"""D75 (2026-11-12): the live view is a morphology reconstruction, whatever the acquisition order.
Mid cross-hatch the live buffer holds the new frame's lines over the previous frame's (X-fast rows
over Y-fast columns, or the reverse).  Row align must level every pixel along the scan line that
wrote it, so per-line offsets of EITHER parity never reach the screen; levelling the whole buffer
along the painting parity showed the previous frame as 90-degree stripes (bench screenshot)."""
import numpy as np
import pytest

import reconstruct as R

H = HALF = 32


def _surface():
    y, x = np.mgrid[0:H, 0:HALF].astype(np.float64)
    return (300 * np.sin(x / 4.0) * np.cos(y / 5.0) + 200 * np.exp(-((x - 20) ** 2 + (y - 10) ** 2) / 20)
            ).astype(np.float32)


def _feed(fold, surf, transposed, n_lines, rng, offset_scale=5000.0):
    """n_lines of one frame (raw line counter 0..n_lines-1): X-fast lines are rows of surf,
    Y-fast lines its columns, each with its own random offset (line-to-line Z jumps and drift)."""
    for raw in range(n_lines):
        k = R.fold_row(raw, H)
        prof = (surf[:, k] if transposed else surf[k, :]) + rng.normal(0, offset_scale)
        line = np.concatenate([prof, prof[::-1]]).astype(np.float32)
        fold.add_line(raw, line, line, flags=R.FLAG_TRANSPOSED if transposed else 0)


@pytest.mark.usefixtures("xodd_transpose")          # mixed line directions exist only there
@pytest.mark.parametrize("first_t", [False, True])
@pytest.mark.parametrize("method", ["Median", "Poly deg 5"])
@pytest.mark.parametrize("n_new", [5, H // 2, H - 3])   # >= H: the up sweep covered it all
def test_mid_crosshatch_display_is_offset_free(first_t, method, n_new):
    rng = np.random.default_rng(7)
    surf = _surface()
    fold = R.LiveFold(H, HALF)
    _feed(fold, surf, first_t, 2 * H, rng)            # a full frame of one parity
    _feed(fold, surf, not first_t, n_new, rng)        # part of the next, the other parity
    assert fold.pix_t.any() and not fold.pix_t.all()  # the buffer really is mixed
    # what the panel shows equals the same levelling of the bare surface: every line offset of
    # both parities is gone, so only morphology is left
    shown = R.align_lines_mixed(fold.z_trace, method, fold.pix_t)
    truth = R.align_lines_mixed(surf, method, fold.pix_t)
    np.testing.assert_allclose(shown, truth, atol=0.5)
    # the old single-direction levelling kept the previous frame's offsets (the 90-degree stripes)
    old = R.align_lines(fold.z_trace, method, fold.transposed)
    assert np.max(np.abs(old - truth)) > 100


@pytest.mark.parametrize("mode", list(R.XHATCH_ODD_MODES))
def test_turned_odd_frame_renders_the_same_morphology(mode):
    """D76: with the turn placement, an odd frame whose fold image F satisfies
    odd_to_physical(F) = surface renders exactly the X-fast frame's morphology, live and replay,
    and every line is a row (no mixed line directions mid-frame)."""
    R.set_xhatch_odd_mode(mode)
    rng = np.random.default_rng(11)
    surf = _surface()
    F = R.odd_from_physical(surf)                     # what the odd frame's lines carry
    fold = R.LiveFold(H, HALF)
    recs = []
    for raw in range(2 * H):
        k = R.fold_row(raw, H)
        prof = F[k] + rng.normal(0, 5000.0)
        line = np.concatenate([prof, prof[::-1]]).astype(np.float32)
        fold.add_line(raw, line, line, flags=R.FLAG_TRANSPOSED)
        recs.append((0.0, raw, line, line))
    assert fold.pix_t.all() == R.odd_lines_are_columns() and fold.pix_t.any() == fold.pix_t.all()
    for m in ("Median", "Poly deg 5"):
        np.testing.assert_allclose(R.align_lines_mixed(fold.z_trace, m, fold.pix_t),
                                   R.align_lines_mixed(surf, m, fold.pix_t), atol=0.5)
    exact = R.LiveFold(H, HALF)                       # no offsets: the line placement IS the
    for raw in range(H):                              # array transform, pixel for pixel
        prof = F[R.fold_row(raw, H)]
        exact.add_line(raw, np.concatenate([prof, prof[::-1]]), np.zeros(2 * HALF), flags=1)
    np.testing.assert_array_equal(exact.z_trace, surf)
    s = {"first_record": 0, "last_record": H - 1, "dir": "up", "transposed": True}
    replay = R.sweep_image(recs, s, H, HALF, "z_trace")
    live_up = R.LiveFold(H, HALF)
    for r in recs[:H]:
        live_up.add_line(r[1], r[2], r[3], flags=R.FLAG_TRANSPOSED)
    np.testing.assert_array_equal(replay, live_up.z_trace)          # live == replay (D31)


@pytest.mark.parametrize("mode", list(R.XHATCH_ODD_MODES) + list(R.XHATCH_ODD_ALIASES))
def test_odd_placement_inverse_and_shift(mode):
    a = np.arange(H * HALF, dtype=np.float32).reshape(H, HALF)
    np.testing.assert_array_equal(R.odd_from_physical(R.odd_to_physical(a, mode), mode), a)
    # a content shift by (dx cols, dy rows) in the frame's own axes, seen in physical axes,
    # maps back through odd_shift_to_frame
    F = np.zeros((H, HALF), np.float32); F[10, 12] = 1
    G = np.zeros((H, HALF), np.float32); G[10 + 3, 12 + 2] = 1          # frame shift (2, 3)
    p0 = np.argwhere(R.odd_to_physical(F, mode))[0]; p1 = np.argwhere(R.odd_to_physical(G, mode))[0]
    dy_p, dx_p = (p1 - p0)
    assert R.odd_shift_to_frame(int(dx_p), int(dy_p), mode) == (2, 3)


@pytest.mark.usefixtures("xodd_transpose")
def test_pix_t_tracks_the_writing_line():
    rng = np.random.default_rng(1)
    fold = R.LiveFold(H, HALF)
    _feed(fold, _surface(), True, 2 * H, rng)
    assert fold.pix_t.all()
    _feed(fold, _surface(), False, 10, rng)           # rows 0..9 rewritten by X-fast lines
    assert not fold.pix_t[:10].any() and fold.pix_t[10:].all()
    fold.reset()
    assert not fold.pix_t.any()


@pytest.mark.parametrize("t", [False, True])
def test_single_parity_unchanged(t):
    a = np.random.default_rng(3).normal(size=(H, HALF)).astype(np.float32)
    for m in R.ROW_ALIGN_METHODS:
        np.testing.assert_array_equal(R.align_lines_mixed(a, m, np.full(a.shape, t)),
                                      R.align_lines(a, m, t))
