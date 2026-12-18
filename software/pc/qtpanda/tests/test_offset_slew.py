"""F5 / D61: offset slew.  XOFS/YOFS while scanning moves the scan centre (the piezo moves the
tip) at the ramp speed instead of in one tick; during the start ramp the target moves with it,
idle or RAMP 0 applies it at once; HALT never moves X/Y (D62).  Lines recorded
while the offset moves carry header flag 0x08.  Checked on fw_ref (the literal port), and on the
emulator end to end."""
import struct
import time

import numpy as np
import pytest

import fw_ref
import scan_paths as S
from emulator import firmware_emulator as E

SPEC = S.Spec(spp=20, bins=32, scan_size=40000, xo=300, yo=-200)   # scan speed 125 units/tick


def _pair(block_args=None, change=(10000, -6000), at=None):
    """Two ports from the same RUN; the second gets XOFS/YOFS += change at tick `at` of the scan.
    Returns (positions without, positions with, per-tick applied offsets of the second, port)."""
    blk = None
    if block_args:
        name, params, rot, seq = block_args
        blk = S.make_block(name, params, SPEC, rotation_deg=rot, sequence=seq)
    a = fw_ref.FirmwareRef57(SPEC, blk, ramp=True)            # RAMP 1 (the default)
    b = fw_ref.FirmwareRef57(SPEC, blk, ramp=True)
    a.run(); b.run()
    while not (a.scanning and not a.rampActive):              # through the start ramp
        a.tick(); b.tick()
    N = SPEC.ticks_per_frame
    at = N // 3 if at is None else at
    pa, pb, off = [], [], []
    b.slew_ticks = set()
    for k in range(2 * N):
        if k == at:
            b.set_offset(SPEC.xo + change[0], SPEC.yo + change[1])
        before = (b.xo, b.yo)
        pa.append(a.tick()[:2]); pb.append(b.tick()[:2]); off.append((b.xo, b.yo))
        if (b.xo, b.yo) != before:
            b.slew_ticks.add(b.tickCount)
    return np.array(pa, np.int64), np.array(pb, np.int64), np.array(off, np.int64), b, at


@pytest.mark.parametrize("block_args", [
    None,                                                                    # raster
    ("raster", {}, 30.0, "crosshatch"),
    ("spiral_fermat", {"turns": 4, "direction": "out-in"}, 15.0, "none"),
    ("spokes", {"spokes": 5, "stride": 2}, -45.0, "crosshatch"),
])
def test_offset_change_while_scanning_slews_at_ramp_speed(block_args):
    pa, pb, off, b, at = _pair(block_args)
    v = b.slewV
    assert v == b.ramp_speed() and v < 10000
    # the path is unchanged; only the applied offset is added (positions are linear in it)
    np.testing.assert_array_equal(pb - pa, off - np.array([SPEC.xo, SPEC.yo]))
    # the applied offset moves at most v per axis per tick, and reaches the command exactly
    d = np.abs(np.diff(off, axis=0)).max()
    assert d == v
    k = np.arange(len(off)) - at + 1
    exp_x = SPEC.xo + np.clip(k * v, 0, 10000) * (k > 0)
    exp_y = SPEC.yo - np.clip(k * v, 0, 6000) * (k > 0)
    np.testing.assert_array_equal(off[:, 0], exp_x)
    np.testing.assert_array_equal(off[:, 1], exp_y)
    # no tick moves the tip by more than the scan's own step plus the slew
    scan_step = np.abs(np.diff(pa, axis=0)).max(axis=1)
    tip_step = np.abs(np.diff(pb, axis=0)).max(axis=1)
    assert (tip_step <= scan_step + v).all()
    # FW 5.6 (and this port before F5) added the whole change to one tick's step
    excess = tip_step - scan_step
    assert excess.max() <= v < 10000


def test_slewed_lines_are_flagged_and_only_those():
    pa, pb, off, b, at = _pair(None)
    per_line = SPEC.spp * SPEC.bins
    assert len(b.slew_ticks) == -(-10000 // b.slewV)              # ticks to arrive (x is longer)
    for h in b.lines:
        ticks = set(range(h["tick"], h["tick"] + per_line))
        assert bool(h["flags"] & 0x08) == bool(ticks & b.slew_ticks), h
    assert sum(bool(h["flags"] & 0x08) for h in b.lines) >= 1


def test_small_change_applies_in_one_tick_without_a_slew_lasting():
    pa, pb, off, b, at = _pair(None, change=(40, -40))
    assert (off[at] == [SPEC.xo + 40, SPEC.yo - 40]).all()
    assert (off[at - 1] == [SPEC.xo, SPEC.yo]).all()


def _run_ramp(dac=(60000, 2000), ramp=True):
    fr = fw_ref.FirmwareRef57(SPEC, ramp=ramp, dac_x=dac[0], dac_y=dac[1])
    fr.run()
    return fr


def test_offset_change_during_start_ramp_moves_the_target_no_jump_at_scan_start():
    fr = _run_ramp()
    pos = [fr.tick()[:2] for _ in range(50)]
    assert fr.rampActive and not fr.scanning
    fr.set_offset(SPEC.xo + 8000, SPEC.yo + 3000)
    assert (fr.xo, fr.yo) == (SPEC.xo + 8000, SPEC.yo + 3000)        # applied at once
    while not fr.scanning:
        pos.append(fr.tick()[:2])
    # arrival = the scan start at the new offset; then the scan runs from there
    ref = fw_ref.FirmwareRef57(S.Spec(spp=20, bins=32, scan_size=40000, xo=SPEC.xo + 8000,
                                      yo=SPEC.yo + 3000), ramp=False)
    ref.run()
    assert tuple(pos[-1]) == ref.scan_start_pos()
    for _ in range(3 * SPEC.spp * SPEC.bins):
        x, y, s = fr.tick()
        assert (x, y) == ref.tick()[:2]
    p = np.array(pos, np.int64)
    assert np.abs(np.diff(p, axis=0)).max() <= fr.ramp_speed()
    assert not any(h["flags"] & 0x08 for h in fr.lines)


def test_halt_during_start_ramp_stops_in_place():
    """D62: HALT mid-ramp stops X/Y; an offset change afterwards moves nothing until RUN."""
    fr = _run_ramp()
    for _ in range(50):
        fr.tick()
    assert fr.rampActive
    here = (fr.x_pos, fr.y_pos)
    fr.halt()
    fr.set_offset(-7000, 9000)
    assert (fr.xo, fr.yo) == (-7000, 9000)
    for _ in range(500):
        assert fr.tick()[:2] == here


def test_halt_during_a_slew_stops_in_place_and_next_run_starts_at_the_command():
    fr = _run_ramp(dac=(32768, 32768))
    while len(fr.lines) < 2:
        fr.tick()
    fr.set_offset(SPEC.xo + 30000, None)
    fr.tick(); fr.tick()
    assert fr.xo != fr.xoCmd                                          # mid-slew
    here = (fr.x_pos, fr.y_pos)
    fr.halt()
    assert not fr.rampActive and (fr.xo, fr.yo) == (SPEC.xo + 30000, SPEC.yo)
    for _ in range(500):
        assert fr.tick()[:2] == here                                  # X/Y do not move on HALT
    fr.stm_dac_x, fr.stm_dac_y = 32768 + (fr.x_pos >> 4), 32768 + (fr.y_pos >> 4)
    fr.run()
    sx, sy = fr.scan_start_pos()
    ref = fw_ref.FirmwareRef57(S.Spec(spp=20, bins=32, scan_size=40000, xo=SPEC.xo + 30000,
                                      yo=SPEC.yo), ramp=False)
    assert (sx, sy) == ref.scan_start_pos()


def test_idle_applies_at_once_and_ramp0_keeps_the_fw56_jump():
    fr = fw_ref.FirmwareRef57(SPEC, ramp=True)
    fr.set_offset(1234, -4321)
    assert (fr.xo, fr.yo) == (1234, -4321)
    fr = fw_ref.FirmwareRef57(SPEC, ramp=False)                      # RAMP 0 = FW 5.6
    fr.run()
    for _ in range(100):
        fr.tick()
    x0 = fr.tick()[0]
    fr.set_offset(SPEC.xo + 10000, None)
    x1 = fr.tick()[0]
    assert (fr.xo, fr.xoCmd) == (SPEC.xo + 10000, SPEC.xo + 10000)
    assert abs(x1 - x0) > 10000 - 200                                 # the whole change in one tick


def test_geometry_update_keeps_the_offsets():
    """update_geometry (SCSZ/IPLN/...) leaves applied and commanded offsets alone."""
    fr = _run_ramp(dac=(32768, 32768))
    while len(fr.lines) < 1:
        fr.tick()
    fr.set_offset(SPEC.xo + 20000, None)
    fr.tick()
    xo = fr.xo
    fr.update_geometry(S.Spec(spp=20, bins=32, scan_size=50000, xo=0, yo=0))
    assert (fr.xo, fr.xoCmd) == (xo, SPEC.xo + 20000)
    while fr.xo != fr.xoCmd:
        fr.tick()


# ------------------------------------------------------------------ emulator end to end
def _drain(emu, wait=0.05):
    time.sleep(wait)
    out = b""
    while emu.in_waiting:
        out += emu.read(emu.in_waiting)
    return out


def _v_flags(raw, n):
    size = 17 + 22 * n + 4
    out = []
    while len(raw) >= size and raw[:1] == b"V":
        fr, raw = raw[:size], raw[size:]
        out.append(struct.unpack(">HHIHHHBB", fr[1:17])[7])
    return out


def _diag(raw):
    line = [l for l in raw.decode("latin-1", "replace").splitlines() if l.startswith("DIAG")][-1]
    return dict(kv.split("=", 1) for kv in line.split()[1:])


def test_emulator_slews_xofs_flags_lines_and_reports_in_diag():
    n = 16
    emu = E.EmulatedSerial(timeout=0.05)
    raw = b""
    for c in ("VERS", "SETD 10", f"IPLN {n}", "SPPX 40", "SCSZ 4000", "LRAT 20000", "LFMT 2"):
        emu.write(c.encode()); raw += _drain(emu, 0.02)
    assert b"OSLW" in raw
    emu.write(b"RUN ")
    raw = b""
    while len(_v_flags(raw, n)) < 3:
        raw += _drain(emu, 0.02)
    emu.write(b"XOFS 400000")                        # ~30,800 ticks at 13 units/tick: ~48 lines
    raw += _drain(emu, 0.01)
    emu.write(b"DIAG")
    d = _diag(_drain(emu, 0.05))
    assert d["xo_cmd"] == "400000"
    t_end = time.time() + 20
    while time.time() < t_end:
        raw += _drain(emu, 0.05)
        fl = _v_flags(raw, n)
        if any(f & 0x08 for f in fl) and not fl[-1] & 0x08:
            break
    emu.write(b"DIAG")
    d = _diag(_drain(emu, 0.1))
    emu.write(b"HALT"); emu.close()
    fl = _v_flags(raw, n)
    slewed = [i for i, f in enumerate(fl) if f & 0x08]
    assert slewed and slewed == list(range(slewed[0], slewed[-1] + 1))   # one contiguous run
    assert not fl[0] & 0x08 and not fl[-1] & 0x08
    assert len(slewed) >= 2                                              # it took several lines
    assert d["xo"] == "400000" and d["xo_cmd"] == "400000"


def test_frame_logger_counts_slewed_lines_in_the_sidecar(tmp_path):
    import json
    import frame_logger
    from serial_reader import FLAG_OFFSET_SLEW, LineRecord
    bins = 8
    fl = frame_logger.FrameLogger(log_dir=str(tmp_path))
    fl.start({"pixels_per_line": bins}, firmware="QTPANDA-FW 5.7 CAPS:OSLW")
    for k in range(6):
        z = np.zeros(bins, np.int32)
        fl.on_record(LineRecord(k, z, z, 2, tick=1 + k * bins, boot=1, seq=k, frame=0, path_id=0,
                                flags=FLAG_OFFSET_SLEW if k in (2, 3) else 0,
                                sum_adc=z, sum_log=z, n_valid=z, n_clip=z, n_lost=z, torn=False))
    path = fl.stop()
    side = json.load(open(path[:-len(".frames")] + ".json"))
    assert side["n_offset_slew_lines"] == 2
    assert [r["flags"] for r in frame_logger.read_records(path)] == [0, 0, 8, 8, 0, 0]
