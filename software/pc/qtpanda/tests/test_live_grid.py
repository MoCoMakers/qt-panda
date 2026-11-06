"""C2 + CR6 (pipeline v2): live view of non-raster paths equals the replay Run.frame gridding;
right-click recentre maps the clicked point to the right offset."""
import json
import os
import struct

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

import calibration
import frame_logger
import reconstruct as R
import scan_paths as S


def _spiral_recording(tmp_path, frames=2, seq="none"):
    spec = S.Spec(spp=4, bins=64, segments=64, scan_size=40000)
    blk = S.make_block("spiral_fermat", {"turns": 16, "direction": "out"}, spec, sequence=seq)
    surf = lambda x, y: 1000.0 * np.sin(x / 6000.0) + 700.0 * np.cos(y / 9000.0)
    head = struct.Struct("<BdHH")
    fp = str(tmp_path / "scan_g.frames")
    lines = []
    with open(fp, "wb") as f:
        for fr in range(frames):
            m = S.reconstruct(blk, fr)
            for seg in range(spec.segments):
                z = (surf(m["x"][seg] - spec.xo, m["y"][seg] - spec.yo) + 50 * fr).astype("<i4")
                e = (z // 7).astype("<i4")
                f.write(head.pack(frame_logger._MAGIC, 1000.0 + len(lines) * 0.01, seg, spec.bins))
                f.write(z.tobytes()); f.write(e.tobytes())
                lines.append((seg, z, e))
    with open(fp[:-len(".frames")] + ".json", "w") as f:
        json.dump({"settings": {"pixels_per_line": 64}, "scan_path": blk,
                   "firmware": "QTPANDA-FW 5.7 CAPS:RUN,SPTH"}, f)
    return fp, blk, lines


@pytest.mark.parametrize("seq", ["none", "crosshatch"])
def test_livegrid_equals_replay_frame(tmp_path, seq):
    fp, blk, lines = _spiral_recording(tmp_path, frames=2, seq=seq)
    grid = R.LiveGrid(blk, npx=32)
    run = R.Run(fp, R.RunOptions(peaks_bright=False, line_index="stamped"))
    for k, (seg, z, e) in enumerate(lines):
        grid.add_line(seg, z, e)
        if seg == 63:                                    # frame complete: live == replay
            fr = k // 64
            gz, ge, gcnt = grid.images()
            rz, rcnt, _ = run.frame(fr, "z_trace", npx=32)
            re_, _, _ = run.frame(fr, "e_trace", npx=32)
            seen = rcnt > 0
            np.testing.assert_array_equal(gcnt, rcnt)
            np.testing.assert_allclose(gz[seen], rz[seen], rtol=0, atol=1e-3)
            np.testing.assert_allclose(ge[seen], re_[seen], rtol=0, atol=1e-3)
    assert grid.frame == 1


def test_livegrid_paints_into_the_live_raster(qapp, tmp_path):
    import live_raster
    fp, blk, lines = _spiral_recording(tmp_path, frames=1)
    lr = live_raster.LiveRaster(calibration.Calibration(), image_height=32, pixels_per_line=64)
    grid = R.LiveGrid(blk, npx=32)
    for seg, z, e in lines:
        grid.add_line(seg, z, e)
    z, e, cnt = grid.images()
    assert lr.set_external_images(z, e)
    seen = cnt > 0
    np.testing.assert_array_equal(lr._z_trace[seen], z[seen])
    assert np.isfinite(lr._z_trace).all()                 # unvisited cells drawn at the median


def test_cr6_right_click_recentres_on_the_clicked_point(qapp):
    import live_raster
    lr = live_raster.LiveRaster(calibration.Calibration(), image_height=256, pixels_per_line=512)
    lr.set_scan_geometry(30.0, 2.0, -1.0)
    # the image is half (256) wide in view units: its right edge is the scan's +X edge
    assert lr.view_to_offset(256, 128) == pytest.approx((2.0 + 15.0, -1.0))
    assert lr.view_to_offset(128, 128) == pytest.approx((2.0, -1.0))
    assert lr.view_to_offset(0, 0) == pytest.approx((2.0 - 15.0, -1.0 - 15.0))
