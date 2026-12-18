"""scan_paths — bit-exactness against the literal firmware port, custom-file equivalence,
transforms, determinism and the recording contract.  Also runs without pytest:
python tests/test_scan_paths.py (plain_pytest)."""
import hashlib
import json
import math

import numpy as np

import plain_pytest
from plain_pytest import pytest

import scan_paths as S

SMALL = [S.Spec(spp=3, bins=16, scan_size=100000), S.Spec(spp=5, bins=22, scan_size=77777, xo=1234, yo=-999),
         S.Spec(spp=1, bins=10, scan_size=524287, line_repeat=2)]


@pytest.mark.parametrize("spec", SMALL)
def test_raster_matches_literal_firmware_port(spec):
    ref = S.FirmwareRasterRef(spec)
    N = spec.ticks_per_frame * 2 + 7                      # two frames and a bit: wraps and resyncs
    rx, ry = zip(*[ref.tick()[:2] for _ in range(N)])
    blk = S.default_block(spec)
    n = np.arange(1, N + 1)
    x, y = S.ticks(blk, n)
    assert np.array_equal(x, rx) and np.array_equal(y, ry)


def test_raster_matches_port_at_oct22_settings():
    spec = S.Spec(spp=19, bins=512, scan_size=262144)      # 10 Hz lines, 512 px, 10 us ticks
    ref = S.FirmwareRasterRef(spec)
    N = 60000                                               # ~6 lines, several turnarounds
    rx, ry = zip(*[ref.tick()[:2] for _ in range(N)])
    x, y = S.ticks(S.default_block(spec), np.arange(1, N + 1))
    assert np.array_equal(x, rx) and np.array_equal(y, ry)


@pytest.mark.parametrize("spec", SMALL[:2] + [S.Spec(spp=19, bins=64, scan_size=262144)])
def test_custom_file_of_the_raster_is_bit_exact(spec):
    cust = S.raster_to_custom(spec)
    cust = json.loads(json.dumps(cust))                     # survives a file round trip
    a = S.frame_ticks(S.default_block(spec))
    b = S.frame_ticks(S.make_block("custom", {}, spec, custom=cust))
    assert np.array_equal(a[1], b[1]) and np.array_equal(a[2], b[2])


def test_rotation_zero_is_identity_and_ninety_is_exact():
    spec = SMALL[1]
    base = S.frame_ticks(S.default_block(spec))
    r0 = S.frame_ticks(S.make_block("raster", {}, spec, rotation_deg=0.0))
    assert np.array_equal(base[1], r0[1]) and np.array_equal(base[2], r0[2])
    r90 = S.frame_ticks(S.make_block("raster", {}, spec, rotation_deg=90.0))
    assert np.array_equal(r90[1] - spec.xo, -(base[2] - spec.yo))
    assert np.array_equal(r90[2] - spec.yo, base[1] - spec.xo)


def test_crosshatch_transposes_odd_frames_and_joins_seamlessly():
    spec = SMALL[0]
    blk = S.make_block("raster", {}, spec, sequence="crosshatch")
    _, x0, y0 = S.frame_ticks(blk, 0)
    _, x1, y1 = S.frame_ticks(blk, 1)
    assert np.array_equal(x1 - spec.xo, y0 - spec.yo) and np.array_equal(y1 - spec.yo, x0 - spec.xo)
    # the frame ends at the (-L, -L) corner, which the transpose maps onto itself
    assert x0[-1] == y0[-1]


@pytest.mark.parametrize("name,params", [("spiral_arch", {"speed": "cav"}), ("spiral_arch", {"speed": "clv"}),
                                         ("spiral_fermat", {}), ("loops_centre", {}), ("spokes", {}), ("rose", {})])
def test_paths_deterministic_and_in_range(name, params):
    spec = S.Spec(spp=4, bins=64, segments=64, scan_size=200000)
    blk = S.make_block(name, params, spec)
    a = S.frame_ticks(blk); b = S.frame_ticks(json.loads(json.dumps(blk)))
    assert np.array_equal(a[1], b[1]) and np.array_equal(a[2], b[2])
    R = spec.scan_size // 2
    assert np.abs(a[1] - spec.xo).max() <= R + 1 and np.abs(a[2] - spec.yo).max() <= R + 1


def test_isqrt_exact():
    v = np.array([0, 1, 2, 3, 4, 15, 16, 17, (1 << 32), (1 << 52) + 12345, (1 << 62) - 1], dtype=np.int64)
    import math
    assert [int(r) for r in S.isqrt_vec(v)] == [math.isqrt(int(t)) for t in v]


def test_sine_table_frozen():
    # The firmware will embed these exact values; a change here must be a new path version.
    h = hashlib.sha256(S.SIN_TABLE.astype("<i8").tobytes()).hexdigest()
    assert h == S_TABLE_SHA


def test_reconstruct_shapes_and_legacy_default():
    spec = SMALL[0]
    m = S.reconstruct(S.read_block({}, spec_if_missing=spec))
    assert m["x"].shape == (spec.segments, spec.bins)
    assert m["tick0"][0, 0] == 1 and m["tick0"][-1, -1] == spec.ticks_per_frame - spec.spp + 1
    with pytest.raises(ValueError):
        S.read_block({})


S_TABLE_SHA = "d0c9d680b3c45f3fe9e123c3f5b9ec6dfb0c40cd837b1e6f8e51a7234ae528f9"   # frozen 2026-10-23


@pytest.mark.parametrize("name,params", [("spiral_fermat", {"turns": 128}), ("spiral_arch", {"turns": 128}),
                                         ("rose", {"loops": 1024}), ("loops_centre", {"loops": 200})])
def test_no_int64_overflow_at_full_size(name, params):
    spec = S.Spec(spp=19, bins=512, segments=512, scan_size=262144)       # 49.8 s frame
    n, x, y = S.frame_ticks(S.make_block(name, params, spec))
    R = spec.scan_size // 2
    assert np.abs(x).max() <= R + 1 and np.abs(y).max() <= R + 1
    assert np.isfinite(x.astype(float)).all()


# ------------------------------------------------------------------ FW 5.8: cross-hatch order (sequence version 2)
def _fast_axis(blk, frame, line=3):
    """Fast-axis vector of a raster frame: half the trace minus the retrace of one line (the
    slow-axis drift, the same in both, cancels), from the X turnarounds of line `line`."""
    spec = S.Spec.from_dict(blk["spec"])
    xden = spec.spp * spec.bins
    n = np.array([line * xden, line * xden + xden // 2, (line + 1) * xden], np.int64)
    x, y = S.ticks(blk, n, frame)
    p = np.stack([x, y], 1).astype(float)
    return (2 * p[1] - p[0] - p[2]) / 2


def _deg(v):
    return math.degrees(math.atan2(v[1], v[0]))


@pytest.mark.parametrize("deg", [0.0, 15.0, 30.0, 45.0])
def test_v2_odd_frame_is_the_even_frame_turned_plus_90(deg):
    """FW 5.8 transposes before rotating: in DAC axes the odd frame's fast axis is the even
    frame's turned +90 degrees at every rotation (FW 5.7: 90 - 2*angle, 0 at 45 degrees)."""
    spec = SMALL[0]
    blk = S.make_block("raster", {}, spec, rotation_deg=deg, sequence="crosshatch",
                       sequence_version=2)
    f0, f1 = _fast_axis(blk, 0), _fast_axis(blk, 1)
    assert abs(_deg(f0) - deg) < 0.01
    assert abs((_deg(f1) - _deg(f0) - 90.0 + 180.0) % 360.0 - 180.0) < 0.01
    np.testing.assert_allclose(f1, [-f0[1], f0[0]], atol=2.0)            # R(+90) f0
    v1 = dict(blk, sequence={"id": "crosshatch", "version": 1})
    g1 = _fast_axis(v1, 1)
    assert abs((_deg(g1) - _deg(f0) - (90.0 - 2 * deg) + 180.0) % 360.0 - 180.0) < 0.01


@pytest.mark.parametrize("deg", [0.0, 15.0, 30.0, 45.0])
def test_v2_odd_frame_is_transpose_then_rotation_and_v1_is_unchanged(deg):
    spec = SMALL[1]                                       # offset scan centre
    cs = S.rot_q15(deg)
    raw = S.frame_ticks(S.make_block("raster", {}, spec), 0)
    u, v = raw[1] - spec.xo, raw[2] - spec.yo
    b2 = S.make_block("raster", {}, spec, rotation_deg=deg, sequence="crosshatch", sequence_version=2)
    b1 = S.make_block("raster", {}, spec, rotation_deg=deg, sequence="crosshatch")
    assert b1["sequence"]["version"] == 1 and S.sequence_version(b1) == 1     # default = FW 5.7
    _, x2, y2 = S.frame_ticks(b2, 1)
    np.testing.assert_array_equal(x2, spec.xo + ((v * cs[0] - u * cs[1]) >> 15))
    np.testing.assert_array_equal(y2, spec.yo + ((v * cs[1] + u * cs[0]) >> 15))
    # version 1 (and a block without a version: every FW 5.7 sidecar) keep rotate-then-swap
    _, x0, y0 = S.frame_ticks(b1, 0)
    _, x1, y1 = S.frame_ticks(b1, 1)
    np.testing.assert_array_equal(x1 - spec.xo, y0 - spec.yo)
    np.testing.assert_array_equal(y1 - spec.yo, x0 - spec.xo)
    legacy = dict(b1, sequence={"id": "crosshatch"})
    np.testing.assert_array_equal(S.frame_ticks(legacy, 1)[1], x1)
    # even frames do not depend on the version
    np.testing.assert_array_equal(S.frame_ticks(b2, 0)[1], x0)
    if deg == 0.0:
        np.testing.assert_array_equal(x2, x1)                             # no rotation: same


@pytest.mark.parametrize("deg", [0.0, 15.0, 30.0, 45.0])
def test_v2_crosshatch_frames_join_seamlessly_and_v1_jumps(deg):
    """Frames end at the (-L, -L) corner; v2 maps it onto itself in both parities, so a rotated
    cross-hatch scan joins frames with an ordinary step.  v1 (FW 5.7) jumps when rotated."""
    spec = SMALL[0]
    for sv in (1, 2):
        blk = S.make_block("raster", {}, spec, rotation_deg=deg, sequence="crosshatch",
                           sequence_version=sv)
        _, x0, y0 = S.frame_ticks(blk, 0)
        _, x1, y1 = S.frame_ticks(blk, 1)
        step = np.hypot(np.diff(x0), np.diff(y0)).max()
        joins = [math.hypot(x1[0] - x0[-1], y1[0] - y0[-1]),            # frame 0 -> 1
                 math.hypot(x0[0] - x1[-1], y0[0] - y1[-1])]             # frame 1 -> 2
        if sv == 2 or deg == 0.0:
            assert max(joins) <= step + 2, (sv, deg, joins, step)
        else:
            assert min(joins) > 4 * step, (sv, deg, joins, step)          # the FW 5.7 jump


@pytest.mark.parametrize("name,params", [("raster", {}), ("spiral_fermat", {"turns": 4}),
                                         ("rose", {"loops": 8})])
def test_v2_reconstruct_odd_frames_from_their_own_ticks(name, params):
    """bin_sums(frame=1): the >>15 floor of the rotation does not commute with a transpose done
    first, so the odd frame's per-bin means come from its own ticks; reconstruct() picks them."""
    spec = S.Spec(spp=7, bins=24, segments=24, scan_size=40000, xo=123, yo=-77)
    shp = (spec.segments, spec.bins, spec.spp)
    blk = S.make_block(name, params, spec, rotation_deg=30.0, sequence="crosshatch",
                       sequence_version=2)
    assert S.odd_sums_own(blk)
    s0, s1 = S.bin_sums(blk), S.bin_sums(blk, 4, 1000, 1)
    for fr in (0, 1, 2, 3):
        n, x, y = S.frame_ticks(blk, fr)
        for sums in (None, s0, {0: s0, 1: s1}):
            m = S.reconstruct(blk, fr, sums=sums)
            assert np.array_equal(m["x"], x.reshape(shp).mean(-1)), (fr, type(sums))
            assert np.array_equal(m["y"], y.reshape(shp).mean(-1)), (fr, type(sums))
    # the version-1 shortcut would be wrong here (it is exact only for rotate-then-swap)
    sx, sy = S.swap_sums(*s0, spec, True)
    assert not (np.array_equal(sx, s1[0]) and np.array_equal(sy, s1[1]))
    assert not S.odd_sums_own(S.make_block(name, params, spec, rotation_deg=30.0,
                                           sequence="crosshatch"))           # v1
    assert not S.odd_sums_own(S.make_block(name, params, spec, sequence="crosshatch",
                                           sequence_version=2))              # unrotated


def test_transform_order_flag_and_firmware_sequence_version():
    spec = S.Spec(spp=1, bins=4, xo=10, yo=-20)
    x, y = np.array([1000, -300]), np.array([50, 700])
    cs = S.rot_q15(30.0)
    a = S.transform(x, y, spec, cs, True)                                  # default: v1 order
    r = S.transform(x, y, spec, cs, False)
    assert np.array_equal(a[0] - spec.xo, r[1] - spec.yo)
    sw = S.transform(x, y, spec, None, True)
    b = S.transform(x, y, spec, cs, True, swap_first=True)
    assert all(np.array_equal(p, q) for p, q in zip(b, S.transform(*sw, spec, cs, False)))
    vers = "QTPANDA-FW 5.8 BUILD:2026-11-05_14:03:59 CAPS:RUN,STRM,SPTH,CFGR,XORD"
    assert S.firmware_sequence_version(vers) == 2
    assert S.firmware_sequence_version("QTPANDA-FW 5.7 CAPS:RUN,SPTH") == 1
    assert S.firmware_sequence_version("QTPANDA-FW 5.9 CAPS:RUN") == 2
    assert S.firmware_sequence_version("QTPANDA-FW 5.7-dev CAPS:RUN,XORD") == 2
    assert S.firmware_sequence_version(None) is None and S.firmware_sequence_version("") is None
    # the GUI's VERS parser (main.py _note_fw_version) still yields clean capability names
    caps = frozenset(c.strip() for c in vers.split("CAPS:", 1)[1].split(",") if c.strip())
    assert caps == {"RUN", "STRM", "SPTH", "CFGR", "XORD"}


if __name__ == "__main__":
    plain_pytest.run(globals())
