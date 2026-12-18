"""Pre-bench audit fixes in live_raster (docs/test-plans/pre-bench-audit.md section 7):
A9 repaint budget, A12 recenter through the scan transform, A13 levels for the non-raster
view, A7 CRC-bad lines never paint.  Offscreen widget; settings ini from conftest (scratch)."""
import math
import time

import numpy as np
import pytest

import calibration
import scan_paths


@pytest.fixture
def lr(qapp):
    import live_raster
    w = live_raster.LiveRaster(calibration.Calibration(), image_height=256, pixels_per_line=512)
    for chk in (w._chk_plane, w._chk_rowalign):
        chk.setChecked(False)
    yield w
    w._repaint_timer.stop()
    w.deleteLater()


def _line(rng, ppl=512):
    return (rng.integers(-50_000, 50_000, ppl).astype(np.int32),
            rng.integers(-50_000, 50_000, ppl).astype(np.int32))


# ---------------------------------------------------------------- A9
RATE = 195.0                     # fastest line rate the firmware streams (lines/s)


@pytest.mark.parametrize("opt", ["none", "plane", "row", "lin", "all"])
def test_a9_update_line_stays_well_below_gui_saturation(qapp, lr, opt):
    """Paced at 195 lines/s with each display option on, update_line plus the deferred repaints
    (event loop) average well under the 5.1 ms line period (was 7.7 ms/line with Plane level)."""
    lr._chk_plane.setChecked(opt in ("plane", "all"))
    lr._chk_rowalign.setChecked(opt in ("row", "all"))
    if opt in ("lin", "all"):
        lr.set_current_display(True, 1000)
    rng = np.random.default_rng(7)
    lines = [_line(rng) for _ in range(64)]
    for k in range(20):                                          # warm-up
        lr.update_line(k, *lines[k % 64])
    # Wall time in the GUI thread, one second of lines per window.  The deferred repaint is fired
    # here when due rather than via processEvents, which would also time timers of widgets left
    # by other tests.  The best of three windows counts (a loaded machine inflates one window).
    n, k0, results, repaints = int(RATE), 20, [], []
    orig = lr._repaint_now
    lr._repaint_now = lambda: (repaints.append(1), orig())
    for _window in range(3):
        busy, t0 = 0.0, time.perf_counter()
        for i in range(n):
            a = time.perf_counter()
            lr.update_line(k0 + i, *lines[i % 64])
            tm = lr._repaint_timer                               # deferred repaints count too
            if tm.isActive() and tm.remainingTime() == 0:
                tm.stop(); lr._repaint_now()
            busy += time.perf_counter() - a
            while time.perf_counter() < t0 + (i + 1) / RATE:
                time.sleep(0.0005)
        k0 += n
        results.append(busy / n)
        if results[-1] < 0.5 / RATE:
            break
    assert min(results) < 0.5 / RATE, f"{opt}: " + ", ".join(f"{r * 1e3:.2f}" for r in results) + " ms/line"
    # the display still refreshes (>= 5 Hz) and the buffers took every line
    assert len(repaints) >= 5 * len(results)
    assert lr._paint_counter >= n


def test_a9_last_lines_reach_the_screen(qapp, lr):
    """A throttled repaint is deferred, not dropped: the final buffer is displayed."""
    lr._chk_plane.setChecked(True)
    rng = np.random.default_rng(3)
    for k in range(5):
        lr.update_line(k, *_line(rng))
    deadline = time.monotonic() + 2.0
    while lr._repaint_timer.isActive() and time.monotonic() < deadline:
        qapp.processEvents(); time.sleep(0.005)
    np.testing.assert_array_equal(lr._img_zt.image, lr._z_disp(lr._z_trace))


# ---------------------------------------------------------------- A12
def _fw_stage_offset(scan_disp_nm, rotation_deg, swap):
    """Where the firmware puts a scan-frame displacement: sp_transform (rotate about the centre
    then transpose) via scan_paths.transform, in integer position units (1 nm = 1000 units)."""
    spec = scan_paths.Spec(spp=1, bins=2, scan_size=100_000, xo=0, yo=0)
    x, y = (int(round(d * 1000)) for d in scan_disp_nm)
    tx, ty = scan_paths.transform(x, y, spec, scan_paths.rot_q15(rotation_deg), swap)
    return tx / 1000.0, ty / 1000.0


# Updated 2026-12-17.  These tests were written for A12 (2026-10-24: the right-click recenter
# FOLLOWED the scan rotation).  D69 (2026-11-05) deliberately changed that: the panels show the
# observer frame (rotation and cross-hatch transpose already undone) and the firmware adds
# XOFS/YOFS in the DAC frame, so a click maps to an offset with NO rotation (live_raster.
# view_to_offset).  The tests had kept the old A12 expectation (and the old call form) since then.
# They now check the D69 contract: the click -> offset map does not depend on the rotation or the
# transform order.  (Not yet verified on the bench with a rotated scan.)
@pytest.mark.parametrize("deg,swap_first", [(0.0, False), (30.0, False), (90.0, False),
                                            (-45.0, False), (30.0, True)])
def test_d69_recenter_is_rotation_independent(lr, deg, swap_first):
    lr.set_scan_geometry(40.0, 3.0, -2.0)
    lr.set_scan_transform(*scan_paths.rot_q15(deg), swap_first)
    half, H = lr._half, lr._H
    for px, py in ((half, H / 2), (half / 2, 0), (0.3 * half, 0.8 * H)):
        u = (px / half - 0.5) * 40.0
        v = (py / H - 0.5) * 40.0
        x, y = lr.view_to_offset(px, py)
        assert (x - 3.0, y + 2.0) == pytest.approx((u, v), abs=2e-3)


def test_d69_rotation_does_not_move_the_recenter(lr):
    lr.set_scan_geometry(30.0, 2.0, -1.0)
    assert lr.view_to_offset(256, 128) == pytest.approx((17.0, -1.0))
    lr.set_scan_transform(*scan_paths.rot_q15(90.0), False)
    assert lr.view_to_offset(256, 128) == pytest.approx((17.0, -1.0), abs=1e-3)
    lr.set_scan_transform(*scan_paths.rot_q15(0.0), False)
    assert lr.view_to_offset(256, 128) == pytest.approx((17.0, -1.0))


def test_a12_grid_view_is_stage_frame(lr):
    """The non-raster grid is binned on transformed positions with its own span; back on the
    raster, the D69 observer frame again maps a click with no rotation."""
    lr.set_scan_geometry(30.0, 0.0, 0.0)
    lr.set_scan_transform(*scan_paths.rot_q15(45.0), False)
    z = np.zeros(lr._z_trace.shape, np.float32)
    lr.set_external_images(z, z, frame=0, span=1.5)
    assert lr.view_to_offset(lr._half, lr._H / 2) == pytest.approx((22.5, 0.0))
    lr.update_line(0, *_line(np.random.default_rng(0)))        # back to the raster
    assert lr.view_to_offset(lr._half, lr._H / 2) == pytest.approx((15.0, 0.0), abs=1e-3)


# ---------------------------------------------------------------- A13
def _img(lr, lo, hi):
    return np.linspace(lo, hi, lr._z_trace.size, dtype=np.float32).reshape(lr._z_trace.shape)


def test_a13_grid_levels_per_cycle(lr):
    lr._chk_peaks.setChecked(False)                 # raw values: levels read back directly
    lr._rb_lvl_cycle.setChecked(True)
    lr.clear()
    lr.set_external_images(_img(lr, 0, 100), _img(lr, 0, 10), frame=0)
    lo, hi = lr._hist_z.getLevels()
    assert lo == pytest.approx(2, abs=0.5) and hi == pytest.approx(98, abs=0.5)
    lr.set_external_images(_img(lr, 1000, 2000), _img(lr, 0, 10), frame=0)   # same frame
    assert lr._hist_z.getLevels()[1] == pytest.approx(98, abs=0.5)
    lr.set_external_images(_img(lr, 1000, 2000), _img(lr, 0, 10), frame=1)   # frame closed
    lo, hi = lr._hist_z.getLevels()
    assert lo == pytest.approx(1020, abs=1) and hi == pytest.approx(1980, abs=1)


def test_a13_grid_levels_continuous_rate_limited_and_off(lr):
    lr._chk_peaks.setChecked(False)
    lr._rb_lvl_cont.setChecked(True)
    lr.clear()
    lr._last_ext_autolevel = 0.0
    lr.set_external_images(_img(lr, 0, 100), _img(lr, 0, 10))
    assert lr._hist_z.getLevels()[1] == pytest.approx(98, abs=0.5)
    lr.set_external_images(_img(lr, 500, 600), _img(lr, 0, 10))              # within 0.5 s
    assert lr._hist_z.getLevels()[1] == pytest.approx(98, abs=0.5)
    lr._last_ext_autolevel -= 1.0
    lr.set_external_images(_img(lr, 500, 600), _img(lr, 0, 10))
    assert lr._hist_z.getLevels()[1] == pytest.approx(598, abs=0.5)
    lr._rb_lvl_off.setChecked(True)
    lr._last_ext_autolevel -= 1.0
    lr.set_external_images(_img(lr, 0, 10), _img(lr, 0, 10), frame=5)
    assert lr._hist_z.getLevels()[1] == pytest.approx(598, abs=0.5)


# ---------------------------------------------------------------- A7
def test_a7_crc_bad_line_never_paints(lr):
    rng = np.random.default_rng(1)
    z, e = _line(rng)
    lr.update_line(3, z, e, crc_ok=False)
    assert not lr._painted.any() and lr._last_raw_row == -1
    lr.update_line(3, z, e, crc_ok=None)                    # 'L' frames: no CRC, paint
    assert lr._painted[3]
    lr.update_line(4, z, e)                                 # default: paint (torn lines too)
    assert lr._painted[4]
