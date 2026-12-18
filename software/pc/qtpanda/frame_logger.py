"""frame_logger — verbatim capture of continuous-scan line frames (roadmap L1).

The continuous-scan push stream (binary 'L' frames: line number + per-pixel
averaged Z and error, up to ~48.8 Hz at 512 px) previously painted the raster
and evaporated — the 2026-07-09 EMI test frames survive only as screenshots.
This module writes every frame verbatim to disk, before any GUI fan-out, so a
run can be replayed (replay/sweep_player.py; replay_frames.py rebuilds the final live buffers)
and analyzed raw.  For images use read_records(): read_frames() drops the line header flags
(cross-hatch transpose, rotation, slew, clamp) and the CRC status, so it must never feed a
display (audit 2026-11-05).

Qt-free.  The GUI connects ``on_line`` to ScanController.lineReady *ahead of*
the LiveRaster connection (Qt invokes slots in connection order), so a frame
is on disk before it is drawn.

File pair per run:
  <base>.frames — binary, little-endian records:
        magic 'F' (1B) | pc_time f64 | line_number u16 | pixels u16
        | z int32[pixels] | err int32[pixels]
        magic 'G' (FW 5.7 'V' frames, pipeline v2): pc_time f64 | line u16
        | bins u16 | tick u32 | boot u16 | seq u16 | frame u16 | path u8
        | flags u8 | status u8 | z i32[N] | err i32[N] | sum_adc i32[N]
        | sum_log i32[N] | n_valid u16[N] | n_clip u16[N] | n_lost u16[N]
        A v1 stream is still written as 'F' records, byte-identical to before;
        read_frames() yields (t, line, z, err) from either, read_records() all.
  <base>.json   — sidecar: settings snapshot at start, then finalized at stop
        with n_frames / drop stats / t_end (rewritten in place, so a crash
        mid-run leaves the start-time sidecar plus all frames flushed so far).

Drop detection: firmware line numbers increment and wrap at the line count;
any jump is counted (dropped = (line - last - 1) mod wrap) — truncation is
never silent (same principle as the broker's drop counters).
"""
import json
import os
import struct
import time

import numpy as np

import data_paths
import session_journal

_REC_HEAD = struct.Struct('<BdHH')   # magic, pc_time, line_number, pixels
_MAGIC = 0x46                        # 'F'
_G_HEAD = struct.Struct('<BdHHIHHHBBB')  # 'G' + pc_time, line, bins, tick, boot, seq, frame,
_MAGIC_G = 0x47                          #   path, flags, status  (pipeline v2)
FORMAT_VERSION = 2                       # sidecar: writer understands 'F' and 'G'


class FrameLogger:
    def __init__(self, log_dir=None):
        # None -> today's data_paths folder, resolved at each start()
        self.log_dir = log_dir
        self._f = None
        self.base_path = None
        self._sidecar = None
        self.n_frames = 0
        self.n_dropped = 0
        self._last_line = None
        self._wrap = None

    # -- lifecycle ---------------------------------------------------------
    def start(self, settings=None, scan_path=None, firmware=None):
        """Open a new .frames/.json pair; ``settings`` is a plain dict snapshot
        of everything needed for faithful replay (geometry, feedback, bias,
        calibration...).  Closes any prior run first."""
        self.stop()
        log_dir = self.log_dir or data_paths.day_dir()
        os.makedirs(log_dir, exist_ok=True)
        base = os.path.join(
            log_dir,
            f"scan_{int(time.time() * 1000)}{session_journal.tag()}")
        self.base_path = base
        self._f = open(base + ".frames", "ab")
        self.n_frames = 0
        self.n_dropped = 0
        self._last_line = None
        self._wrap = None
        self._last_seq = None
        self.n_torn = 0
        self.n_crc_bad = 0
        self.n_slewed = 0
        self._sidecar = {
            "t_start": time.time(),
            "session": session_journal.session_id(),
            "format_version": FORMAT_VERSION,
            "firmware": firmware,           # VERS reply (None = not known at start)
            "boot_ids": [],                 # from 'G' records (FW 5.7 LFMT 2)
            "scan_path": scan_path,         # scan_paths block (None = legacy raster)
            "settings": settings or {},     # the GUI's values (intent)
            # D65: the firmware's own report at RUN (the reference) + tick-stamped later ones
            "fw_settings": None,
            "fw_changes": [],
            "settings_check": None,         # intent vs firmware: [(key, intent, firmware)]
            "format": "F:<BdHH then z:int32[pixels] then err:int32[pixels], "
                      "little-endian; G: see frame_logger docstring",
        }
        self._write_sidecar()
        session_journal.record("scan_frames_start", path=base + ".frames")
        return base + ".frames"

    def stop(self):
        if self._f is None:
            return None
        path = self.base_path + ".frames"
        try:
            self._f.close()
        except OSError:
            pass
        self._f = None
        self._sidecar.update({
            "t_end": time.time(),
            "n_frames": self.n_frames,
            "n_dropped_lines": self.n_dropped,
            "n_torn_lines": self.n_torn,
            "n_crc_bad_lines": self.n_crc_bad,
            "n_offset_slew_lines": self.n_slewed,   # 'G' flag 0x08: offset moving (F5)
        })
        self._write_sidecar()
        session_journal.record("scan_frames_stop", path=path)
        if self.n_dropped:
            session_journal.note(
                f"frame log {os.path.basename(path)}: "
                f"{self.n_dropped} dropped line(s) detected", src="auto")
        return path

    def is_active(self):
        return self._f is not None

    def status(self):
        return {
            "active": self.is_active(),
            "path": (self.base_path + ".frames") if self.base_path else None,
            "frames": self.n_frames,
            "dropped_lines": self.n_dropped,
        }

    def set_firmware(self, vers):
        """VERS reply that arrived after start() (the GUI asks when a reader owns the port)."""
        if self._sidecar is not None and vers and self._sidecar.get("firmware") != vers:
            self._sidecar["firmware"] = vers
            self._write_sidecar()

    # -- per-record sink (connect to ScanController.recordReady) ------------
    def on_record(self, rec):
        """serial_reader.LineRecord: fmt 1 -> exactly on_line(); fmt 2 -> a 'G' record."""
        if getattr(rec, "fmt", 1) != 2:
            self.on_line(rec.line, rec.z, rec.err)
            return
        if self._f is None:
            return
        n = int(min(len(rec.z), len(rec.err)))
        self._f.write(_G_HEAD.pack(_MAGIC_G, time.time(), int(rec.line) & 0xFFFF, n,
                                   int(rec.tick) & 0xFFFFFFFF, int(rec.boot) & 0xFFFF,
                                   int(rec.seq) & 0xFFFF, int(rec.frame) & 0xFFFF,
                                   int(rec.path_id) & 0xFF, int(rec.flags) & 0xFF,
                                   (1 if rec.torn else 0)
                                   | (2 if getattr(rec, "crc_ok", None) is False else 0)))
        for arr, dt in ((rec.z, '<i4'), (rec.err, '<i4'), (rec.sum_adc, '<i4'),
                        (rec.sum_log, '<i4'), (rec.n_valid, '<u2'), (rec.n_clip, '<u2'),
                        (rec.n_lost, '<u2')):
            self._f.write(np.asarray(arr, dtype=dt)[:n].tobytes())
        self._f.flush()
        self.n_frames += 1
        if getattr(rec, "crc_ok", None) is False:
            self.n_crc_bad += 1
            return          # recorded as received; its header fields are not trusted
        if rec.torn:
            self.n_torn += 1
        if int(rec.flags) & 0x08:
            self.n_slewed += 1
        if rec.boot not in self._sidecar["boot_ids"]:
            self._sidecar["boot_ids"].append(int(rec.boot))
            self._write_sidecar()
        # exact drop count from the firmware sequence (a RUN restarts it at 0)
        if self._last_seq is not None and rec.seq != 0:
            self.n_dropped += (rec.seq - self._last_seq - 1) & 0xFFFF
        self._last_seq = rec.seq

    def on_fw_config(self, cfg, mismatches=None):
        """D65: a parsed CFG report (fw_config.parse_cfg).  The first RUN report becomes
        ``fw_settings``; every report (RUN included) is kept in order in ``fw_changes``."""
        if self._f is None or not cfg:
            return
        if cfg.get("cmd", "").strip() == "RUN" and self._sidecar["fw_settings"] is None:
            # the report verbatim, plus the names replay reads (reconstruct.resolve_path)
            fs = dict(cfg)
            fs.update(scan_size=cfg.get("size"), path_id=cfg.get("path"),
                      path_params=cfg.get("p"), rot_cos_q15=cfg.get("cos"),
                      rot_sin_q15=cfg.get("sin"),
                      isr_hz=(1e6 / cfg["dt_us"]) if cfg.get("dt_us") else None)
            self._sidecar["fw_settings"] = fs
            if mismatches is not None:
                self._sidecar["settings_check"] = [list(m) for m in mismatches]
        self._sidecar["fw_changes"].append(cfg)
        self._write_sidecar()

    def _write_sidecar(self):
        with open(self.base_path + ".json", "w") as f:
            json.dump(self._sidecar, f, indent=2)

    # -- per-frame sink (connect to lineReady, BEFORE the raster) ----------
    def on_line(self, line_number, z_arr, err_arr):
        if self._f is None:
            return
        z = np.asarray(z_arr, dtype='<i4')
        e = np.asarray(err_arr, dtype='<i4')
        n = int(min(len(z), len(e)))
        self._f.write(_REC_HEAD.pack(_MAGIC, time.time(),
                                     int(line_number) & 0xFFFF, n))
        self._f.write(z[:n].tobytes())
        self._f.write(e[:n].tobytes())
        self._f.flush()               # a crash loses at most one frame
        self.n_frames += 1

        # Drop accounting.  The firmware wraps its line counter at
        # pixelsPerLine, which equals this record's pixel count — no
        # inference needed.  A geometry change (pixel count changes) or a
        # scan restart (counter reset to 0 from far away) starts a fresh
        # stream instead of being counted: the old inferred-wrap scheme
        # booked ~448 phantom drops per sweep after a 512→64 px change
        # (67,129 "dropped" lines on 2026-07-31 were this artifact).
        if self._wrap != n:
            if self._wrap is not None:
                self._last_line = None    # geometry changed: new stream
            self._wrap = n
        if self._last_line is not None and self._wrap:
            gap = (line_number - self._last_line - 1) % self._wrap
            if line_number == 0 and gap > self._wrap // 2:
                gap = 0                   # counter reset (RUN), not drops
            if gap:
                self.n_dropped += gap
        self._last_line = line_number


# -- reading back -----------------------------------------------------------
_CHUNK = 8 << 20


def _record_size_at(buf, pos):
    """Size of a plausible record whose header starts at buf[pos], else None.
    Plausible = known magic, 1..4096 pixels, PC time inside 2020..2040.
    Caller guarantees the full header is in buf."""
    m = buf[pos]
    if m == _MAGIC:
        _, t, _line, n = _REC_HEAD.unpack_from(buf, pos)
        size = _REC_HEAD.size + 8 * n
    elif m == _MAGIC_G:
        _, t, _line, n = _G_HEAD.unpack_from(buf, pos)[:4]
        size = _G_HEAD.size + 22 * n
    else:
        return None
    if not (0 < n <= 4096 and 1.58e9 < t < 2.21e9):
        return None
    return size


def _plausible_at(need, view):
    """True when a plausible record starts at the read position and is followed by
    another plausible record header or by end of file (resync after a damaged region)."""
    if not need(_G_HEAD.size):
        return False
    buf, pos = view()
    size = _record_size_at(buf, pos)
    if size is None:
        return False
    if not need(size + 1):
        return need(size)                 # record runs exactly to EOF
    if not need(size + _G_HEAD.size):
        return False
    buf, pos = view()
    return _record_size_at(buf, pos + size) is not None


def read_records(path, skipped=None):
    """Yield every record as a dict: always t, line, z, err, fmt; for 'G' records also tick,
    boot, seq, frame, path_id, flags, torn, sum_adc, sum_log, n_valid, n_clip, n_lost.
    Stops cleanly at a truncated trailing record (crash mid-write).  A damaged region in the
    middle (a hard crash tore a record, 2026-11-12) is skipped up to the next valid record
    instead of losing the rest of the file; pass a list as `skipped` to receive
    (file_offset, n_bytes) per skipped region.  Reads 8 MB chunks and parses records out of
    them; arrays are views into the chunk (audit Q2: 3 reads per record dominated index
    builds on 1 GB days)."""
    if skipped is None:
        skipped = []
    with open(path, "rb") as f:
        buf, pos, base = b"", 0, 0        # base = file offset of buf[0]

        def need(k):
            nonlocal buf, pos, base
            if len(buf) - pos >= k:
                return True
            base += pos
            buf = buf[pos:] + f.read(max(_CHUNK, k))
            pos = 0
            return len(buf) >= k

        while True:
            if not need(1):
                return
            m = buf[pos]
            if m == _MAGIC:
                if not need(_REC_HEAD.size):
                    return
                _, t, line, n = _REC_HEAD.unpack_from(buf, pos)
                if not need(_REC_HEAD.size + 8 * n):
                    return
                o = pos + _REC_HEAD.size
                yield {"t": t, "line": line, "fmt": 1,
                       "z": np.frombuffer(buf, '<i4', n, o),
                       "err": np.frombuffer(buf, '<i4', n, o + 4 * n)}
                pos = o + 8 * n
            elif m == _MAGIC_G:
                if not need(_G_HEAD.size):
                    return
                (_, t, line, n, tick, boot, seq, frame, path_id, flags,
                 status) = _G_HEAD.unpack_from(buf, pos)
                if not need(_G_HEAD.size + 22 * n):
                    return
                o = pos + _G_HEAD.size
                rec = {"t": t, "line": line, "fmt": 2, "tick": tick, "boot": boot,
                       "seq": seq, "frame": frame, "path_id": path_id,
                       "flags": flags, "torn": bool(status & 1),
                       "crc_bad": bool(status & 2)}
                for key, dt, size in (("z", '<i4', 4), ("err", '<i4', 4), ("sum_adc", '<i4', 4),
                                      ("sum_log", '<i4', 4), ("n_valid", '<u2', 2),
                                      ("n_clip", '<u2', 2), ("n_lost", '<u2', 2)):
                    rec[key] = np.frombuffer(buf, dt, n, o)
                    o += size * n
                pos = o
                yield rec
            else:
                # Damaged region (a record torn by a hard crash, 2026-11-12): skip to the next
                # byte where a plausible record starts and is followed by another record or EOF.
                start = base + pos
                while True:
                    pos += 1
                    if not need(1):
                        skipped.append((start, base + pos - start))
                        return
                    if _plausible_at(need, lambda: (buf, pos)):
                        break
                skipped.append((start, base + pos - start))


def read_frames(path):
    """Yield (pc_time, line_number, z int32[], err int32[]) from a .frames
    file of any version ('F' and 'G' records).  Stops cleanly at a truncated
    trailing record (crash mid-write)."""
    for r in read_records(path):
        yield r["t"], r["line"], r["z"], r["err"]


def read_sidecar(frames_path):
    """The sidecar dict for a .frames path (or {} if absent)."""
    path = frames_path.replace(".frames", ".json")
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}
