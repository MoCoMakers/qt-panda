"""B7 (pipeline v2): sweep_index on reconstruct.py — index version + rebuild, frozen sweep
numbering (D39), slip-corrected rows with a change-log (D34), and the exact stamped revert."""
import json
import os
import struct

import numpy as np

import frame_logger
import reconstruct as R
import scan_paths as S
from replay import sweep_index as SI
from test_reconstruct_equivalence import _firmware_stamps, _old_sweep_image


def _write_frames(path, stamps, ppl, seed=1):
    rng = np.random.default_rng(seed)
    head = struct.Struct("<BdHH")
    with open(path, "wb") as f:
        for k, line in enumerate(stamps):
            z = rng.integers(-999, 999, ppl).astype("<i4"); e = rng.integers(-999, 999, ppl).astype("<i4")
            f.write(head.pack(frame_logger._MAGIC, 1000.0 + k, line, ppl)); f.write(z.tobytes()); f.write(e.tobytes())
    with open(path[:-len(".frames")] + ".json", "w") as f:
        json.dump({"settings": {"pixels_per_line": ppl}}, f)


def _recording(tmp_path):
    stamps, true = _firmware_stamps(S.Spec(spp=2, bins=16), frames=4)
    fp = str(tmp_path / "scan_1.frames")
    _write_frames(fp, stamps, 16)
    return fp, stamps, true


def test_index_version_and_rebuild(tmp_path):
    fp, _, _ = _recording(tmp_path)
    idx = SI.load_or_build(fp)
    assert idx["index_version"] == SI.INDEX_VERSION and idx["line_index"] == "slip_corrected"
    # an old (unversioned) index newer than the .frames is rebuilt, not trusted
    old = dict(idx); old.pop("index_version"); old["sweeps"] = []
    with open(SI.index_path(fp), "w") as f:
        json.dump(old, f)
    assert SI.load_or_build(fp)["sweeps"] == idx["sweeps"]


def test_numbering_frozen_and_changelog_written(tmp_path):
    fp, stamps, _ = _recording(tmp_path)
    idx = SI.write_index(fp)
    stamped = SI.build_index(fp, line_index="stamped")
    ident = lambda ss: [(s["i"], s["dir"], s["first_record"], s["last_record"]) for s in ss]
    assert ident(idx["sweeps"]) == ident(stamped["sweeps"])  # D39: same sweeps, same numbers
    log = json.load(open(R.corrections_path(fp)))
    assert log["decision"] == "D34" and "revert" in log
    assert log["info"]["affected_sweeps"] and log["info"]["examples"]


def test_stamped_revert_is_exactly_the_old_image(tmp_path):
    fp, _, _ = _recording(tmp_path)
    idx = SI.build_index(fp, line_index="stamped")
    recs = SI.load_frames(fp)
    H, half = idx["image_height"], 8
    for sw in idx["sweeps"]:
        for ch in ("z_trace", "z_retrace", "e_trace", "e_retrace"):
            np.testing.assert_array_equal(SI.sweep_image(recs, sw, H, half, ch),
                                          _old_sweep_image(recs, sw, H, half, ch))


def test_corrected_rows_are_where_lines_were_scanned(tmp_path):
    fp, stamps, true = _recording(tmp_path)
    idx = SI.build_index(fp)
    recs = SI.load_frames(fp)
    lines = SI.line_indices_for(recs, idx)
    assert lines == true
    true_recs = [(t, tl, z, e) for (t, _, z, e), tl in zip(recs, true)]
    sw_true, _ = R.build_sweeps(true_recs, idx["image_height"])
    for s_st, s_tr in zip(idx["sweeps"], sw_true):
        if s_tr["partial"] or s_tr["first_record"] == 0:
            continue
        np.testing.assert_array_equal(SI.sweep_image(recs, s_st, 8, 8, "z_trace", lines),
                                      SI.sweep_image(true_recs, s_tr, 8, 8, "z_trace"))


def test_player_daydata_toggle(tmp_path):
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replay"))
    import sweep_player as P                   # replay/ tools import their siblings flat
    fp, _, _ = _recording(tmp_path)
    d = P.DayData(fp, None)
    i = next(k for k, s in enumerate(d.sweeps) if not s[2]["partial"] and s[2]["first_record"] > 0)
    a, _, _ = d.image(i, "z_trace")
    d.line_index = "stamped"
    b, _, _ = d.image(i, "z_trace")
    assert not np.array_equal(np.nan_to_num(a), np.nan_to_num(b))   # the toggle really changes rows


# ------------------------------------------------------------------ CN6 (index v3)
def _multi_geometry(tmp_path, slow_sweep=None):
    """A recording that starts at 16 px/line (sidecar) and switches to 32 mid-run, like the
    Sep 24 512 -> 1024 px stretches.  Lines at 10 lines/s; optionally one slow sweep."""
    rng = np.random.default_rng(3)
    head = struct.Struct("<BdHH")
    fp = str(tmp_path / "scan_2.frames")
    t, recs = 1000.0, []
    for ppl, n_lines in ((16, 48), (32, 96)):
        for k in range(n_lines):
            recs.append((t, k % ppl, ppl))
            t += 0.1 if not (slow_sweep and slow_sweep[0] <= len(recs) < slow_sweep[1]) else 0.3
    with open(fp, "wb") as f:
        for t, line, ppl in recs:
            f.write(head.pack(frame_logger._MAGIC, t, line, ppl))
            f.write(rng.integers(-99, 99, 2 * ppl).astype("<i4").tobytes())
    with open(fp[:-len(".frames")] + ".json", "w") as f:
        json.dump({"settings": {"pixels_per_line": 16, "line_rate_hz": 10.0,
                                "isr_rate_hz": 10.0 * 16 * 625}}, f)   # 100 kHz, spp 625
    return fp


def test_cn6_fold_height_per_geometry_epoch(tmp_path):
    idx = SI.build_index(_multi_geometry(tmp_path), line_index="stamped")
    big = [s for s in idx["sweeps"] if s["epoch"] == 1]
    assert {s["H"] for s in big} == {16} and all(s["lines"] == 16 for s in big)   # not 8-line pieces
    assert {s["H"] for s in idx["sweeps"] if s["epoch"] == 0} == {8}
    assert not idx["legacy_same"] and len(idx["legacy_sweeps"]) > len(idx["sweeps"])


def test_cn6_display_numbers_keep_old_references(tmp_path):
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replay"))
    import sweep_player as P
    d = P.DayData(_multi_geometry(tmp_path), None)
    # epoch 0 (folded right before and after) keeps plain numbers 0..5
    assert d.numbers[:6] == [f"#{k}" for k in range(6)]
    # epoch 1: each corrected 16-line sweep absorbed two old 8-line pieces
    assert all(n.endswith("+1") for n in d.numbers[6:])


def test_cn6_timing_flag_from_journaled_rate(tmp_path):
    fp = _multi_geometry(tmp_path, slow_sweep=(16, 24))
    idx = SI.build_index(fp, line_index="stamped")
    flagged = [s["i"] for s in idx["sweeps"] if s["timing_suspect"]]
    assert flagged == [2]                       # the third 8-line sweep was recorded 3x slower
    assert abs(idx["sweeps"][0]["expected_line_rate_hz"] - 10.0) < 1e-9


# ------------------------------------------------------------------ sample tilt vs Z drift (index v4, D48)
def test_tilt_separated_from_zdrift(tmp_path):
    """A tilted surface (Z grows along X and along rows) scanned while Z also drifts in time:
    up/down pairs must return the tilt and the drift separately."""
    H, ppl, line_dt = 16, 32, 0.05
    tx, ty, drift = 3.0, -5.0, 40.0                 # Z units / px, / px, / s
    head = struct.Struct("<BdHH")
    fp = str(tmp_path / "scan_t.frames")
    cols = np.arange(H)
    with open(fp, "wb") as f:
        for k in range(4 * 2 * H):                  # 4 frames, FW 5.7 stamps (true lines)
            t = 1000.0 + k * line_dt
            raw = k % (2 * H)
            row = raw if raw < H else 2 * H - 1 - raw
            trace = tx * cols + ty * row + drift * (t - 1000.0)
            z = np.concatenate([trace, trace[::-1]]).astype("<i4")
            f.write(head.pack(frame_logger._MAGIC, t, raw, ppl))
            f.write(z.tobytes()); f.write(np.zeros(ppl, "<i4").tobytes())
    with open(fp[:-len(".frames")] + ".json", "w") as f:
        json.dump({"settings": {"pixels_per_line": ppl}, "firmware": "QTPANDA-FW 5.7 CAPS:RUN"}, f)
    idx = SI.build_index(fp)
    pairs = idx["tilt_pairs"]
    assert len(pairs) >= 3
    for p in pairs:
        assert abs(p["tilt_x"] - tx) < 0.05 and abs(p["tilt_y"] - ty) < 0.05
        assert abs(p["zdrift_per_s"] - drift) < 0.5
    # display: plane levelling removes the tilt (and the in-sweep drift ramp)
    img = SI.sweep_image(SI.load_frames(fp), idx["sweeps"][1], H, H, "z_trace")
    flat = R.display(img, "z_trace", R.RunOptions(peaks_bright=False, plane_level=True))
    assert np.nanmax(np.abs(flat)) < 2.0                # integer heights: rounding only
