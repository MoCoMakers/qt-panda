"""Software emulator of the dans-software-port Teensy firmware.

Purpose
-------
Everything in `SMOKE_TEST.md` is gated on physical hardware. This module lets
the *software* continuous-scan path — `stm_control` → `SerialReaderThread` →
`ScanController` → `live_raster` — be exercised end-to-end with no instrument,
so the C/D/E test groups can be rehearsed (and regression-tested) off the bench.

Scope / fidelity
----------------
`EmulatedSerial` is a drop-in for `serial.Serial` (the subset the codebase
actually uses: ``write``, ``read``, ``readline``, ``in_waiting`` /
``inWaiting()``, ``cancel_read``, ``close``, ``is_open``, ``timeout``). It
models the *protocol and frame bytes* faithfully — byte-exact to
``binary_frame.hpp`` and the `main.ino` command dispatcher — and the *state
machine* (setpoint gate on `ENGA`, `is_scanning` flag, mid-scan parameter
changes). It does **not** model analog physics: the topography is a fixed
synthetic surface. It is a wiring/throughput/UI harness, not a control-loop
simulator, and is no substitute for the bench.

Usage
-----
GUI:           open the serial port with device name ``EMU`` (see
               ``stm_control.STM_Control.open``).
Headless demo: ``python emulator/firmware_emulator.py``  (drives a full
               C5→E2 cycle through the real ``SerialReaderThread`` and
               prints frame stats).

Note
----
This folder is a transient development harness. It is **excluded from the
public repo** (see ``emulator/README.md`` and the ``.gitignore`` entry).
``stm_control`` imports it lazily and only when the device name is ``EMU``,
so deleting this folder cannot affect the shippable code.
"""
from __future__ import annotations

import math
import os
import random
import struct
import sys
import threading
import time

# Faithful to teensy/arduinosrc/main/main.ino:checkSerial()
CMD_LENGTH = 4

# z_pos amplitude (20-bit-ish). Kept well inside int32 and inside the
# >>shift+32768 mapping ScanController applies to drive the Z gauge.
_Z_BASE = 0
_Z_AMPL = 180_000


def _surface(x, y):
    """FW 5.7 emulation: a fixed bumpy sample in tip-position units (20-bit X/Y), so offsets,
    rotation and non-raster paths image the same features where the tip actually is."""
    return (math.sin(2 * math.pi * x / 7000.0) * math.cos(2 * math.pi * y / 10000.0)
            + 0.35 * math.sin(2 * math.pi * x / 1900.0))


def _test_surface():
    """Optional tilt / bow / catch-up model for surface-profile tests (D69), off unless
    QTPANDA_EMU_SURFACE="tilt_x,tilt_y,bow,lag" is set.  Height = -z; tilt in z units per position
    unit, bow in z units per position unit squared (radial: Z depends on the distance from the scan
    centre, like a bending disc scanner), lag = extra ADC counts per z unit of climb between pixels
    (the current rises while the height control lags uphill, falls downhill)."""
    raw = os.environ.get("QTPANDA_EMU_SURFACE")
    if not raw:
        return None
    tx, ty, bow, lag = (float(v) for v in raw.split(","))
    return tx, ty, bow, lag


def _build_L_frame(line_no: int, z, err) -> bytes:
    """0x4C | u16 line | u16 pixels | i32 z[N] BE | i32 err[N] BE | 0x0A.

    Identical layout to binary_frame.hpp::emitBinaryFrame and to the
    tests/conftest.py::build_L_frame the parser tests already lock down.
    """
    assert len(z) == len(err)
    n = len(z)
    out = bytearray()
    out.append(0x4C)
    out += struct.pack(">H", line_no & 0xFFFF)
    out += struct.pack(">H", n & 0xFFFF)
    out += b"".join(struct.pack(">i", int(v)) for v in z)
    out += b"".join(struct.pack(">i", int(v)) for v in err)
    out.append(0x0A)
    return bytes(out)


def _build_V_frame(line_no, z, err, tick, boot, seq, frame, path_id, flags,
                   sum_adc, sum_log, n_valid, n_clip, n_lost, torn=False) -> bytes:
    """FW 5.7 'V' frame, byte-exact to binary_frame.hpp::emitLineFrameV2Body plus
    the status byte and 0x0A that emitPendingLine() appends."""
    n = len(z)
    out = bytearray(b"V")
    out += struct.pack(">HHIHHHBB", line_no & 0xFFFF, n, tick & 0xFFFFFFFF, boot & 0xFFFF,
                       seq & 0xFFFF, frame & 0xFFFF, path_id, flags)
    out += struct.pack(f">{n}i", *[int(v) for v in z])
    out += struct.pack(f">{n}i", *[int(v) for v in err])
    out += struct.pack(f">{n}i", *[int(v) for v in sum_adc])
    out += struct.pack(f">{n}i", *[int(v) for v in sum_log])
    out += struct.pack(f">{n}H", *[int(v) for v in n_valid])
    out += struct.pack(f">{n}H", *[int(v) for v in n_clip])
    out += struct.pack(f">{n}H", *[int(v) for v in n_lost])
    out.append(1 if torn else 0)
    out += struct.pack(">H", _crc16(bytes(out)))      # CRC-16 over magic..status (D51)
    out.append(0x0A)
    return bytes(out)


def _crc16(data):
    import os as _os, sys as _sys
    here = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    if here not in _sys.path:
        _sys.path.insert(0, here)
    import frame_crc
    return frame_crc.crc16(data)


def _build_S_frame(t_ms, adc, dac_z, bias, steps, flags) -> bytes:
    """0x53 | u32 t | i16 adc | u16 dac_z | u16 bias | i32 steps | u8 flags | 0x0A."""
    return b"S" + struct.pack(">IhHHiB", t_ms & 0xFFFFFFFF, int(adc), int(dac_z) & 0xFFFF,
                              int(bias) & 0xFFFF, int(steps), flags) + b"\n"


def stamped_line(k, bins, fw="5.8"):
    """Line number the firmware stamps on the k-th line since RUN (k = 0, 1, ...).
    FW 5.6 (R19 slip): the first frame is stamped 0..bins-2 then 0, every later line
    true + 1; FW 5.7 and later: the true index.  Proved against scan_paths.FirmwareRasterRef."""
    if fw != "5.6":
        return k % bins
    if k < bins:
        return k if k < bins - 1 else 0
    return (k % bins + 1) % bins


def _build_M_frame(idx: int, bias: int, in_phase: int, quad: int) -> bytes:
    """0x4D | u16 idx | i32 bias | i32 in | i32 quad | 0x0A."""
    out = bytearray()
    out.append(0x4D)
    out += struct.pack(">H", idx & 0xFFFF)
    out += struct.pack(">i", int(bias))
    out += struct.pack(">i", int(in_phase))
    out += struct.pack(">i", int(quad))
    out.append(0x0A)
    return bytes(out)


class EmulatedSerial:
    """pyserial-compatible emulator of the STM firmware."""

    def __init__(self, timeout: float = 1.0, fw: str = "5.9"):
        self.timeout = timeout
        self.is_open = True
        # "5.9" (default: today's firmware; as 5.8 on the wire plus the MOTQ capability: the motor
        # queue itself is not modelled here, MTMV is instant), "5.8", "5.7" (rotate-then-swap
        # cross-hatch, no 0x10 flag) or "5.6" (legacy wire behaviour)
        self._fw = fw
        self._v57 = fw != "5.6"        # the FW 5.7 command set and scan (also in 5.8)
        self._fw58 = fw not in ("5.6", "5.7")

        # --- emulated firmware state -------------------------------------
        # power-on/RSET bias: FW 5.7 boots to +40 mV (BIAS_DEFAULT_DAC, 2026-10-30); 5.6 to 0 V
        self._bias = 32331 if self._v57 else 32768
        self._dac_x = 32768
        self._dac_y = 32768
        self._dac_z = 32768
        self._adc = 0
        self._steps = 0
        self._is_approaching = False
        self._is_const_current = False
        self._is_scanning = False
        self._t0 = time.monotonic()

        self._setpoint = None          # None until SETP — gates ENGA (C5)
        self._engaged = False
        self._kp = 0.0
        self._ki = 0.0
        self._scan_size = 50_000
        self._pixels_per_line = 256    # IPLN; even by convention
        self._line_rate_hz = 1.0       # LRAT / 100
        self._x_ofs = 0
        self._y_ofs = 0
        self._control_dt_us = 40       # SETD
        self._sppx = 0                 # SPPX override (0 = derived)
        self._lrpt = 1                 # LRPT
        self._rawd = 0                 # RAWD decimation (state only)
        self._sppr = 0                 # SPPR rounding
        # FW 5.7 state
        self._boot = random.getrandbits(16)
        self._lfmt = 1
        self._vthr = (64, 32000)
        self._vofs = 0
        self._ramp = True
        self._prot = 1
        self._cfgr = False                 # D65: CFG reports (CFGR 1)
        self._line_buf = ""
        self._path = {"id": 0, "p": [0, 0, 0, 0], "cos": 32768, "sin": 0, "seq": 0}
        self._refused = 0
        self._last_refused = "----"
        self._err = None
        self._seq = 0
        self._strm_hz = 0
        self._strm_thread = None
        self._strm_stop = threading.Event()

        # --- I/O plumbing ------------------------------------------------
        self._out = bytearray()
        self._lock = threading.Lock()
        self._data_ready = threading.Condition(self._lock)
        self._cancelled = False

        self._scan_thread = None
        self._ref = None                      # fw_ref of the running FW 5.7 scan
        self._scan_stop = threading.Event()
        self._line_no = 0

    # ====================================================================
    # pyserial surface
    # ====================================================================
    def write(self, data: bytes) -> int:
        # The PC sends exactly one command per write() (stm_control.send_cmd);
        # mirror checkSerial(): first CMD_LENGTH bytes are the command, the
        # remainder is the parseInt/parseFloat argument tail.
        if not data:
            return 0
        text = data.decode("ascii", errors="replace")
        if self._prot == 2:            # PROT 2: newline-terminated lines, OK/ERR replies
            self._line_buf += text
            while "\n" in self._line_buf:
                line, self._line_buf = self._line_buf.split("\n", 1)
                line = line.rstrip("\r")
                if not line:
                    continue
                cmd = (line[:CMD_LENGTH]).ljust(CMD_LENGTH)
                self._err, self._known = None, True
                self._dispatch(cmd, line[CMD_LENGTH:].strip())
                if self._prot != 2:    # "PROT 1" switched back: no reply
                    continue
                if not self._known:
                    self._emit_ascii(f"ERR unknown {cmd}")
                elif self._err:
                    self._emit_ascii(self._err)
                else:
                    self._emit_ascii(f"OK {cmd}")
            return len(data)
        if len(data) < CMD_LENGTH:
            return len(data)
        cmd, args = text[:CMD_LENGTH], text[CMD_LENGTH:].strip()
        self._dispatch(cmd, args)
        return len(data)

    def read(self, n: int = 1) -> bytes:
        """Block up to ``timeout`` for data; return what's available (or b'')."""
        deadline = time.monotonic() + (self.timeout or 0)
        with self._data_ready:
            while not self._out and not self._cancelled and self.is_open:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return b""
                self._data_ready.wait(remaining)
            if self._cancelled:
                self._cancelled = False
                return b""
            chunk = bytes(self._out[:n])
            del self._out[:n]
            return chunk

    def readline(self) -> bytes:
        """Read up to and including the next 0x0A, or until timeout."""
        deadline = time.monotonic() + (self.timeout or 0)
        line = bytearray()
        while True:
            with self._data_ready:
                idx = self._out.find(b"\n")
                if idx != -1:
                    line += self._out[: idx + 1]
                    del self._out[: idx + 1]
                    return bytes(line)
                if self._out:
                    line += self._out
                    self._out.clear()
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not self.is_open:
                    return bytes(line)
                self._data_ready.wait(remaining)

    @property
    def in_waiting(self) -> int:
        with self._lock:
            return len(self._out)

    def inWaiting(self) -> int:          # legacy pyserial spelling (stm_control)
        return self.in_waiting

    def cancel_read(self):
        with self._data_ready:
            self._cancelled = True
            self._data_ready.notify_all()

    def reset_input_buffer(self):
        with self._lock:
            self._out.clear()

    def close(self):
        self._stop_scan()
        self._set_stream(0)
        with self._data_ready:
            self.is_open = False
            self._data_ready.notify_all()

    # ====================================================================
    # internals
    # ====================================================================
    def _emit(self, data: bytes):
        with self._data_ready:
            self._out += data
            self._data_ready.notify_all()

    def _emit_ascii(self, line: str):
        self._emit((line + "\n").encode("ascii"))

    def _arg_ints(self, args: str):
        out = []
        for tok in args.split():
            try:
                out.append(int(float(tok)))
            except ValueError:
                pass
        return out

    # ---- FW 5.7 helpers ----------------------------------------------------
    def _refuse(self, cmd, why):
        self._refused += 1
        self._last_refused = cmd
        self._err = f"{why} {cmd}"

    def _xy_busy(self):
        return self._is_scanning

    def _spp(self):
        """samplesPerPixel exactly as updateStepSizes() derives it."""
        divisor = max(self._line_rate_hz * self._control_dt_us * self._pixels_per_line, 1.0)
        spp = int(1e6 / divisor + (0.5 if self._sppr else 0.0))
        if self._sppx > 0:
            spp = self._sppx
        return min(max(spp, 1), 4000)

    def _ticks(self):
        return int((time.monotonic() - self._t0) * 1e6 / self._control_dt_us)

    def _spec(self):
        _sp = _scan_paths()
        return _sp.Spec(spp=self._spp(), bins=self._pixels_per_line, scan_size=self._scan_size,
                        xo=self._x_ofs, yo=self._y_ofs, line_repeat=self._lrpt,
                        tick_us=float(self._control_dt_us))

    def _path_block(self):
        _sp = _scan_paths()
        names = {v: k for k, v in _sp.FW_PATH_IDS.items()}
        pid, p = self._path["id"], self._path["p"]
        params = {}
        if pid == 1:
            params = {"turns": p[0], "speed": ["cav", "clv"][p[1]], "direction": ["out", "in", "out-in"][p[2]], "sense": p[3]}
        elif pid == 2:
            params = {"turns": p[0], "direction": ["out", "in", "out-in"][p[1]], "sense": p[2]}
        elif pid == 3:
            params = {"loops": p[0], "rotate_per_loop": p[1], "sense": p[2]}
        elif pid == 4:
            params = {"spokes": p[0], "stride": p[1], "sense": p[2]}
        elif pid == 5:
            params = {"loops": p[0], "precession_turns_q16": p[1]}
        blk = _sp.make_block(names[pid], params, self._spec(),
                             sequence="crosshatch" if self._path["seq"] else "none",
                             sequence_version=2 if self._fw58 else 1)   # FW 5.8 XORD order
        blk["transform"].update(cos_q15=self._path["cos"], sin_q15=self._path["sin"])
        return blk

    def _set_stream(self, hz):
        self._strm_stop.set()
        t = self._strm_thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.0)
        self._strm_thread = None
        self._strm_hz = min(max(int(hz), 0), 500)
        if self._strm_hz and self.is_open:
            self._strm_stop = threading.Event()
            self._strm_thread = threading.Thread(target=self._stream_loop, name="EmuStrm", daemon=True)
            self._strm_thread.start()

    def _stream_loop(self):
        stop = self._strm_stop
        while not stop.is_set() and self.is_open:
            flags = (1 if self._is_approaching else 0) | (2 if self._is_const_current else 0) \
                | (4 if self._is_scanning else 0)
            self._emit(_build_S_frame(int((time.monotonic() - self._t0) * 1000), self._adc,
                                      self._dac_z, self._bias, self._steps, flags))
            stop.wait(1.0 / self._strm_hz)

    def _geom(self):
        return (self._spp(), self._pixels_per_line, self._scan_size, self._lrpt)

    def _dispatch(self, cmd: str, args: str):
        """serialCommand(): the command, then (FW 5.7) the firmware's in-place rules for a
        running non-raster path (audit A3) and the CFG report (D65, CFGR 1)."""
        self._err = None
        busy0, geom0 = self._xy_busy(), self._geom()
        self._dispatch_cmd(cmd, args)
        if not self._v57:
            return
        if (busy0 and self._is_scanning and self._path["id"] != 0
                and cmd not in ("RUN ", "HALT", "STOP") and self._geom() != geom0):
            self._stop_scan()                          # preparePath(): stop in place, refuse
            self._refuse(cmd, "ERR path-running")
        if (self._cfgr and self._known and (busy0 or self._xy_busy())
                and cmd not in ("HALT", "STOP", "GSTS", "DIAG", "RATE", "VERS", "PDMP", "CFGR")):
            self._emit_ascii(self._cfg_line(cmd))

    def _cfg_line(self, cmd):
        ref = self._ref if self._is_scanning else None
        scan = int(bool(ref and ref.scanning)) if self._is_scanning else 0
        ramping = int(bool(ref and ref.rampActive)) if self._is_scanning else 0
        if self._is_scanning and ref is None:
            ramping = 1                                # the scan thread has not built fw_ref yet
        p = self._path
        return (f"CFG cmd={cmd} ok={0 if self._err else 1} t={self._ticks() & 0xFFFFFFFF} "
                f"boot={self._boot} scan={scan} ramping={ramping} cc={int(self._engaged)} "
                f"size={self._scan_size} ppl={self._pixels_per_line} spp={self._spp()} "
                f"lrpt={self._lrpt} lrat_c={int(round(self._line_rate_hz * 100))} "
                f"sppx={self._sppx} sppr={self._sppr} dt_us={self._control_dt_us} "
                f"xo={ref.xo if ref else self._x_ofs} yo={ref.yo if ref else self._y_ofs} "
                f"xoc={self._x_ofs} yoc={self._y_ofs} path={p['id']} "
                f"p={','.join(str(v) for v in p['p'])} cos={p['cos']} sin={p['sin']} "
                f"seq={p['seq']} ramp={int(self._ramp)} lfmt={self._lfmt} "
                f"setp={self._setpoint or 0} kp={self._kp:.9f} ki={self._ki:.9f} invz=0 "
                f"vthr={self._vthr[0]},{self._vthr[1]} vofs={self._vofs} dacx={self._dac_x} "
                f"dacy={self._dac_y} dacz={self._dac_z} bias={self._bias} prot={self._prot}")

    def _dispatch_cmd(self, cmd: str, args: str):
        ints = self._arg_ints(args)
        self._known = True

        def a(i, default=0):
            return ints[i] if i < len(ints) else default

        if cmd == "RSET":
            boot = self._boot                          # RSET is not a reboot
            self.__init__(timeout=self.timeout, fw=self._fw)
            self._boot = boot
        elif cmd == "GSTS":
            self._emit_ascii(self._status_line())
        elif cmd == "BIAS":
            self._bias = a(0)
        elif cmd == "DACX":
            if self._v57 and self._xy_busy():
                self._refuse(cmd, "ERR busy")
            else:
                self._dac_x = min(max(a(0), 0), 65535)
        elif cmd == "DACY":
            if self._v57 and self._xy_busy():
                self._refuse(cmd, "ERR busy")
            else:
                self._dac_y = min(max(a(0), 0), 65535)
        elif cmd == "DACZ":
            if self._v57 and self._engaged:
                self._refuse(cmd, "ERR busy")
            else:
                self._dac_z = a(0)
        elif cmd == "ADCR":
            self._emit_ascii(str(self._adc))
        elif cmd == "MTMV":
            self._steps += a(0)
        elif cmd in ("MTOF", "MTDR"):
            pass
        elif cmd == "APRH":
            self._adc = a(0)
            self._emit_ascii("Approached!")
            self._emit_ascii(str(self._adc))
        elif cmd == "CCON":
            self._is_const_current = True
            self._setpoint = a(0)
        elif cmd == "CCOF":
            self._is_const_current = False
        elif cmd in ("PIDS", "SETL"):
            pass
        elif cmd == "STOP":
            self._stop_scan()
            self._is_const_current = False

        # ---- new continuous-scan command set -----------------------------
        elif cmd == "SETP":
            self._setpoint = min(max(a(0), -32768), 32768)
        elif cmd == "KPGA":
            self._kp = float(args) if args else 0.0
        elif cmd == "KIGA":
            self._ki = float(args) if args else 0.0
        elif cmd == "SCSZ":
            self._scan_size = min(max(a(0), 0), 1 << 21) if self._v57 else a(0)
        elif cmd == "IPLN":
            self._pixels_per_line = max(2, a(0, 256))
        elif cmd == "LRAT":
            self._line_rate_hz = max(0.01, a(0, 100) / 100.0)
        elif cmd == "XOFS":
            self._x_ofs = a(0)
        elif cmd == "YOFS":
            self._y_ofs = a(0)
        elif cmd == "SETD":
            self._control_dt_us = min(1000, max(5, a(0, 40)))
        elif cmd == "SPPX":
            self._sppx = max(0, a(0))
        elif cmd == "LRPT":
            v = min(64, max(1, a(0, 1)))
            if v > 1 and self._path["id"] != 0:
                self._refuse(cmd, "ERR path")
            else:
                self._lrpt = v
        elif cmd == "RAWD":
            self._rawd = max(0, a(0))
        elif cmd == "STRM":
            self._set_stream(a(0))
        elif cmd == "VERS":
            if self._fw58:                         # BUILD: the firmware's compile stamp
                v59 = self._fw != "5.8"
                self._emit_ascii(f"QTPANDA-FW {'5.9' if v59 else '5.8'} BUILD:emulator "
                                 "CAPS:RUN,STRM,RAWD,SPPX,LRPT,DIAG,"
                                 "GABT,TICK,LFMT2,SPTH,PROT2,PDMP,RAMP,RATE,BUSY,R19FIX,OSLW,CFGR,"
                                 "XORD" + (",MOTQ" if v59 else ""))
            elif self._v57:
                self._emit_ascii("QTPANDA-FW 5.7 CAPS:RUN,STRM,RAWD,SPPX,LRPT,DIAG,GABT,"
                                 "TICK,LFMT2,SPTH,PROT2,PDMP,RAMP,RATE,BUSY,R19FIX,OSLW,CFGR")
            else:
                self._emit_ascii("QTPANDA-FW 5.6 CAPS:RUN,STRM,RAWD,SPPX,LRPT,DIAG,GABT")
        elif cmd == "DIAG":
            line = (f"DIAG dt_us={self._control_dt_us} isr_max_us=3 isr_overruns=0 "
                    f"dropped_lines=0")
            if self._v57:
                line += (f" torn_lines=0 isr_max_cyc=1800 tick={self._ticks()} boot={self._boot}"
                         f" refused={self._refused} last_refused={self._last_refused}"
                         f" lfmt={self._lfmt} path={self._path['id']} ramp={int(self._ramp)}")
                ref = self._ref if self._is_scanning else None
                line += (f" xo={ref.xo if ref else self._x_ofs} yo={ref.yo if ref else self._y_ofs}"
                         f" xo_cmd={self._x_ofs} yo_cmd={self._y_ofs} prot={self._prot}")
            self._emit_ascii(line)
        elif self._v57 and cmd in ("LFMT", "VTHR", "VOFS", "RATE", "SPPR", "RAMP",
                                           "SPTH", "SROT", "SSEQ", "PDMP", "PROT", "CFGR"):
            self._dispatch_57(cmd, ints)
        elif cmd == "ENGA":
            if self._setpoint is None:
                self._emit_ascii("ENGA refused: no setpoint (use SETP first)")
            else:
                self._engaged = True
                self._is_const_current = True
                self._emit_ascii("ENGA OK")
        elif cmd == "RTRC":
            self._engaged = False
            self._is_const_current = False
            self._stop_scan()
            self._dac_z = 0          # fully retracted, like FW retract() (F2)
        elif cmd == "RUN ":
            if self._v57 and self._path["id"] != 0:
                if _scan_paths().fw_check(self._path_block()) != 0:
                    self._refuse(cmd, "ERR path-geometry")
                    return
            if self._v57 and self._is_scanning:
                self._stop_scan()                      # audit A2: stop in place, then ramp
            self._start_scan()
        elif cmd == "HALT":
            self._stop_scan()
        elif cmd == "LIDV":
            self._lock_in_didv(*(ints + [0, 0, 0, 0])[:4])
        else:
            # Unknown / unmodelled commands are silently ignored, exactly like
            # serialCommand()'s final no-op branch (PROT 2 answers ERR unknown).
            self._known = False

    def _dispatch_57(self, cmd, ints):
        def a(i, default=0):
            return ints[i] if i < len(ints) else default

        if cmd == "LFMT":
            if a(0) not in (1, 2):
                self._refuse(cmd, "ERR range")
            elif self._xy_busy():
                self._refuse(cmd, "ERR busy")
            else:
                self._lfmt = a(0)
        elif cmd == "VTHR":
            lo, hi = a(0), a(1)
            if lo < 0 or hi <= lo or hi > 32768:
                self._refuse(cmd, "ERR range")
            else:
                self._vthr = (lo, hi)
        elif cmd == "VOFS":
            self._vofs = a(0)
        elif cmd == "RATE":
            spp = self._spp()
            hz = 1e6 / (self._control_dt_us * spp * self._pixels_per_line * self._lrpt)
            self._emit_ascii(f"RATE hz={hz:.5f} spp={spp} ppl={self._pixels_per_line} "
                             f"lrpt={self._lrpt} dt_us={self._control_dt_us} sppr={self._sppr} "
                             f"sppx={self._sppx}")
        elif cmd == "SPPR":
            self._sppr = 1 if a(0) == 1 else 0
        elif cmd == "RAMP":
            self._ramp = a(0) != 0
        elif cmd == "SPTH":
            if self._xy_busy():
                self._refuse(cmd, "ERR busy"); return
            pid = a(0)
            if not 0 <= pid <= 5:
                self._refuse(cmd, "ERR range"); return
            if pid != 0 and self._lrpt != 1:
                self._refuse(cmd, "ERR lrpt"); return
            old = dict(self._path)
            self._path = dict(old, id=pid, p=[a(1), a(2), a(3), a(4)])
            if pid != 0 and _scan_paths().fw_check(self._path_block()) != 0:
                self._path = old
                self._refuse(cmd, "ERR path-geometry")
        elif cmd == "SROT":
            if self._xy_busy():
                self._refuse(cmd, "ERR busy")
            else:
                self._path.update(cos=a(0, 32768), sin=a(1))
        elif cmd == "SSEQ":
            if self._xy_busy():
                self._refuse(cmd, "ERR busy")
            else:
                self._path["seq"] = 1 if a(0) == 1 else 0
        elif cmd == "PDMP":
            if self._xy_busy():
                self._refuse(cmd, "ERR busy"); return
            n, frame = max(1, min(a(0, 1), 200000)), a(1)
            _sp = _scan_paths()
            blk = self._path_block()
            ticks = list(range(1, n + 1))
            x, y = _sp.ticks(blk, ticks, frame)
            N = _sp.Spec.from_dict(blk["spec"]).ticks_per_frame
            self._emit_ascii(f"PDMP BEGIN id={self._path['id']} N={N} frame={frame}")
            self._emit(("".join(f"PDMP {k} {int(xi)} {int(yi)}\n"
                                for k, xi, yi in zip(ticks, x, y))).encode("ascii"))
            self._emit_ascii(f"PDMP END {n}")
        elif cmd == "PROT":
            self._prot = 2 if a(0) == 2 else 1
            self._line_buf = ""
        elif cmd == "CFGR":
            self._cfgr = a(0) == 1

    def _status_line(self) -> str:
        t_ms = int((time.monotonic() - self._t0) * 1000)
        vals = [self._bias, self._dac_z, self._dac_x, self._dac_y,
                self._adc, self._steps,
                int(self._is_approaching), int(self._is_const_current),
                int(self._is_scanning), t_ms]
        return ",".join(str(v) for v in vals)

    # ---- continuous scan -------------------------------------------------
    def _start_scan(self):
        if self._is_scanning:
            return
        self._seq = 0
        self._run_tick = self._ticks()
        self._dac_x0, self._dac_y0 = self._dac_x, self._dac_y   # where the RUN ramp starts
        self._is_scanning = True
        self._scan_stop.clear()
        self._scan_thread = threading.Thread(
            target=self._scan_loop, name="EmuScan", daemon=True)
        self._scan_thread.start()

    def _stop_scan(self):
        self._is_scanning = False
        self._scan_stop.set()
        t = self._scan_thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        self._scan_thread = None                       # D62: X/Y stay where the scan left them

    def _scan_loop(self):
        if self._v57:
            return self._scan_loop_57()
        # Line numbers wrap at pixels per line like the firmware (the old
        # emulator counted to 0xFFFF); FW 5.6 mode reproduces the R19 slip.
        k = 0
        bins_prev = None
        while not self._scan_stop.is_set() and self.is_open:
            n = self._pixels_per_line          # re-read each line: D2/D6 live
            if n != bins_prev:
                k, bins_prev = 0, n            # geometry change restarts the count
            period = max(1.0 / self._line_rate_hz, 0.005)
            line = stamped_line(k, n, self._fw)
            self._line_no = line
            z, err = self._synthetic_line(k % n, n)
            if self._v57 and self._lfmt == 2:
                spp = self._spp()
                adc = 1000
                sum_log = int(round(math.log(adc + 1) * ((2 ** 19 - 1) / math.log(2 ** 15 + 1)))) * spp
                # exact like the firmware: the k-th line's first sample is
                # RUN tick + 1 + k * spp * bins * LRPT (ramp time ignored here)
                tick0 = (self._run_tick + 1 + k * spp * n * self._lrpt) & 0xFFFFFFFF
                self._emit(_build_V_frame(
                    line, z, err, tick0, self._boot, self._seq, k // (n * self._lrpt),
                    self._path["id"], (0x02 if self._lrpt > 1 else 0),
                    [adc * spp] * n, [sum_log] * n, [spp] * n, [0] * n, [0] * n))
            else:
                self._emit(_build_L_frame(line, z, err))
            self._seq = (self._seq + 1) & 0xFFFF
            k += 1
            self._scan_stop.wait(period)

    def _geometry_key(self):
        p = self._path
        return (self._spp(), self._pixels_per_line, self._scan_size,
                self._lrpt, p["id"], tuple(p["p"]), p["cos"], p["sin"], p["seq"])

    def _scan_loop_57(self):
        """FW 5.7 (audit P1): positions, ramp, line headers and frame ends come from fw_ref, the
        literal port of the firmware ISR, ticked in step with the emulator clock.  Each line is
        sent when the clock reaches its last tick; each pixel's z is the sample surface at the
        mean tip position over the pixel's final pass.  A geometry command while running takes
        effect at the next line boundary (the firmware applies it on the next tick); XOFS/YOFS
        go to fw_ref.set_offset there, so a change while scanning slews like the firmware (F5).
        FW 5.8 (the default): fw_ref also flags lines with a clamped X/Y DAC output 0x10 and an
        offset jump under RAMP 0 0x08, and the cross-hatch transpose comes before the rotation
        (_path_block writes sequence version 2)."""
        _sp = _scan_paths()
        import fw_ref
        key = self._geometry_key()
        ref = fw_ref.FirmwareRef57(self._spec(), self._path_block(), ramp=self._ramp,
                                   dac_x=self._dac_x0, dac_y=self._dac_y0,
                                   tick0=self._run_tick & 0xFFFFFFFF,
                                   fw="5.8" if self._fw58 else "5.7")
        ref.run()
        self._ref = ref                        # DIAG reads the applied (slewing) offset
        now = self._run_tick                   # unwrapped tick of ref.tickCount
        px, sx, sy, ns = [], 0, 0, 0
        seen = 0
        while not self._scan_stop.is_set() and self.is_open:
            x, y, scanning = ref.tick()
            now += 1
            if scanning:
                sx += x; sy += y; ns += 1
                if ref.sampleCounter == 0:     # a pixel completed on this tick
                    px.append((sx / ns, sy / ns)); sx = sy = ns = 0
            elif not ref.scanning and not ref.rampActive:
                self._refuse("SPTH", "ERR path-geometry")   # preparePath() stopped the scan
                self._is_scanning = False
                return
            if len(ref.lines) == seen:
                continue
            h = ref.lines[seen]; seen += 1
            n = ref.spec.bins
            pos = px[-n:]; px = []
            self._dac_x = min(max(32768 + (x >> 4), 0), 65535)     # the DAC clamps (0x10)
            self._dac_y = min(max(32768 + (y >> 4), 0), 65535)
            wait = (now - self._ticks()) * self._control_dt_us / 1e6
            if wait > 0 and self._scan_stop.wait(wait):
                return
            ts = _test_surface()
            if ts is None:
                z = [int(_Z_BASE + _Z_AMPL * _surface(u, v)) for u, v in pos]
            else:                                   # height = -z: z falls where the surface rises
                tx, ty, bow, _lag = ts
                z = [int(_Z_BASE + 0.02 * _Z_AMPL * _surface(u, v) - (tx * u + ty * v + bow * (u * u + v * v)))
                     for u, v in pos]
            err = [((v >> 9) % 2001) - 1000 for v in z]
            self._line_no = h["line"]
            if self._lfmt == 2:
                spp = ref.spec.spp
                adc = 1000
                if ts is None:
                    adcs = [adc] * n
                else:                               # pixels in time order: climbing (z falling) -> more current
                    dz = [0] + [z[i] - z[i - 1] for i in range(1, n)]
                    dz[0] = dz[1] if n > 1 else 0
                    adcs = [int(min(30000, max(1, adc - ts[3] * d))) for d in dz]
                sum_log = int(round(math.log(adc + 1) * ((2 ** 19 - 1) / math.log(2 ** 15 + 1)))) * spp
                self._emit(_build_V_frame(
                    h["line"], z, err, h["tick"], self._boot, h["seq"], h["frame"],
                    self._path["id"], h["flags"],
                    [a * spp for a in adcs], [sum_log] * n, [spp] * n, [0] * n, [0] * n))
            else:
                self._emit(_build_L_frame(h["line"], z, err))
            self._seq = (h["seq"] + 1) & 0xFFFF
            if self._geometry_key() != key:     # SCSZ/IPLN/LRAT/... while running
                key = self._geometry_key()
                ref.update_geometry(self._spec(), self._path_block())
            if (self._x_ofs, self._y_ofs) != (ref.xoCmd, ref.yoCmd):   # XOFS/YOFS: slew
                ref.set_offset(self._x_ofs, self._y_ofs)

    def _synthetic_line(self, line_no: int, n: int):
        """A fixed bumpy surface. First half = trace, second = retrace
        (reversed) so the live raster's Direction toggle shows the same
        features. err = small bounded residual."""
        half = max(1, n // 2)
        y = line_no
        trace = []
        for i in range(half):
            zx = math.sin(2 * math.pi * i / 37.0) * math.cos(2 * math.pi * y / 53.0)
            zx += 0.35 * math.sin(2 * math.pi * i / 7.0)
            trace.append(int(_Z_BASE + _Z_AMPL * zx))
        retrace = list(reversed(trace))
        z = trace + retrace
        if len(z) < n:                      # odd n: pad (asymmetric, like fw)
            z += [z[-1]] * (n - len(z))
        err = [((v >> 9) % 2001) - 1000 for v in z]   # deterministic ±1000
        return z, err

    # ---- lock-in dI/dV ---------------------------------------------------
    def _lock_in_didv(self, bias_center, bias_amp, freq_hz, n_periods):
        n_periods = max(0, int(n_periods))
        for k in range(n_periods):
            phase = 2 * math.pi * k / max(1, n_periods)
            bias = int(bias_center + bias_amp * math.sin(phase))
            in_phase = int(bias_amp * math.cos(phase) * 0.5)
            quad = int(bias_amp * math.sin(phase) * 0.1)
            self._emit(_build_M_frame(k, bias, in_phase, quad))


def _scan_paths():
    """scan_paths lives in the qtpanda folder above (imported lazily, PDMP/SPTH only)."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if here not in sys.path:
        sys.path.insert(0, here)
    import scan_paths
    return scan_paths


# ========================================================================
# Headless self-demo: a real SerialReaderThread driven by the emulator,
# walking SMOKE_TEST.md C2→C8 + E1 without hardware or a GUI.
# ========================================================================
def _demo():
    import os
    import sys

    # This module lives in the isolated dans-software-port/emulator/ folder;
    # the package under test is over in ../pc/qtpanda/.
    _here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.normpath(os.path.join(_here, "..", "pc", "qtpanda")))
    from PySide6.QtCore import QCoreApplication, Qt
    from serial_reader import SerialReaderThread

    QCoreApplication.instance() or QCoreApplication([])
    emu = EmulatedSerial(timeout=0.2)
    reader = SerialReaderThread(emu)

    stats = {"lines": 0, "px": None, "lock": 0, "ascii": []}
    reader.lineFrame.connect(
        lambda ln, z, e: stats.update(lines=stats["lines"] + 1,
                                      px=len(z)), Qt.DirectConnection)
    reader.lockInPoint.connect(
        lambda *a: stats.update(lock=stats["lock"] + 1), Qt.DirectConnection)
    reader.asciiLine.connect(
        lambda s: stats["ascii"].append(s), Qt.DirectConnection)
    reader.start()

    def send(c):
        emu.write(c.encode())

    print("C5  ENGA before SETP ->", end=" ")
    send("ENGA"); time.sleep(0.1)
    print(stats["ascii"][-1] if stats["ascii"] else "(no reply)")

    send("SETP 1000")
    send("KPGA 0"); send("KIGA 4.5776")
    send("SCSZ 50000"); send("IPLN 256"); send("LRAT 1000")
    send("ENGA"); time.sleep(0.1)
    print("C4  ENGA with setpoint ->", stats["ascii"][-1])

    print("C6  RUN  (1 s of frames @ 10 Hz)...")
    send("RUN ")
    time.sleep(1.0)
    send("IPLN 512"); time.sleep(0.5)   # D2: mid-scan resolution change
    send("HALT"); time.sleep(0.2)
    print(f"C7  is_scanning during run: frames={stats['lines']} "
          f"last_px={stats['px']} (expect 512 after D2)")

    send("LIDV 0 1000 1000 5"); time.sleep(0.2)
    print(f"E1  LIDV -> {stats['lock']} 'M' frames (expect 5)")

    send("LIDV 0 0 0 0"); time.sleep(0.1)
    print("E2  LIDV zero-args: no crash")

    reader.stop(); reader.wait(2000); emu.close()
    print(f"\nTOTAL  L frames={stats['lines']}  M frames={stats['lock']}  "
          f"ascii={stats['ascii']}")


if __name__ == "__main__":
    _demo()
