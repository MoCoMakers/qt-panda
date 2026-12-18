"""B6 gate (pipeline v2): the shared Run.  A session painted live (LiveFold, the live raster's
own accumulator, gate 2) and the same session replayed from its recording through Run must
show the same rows; non-raster recordings grid back to their surface; the player uses the
same option model."""
import json
import os
import struct
import sys
import time

import numpy as np
import pytest

import frame_logger
import reconstruct as R
import scan_paths as S
from emulator import firmware_emulator as E


def _record_emulator_session(qapp, tmp_path, lfmt):
    from PySide6.QtCore import Qt
    from serial_reader import SerialReaderThread
    emu = E.EmulatedSerial(timeout=0.05)
    for c in (b"SETD 10", b"IPLN 16", b"LRAT 20000", f"LFMT {lfmt}".encode()):
        emu.write(c)
    fl = frame_logger.FrameLogger(log_dir=str(tmp_path / f"lfmt{lfmt}"))
    fl.start({"pixels_per_line": 16}, firmware="QTPANDA-FW 5.7 CAPS:RUN")
    live = []
    rd = SerialReaderThread(emu)
    rd.lineRecord.connect(fl.on_record, Qt.DirectConnection)
    rd.lineFrame.connect(lambda ln, z, e: live.append((ln, z, e)), Qt.DirectConnection)
    rd.start()
    emu.write(b"RUN ")
    t_end = time.time() + 10                       # wait for lines, not a fixed time (load-safe)
    while len(live) < 48 and time.time() < t_end:
        time.sleep(0.02)
    emu.write(b"HALT"); time.sleep(0.05)
    rd.stop(); rd.wait(2000); emu.close()
    return fl.stop(), live


@pytest.mark.parametrize("lfmt", [1, 2])
@pytest.mark.parametrize("dx,dy", [(0, 0), (2, -1)])
def test_replay_run_equals_live_paint(qapp, tmp_path, lfmt, dx, dy):
    path, live = _record_emulator_session(qapp, tmp_path, lfmt)
    run = R.Run(path, R.RunOptions(peaks_bright=False, drift_dx=dx, drift_dy=dy))
    assert len(run.records) == len(live) > 40
    fold = R.LiveFold(8, 8, dx, dy)                  # what the live raster paints
    checked = 0
    for k, (ln, z, e) in enumerate(live):
        fold.add_line(ln, z, e)
        ends = [i for i, s in enumerate(run.sweeps) if s["last_record"] == k and not s["partial"]]
        for i in ends:
            for ch, buf in (("z_trace", fold.z_trace), ("e_retrace", fold.e_retrace)):
                img, prov = run.sweep(i, ch)
                rows = np.isfinite(img).any(axis=1)
                assert rows.sum() >= 8 - abs(dy)
                np.testing.assert_array_equal(img[rows], buf[rows])      # NaN edges match too
                # D64: down sweeps lose exactly |dx| edge columns to the calibration, no wrap
                empty = (~np.isfinite(img[rows])).sum(axis=1)
                want = abs(dx) if run.sweeps[i]["dir"] == "down" else 0
                assert (empty == want).all()
                assert prov["options"]["drift_dx"] == dx and prov["algo_version"] == R.ALGO_VERSION
            checked += 1
    assert checked >= 4


def test_display_options_match_live_conventions():
    rng = np.random.default_rng(0)
    img = rng.normal(size=(6, 5)).astype(np.float32)
    o = R.RunOptions()
    np.testing.assert_array_equal(R.display(img, "z_trace", o), R.z_display(img, True))
    lin = R.RunOptions(err_linear=True, setpoint_lsb=160)
    np.testing.assert_array_equal(R.display(img, "e_trace", lin),
                                  R.linearize_err(img, R.setlog_of(160)))
    al = R.display(img, "z_trace", R.RunOptions(row_align="Median"))
    np.testing.assert_allclose(np.median(al, axis=1), 0, atol=1e-6)


def test_nonraster_frame_grids_back_to_the_surface(tmp_path):
    spec = S.Spec(spp=4, bins=64, segments=64, scan_size=40000)
    blk = S.make_block("spiral_fermat", {"turns": 16, "direction": "out"}, spec)
    m = S.reconstruct(blk, 0)
    surf = lambda x, y: 1000.0 * np.sin(x / 6000.0) + 700.0 * np.cos(y / 9000.0)
    head = struct.Struct("<BdHH")
    fp = str(tmp_path / "scan_3.frames")
    with open(fp, "wb") as f:
        for seg in range(spec.segments):
            z = surf(m["x"][seg] - spec.xo, m["y"][seg] - spec.yo).astype("<i4")
            f.write(head.pack(frame_logger._MAGIC, 1000.0 + seg * 0.01, seg, spec.bins))
            f.write(z.tobytes()); f.write(np.zeros(spec.bins, "<i4").tobytes())
    with open(fp[:-len(".frames")] + ".json", "w") as f:
        json.dump({"settings": {"pixels_per_line": 64}, "scan_path": blk,
                   "firmware": "QTPANDA-FW 5.7 CAPS:RUN"}, f)
    run = R.Run(fp, R.RunOptions(peaks_bright=False, line_index="stamped"))
    assert not run.raster
    img, cnt, prov = run.frame(0, "z_trace", npx=24)
    ext = prov["extent_units"]
    c = (np.arange(24) + 0.5) / 24 * ext - ext / 2
    truth = surf(c[None, :], c[:, None])
    seen = cnt > 0
    assert seen.mean() > 0.6                                   # the spiral's disc in the square
    assert np.nanmax(np.abs(img[seen] - truth[seen])) < 0.12 * 1700   # within a pixel's slope
    assert prov["path"] == "spiral_fermat"


def test_player_uses_the_shared_options(qapp, tmp_path):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replay"))
    import sweep_player as P
    path, _ = _record_emulator_session(qapp, tmp_path, 1)
    w = P.Player(P.DayData(path, None))
    w.cmb_updown.setCurrentIndex(1)                            # manual up/down calibration
    w.sb_dx.setValue(1); w.cmb_align.setCurrentIndex(1)
    o = w.options()
    assert (o.drift_dx, o.row_align, o.peaks_bright, o.updown) == (1, R.ROW_ALIGN_METHODS[0], True,
                                                                   "manual")
    img, _, s = w.data.image(w.a, "z_trace")
    # D69: _disp takes the entry index (its orientation comes with it) and goes through the
    # shared render, observer frame included
    np.testing.assert_array_equal(np.nan_to_num(w._disp(img, w.a, "z_trace")),
                                  np.nan_to_num(R.render(img, "z_trace", o, s["dir"],
                                                         w.data.orientation(w.a))))
    w.close()


def test_player_defaults_to_the_recorded_updown_calibration(qapp, tmp_path):
    """D64: replay places down sweeps with the calibration saved in the recording's sidecar;
    'off' and pre-D64 recordings use none."""
    import json
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replay"))
    import sweep_player as P
    path, _ = _record_emulator_session(qapp, tmp_path, 1)
    side = path[:-len(".frames")] + ".json"
    w = P.Player(P.DayData(path, None))
    s = w.data.sweeps[w.a][2]
    assert w.options(s).updown == "recorded" and (w.options(s).drift_dx, w.options(s).drift_dy) == (0, 0)
    w.close()
    d = json.load(open(side))
    d.setdefault("settings", {})[R.UPDOWN_KEY] = R.updown_cal_block(3, -2)
    json.dump(d, open(side, "w"))
    cached = path[:-len(".frames")] + ".sweeps.json"           # the index caches the settings
    if os.path.exists(cached):
        os.remove(cached)
    w = P.Player(P.DayData(path, None))
    s = w.data.sweeps[w.a][2]
    o = w.options(s)
    assert (o.drift_dx, o.drift_dy, o.updown) == (3, -2, "recorded")
    w._disp(w.data.image(w.a, "z_trace")[0], w.a, "z_trace")
    assert (w.sb_dx.value(), w.sb_dy.value()) == (3, -2) and not w.sb_dx.isEnabled()
    w.cmb_updown.setCurrentIndex(2)
    assert (w.options(s).drift_dx, w.options(s).updown) == (0, "off")
    w.close()


def test_player_draws_event_labels_with_braces(qapp, tmp_path):
    """Journal notes such as 'RUN with experimental scan path raster {} ...' become timeline
    event labels; pyqtgraph format()s them, so braces must not crash the player (2026-10-29)."""
    import json
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replay"))
    import sweep_player as P
    path, _ = _record_emulator_session(qapp, tmp_path, 1)
    t = json.load(open(path[:-len(".frames")] + ".json"))["t_start"]
    label = "RUN with experimental scan path raster {} rot 0.0 {'turns': 64}"
    doc = {"day": "test", "generated": t, "generator": "test",
           "regions": [{"t0": t, "t1": t + 1, "kind": "scanning", "label": "scan"}],
           "events": [{"t": t, "kind": "note", "label": label, "important": True}],
           "brackets": []}
    json.dump(doc, open(os.path.join(os.path.dirname(path), "TIMELINE.json"), "w"))
    w = P.Player(P.DayData(path, None))
    assert w.data.timeline and w.data.timeline["events"][0]["label"] == label
    w.close()


def test_player_lock_keeps_b_and_drag_sets_the_distance(qapp, tmp_path):
    """Operator 2026-11-19: turning 'Lock B to A' on must not move B; the A-B distance comes
    from where B is (drag B to change it), not from a separate count box."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replay"))
    import sweep_player as P
    path, _ = _record_emulator_session(qapp, tmp_path, 1)
    w = P.Player(P.DayData(path, 4))                           # 4-row sweeps: several
    n = len(w.data.sweeps)
    assert n >= 5 and not hasattr(w, "spin_off")
    w.chk_lock.setChecked(False)
    w.seek(0); w.b = 3; w.seek(0)
    assert (w.a, w.b) == (0, 3)
    w.chk_lock.setChecked(True)                                # locking never moves B
    assert (w.a, w.b) == (0, 3)
    w.seek(1)                                                  # B keeps its distance
    assert w.b == 4
    w.cur_b.setValue(w.data.sweeps[2][2]["t_end"])             # drag B next to A
    w._drag_b(w.cur_b)
    assert w.b == 2
    w.seek(2)
    assert w.b == 3
    w.close()
