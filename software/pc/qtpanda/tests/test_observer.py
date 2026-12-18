"""Golden orientation tests (audit 2026-11-05, D69).

The expected images come from the scan_paths commanded positions (what the instrument does), never
from the display code's own convention: a surface that is asymmetric under every flip and rotation
is sampled at each bin's mean commanded DAC position, folded exactly as recordings are
(reconstruct.sweep_image, LiveFold), taken to the observer frame (observer.to_observer), and
compared with the surface evaluated on the observer grid.  The 7 wrong dihedral orientations must
fail by a wide margin, so a transposed, mirrored or counter-rotated image cannot pass.

Runs under pytest, or as plain Python (the project's Docker image has no pytest):
    python tests/test_observer.py
"""
import inspect
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import observer as O  # noqa: E402
import reconstruct as R  # noqa: E402
import scan_paths as S  # noqa: E402

SPEC = dict(spp=2, bins=64, scan_size=1 << 20, xo=0, yo=0)


def _surface(x, y, size):
    """Asymmetric under all 8 dihedral maps and under a sign flip."""
    X, Y = np.asarray(x, np.float64) / size, np.asarray(y, np.float64) / size
    return 1000.0 * X + 2300.0 * Y + 1500.0 * X * Y + 800.0 * X * X + 300.0


def _block(rot_deg, seq, seq_version=1):
    blk = S.make_block("raster", {}, S.Spec(**SPEC), rotation_deg=rot_deg, sequence=seq)
    blk["sequence"]["version"] = seq_version
    return blk


def _recording(block, frames):
    """Records (t, line, z, err) of `frames` frames, z = the surface at each bin's mean commanded
    position (the firmware averages its spp ticks), plus the frame of each record."""
    spec = S.Spec.from_dict(block["spec"])
    recs, frame_of = [], []
    for f in range(frames):
        _n, x, y = S.frame_ticks(block, f)
        xb = x.reshape(spec.segments, spec.bins, spec.spp).mean(-1) - spec.xo
        yb = y.reshape(spec.segments, spec.bins, spec.spp).mean(-1) - spec.yo
        for line in range(spec.segments):
            z = _surface(xb[line], yb[line], spec.scan_size).astype(np.float32)
            recs.append((float(len(recs)), line, z, z.copy()))
            frame_of.append(f)
    return recs, frame_of


def _sweeps(block, frames):
    spec = S.Spec.from_dict(block["spec"])
    H, out = spec.bins // 2, []
    for f in range(frames):
        a = f * spec.segments
        for d, (lo, hi) in (("up", (a, a + H - 1)), ("down", (a + H, a + 2 * H - 1))):
            out.append({"first_record": lo, "last_record": hi, "dir": d, "frame": f,
                        "transposed": S.frame_swap(block, f)})
    return out


def _expected(n, f, size):
    """The surface on an n x n observer grid covering f scan sizes (DAC frame, y down)."""
    co, pitch = (n - 1) / 2.0, f * size / n
    rr, kk = np.mgrid[0:n, 0:n].astype(np.float64)
    return _surface((kk - co) * pitch, (rr - co) * pitch, size)


def _rmse(a, b):
    ok = np.isfinite(a) & np.isfinite(b)
    return float(np.sqrt(np.mean((a[ok] - b[ok]) ** 2))), int(ok.sum())


DIHEDRAL = [("identity", lambda a: a), ("rot90", lambda a: np.rot90(a, 1)),
            ("rot180", lambda a: np.rot90(a, 2)), ("rot270", lambda a: np.rot90(a, 3)),
            ("transpose", lambda a: a.T), ("anti-transpose", lambda a: np.rot90(a, 2).T),
            ("flip-x", lambda a: a[:, ::-1]), ("flip-y", lambda a: a[::-1])]


def _check_case(rot_deg, seq, seq_version=1, frames=2):
    blk = _block(rot_deg, seq, seq_version)
    spec = S.Spec.from_dict(blk["spec"])
    H = half = spec.bins // 2
    recs, _ = _recording(blk, frames)
    for sw in _sweeps(blk, frames):
        img = R.sweep_image(recs, sw, H, half, "z_trace")
        orient = O.raster_from_block(blk, sw["transposed"])
        obs = O.to_observer(img, orient)
        f = O.side_factor(orient)
        exp = _expected(obs.shape[0], f, spec.scan_size)
        spread = float(np.nanstd(exp))
        err, n_ok = _rmse(obs, exp)
        tag = f"rot {rot_deg} {seq} v{seq_version} frame {sw['frame']} {sw['dir']}"
        quarter = orient.quarter_turns is not None
        # nearest-neighbour resampling of a 32 px image costs up to ~0.7 px of gradient
        assert err < (0.06 if quarter else 0.2) * spread, f"{tag}: rmse {err:.1f} vs spread {spread:.1f}"
        assert n_ok >= 0.5 * obs.size, f"{tag}: only {n_ok} finite pixels"
        if quarter:
            for name, fn in DIHEDRAL[1:]:
                bad, _ = _rmse(fn(obs), exp)
                assert bad > 0.3 * spread, f"{tag}: wrong orientation '{name}' also fits ({bad:.1f})"
        else:   # the opposite rotation and the mirrors must fail
            wrong = O.Orientation(orient.cos_q15, -orient.sin_q15, False, orient.transposed, "test")
            for name, alt in (("counter-rotated", O.to_observer(img, wrong)),
                              ("mirrored", obs[:, ::-1]), ("flipped", obs[::-1])):
                bad, _ = _rmse(alt, _expected(alt.shape[0], f, spec.scan_size))
                assert bad > 2.0 * err and bad > 0.3 * spread, f"{tag}: {name} also fits ({bad:.1f})"


def test_raster_unrotated_both_sweeps():
    _check_case(0, "none")


def test_raster_quarter_turns():
    for deg in (90, 180, 270, -90):
        _check_case(deg, "none")


def test_raster_arbitrary_angles():
    for deg in (30, -15, 45):
        _check_case(deg, "none")


@pytest.mark.usefixtures("xodd_transpose")
def test_crosshatch_fw57_order():
    """FW <= 5.7 rotates, then swaps: odd frames need the opposite rotation (Swap.R = R(-t).Swap)."""
    for deg in (0, 90, 30):
        _check_case(deg, "crosshatch", seq_version=1, frames=2)


@pytest.mark.usefixtures("xodd_transpose")
def test_crosshatch_fw58_order():
    """FW 5.8 swaps, then rotates (sequence version 2): both parities take the same rotation."""
    if "swap_first" not in inspect.signature(S.transform).parameters:
        print("  (skipped: scan_paths has no version-2 order yet)")
        return
    for deg in (0, 90, 30):
        _check_case(deg, "crosshatch", seq_version=2, frames=2)


def test_livefold_matches_replay_with_flags():
    """Live (LiveFold fed line by line with the header flags) == replay (sweep_image) for both
    cross-hatch parities: the buffer after each sweep equals that sweep's replay image."""
    blk = _block(0, "crosshatch")
    spec = S.Spec.from_dict(blk["spec"])
    H = half = spec.bins // 2
    recs, frame_of = _recording(blk, 2)
    fold = R.LiveFold(H, half)
    sweeps = _sweeps(blk, 2)
    for sw in sweeps:
        for k in range(sw["first_record"], sw["last_record"] + 1):
            t, line, z, e = recs[k]
            flags = R.FLAG_TRANSPOSED if S.frame_swap(blk, frame_of[k]) else 0
            fold.add_line(line, z, e, flags=flags)
        ref = R.sweep_image(recs, sw, H, half, "z_trace")
        assert np.array_equal(fold.z_trace, ref), f"live != replay, frame {sw['frame']} {sw['dir']}"


def _scratch(name):
    """A writable folder: pytest's tmp_path lives in tests/_tmp (conftest); plain runs use it too."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp", "test_observer", name)
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        os.remove(os.path.join(d, f))
    return d


def _log_v2(block, frames, folder, rot_cs=None):
    """A real frame-v2 recording ('G' records with tick, frame and header flags) of the golden
    surface, written by frame_logger, plus the records for reference images."""
    import types
    import frame_logger
    spec = S.Spec.from_dict(block["spec"])
    recs, frame_of = _recording(block, frames)
    # the file stores int32 samples: the reference must hold the same values
    recs = [(t, line, z.astype(np.int32).astype(np.float32), e.astype(np.int32).astype(np.float32))
            for t, line, z, e in recs]
    fl = frame_logger.FrameLogger(log_dir=folder)
    fl.start({"pixels_per_line": spec.bins}, scan_path=block,      # as main.py records a run
             firmware="QTPANDA-FW 5.7 CAPS:RUN,SPTH,LFMT2")
    nb = spec.bins
    for k, (t, line, z, e) in enumerate(recs):
        f = frame_of[k]
        flags = (R.FLAG_TRANSPOSED if S.frame_swap(block, f) else 0) | (
            R.FLAG_ROTATED if rot_cs and tuple(rot_cs) != (S.Q15, 0) else 0)
        fl.on_record(types.SimpleNamespace(
            line=line, z=z.astype(np.int32), err=e.astype(np.int32), fmt=2,
            tick=1 + k * spec.spp * nb, boot=7, seq=k & 0xFFFF, frame=f, path_id=0, flags=flags,
            sum_adc=np.zeros(nb, np.int32), sum_log=np.zeros(nb, np.int32),
            n_valid=np.full(nb, spec.spp), n_clip=np.zeros(nb), n_lost=np.zeros(nb),
            torn=False, crc_ok=True))
    return fl.stop(), recs


@pytest.mark.usefixtures("xodd_transpose")
def test_replay_frames_honours_flags_height_and_orientation():
    """The replay_frames bug (audit 2026-11-05): a v2 cross-hatch recording rebuilt with no
    height argument must fold at the recorded height, transpose odd frames back and come out
    in the observer frame matching the golden surface."""
    import replay_frames
    blk = _block(0, "crosshatch")
    spec = S.Spec.from_dict(blk["spec"])
    path, recs = _log_v2(blk, 2, _scratch("replay_frames"))
    out = replay_frames.rebuild_images(path)          # no height: from the recording
    H = spec.bins // 2
    assert out["image_height"] == H
    last = _sweeps(blk, 2)[-1]                         # frame 1 (Y-fast), down sweep
    assert last["transposed"]
    ref = R.sweep_image(recs, last, H, H, "z_trace")
    assert np.array_equal(out["z_trace"], ref)
    obs = O.to_observer(out["z_trace"], out["orientation"])
    exp = _expected(obs.shape[0], 1.0, spec.scan_size)
    err, _ = _rmse(obs, exp)
    assert err < 0.06 * float(np.std(exp)), err


@pytest.mark.usefixtures("xodd_transpose")
def test_run_renders_every_sweep_in_the_observer_frame():
    """reconstruct.Run (replay index + render) on real v2 recordings: a 90-degree raster and a
    cross-hatch run; every sweep, up and down, matches the golden surface in the observer frame.
    The orientation comes from the recording itself (the index keeps no block for rasters)."""
    for deg, seq in ((90, "none"), (0, "crosshatch"), (180, "none")):
        blk = _block(deg, seq)
        spec = S.Spec.from_dict(blk["spec"])
        path, _ = _log_v2(blk, 2, _scratch(f"run_{deg}_{seq}"), rot_cs=S.rot_q15(deg))
        run = R.Run(path, R.RunOptions(peaks_bright=False, line_index="stamped"))
        assert len(run.sweeps) == 4, (deg, seq, len(run.sweeps))
        for i in range(len(run.sweeps)):
            img, prov = run.sweep(i, "z_trace")
            exp = _expected(img.shape[0], 1.0, spec.scan_size)
            err, _ = _rmse(img, exp)
            assert err < 0.06 * float(np.std(exp)), (deg, seq, i, err)
            assert prov["observer"]["rotation_deg"] == (0.0 if deg == 0 else
                                                        round(math.degrees(math.atan2(
                                                            *S.rot_q15(deg)[::-1])), 6))


def test_quarter_turn_resample_equals_rot90():
    rng = np.random.default_rng(7)
    img = rng.normal(size=(32, 32)).astype(np.float32)
    for deg in (0, 90, 180, 270):
        c, s = S.rot_q15(deg)
        o = O.raster(c, s, False, True)
        assert np.array_equal(O.to_observer(img, o), O.to_observer(img, o, force_resample=True)), deg


def test_orientation_is_required():
    try:
        O.to_observer(np.zeros((4, 4)), None)
    except TypeError:
        return
    raise AssertionError("to_observer accepted no orientation")


def test_grid_is_already_dac_frame():
    img = np.arange(12.0).reshape(3, 4)
    assert np.array_equal(O.to_observer(img, O.grid()), img)
    assert "unverified" in O.describe(O.grid())


def test_describe_names_every_step():
    c, s = S.rot_q15(90)
    d = O.describe(O.raster(c, s, True, True))
    assert "odd frame" in d and "rotation undone" in d and "unverified" in d


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except Exception as e:                       # noqa: BLE001
                fails += 1
                print("FAIL", name, "-", type(e).__name__, e)
    print("failures:", fails)
    sys.exit(1 if fails else 0)
