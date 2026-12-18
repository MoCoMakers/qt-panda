"""sweep_index — derived per-sweep index over logged continuous-scan frames.

FIRST step of the day-wrap-up chain — authoritative runbook:
TIMELINE_SKILL.md (this folder).  Order: sweep_index.py → /timeline
skill → daylog.py --write → scan-notes summary → make_bundle.py.

The .frames files already hold everything needed for sweep-level replay:
every line carries its own pc_time, and the Y triangle folds one
line-counter cycle (0..2H-1) into an up sweep then a mirrored down sweep
(same mapping as LiveRaster/replay_frames, corrected 2026-07-15).  This
module segments a .frames file into completed sweeps — each with start/end
timestamps, line count, direction, and a partial flag — entirely offline
(no hardware, no COM port; days later is the design case).

The index is DERIVED and regenerable; it never modifies the verbatim data.
Written as <base>.sweeps.json next to the .frames file.

Geometry changes (pixels-per-line) mid-file split the index into epochs;
sweeps only stack within an epoch.  Partial sweeps (scan started/halted
mid-pass, or dropped lines) stay in the index flagged partial — viewable,
not stackable; the raw ISR tap holds their ground truth.

CLI:
    python sweep_index.py <file.frames | day-folder> [--height H]
"""
import bisect
import json
import os
import re
import sys

import numpy as np

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import frame_logger
import reconstruct

# v2 (2026-10-23): segmentation/fold via reconstruct.py; slip-corrected rows (D34) with frozen
# sweep numbering (D39) and a <base>.corrections.json change-log.  Older indexes are rebuilt.
INDEX_VERSION = 7          # v7: path-aware, CRC/flags, tick rows (A10/A11/A17); v6: journaled setpoint
                           # per sweep; v5: quality labels; v4: tilt (D48); v3: CN6
DEFAULT_LINE_INDEX = "slip_corrected"

DEFAULT_HEIGHT = 256
_SID_RE = re.compile(r"_s(\d{13})")


def _session_of(path):
    m = _SID_RE.search(os.path.basename(path))
    return int(m.group(1)) if m else None


def load_frames(frames_path):
    """All line records of a file in memory: list of (t, line, z, e).
    A one-hour run at ~4 Hz lines is tens of MB — fine to hold."""
    return list(frame_logger.read_frames(frames_path))


def _scsz_timeline(frames_path, sidecar):
    """Journaled scan-size changes [(t, nm), ...] covering this run.

    The sidecar's scan_size_nm is captured once at RUN; mid-scan zooms
    only exist as journaled SCSZ commands (20-bit firmware units).
    Convert with the sidecar's own calibration: X-DAC volts per 16-bit
    LSB × piezo nm/V ÷ 16 (20-bit position → 16-bit DAC)."""
    cal = (sidecar.get("settings") or {}).get("calibration") or {}
    v_lsb, nm_v = cal.get("dac_x_v_per_lsb"), cal.get("piezo_x_nm_per_v")
    if not (v_lsb and nm_v):
        return []
    out = []
    for t, cmd in _journal_commands(frames_path, sidecar):
        if cmd.startswith("SCSZ "):
            try:
                units = float(cmd.split()[1])
            except (IndexError, ValueError):
                continue
            out.append((t, round(units * v_lsb * nm_v / 16.0, 4)))
    return out


def _journal_commands(frames_path, sidecar):
    """[(t, cmd), ...] journaled commands of this recording's session (empty if none)."""
    sid = _session_of(frames_path)
    jpath = (os.path.join(os.path.dirname(os.path.abspath(frames_path)),
                          f"session_{sid}.jsonl") if sid else None)
    if not (jpath and os.path.isfile(jpath)):   # bundle moved: try sidecar's
        jpath = (sidecar.get("settings") or {}).get("journal")
    if not (jpath and os.path.isfile(jpath)):
        return []
    out = []
    with open(jpath, errors="replace") as f:
        for ln in f:
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if rec.get("type") == "command":
                out.append((rec.get("t", 0.0), str(rec.get("data", {}).get("cmd", ""))))
    return out


def _setpoint_timeline(frames_path, sidecar):
    """[(t, setpoint ADC counts), ...] from the journaled SETP / CCON commands (the exact value
    the firmware regulated to, whatever the preamp gain)."""
    out = []
    for t, cmd in _journal_commands(frames_path, sidecar):
        v = reconstruct.setpoint_lsb_of_cmd(cmd)
        if v:
            out.append((t, v))
    return out


def _rate_timeline(frames_path, sidecar, t0):
    """[(t, expected emitted lines/s), ...]: the firmware's realised rate after every journaled
    LRAT / IPLN / SPPX / LRPT / SETD change from the recording's start state (sidecar), with
    samples/pixel derived like updateStepSizes() (truncation, clamp 1..4000)."""
    st = sidecar.get("settings") or {}
    cal = st.get("calibration") or {}
    state = {"rate": st.get("line_rate_hz"), "ppl": st.get("pixels_per_line"),
             "sppx": st.get("samples_per_pixel") or 0, "lrpt": st.get("line_repeat") or 1,
             "isr": st.get("isr_rate_hz") or cal.get("control_rate_hz")}

    def realised():
        try:
            dt_us = 1e6 / float(state["isr"])
            rate, ppl = float(state["rate"]), int(state["ppl"])
        except (TypeError, ValueError, ZeroDivisionError):
            return None
        spp = int(state["sppx"]) or int(1e6 / max(rate * dt_us * ppl, 1.0))
        spp = min(max(spp, 1), 4000)
        return 1e6 / (dt_us * spp * ppl * max(int(state["lrpt"]), 1))

    out = [(t0, realised())]
    for t, cmd in _journal_commands(frames_path, sidecar):
        parts = cmd.split()
        if t < t0 or len(parts) < 2:
            continue
        try:
            v = float(parts[1])
        except ValueError:
            continue
        key = {"LRAT": ("rate", v / 100.0), "IPLN": ("ppl", v), "SPPX": ("sppx", v),
               "LRPT": ("lrpt", v), "SETD": ("isr", 1e6 / v if v > 0 else None)}.get(parts[0])
        if key:
            state[key[0]] = key[1]
            out.append((t, realised()))
    return out


def load_records(frames_path):
    """(records, v2) of a file: records = [(t, line, z, e)]; v2 = the full 'G' record dicts when
    every record is one (FW 5.7 LFMT 2), else None."""
    skipped = []
    recs = list(frame_logger.read_records(frames_path, skipped))
    if skipped:
        print(f"  WARNING {os.path.basename(frames_path)}: skipped {len(skipped)} damaged "
              f"region(s), {sum(n for _o, n in skipped)} bytes (crash); records on both sides kept")
    records = [(r["t"], r["line"], r["z"], r["err"]) for r in recs]
    return records, (recs if recs and all(r["fmt"] == 2 for r in recs) else None)


def _crosshatch(sidecar):
    """Did this recording run the cross-hatch sequence (firmware settings first, then intent)?"""
    fw = sidecar.get("fw_settings") or {}
    if fw.get("seq") is not None:
        return int(fw["seq"]) == 1
    return ((sidecar.get("scan_path") or {}).get("sequence") or {}).get("id") == "crosshatch"


def _wrap_frames(records, H, skip=()):
    """v1 frame numbers: one per line-counter cycle (a wrap starts the next), from 0 at the
    start of the file (a recording starts at RUN); a geometry change restarts the count."""
    out, f, prev, n = [None] * len(records), 0, None, None
    for k, (_t, line, z, _e) in enumerate(records):
        if k in skip:
            continue
        if n is not None and len(z) != n:
            f, prev = 0, None
        n = len(z)
        h = H or max(n // 2, 1)
        raw = line % (2 * h)
        if prev is not None and raw < prev:
            f += 1
        out[k], prev = f, raw
    return out


def _line_flags(sweeps, v2, skip, lrpt):
    """Per sweep from the 'G' headers and status: transposed (flag 0x01, majority), line repeat
    (0x02), offset-slew lines (0x08), DAC-clamped lines (0x10, FW 5.8; absent from indexes
    built before it: read n_clamped with .get("n_clamped", 0)), torn and CRC-bad records, and
    lines dropped (sequence gaps between the usable records, less the CRC-bad lines that filled
    them; a CRC-bad record's own sequence number is never read)."""
    for s in sweeps:
        ids = range(s["first_record"], s["last_record"] + 1)
        good = [k for k in ids if k not in skip]
        fl = [int(v2[k].get("flags", 0)) for k in good]
        s["transposed"] = bool(fl) and 2 * sum(f & reconstruct.FLAG_TRANSPOSED for f in fl) > len(fl)
        s["line_repeat"] = (int(lrpt or 0) or None) if any(f & reconstruct.FLAG_LINE_REPEAT
                                                           for f in fl) else 1
        s["slewed_lines"] = [k for k in good if int(v2[k].get("flags", 0)) & reconstruct.FLAG_SLEW]
        s["n_slewed"] = len(s["slewed_lines"])
        s["clamped_lines"] = [k for k in good if int(v2[k].get("flags", 0)) & reconstruct.FLAG_CLAMPED]
        s["n_clamped"] = len(s["clamped_lines"])
        s["motor_lines"] = [k for k in good if int(v2[k].get("flags", 0)) & reconstruct.FLAG_MOTOR]
        s["n_motor"] = len(s["motor_lines"])           # FW 5.9: lines with a motor step
        s["n_torn"] = sum(1 for k in good if v2[k].get("torn"))
        s["n_crc_bad"] = sum(1 for k in ids if k in skip)
        seqs = np.array([v2[k]["seq"] for k in good], np.int64)
        gap = int(np.sum((np.diff(seqs) & 0xFFFF) - 1)) if len(seqs) > 1 else 0
        s["dropped"] = max(gap - s["n_crc_bad"], 0)   # never received (CRC-bad ones are counted apart)


def build_index(frames_path, image_height=None, records=None, line_index=DEFAULT_LINE_INDEX,
                v2=None):
    """Segment a .frames file into sweeps.  Returns the index dict.

    v7 (A10/A11/A17, CRC): path-aware.  The firmware's path (reconstruct.resolve_path: 'G'
    line headers, then fw_settings, then the scan_path block) decides: raster recordings are
    folded into sweeps, any other path is split into frames (dir "frame") that the player and
    Run.frame grid with the path map.  'G' recordings: CRC-bad records are left out of every
    sweep, label, tilt and drop count (listed in crc_bad_records); rows and frames come from the
    tick index; quality labels use the firmware's tick counts; cross-hatch odd frames are
    flagged "transposed" and per-sweep torn / slewed / dropped counts are recorded.  'F'
    recordings index exactly as before (plus the v7 keys)."""
    sidecar = frame_logger.read_sidecar(frames_path) or {}
    settings = sidecar.get("settings", {})
    if records is None:
        records, v2 = load_records(frames_path)
    skip = reconstruct.crc_bad_records(v2)
    block, path_info = reconstruct.resolve_path(sidecar, v2, skip)
    raster = block is None
    # Derive H from the DATA when not told: the sidecar has no
    # "image_height" key, so the old DEFAULT_HEIGHT fallback folded every
    # non-512-px recording at the wrong period — daylog, sweep_player and
    # the timeline draft then saw 0 full sweeps in a 128-px file that
    # really holds 168 (audit 2026-07-31).
    H = reconstruct.derive_height(settings, records, image_height, DEFAULT_HEIGHT)
    # FW 5.7+ stamps the true line (R19 fixed): the recorded VERS (or, unknown, 'G' records /
    # firmware settings: A17) turns the slip correction off; v2 recordings use the tick index.
    lines, li_info = reconstruct.line_indices(records, H, line_index,
                                              firmware=sidecar.get("firmware"), v2=v2,
                                              skip=skip, sidecar=sidecar)
    frames = li_info.pop("frames", None)
    if v2 is not None and frames is None:
        frames = reconstruct.tick_index(records, v2, skip)[1]
    crosshatch = _crosshatch(sidecar)
    if raster:
        if frames is None and crosshatch:
            frames = _wrap_frames(records, image_height or None, skip)
        # Sweep identity always comes from the STAMPED line numbers (D39).  CN6 (v3): each
        # geometry epoch folds at its own height, so a 1024-px stretch inside a recording that
        # started at 512 px is no longer cut into 256-line pieces.  The old segmentation is kept
        # as "legacy" so the player still shows the old day numbers (#1808 stays #1808, D47).
        # An explicit image_height (callers like lattice_fft) keeps one fixed height.
        sweeps, epochs = reconstruct.build_sweeps(records, image_height or None, skip=skip,
                                                  frames=frames)
        legacy, _ = reconstruct.build_sweeps(records, H, skip=skip, frames=frames)
    else:
        segments = int(block["spec"]["segments"])
        seg_lines = lines if li_info.get("mode") == "tick" else None
        sweeps, epochs = reconstruct.build_frames(records, segments, seg_lines, skip, frames)
        legacy = sweeps
    legacy_same = ([(s["first_record"], s["last_record"]) for s in sweeps]
                   == [(s["first_record"], s["last_record"]) for s in legacy])
    # legacy numbers of each sweep: the legacy sweeps overlapping its records (both lists are
    # in record order: one bisect per sweep, not a scan of every legacy sweep)
    leg_last = [l["last_record"] for l in legacy]
    for s in sweeps:
        s.setdefault("H", H)
        j = bisect.bisect_left(leg_last, s["first_record"])
        s["legacy"] = []
        while j < len(legacy) and legacy[j]["first_record"] <= s["last_record"]:
            s["legacy"].append(legacy[j]["i"])
            j += 1
        if v2 is None and "frame" in s:      # v1: the cross-hatch parity of the counted frame
            s["transposed"] = crosshatch and s.get("frame") is not None and s["frame"] % 2 == 1
    if v2 is not None:
        lrpt = ((sidecar.get("fw_settings") or {}).get("lrpt") or settings.get("line_repeat"))
        _line_flags(sweeps, v2, skip, lrpt)
    _flag_timing(sweeps, _rate_timeline(frames_path, sidecar,
                                        records[0][0] if records else 0.0))
    # quality labels (Z state, current shares): before the tilt, which needs tracking sweeps
    # setpoint in firmware ADC counts per sweep: the journaled SETP/CCON in force (exact,
    # preamp gain included); the sidecar's setpoint_pa assumed the 1X preamp (Sep 17 ran 5X)
    sp_line = _setpoint_timeline(frames_path, sidecar)
    for s in sweeps:
        sp = None
        for t, v in sp_line:
            if t <= s["t_start"]:
                sp = v
            else:
                break
        s["setpoint_lsb"] = sp or reconstruct.setpoint_lsb_of(settings)
        s["setpoint_from"] = "journal" if sp else "sidecar"
        s.update(reconstruct.sweep_quality(records, s, s["setpoint_lsb"], v2, skip))
    if raster:
        tilt_pairs = _measure_tilt(records, sweeps, epochs,
                                   None if line_index == "stamped" else lines, skip, frames)
    else:
        tilt_pairs = []
        for s in sweeps:
            s["tilt"] = None
    if li_info.get("mode") == "slip_corrected" and frames_path and records:
        n_remap = sum(e.get("n_remapped", 0) for e in li_info.get("epochs", []))
        if n_remap:                          # trail details; written by write_index only
            stamps = [r[1] for r in records]
            changed = [k for k, (a, b) in enumerate(zip(stamps, lines)) if a != b]
            li_info["affected_sweeps"] = [s["i"] for s in sweeps if s["last_record"] >= changed[0]]
            li_info["mapping"] = "records >= slip_phase_from_record: corrected = (stamped - 1) mod bins"
            li_info["examples"] = [[k, stamps[k], lines[k]] for k in changed[:8]]

    # per-sweep physical scale: last journaled SCSZ at or before each
    # sweep's start (mid-scan zooms make the sidecar's single value stale)
    scsz = _scsz_timeline(frames_path, sidecar)
    for s in sweeps:
        nm = None
        for t, v in scsz:
            if t <= s["t_start"]:
                nm = v
            else:
                break
        if nm is not None:
            s["scan_size_nm"] = nm

    return {
        "index_version": INDEX_VERSION,
        "line_index": line_index,
        "line_index_info": li_info,
        "firmware": sidecar.get("firmware"),
        "source": os.path.basename(frames_path),
        "session": _session_of(frames_path),
        "image_height": H,
        "settings": settings,
        "t_start": records[0][0] if records else None,
        "t_end": records[-1][0] if records else None,
        "n_records": len(records),
        "epochs": epochs,
        "sweeps": sweeps,
        "legacy_same": legacy_same,
        "tilt_pairs": tilt_pairs,
        "legacy_sweeps": [] if legacy_same else
            [[l["i"], l["t_start"], l["first_record"], l["last_record"]] for l in legacy],
        "raster": raster,
        "scan_path": block,
        "path_info": path_info,
        "fw_settings": sidecar.get("fw_settings"),
        "frame_format": 2 if v2 is not None else 1,
        "crc_bad_records": sorted(skip),
        "n_torn": sum(1 for r in v2 if r.get("torn")) if v2 else 0,
    }


# Expected emitted-line rate from the sidecar (requested rate; the realised one in v2
# sidecars), and a flag when a sweep's PC-timed rate is more than 30% off (CN6: 34 Sep 24
# sweeps, mostly around dropped lines, were silently mistimed).  PC times only: v2
# recordings get exact tick timing from timebase.py.
TIMING_TOLERANCE = 0.30


def _flag_timing(sweeps, timeline):
    """Per sweep: measured PC-timed line rate, the expected rate in force at its start
    (journaled settings), and timing_suspect when they differ by more than 30%."""
    for s in sweeps:
        dt = s["t_end"] - s["t_start"]
        rate = (s["lines"] - 1) / dt if s["lines"] > 1 and dt > 0 else None
        exp = None
        for t, r in timeline:
            if t <= s["t_start"]:
                exp = r
            else:
                break
        s["line_rate_hz"] = rate
        s["expected_line_rate_hz"] = exp
        s["timing_suspect"] = bool(exp and rate and abs(rate / exp - 1.0) > TIMING_TOLERANCE)


def _measure_tilt(records, sweeps, epochs, lines, skip=None, frames=None):
    """Sample tilt is expected on almost every sample (operator 2026-10-24) and must not be
    read as Z drift.  Per complete sweep: the Z-trace plane slopes (gx along X, gy across rows,
    Z units per pixel) and the time per row; per adjacent up/down pair: tilt and Z drift
    separated (reconstruct.tilt_and_zdrift).  Raw Z units; the sweep's nm/px converts them."""
    halves = {e["epoch"]: e["pixels_per_direction"] for e in epochs}
    for s in sweeps:
        s["tilt"] = None
        # only where Z tracked: frozen or railed sweeps have zero slope by construction
        if s["partial"] or s["lines"] < 4 or s.get("z_state", "tracking") != "tracking":
            continue
        # fold axes (rows = slow axis = time) also for transposed sweeps: gy is then the
        # slope across lines, gx along them, as tilt_and_zdrift expects
        img = reconstruct.sweep_image(records, s, s["H"], halves.get(s["epoch"]) or 1,
                                      "z_trace", lines, skip, frames, transpose=False)
        p = reconstruct.plane_fit(img)
        if p is not None:
            dt = (s["t_end"] - s["t_start"]) / max(s["lines"] - 1, 1)
            s["tilt"] = {"gx": p[0], "gy": p[1], "dt_row": dt}
    pairs = []
    full = [s for s in sweeps if s.get("tilt")]
    for a, b in zip(full, full[1:]):
        if a["dir"] != b["dir"] and a["epoch"] == b["epoch"] and b["i"] == a["i"] + 1:
            up, down = (a, b) if a["dir"] == "up" else (b, a)
            r = reconstruct.tilt_and_zdrift(up["tilt"], down["tilt"])
            if up.get("transposed"):          # fold X/Y are the physical Y/X of this frame
                r["tilt_x"], r["tilt_y"] = r["tilt_y"], r["tilt_x"]
                r["transposed"] = True
            r.update(up=up["i"], down=down["i"])
            pairs.append(r)
    return pairs


def index_path(frames_path):
    return frames_path[:-len(".frames")] + ".sweeps.json"


def write_index(frames_path, image_height=None):
    idx = build_index(frames_path, image_height)
    with open(index_path(frames_path), "w") as f:
        json.dump(idx, f, indent=1)
    # D34 change-log trail beside the persisted index (build_index alone stays read-only)
    if idx["line_index_info"].get("affected_sweeps"):
        reconstruct.write_corrections(frames_path, idx["line_index_info"])
    return idx


def load_or_build(frames_path, image_height=None):
    """Cached index, rebuilt automatically when the .frames file is newer
    than its index — so reviewing TODAY mid-session always sees the
    sweeps recorded since the last build."""
    p = index_path(frames_path)
    try:
        if os.path.getmtime(p) >= os.path.getmtime(frames_path):
            with open(p) as f:
                idx = json.load(f)
            if idx.get("index_version") == INDEX_VERSION:
                return idx
    except (OSError, ValueError):
        pass
    return write_index(frames_path, image_height)


def sweep_image(records, sweep, H, half, channel="z_trace", lines=None, skip=None, frames=None):
    """(H, half) float32 image of one sweep; NaN rows = lines never
    received (partial sweep / drops), so viewers can show them distinctly.
    channel: z_trace | z_retrace | e_trace | e_retrace.  `lines` = corrected
    line indices (line_indices_for); None = stamped (the pre-v2 behaviour).
    skip / frames: CRC-bad records and per-record frames (v2, line_frames_for).
    Cross-hatch odd frames come back in physical axes (reconstruct.sweep_image)."""
    return reconstruct.sweep_image(records, sweep, H, half, channel, lines, skip, frames)


def line_indices_for(records, idx, mode=None, v2=None):
    """Line indices for a recording's records under the index's mode (or `mode`)."""
    return line_frames_for(records, idx, mode, v2)[0]


def line_frames_for(records, idx, mode=None, v2=None):
    """(line indices, per-record frames or None) under the index's mode (or `mode`); v2 = the
    'G' record dicts (load_records), which give the tick index and the frames."""
    mode = mode or idx.get("line_index", "stamped")
    skip = frozenset(idx.get("crc_bad_records") or ())
    frames = reconstruct.tick_index(records, v2, skip)[1] if v2 is not None else None
    if mode == "stamped":
        return [r[1] for r in records], frames
    lines, _ = reconstruct.line_indices(records, idx["image_height"], mode,
                                        firmware=idx.get("firmware"), v2=v2, skip=skip,
                                        sidecar={"fw_settings": idx.get("fw_settings")})
    return lines, frames


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "."
    height = None
    if "--height" in sys.argv:
        height = int(sys.argv[sys.argv.index("--height") + 1])
    files = ([target] if target.endswith(".frames") else
             sorted(os.path.join(target, n) for n in os.listdir(target)
                    if n.endswith(".frames")))
    total = 0
    for fp in files:
        idx = write_index(fp, height)
        full = sum(1 for s in idx["sweeps"] if not s["partial"])
        part = len(idx["sweeps"]) - full
        total += len(idx["sweeps"])
        print(f"{os.path.basename(fp)}: {full} full + {part} partial sweeps, "
              f"{len(idx['epochs'])} epoch(s)")
    print(f"indexed {len(files)} files, {total} sweeps")


if __name__ == "__main__":
    main()
