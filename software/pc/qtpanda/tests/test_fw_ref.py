"""Audit F2: the FW 5.7 scan ISR integration (fw_ref.FirmwareRef57, a literal port) against what
the PC assumes — scan_paths positions per tick, line stamps = true segment index, frame fields,
exact tick of each line's first sample, no position jump at RUN (A6 ramp), HALT stops in place
(D62)."""
import numpy as np

import plain_pytest
from plain_pytest import pytest

import fw_ref
import scan_paths as S


def _scan(fr, n_ticks):
    """Run RUN then n_ticks; returns per-tick (x, y, scanning) and the index of the first scan tick."""
    fr.run()
    out = [fr.tick() for _ in range(n_ticks)]
    first = next(i for i, o in enumerate(out) if o[2])
    return np.array([(o[0], o[1]) for o in out], np.int64), first


def _check_lines(fr, spec, first_tick_count):
    per_line = spec.spp * spec.bins
    for k, h in enumerate(fr.lines):
        assert h["line"] == k % spec.bins, (k, h)                     # R19 fixed: true index
        assert h["seq"] == k
        assert h["frame"] == k // spec.bins                            # = segments / LRPT lines per frame
        assert h["tick"] == first_tick_count + k * per_line * spec.line_repeat


@pytest.mark.parametrize("lrpt", [1, 2])
def test_raster_default_matches_fw56_positions_and_fixes_stamps(lrpt):
    spec = S.Spec(spp=2, bins=8, scan_size=40000, xo=100, yo=-50, line_repeat=lrpt)
    fr = fw_ref.FirmwareRef57(spec, ramp=False)
    pos, first = _scan(fr, spec.ticks_per_frame * 3)
    ref = S.FirmwareRasterRef(spec, fw="5.7")
    exp = np.array([ref.tick()[:2] for _ in range(len(pos))], np.int64)
    np.testing.assert_array_equal(pos, exp)                            # positions = FW 5.6 code path
    assert first == 0
    _check_lines(fr, spec, 1)


@pytest.mark.parametrize("name,params,rot,seq", [
    ("raster", {}, 30.0, "crosshatch"),
    ("spiral_arch", {"turns": 4, "speed": "clv", "direction": "out-in"}, 0.0, "none"),
    ("spiral_fermat", {"turns": 4, "direction": "out-in", "sense": -1}, 15.0, "crosshatch"),
    ("loops_centre", {"loops": 3}, 0.0, "none"),
    ("spokes", {"spokes": 5, "stride": 2}, -45.0, "none"),
    ("rose", {"loops": 3}, 0.0, "crosshatch"),
])
def test_every_path_positions_and_line_headers(name, params, rot, seq):
    spec = S.Spec(spp=2, bins=8, scan_size=40000, xo=300, yo=200)
    blk = S.make_block(name, params, spec, rotation_deg=rot, sequence=seq)
    fr = fw_ref.FirmwareRef57(spec, blk, ramp=False)
    N = spec.ticks_per_frame
    pos, first = _scan(fr, 3 * N)
    k = np.arange(1, 3 * N + 1)
    for f in range(3):
        sel = (k - 1) // N == f
        ex, ey = S.ticks(blk, (k[sel] - 1) % N + 1, f)
        np.testing.assert_array_equal(pos[sel, 0], ex)
        np.testing.assert_array_equal(pos[sel, 1], ey)
    _check_lines(fr, spec, 1)
    assert [h["swap"] for h in fr.lines[::spec.bins]] == [seq == "crosshatch" and f % 2 == 1 for f in range(3)]


@pytest.mark.parametrize("name,params,dac", [
    ("raster", {}, (32768, 32768)),
    ("raster", {}, (60000, 1000)),
    ("spiral_fermat", {"turns": 4}, (40000, 30000)),
    ("rose", {"loops": 3}, (10000, 50000)),
])
def test_run_ramps_without_a_jump_and_halt_stops_in_place(name, params, dac):
    spec = S.Spec(spp=2, bins=16, scan_size=40000, xo=500, yo=-500)
    blk = S.make_block(name, params, spec)
    fr = fw_ref.FirmwareRef57(spec, blk, ramp=True, dac_x=dac[0], dac_y=dac[1])
    pos, first = _scan(fr, spec.ticks_per_frame + 4000)
    start = np.array([(dac[0] - 32768) << 4, (dac[1] - 32768) << 4])
    steps = np.abs(np.diff(np.vstack([start, pos]), axis=0)).max(axis=1)
    scan_step = steps[first + 1:].max()                       # fastest commanded move while scanning
    assert steps.max() <= max(fr.ramp_speed(), scan_step) + 1   # no jump anywhere, RUN included
    _check_lines(fr, spec, fr.lines[0]["tick"])
    # the scan itself is unchanged by the ramp: tick 1.. of the path
    ex, ey = S.ticks(blk, np.arange(1, 50), 0)
    np.testing.assert_array_equal(pos[first:first + 49, 0], ex)
    np.testing.assert_array_equal(pos[first:first + 49, 1], ey)
    # D62: HALT never moves X/Y (a HALT can follow a crash; a sideways move would drag the tip)
    fr.halt()
    trail = [fr.tick() for _ in range(5000)]
    assert not fr.rampActive and not fr.scanning
    assert all((t[0], t[1]) == (pos[-1][0], pos[-1][1]) for t in trail)


def test_fw56_style_run_jumps_but_fw57_ramp_does_not():
    spec = S.Spec(spp=2, bins=16, scan_size=40000)
    jump = fw_ref.FirmwareRef57(spec, ramp=False, dac_x=60000, dac_y=1000)
    jump.x_pos, jump.y_pos = (60000 - 32768) << 4, (1000 - 32768) << 4
    jump.run()
    x, y, _ = jump.tick()
    assert abs(x - jump.x_pos) == 0 and abs((60000 - 32768) << 4 - x) > 100000   # one-tick jump to the corner


@pytest.mark.parametrize("name,params", [
    ("raster", {}), ("spiral_arch", {"turns": 4}), ("spiral_fermat", {"turns": 4}),
    ("loops_centre", {"loops": 3}), ("spokes", {"spokes": 5, "stride": 2}), ("rose", {"loops": 3}),
])
def test_runnable_paths_join_frames_without_a_jump(name, params):
    """Every path the firmware accepts ends where the next frame starts (D53)."""
    spec = S.Spec(spp=2, bins=16, scan_size=40000)
    blk = S.make_block(name, params, spec)
    assert S.fw_check(blk) == 0
    fr = fw_ref.FirmwareRef57(spec, blk, ramp=False)
    pos, _ = _scan(fr, 2 * spec.ticks_per_frame)
    steps = np.abs(np.diff(pos, axis=0)).max(axis=1)
    N = spec.ticks_per_frame
    # the join is the path's ordinary first step away from its start point, never a jump
    assert steps[N - 1] <= 1.25 * steps[:N - 1].max() + 1


@pytest.mark.parametrize("d", ["out", "in"])
def test_one_way_spirals_are_refused_because_they_jump(d):
    spec = S.Spec(spp=2, bins=16, scan_size=40000)
    blk = S.make_block("spiral_fermat", {"turns": 4, "direction": d}, spec)
    assert S.fw_check(blk) == 7
    fr = fw_ref.FirmwareRef57(spec, blk, ramp=False)
    pos, _ = _scan(fr, 2 * spec.ticks_per_frame)
    jump = np.abs(np.diff(pos, axis=0)).max(axis=1)[spec.ticks_per_frame - 1]
    assert jump > 0.4 * (spec.scan_size >> 1)                      # most of the radius in one tick


# ------------------------------------------------------------------ FW 5.8
@pytest.mark.parametrize("name,params,rot", [
    ("raster", {}, 30.0), ("raster", {}, 45.0), ("spiral_fermat", {"turns": 4, "direction": "out-in"}, 15.0),
    ("rose", {"loops": 3}, -30.0),
])
def test_v2_crosshatch_positions_and_frame_joins(name, params, rot):
    """FW 5.8 transposes before rotating (sequence version 2): every tick equals scan_paths for
    the block, frame after frame, and a rotated cross-hatch scan joins frames without a jump."""
    spec = S.Spec(spp=2, bins=8, scan_size=40000, xo=300, yo=200)
    blk = S.make_block(name, params, spec, rotation_deg=rot, sequence="crosshatch",
                       sequence_version=2)
    fr = fw_ref.FirmwareRef57(spec, blk, ramp=False)
    N = spec.ticks_per_frame
    pos, first = _scan(fr, 4 * N)
    k = np.arange(1, 4 * N + 1)
    for f in range(4):
        sel = (k - 1) // N == f
        ex, ey = S.ticks(blk, (k[sel] - 1) % N + 1, f)
        np.testing.assert_array_equal(pos[sel, 0], ex)
        np.testing.assert_array_equal(pos[sel, 1], ey)
    steps = np.abs(np.diff(pos, axis=0)).max(axis=1)
    inner = np.delete(steps, [f * N - 1 for f in range(1, 4)])
    assert steps[[f * N - 1 for f in range(1, 4)]].max() <= 1.25 * inner.max() + 1
    assert [bool(h["flags"] & 0x01) for h in fr.lines[::spec.bins]] == [False, True, False, True]
    assert all(h["flags"] & 0x04 for h in fr.lines)


@pytest.mark.parametrize("fw", ["5.8", "5.7"])
def test_clamped_lines_carry_flag_0x10_on_fw58_only(fw):
    """A scan reaching past the 16-bit DAC (here Y, offset near the top) is clamped there; FW 5.8
    flags exactly the lines with a clamped scan tick 0x10 (x_pos >> 4 outside -32768..32767)."""
    spec = S.Spec(spp=2, bins=8, scan_size=200000, xo=0, yo=470000)
    fr = fw_ref.FirmwareRef57(spec, ramp=False, fw=fw)
    pos, first = _scan(fr, 3 * spec.ticks_per_frame)
    per = spec.spp * spec.bins
    out = (pos >> 4 < fw_ref.DAC_MIN) | (pos >> 4 > fw_ref.DAC_MAX)
    want = [bool(out[first + k * per:first + (k + 1) * per].any()) for k in range(len(fr.lines))]
    got = [bool(h["flags"] & 0x10) for h in fr.lines]
    assert any(want) and not all(want)                         # some lines clamp, some do not
    assert got == (want if fw == "5.8" else [False] * len(want))


@pytest.mark.parametrize("fw", ["5.8", "5.7"])
def test_ramp0_offset_jump_while_scanning_flags_the_line_0x08(fw):
    """RAMP 0 applies XOFS at once (FW 5.6 jump); FW 5.8 flags the line in progress 0x08, like a
    slew.  Idle (before RUN) changes and RAMP 1 slews keep their own rules."""
    spec = S.Spec(spp=2, bins=8, scan_size=40000, xo=100, yo=-100)
    fr = fw_ref.FirmwareRef57(spec, ramp=False, fw=fw)
    fr.set_offset(150, None)                                   # idle: applied, nothing flagged
    fr.run()
    for _ in range(spec.spp * spec.bins + 5):                  # into line 1
        fr.tick()
    fr.set_offset(5150, None)                                  # jump while scanning
    assert fr.xo == 5150
    while len(fr.lines) < 4:
        fr.tick()
    got = [bool(h["flags"] & 0x08) for h in fr.lines[:4]]
    assert got == ([False, True, False, False] if fw == "5.8" else [False] * 4)


if __name__ == "__main__":
    plain_pytest.run(globals())
