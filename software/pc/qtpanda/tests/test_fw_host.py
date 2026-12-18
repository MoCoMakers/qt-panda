"""Firmware-in-the-loop: the REAL FW 5.7 C++ (software/firmware/host, emulator/firmware_host.py)
driven through its serial port, checked against the independent references (fw_ref, the Python
emulator, scan_paths) and the pre-bench audit fixes (pre-bench-audit.md §7, D65, D66).

The host model records every X/Y DAC write the ISR makes, so a one-tick jump is measured
directly (maxstep_x/y, in DAC codes).  Skipped when the host exe is not built and no host
compiler is configured (QTPANDA_HOST_CXX)."""
import math
import struct
import time

import numpy as np
import pytest

import frame_crc
import fw_config
import fw_ref
import scan_paths as S
from emulator import firmware_emulator as E
from emulator import firmware_host as H

pytestmark = pytest.mark.skipif(H.exe_path() is None,
                                reason="firmware host not built (set QTPANDA_HOST_CXX)")

SETUP = ("SETD 10", "IPLN 8", "LRAT 2000", "SCSZ 100000", "LFMT 2", "CFGR 1")
JUMP = 5            # DAC codes per tick: scan/ramp speed here is ~2.6; a jump is thousands


@pytest.fixture
def fw():
    s = H.FirmwareHostSerial(timeout=0.05, seed=4711)
    yield s
    s.close()


def _drain(s, wait=0.05):
    time.sleep(wait)
    out = b""
    while s.in_waiting:
        out += s.read(s.in_waiting)
    return out


def _cmd(s, text, wait=0.03):
    s.write(text.encode())
    return _drain(s, wait)


def _split(raw):
    """Byte stream -> ('V', header dict) frames and ASCII lines, in order."""
    out, i = [], 0
    while i < len(raw):
        if raw[i:i + 1] == b"V" and i + 17 <= len(raw):
            bins = struct.unpack(">H", raw[i + 3:i + 5])[0]
            size = 17 + 22 * bins + 4
            if 0 < bins <= 2048 and i + size <= len(raw):
                fr = raw[i:i + size]
                line, bins, tick, boot, seq, frame, pid, flags = struct.unpack(">HHIHHHBB", fr[1:17])
                crc = frame_crc.crc16(fr[:-3])
                out.append(("V", {"line": line, "bins": bins, "tick": tick, "seq": seq,
                                  "frame": frame, "pid": pid, "flags": flags,
                                  "torn": fr[-4] & 1,
                                  "crc_ok": crc == (fr[-3] << 8 | fr[-2])}))
                i += size
                continue
        j = raw.find(b"\n", i)
        if j < 0:
            break
        out.append(("A", raw[i:j].decode("ascii", "replace").strip()))
        i = j + 1
    return out


def _frames(items):
    return [h for k, h in items if k == "V"]


def _cfgs(items):
    return [fw_config.parse_cfg(t) for k, t in items if k == "A" and t.startswith("CFG ")]


def _until(s, pred, timeout=10.0):
    raw, t_end = b"", time.time() + timeout
    while time.time() < t_end:
        raw += _drain(s, 0.02)
        if pred(_split(raw)):
            break
    return _split(raw)


# ------------------------------------------------------------------ identity, protocol
def test_vers_is_the_firmware_string_the_python_emulator_mirrors(fw):
    emu = E.EmulatedSerial(timeout=0.05)
    want = _cmd(emu, "VERS").strip()
    emu.close()
    got = _cmd(fw, "VERS").strip()
    stamp = lambda b: b.split(b" BUILD:")[0] + b" CAPS:" + b.split(b" CAPS:")[1]   # BUILD differs
    assert stamp(got) == stamp(want) and got.startswith(b"QTPANDA-FW 5.9 BUILD:")


def test_idle_commands_are_silent_and_prot2_answers(fw):
    assert _cmd(fw, "CFGR 1") == b"" and _cmd(fw, "SETP 1500") == b""     # PROT 1: GSTS-safe
    assert _cmd(fw, "PROT 2") == b""                     # switched while in PROT 1: silent
    assert _cmd(fw, "SETP 1600\n").strip() == b"OK SETP"
    assert _cmd(fw, "LFMT 7\n").strip() == b"ERR range LFMT"
    assert _cmd(fw, "PROT 1\n") == b""                                     # audit A16


# ------------------------------------------------------------------ scan, frames, references
def test_raster_run_ramps_and_its_lines_equal_the_firmware_port(fw):
    for c in SETUP + ("DACX 52000",):
        _cmd(fw, c)
    fw.control("reset_steps")
    fw.write(b"RUN ")
    items = _until(fw, lambda it: len(_frames(it)) >= 12, 20)
    st = fw.control("state")
    run = _cfgs(items)[0]
    assert run["cmd"].strip() == "RUN" and run["ramping"] == 1 and run["lfmt"] == 2
    assert max(st["maxstep_x"], st["maxstep_y"]) <= JUMP                 # A6 ramp: no jump
    fr = _frames(items)
    assert all(h["crc_ok"] for h in fr) and [h["seq"] for h in fr] == list(range(len(fr)))
    spec = S.Spec(spp=run["spp"], bins=8, scan_size=100000)
    ref = fw_ref.FirmwareRef57(spec, ramp=True, dac_x=52000, dac_y=32768, tick0=run["t"])
    ref.run()
    while len(ref.lines) < len(fr):
        ref.tick()
    for h, r in zip(fr, ref.lines):
        assert (h["line"], h["tick"], h["seq"], h["frame"], h["flags"]) == \
            (r["line"], r["tick"], r["seq"], r["frame"], r["flags"])


@pytest.mark.parametrize("spth,rot,seq,frame", [
    ("SPTH 0 0 0 0 0", (32768, 0), 0, 0),
    ("SPTH 0 0 0 0 0", (28378, 16384), 1, 1),
    ("SPTH 1 8 1 2 1", (32768, 0), 0, 0),
    ("SPTH 2 4 2 1 0", (32768, 0), 0, 1),
    ("SPTH 3 3 0 1 0", (32768, 0), 0, 0),
    ("SPTH 4 5 2 1 0", (32768, 0), 0, 0),
    ("SPTH 5 8 32768 0 0", (32768, 0), 0, 0),
])
def test_pdmp_of_the_real_firmware_equals_scan_paths(fw, spth, rot, seq, frame):
    """Bench V5.1/V5.2 run offline: the firmware's own position dump vs the PC path maths."""
    cmds = ("SETD 10", "IPLN 16", "LRAT 10000", "SCSZ 50000", spth,
            f"SROT {rot[0]} {rot[1]}", f"SSEQ {seq}")
    emu = E.EmulatedSerial(timeout=0.05)
    for c in cmds:
        _cmd(fw, c); _cmd(emu, c)
    blk = emu._path_block()
    emu.close()
    raw = _cmd(fw, f"PDMP 600 {frame}", 0.3)
    rows = [t.split() for k, t in _split(raw) if k == "A" and t.startswith("PDMP ")
            and t.split()[1].isdigit()]
    got = np.array([[int(r[1]), int(r[2]), int(r[3])] for r in rows])
    assert len(got) == 600
    x, y = S.ticks(blk, got[:, 0], frame)
    np.testing.assert_array_equal(got[:, 1], x)
    np.testing.assert_array_equal(got[:, 2], y)


# ------------------------------------------------------------------ audit A1, A2, A3 on the C++
def test_rset_during_the_ramp_leaves_x_y_at_centre_and_no_scan(fw):
    """A1: RSET used to let the ramp continue (jump back from centre) and start a scan."""
    for c in SETUP + ("DACX 64000", "DACY 1000"):
        _cmd(fw, c)
    fw.write(b"RUN ")
    _drain(fw, 0.03)                                     # the ramp takes ~0.2 s from there
    _cmd(fw, "RSET", 0.05)
    fw.control("reset_steps")
    items = _split(_drain(fw, 0.5))
    st = fw.control("state")
    assert (st["dacx"], st["dacy"]) == (32768, 32768)
    assert st["isr_writes_x"] == 0 and not _frames(items)
    assert _cmd(fw, "GSTS").split(b",")[8] == b"0"      # is_scanning


def test_power_on_and_rset_set_the_40_mv_bias_default(fw):
    """Operator 2026-10-30: power-on and RSET bias = +40 mV, never 0 V (dead-bias approach)."""
    import stm_control
    from emulator.firmware_emulator import EmulatedSerial
    assert stm_control.BIAS_DEFAULT_DAC == 32331
    assert abs(stm_control.STM_Status.dac_to_bias_volts(32331) - 0.040) < 1e-4
    assert int(_cmd(fw, "GSTS").split(b",")[0]) == 32331             # power-on (setup -> reset)
    _cmd(fw, "BIAS 30000")
    _cmd(fw, "RSET", 0.05)
    assert int(_cmd(fw, "GSTS").split(b",")[0]) == 32331             # RSET
    assert EmulatedSerial()._bias == stm_control.BIAS_DEFAULT_DAC     # Python emulator agrees


def test_run_while_scanning_ramps_instead_of_jumping(fw):
    """A2: RUN mid-scan used to jump X/Y to the start corner in one tick."""
    for c in SETUP:
        _cmd(fw, c)
    fw.write(b"RUN ")
    _until(fw, lambda it: len(_frames(it)) >= 6)
    fw.control("reset_steps")
    fw.write(b"RUN ")
    items = _until(fw, lambda it: len([h for h in _frames(it) if h["seq"] == 0]) >= 1
                   and len(_frames(it)) >= 3)
    st = fw.control("state")
    assert max(st["maxstep_x"], st["maxstep_y"]) <= JUMP
    assert [c["cmd"].strip() for c in _cfgs(items)][:1] == ["RUN"]


def test_running_spiral_keeps_going_on_the_same_geometry_and_stops_in_place_on_a_new_one(fw):
    """A3: Apply resends geometry; the firmware used to restart the path at tick 0 (a jump)."""
    emu = E.EmulatedSerial(timeout=0.05)
    for c in SETUP + ("SPTH 2 8 2 1 0",):
        _cmd(fw, c); _cmd(emu, c)
    blk = emu._path_block()
    emu.close()
    # the path's own fastest tick (a Fermat spiral leaves the centre fast: r ~ sqrt(n)), in codes
    n = S.Spec.from_dict(blk["spec"]).ticks_per_frame
    x, y = S.ticks(blk, np.arange(1, n + 1), 0)
    own = max(np.abs(np.diff(x)).max(), np.abs(np.diff(y)).max()) / 16 + 2
    fw.write(b"RUN ")
    _until(fw, lambda it: len(_frames(it)) >= 4)
    fw.control("reset_steps")
    items = _split(_cmd(fw, "IPLN 8", 0.3))              # same geometry resent
    same = _cfgs(items)[0]
    assert same["cmd"] == "IPLN" and same["ok"] and same["scan"] == 1
    assert len(_frames(items)) >= 1
    items = _split(_cmd(fw, "SCSZ 60000", 0.3))          # a new size: stop in place, refused
    new = _cfgs(items)[0]
    assert new["cmd"] == "SCSZ" and not new["ok"] and new["scan"] == 0 and new["ramping"] == 0
    st = fw.control("state")
    assert max(st["maxstep_x"], st["maxstep_y"]) <= own     # never more than the path itself
    assert own < 100                                        # (a restart at tick 0: ~1,500+)
    diag = [t for k, t in _split(_cmd(fw, "DIAG", 0.1)) if k == "A" and t.startswith("DIAG")][0]
    assert "last_refused=SCSZ" in diag


def test_dacx_while_scanning_is_refused_without_moving(fw):
    for c in SETUP:
        _cmd(fw, c)
    fw.write(b"RUN ")
    _until(fw, lambda it: len(_frames(it)) >= 3)
    fw.control("reset_steps")
    items = _split(_cmd(fw, "DACX 1000", 0.2))
    assert _cfgs(items)[0]["ok"] is False
    assert fw.control("state")["maxstep_x"] <= JUMP


def test_config_report_ticks_and_intent_check_on_the_real_firmware(fw):
    sent = {}
    for c in SETUP + ("SETP 1500", "KIGA 4.6", "LRPT 3"):
        _cmd(fw, c)
        sent[c[:4]] = c[4:].strip()
    fw.write(b"RUN ")
    items = _until(fw, lambda it: len(_cfgs(it)) >= 1)
    run = _cfgs(items)[0]
    assert fw_config.mismatches(run, fw_config.intent_from_sent(sent)) == []
    items = _split(_cmd(fw, "SETP 1600", 0.1))
    ch = _cfgs(items)[0]
    assert ch["setp"] == 1600 and ch["t"] > run["t"]
    _cmd(fw, "HALT")
    assert _cfgs(_split(_cmd(fw, "SETP 1700", 0.1))) == []          # idle again: silent


# ------------------------------------------------------------------ closed loop on the model
def test_constant_current_engages_and_holds_the_setpoint(fw):
    for c in ("SETD 10", "BIAS 36000", "SETP 1500", "KPGA 0", "KIGA 4.6"):
        _cmd(fw, c)
    assert b"ENGA OK" in _cmd(fw, "ENGA", 0.1)
    time.sleep(2.0)
    vals = [fw.control("state")["adc"] for _ in range(20)]
    assert abs(math.log(np.median(vals)) - math.log(1500)) < 0.3, vals
