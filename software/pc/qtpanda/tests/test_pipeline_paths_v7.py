"""Pre-bench audit §7 fixes in the shared pipeline (reconstruct / scan_paths / sweep_index):
A6 bounded path map, A10 cross-hatch raster transpose (live + replay), A11 path-aware replay
with tick-count labels, A14 NaN-aware row align, tick index robustness, CRC-bad records never
used, A17 firmware inference, header flags, the O(n) legacy overlap, sp_check turn limit."""
import json
import struct
import time
import tracemalloc

import numpy as np

import plain_pytest
from plain_pytest import pytest

import frame_logger
import reconstruct as R
import scan_paths as S
from replay import sweep_index as SI


# ------------------------------------------------------------------ helpers
def _write_g(fp, recs, sidecar):
    """'G' records (frame_logger format) from dicts; sidecar written beside."""
    with open(fp, "wb") as f:
        for r in recs:
            n = len(r["z"])
            f.write(frame_logger._G_HEAD.pack(
                frame_logger._MAGIC_G, r["t"], r["line"] & 0xFFFF, n, r["tick"] & 0xFFFFFFFF,
                r.get("boot", 7), r["seq"] & 0xFFFF, r.get("frame", 0) & 0xFFFF,
                r.get("path_id", 0), r.get("flags", 0), r.get("status", 0)))
            nv = r.get("n_valid", np.full(n, 4)); nc = r.get("n_clip", np.zeros(n))
            nl = r.get("n_lost", np.zeros(n))
            for a, dt in ((r["z"], "<i4"), (r["err"], "<i4"), (np.zeros(n), "<i4"),
                          (np.zeros(n), "<i4"), (nv, "<u2"), (nc, "<u2"), (nl, "<u2")):
                f.write(np.asarray(a, dt).tobytes())
    with open(fp[:-len(".frames")] + ".json", "w") as f:
        json.dump(sidecar, f)


def _surf(r, c):
    return (1000 * np.sin(r / 2.0) + 300 * c + 7 * r * c).astype(np.int64)


def _raster_xhatch_lines(bins=16, frames=4, seq0=0, tick0=1000, spp=3):
    """FW 5.7 raster with cross-hatch: frame f odd is transposed (flag 0x01).  Each line's
    trace samples the physical surface along X (even frames) or along Y (odd frames)."""
    H = bins // 2
    tpl = spp * bins
    out = []
    for f in range(frames):
        for k in range(bins):
            row = R.fold_row(k, H)
            c = np.arange(H)
            tr = _surf(c, row) if f % 2 else _surf(row, c)
            z = np.concatenate([tr, tr[::-1]]).astype(np.int32)
            L = f * bins + k
            out.append(dict(t=100.0 + L * 0.01, line=k, tick=tick0 + L * tpl, seq=seq0 + L,
                            frame=f, flags=(1 if f % 2 else 0), z=z, err=(z // 3).astype(np.int32)))
    return out


# ------------------------------------------------------------------ A6: bounded path map
@pytest.mark.parametrize("name,params", [("raster", {}), ("spiral_arch", {"turns": 4}),
                                         ("spiral_fermat", {"turns": 4}), ("loops_centre", {"loops": 4}),
                                         ("spokes", {"spokes": 16, "stride": 5}), ("rose", {"loops": 8})])
def test_bin_map_equals_full_tick_map(name, params):
    spec = S.Spec(spp=7, bins=24, segments=24, scan_size=40000, xo=123, yo=-77)
    for rot, sv in ((0.0, 1), (30.0, 1), (30.0, 2)):        # sv 2: FW 5.8 transpose-then-rotate
        blk = S.make_block(name, params, spec, rotation_deg=rot, sequence="crosshatch",
                           sequence_version=sv)
        for fr in (0, 1):
            n, x, y = S.frame_ticks(blk, fr)
            shp = (spec.segments, spec.bins, spec.spp)
            for workers, chunk in ((1, 50), (4, 1000), (None, S.MAP_CHUNK_TICKS)):
                sums = S.bin_sums(blk, workers, chunk)
                if sv == 2:
                    sums = {0: sums, 1: S.bin_sums(blk, workers, chunk, 1)}
                m = S.reconstruct(blk, fr, sums=sums)
                assert np.array_equal(m["x"], x.reshape(shp).mean(-1))
                assert np.array_equal(m["y"], y.reshape(shp).mean(-1))
                assert np.array_equal(m["tick0"], n.reshape(shp)[..., 0])
                pm = R.path_map(blk, fr % 2 == 1)               # replay / LiveGrid map
                assert np.array_equal(pm["x"], m["x"]) and np.array_equal(pm["y"], m["y"])


def test_51M_tick_frame_builds_fast_in_bounded_memory():
    """512 px, 1 line/s, 100 kHz: 195 x 512 x 512 = 51 M ticks per frame (audit A6)."""
    spec = S.Spec(spp=195, bins=512, segments=512)
    blk = S.make_block("spiral_arch", {}, spec)
    tracemalloc.start()
    t0 = time.perf_counter()
    sx, sy = S.bin_sums(blk)
    dt = time.perf_counter() - t0
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(f"51 M ticks: {dt:.2f} s, peak {peak / 2**20:.0f} MB")
    assert sx.shape == (512, 512)
    assert peak < 400 * 2 ** 20                      # the full tick map alone was ~1.6 GB
    assert dt < 8.0                                  # ~1.7 s on the bench PC; generous under load


def test_livegrid_large_map_never_blocks_and_keeps_early_lines():
    spec = S.Spec(spp=195, bins=512, segments=512)
    blk = S.make_block("spiral_fermat", {"turns": 16}, spec, sequence="crosshatch")
    R._SUMS_CACHE.clear()
    t0 = time.perf_counter()
    g = R.LiveGrid(blk, npx=64)
    assert time.perf_counter() - t0 < 0.5             # the build runs on a worker thread
    z = np.arange(512, dtype=np.int32)
    assert g.add_line(0, z, z, frame=0, flags=0)      # queued until the map is ready
    assert g.wait(60) and g.error is None
    zi, _, cnt = g.images()
    assert cnt.sum() == np.count_nonzero(g._cells[0][0] >= 0)   # the early line was placed


def _spiral_lines(spec, blk, frames):
    out = []
    for fr in range(frames):
        m = S.reconstruct(blk, fr)
        for seg in range(spec.segments):
            z = (1000 * np.sin((m["x"][seg] - spec.xo) / 5000.0) + 50 * fr).astype(np.int32)
            out.append((seg, fr, z))
    return out


def test_livegrid_explicit_frame_and_flags_beat_a_bad_line_number():
    spec = S.Spec(spp=4, bins=32, segments=32, scan_size=40000)
    blk = S.make_block("spokes", {"spokes": 8, "stride": 3}, spec, sequence="crosshatch")
    lines = _spiral_lines(spec, blk, 2)
    ref, bad = R.LiveGrid(blk, npx=16), R.LiveGrid(blk, npx=16)
    for k, (seg, fr, z) in enumerate(lines):
        ref.add_line(seg, z, z, frame=fr, flags=fr & 1)
        wrong = 0 if k == 40 else seg                 # one corrupted segment number in frame 1
        bad.add_line(wrong, z, z, frame=fr, flags=fr & 1)
    assert bad.frame == ref.frame == 1               # no extra wrap, parity kept
    # orientation from the flags even without the block knowing: transposed map used
    g = R.LiveGrid(S.make_block("spokes", {"spokes": 8, "stride": 3}, spec), npx=16)
    g.add_line(5, lines[37][2], lines[37][2], frame=1, flags=1)
    h = R.LiveGrid(blk, npx=16)
    h.add_line(5, lines[37][2], lines[37][2], frame=1)
    np.testing.assert_array_equal(g.images()[2], h.images()[2])


# ------------------------------------------------------------------ A10: cross-hatch raster
@pytest.mark.usefixtures("xodd_transpose")
def test_crosshatch_raster_live_and_replay_place_transposed_frames(tmp_path):
    lines = _raster_xhatch_lines()
    fp = str(tmp_path / "scan_x.frames")
    _write_g(fp, lines, {"settings": {"pixels_per_line": 16},
                         "firmware": "QTPANDA-FW 5.7 CAPS:RUN",
                         "scan_path": S.make_block("raster", {}, S.Spec(spp=3, bins=16),
                                                   sequence="crosshatch")})
    truth = _surf(np.arange(8)[:, None], np.arange(8)[None, :]).astype(np.float32)
    fold = R.LiveFold(8, 8)
    for k, r in enumerate(lines):
        ev = fold.add_line(r["line"], r["z"], r["err"], flags=r["flags"])
        assert ev["painted"] and ev["transposed"] == bool(r["flags"])
        if k % 16 == 15:                              # frame complete: the physical surface
            np.testing.assert_array_equal(fold.z_trace, truth)
            np.testing.assert_array_equal(fold.z_retrace, truth)
    run = R.Run(fp, R.RunOptions(peaks_bright=False))
    assert run.raster and run.line_mode == "tick"
    assert [s["transposed"] for s in run.sweeps] == [False, False, True, True] * 2
    for i, s in enumerate(run.sweeps):
        img, prov = run.sweep(i, "z_trace")
        assert prov["transposed"] == s["transposed"]
        np.testing.assert_array_equal(img, truth)


def test_transposed_down_sweep_drift_matches_livefold():
    H = 8
    rng = np.random.default_rng(4)
    fold = R.LiveFold(H, H, drift_dx=1, drift_dy=2)
    recs = []
    for k in range(H, 2 * H):                         # one down sweep of a transposed frame
        z = rng.integers(-99, 99, 2 * H).astype(np.int32)
        fold.add_line(k, z, z, flags=R.FLAG_TRANSPOSED)
        recs.append((0.0, k, z, z))
    s = {"first_record": 0, "last_record": H - 1, "dir": "down", "transposed": True}
    raw = R.sweep_image(recs, s, H, H, "z_trace")
    opts = R.RunOptions(peaks_bright=False, drift_dx=1, drift_dy=2)
    out = R.display(raw, "z_trace", opts, "down", transposed=True)
    fin = np.isfinite(out)
    np.testing.assert_array_equal(out[fin], fold.z_trace[fin])


# ------------------------------------------------------------------ A14
def test_row_align_is_nan_aware_like_live():
    rng = np.random.default_rng(5)
    a = (rng.normal(0, 1, (8, 12)) + np.arange(8)[:, None] * 50).astype(np.float32)
    a[3:, :2] = np.nan                                # down-sweep edge columns emptied (D64)
    a[1] = np.nan                                     # a missing line
    opts = R.RunOptions(peaks_bright=False, row_align="Median")
    out = R.display(a, "z_trace", opts)
    ok = np.isfinite(a).any(axis=1)
    expect = R.row_align(a[ok], "Median")             # the live view's NaN-aware path
    np.testing.assert_array_equal(out[ok], expect)
    assert abs(np.nanmedian(out[5])) < 1e-4           # rows with NaN edges are aligned too
    b = a[[0, 2]].copy()                              # fully finite: unchanged behaviour
    np.testing.assert_array_equal(R.display(b, "z_trace", opts), R.row_align(b, "Median"))


@pytest.mark.usefixtures("xodd_transpose")
def test_row_align_follows_the_scan_lines_of_a_transposed_frame():
    """Oct 29 audit: a cross-hatch odd frame in physical axes has its scan lines as columns, so
    line offsets are per column; aligning rows left them in and flattened real structure."""
    rng = np.random.default_rng(6)
    offsets = rng.normal(0, 500, 16)                  # one offset per scan line (column)
    a = (offsets[None, :] + rng.normal(0, 1, (16, 16))).astype(np.float32)
    opts = R.RunOptions(peaks_bright=False, row_align="Median")
    out = R.display(a, "z_trace", opts, transposed=True)
    assert np.abs(np.median(out, axis=0)).max() < 1e-4          # every scan line centred
    assert np.std(out) < 2                                       # offsets gone, noise left
    np.testing.assert_array_equal(out, R.align_lines(a, "Median", transposed=True))
    np.testing.assert_array_equal(R.display(a, "z_trace", opts), R.row_align(a, "Median"))


# ------------------------------------------------------------------ tick index
def _tuples(lines):
    return [(r["t"], r["line"], r["z"], r["err"]) for r in lines]


def test_tick_index_robust_to_bad_tick_bad_stamp_crc_and_seq_wrap():
    bins = 24                                         # not a power of two
    lines = _raster_xhatch_lines(bins=bins, frames=6, seq0=65536 - 50, spp=2)  # starts pre-wrap
    for r in lines:
        r["seq"] &= 0xFFFF
    lines = lines[30:]                                # the file starts after the seq wrap
    truth = [r["line"] for r in lines]
    tframes = [r["frame"] for r in lines]
    lines[10]["tick"] += 7                            # one bad tick
    lines[20]["line"] = 3                             # one bad stamp
    lines[25]["line"] = 99; lines[25]["seq"] = 1234; lines[25]["crc_bad"] = True
    del lines[40:45]                                  # dropped lines
    del truth[40:45]; del tframes[40:45]
    v2 = [dict(r, boot=7) for r in lines]
    skip = R.crc_bad_records(v2)
    out, frames, info = R.tick_index(_tuples(lines), v2, skip)
    good = [k for k in range(len(lines)) if k not in skip]
    assert [out[k] for k in good] == [truth[k] for k in good]
    assert [frames[k] for k in good] == [tframes[k] for k in good]
    assert frames[25] is None and len(info["runs"]) == 1
    assert info["runs"][0]["ticks_per_line"] == 2 * bins and info["runs"][0]["stamp_disagree"] == 1


def test_tick_index_huge_gap_resolved_by_ticks():
    bins, tpl = 10, 30
    seq = [0, 1, 2, 3, 70003 & 0xFFFF, 70004 & 0xFFFF]   # 70000 lines lost in one gap
    L = [0, 1, 2, 3, 70003, 70004]
    recs = [(0.0 + i, l % bins, np.zeros(bins, np.int32), np.zeros(bins, np.int32))
            for i, l in enumerate(L)]
    v2 = [{"tick": 100 + l * tpl, "seq": s, "boot": 1, "frame": (l // bins) & 0xFFFF}
          for l, s in zip(L, seq)]
    out, frames, _ = R.tick_index(recs, v2)
    assert out == [l % bins for l in L] and frames == [(l // bins) & 0xFFFF for l in L]


# ------------------------------------------------------------------ A17 firmware inference
def test_firmware_slip_inference():
    assert R.firmware_has_slip(None) is True               # pre-VERS data: all old firmware
    assert R.firmware_has_slip(None, v2=[{"tick": 1}]) is False
    assert R.firmware_has_slip(None, sidecar={"fw_settings": {"spp": 3}}) is False
    assert R.firmware_has_slip("QTPANDA-FW 5.6 CAPS:RUN") is True
    assert R.firmware_has_slip("QTPANDA-FW 5.7-dev") is False
    assert R.firmware_has_slip("QTPANDA-FW 5.7 CAPS:RUN", v2=None) is False
    recs = [(0.0, k % 8, np.zeros(8), np.zeros(8)) for k in range(20)]
    lines, info = R.line_indices(recs, 4, "slip_corrected", sidecar={"fw_settings": {"spp": 1}})
    assert lines == [r[1] for r in recs] and "skipped" in info


# ------------------------------------------------------------------ A11 + CRC + flags: replay index
def test_v2_raster_index_crc_flags_and_tick_count_labels(tmp_path):
    lines = _raster_xhatch_lines(frames=2)
    lines[3]["status"] = 2; lines[3]["line"] = 0; lines[3]["z"] = np.full(16, 10 ** 6, np.int32)
    lines[5]["status"] = 1                            # torn: kept, flagged
    lines[6]["flags"] |= R.FLAG_SLEW
    lines[4]["flags"] |= R.FLAG_CLAMPED               # FW 5.8: X/Y DAC clamped on this line
    for r in lines[16:24]:                            # frame 1 up sweep: half the ticks lost
        r["n_lost"] = np.full(16, 4); r["n_valid"] = np.full(16, 4)
    fp = str(tmp_path / "scan_q.frames")
    _write_g(fp, lines, {"settings": {"pixels_per_line": 16, "setpoint_lsb": 300}})
    idx = SI.build_index(fp)
    assert idx["index_version"] == 7 and idx["raster"] and idx["crc_bad_records"] == [3]
    assert idx["line_index_info"]["mode"] == "tick"
    s0, s2 = idx["sweeps"][0], idx["sweeps"][2]
    assert len(idx["sweeps"]) == 4 and s0["lines"] == 7 and s0["n_crc_bad"] == 1
    assert s0["n_torn"] == 1 and s0["slewed_lines"] == [6] and s0["dropped"] == 0
    assert s0["clamped_lines"] == [4] and s0["n_clamped"] == 1 and s2["n_clamped"] == 0
    assert s0["shares_from"] == "v2 tick counts" and s0["no_current"] == 0.0
    assert s2["no_current"] == pytest.approx(0.5) and s2["transposed"]
    run = R.Run(fp, R.RunOptions(peaks_bright=False))
    img, _ = run.sweep(0)
    assert np.nanmax(img) < 10 ** 6 and np.isnan(img[3]).all()   # CRC-bad line never drawn


def test_v2_nonraster_replay_uses_the_path_and_firmware_wins(tmp_path):
    spec = S.Spec(spp=4, bins=32, segments=32, scan_size=40000)
    blk = S.make_block("spokes", {"spokes": 8, "stride": 3}, spec, sequence="crosshatch")
    lines = _spiral_lines(spec, blk, 2)
    recs = [dict(t=10.0 + k * 0.01, line=seg, tick=500 + k * 128, seq=k, frame=fr,
                 path_id=S.FW_PATH_IDS["spokes"], flags=fr & 1, z=z, err=z)
            for k, (seg, fr, z) in enumerate(lines)]
    fp = str(tmp_path / "scan_p.frames")
    _write_g(fp, recs, {"settings": {"pixels_per_line": 32}, "scan_path": blk})
    idx = SI.build_index(fp)
    assert not idx["raster"] and [s["dir"] for s in idx["sweeps"]] == ["frame", "frame"]
    assert [s["frame"] for s in idx["sweeps"]] == [0, 1] and idx["sweeps"][1]["transposed"]
    run = R.Run(fp, R.RunOptions(peaks_bright=False))
    g = R.LiveGrid(blk, npx=16)
    for r in recs:
        g.add_line(r["line"], r["z"], r["err"], frame=r["frame"], flags=r["flags"])
    gz, _, gcnt = g.images()
    rz, rcnt, prov = run.frame(1, npx=16)
    np.testing.assert_array_equal(gcnt, rcnt)
    seen = rcnt > 0
    np.testing.assert_allclose(gz[seen], rz[seen], atol=1e-3)
    assert prov["transposed"]
    # the same file with headers saying raster (SPTH refused): the firmware is the reference
    for r in recs:
        r["path_id"] = 0
    _write_g(fp, recs, {"settings": {"pixels_per_line": 32}, "scan_path": blk})
    idx = SI.build_index(fp)
    assert idx["raster"] and "overridden" in idx["path_info"]


def test_player_shows_nonraster_frames(qapp, tmp_path):
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replay"))
    import sweep_player as P
    spec = S.Spec(spp=4, bins=32, segments=32, scan_size=40000)
    blk = S.make_block("spokes", {"spokes": 8, "stride": 3}, spec)
    fp = str(tmp_path / "scan_pl.frames")
    recs = [dict(t=10.0 + k * 0.01, line=seg, tick=500 + k * 128, seq=k, frame=fr, path_id=4,
                 z=z, err=z) for k, (seg, fr, z) in enumerate(_spiral_lines(spec, blk, 1))]
    _write_g(fp, recs, {"settings": {"pixels_per_line": 32}, "scan_path": blk})
    d = P.DayData(fp, None)
    img, idx, s = d.image(0, "z_trace")
    assert s["dir"] == "frame" and img.shape == (16, 16) and np.isfinite(img).any()
    assert "frame 0" in d.label(0)


def test_resolve_path_prefers_firmware_settings():
    spec = S.Spec(spp=4, bins=32, segments=32)
    blk = S.make_block("spiral_arch", {"turns": 8}, spec)
    side = {"scan_path": blk, "fw_settings": {"spp": 5, "ppl": 32, "lrpt": 1, "scan_size": 7000,
                                              "isr_hz": 50000}}
    got, info = R.resolve_path(side)
    assert got["spec"]["spp"] == 5 and got["spec"]["scan_size"] == 7000
    assert got["spec"]["tick_us"] == 20.0 and info["spec_from_fw"]["spp"] == [4, 5]
    side["fw_settings"].update(path_id=4, path_params=[16, 5, 1, 0])   # firmware ran spokes
    got, info = R.resolve_path(side)
    assert got["id"] == "spokes" and got["params"]["spokes"] == 16 and "overridden" in info
    assert R.resolve_path({})[0] is None                                # legacy: raster


# ------------------------------------------------------------------ scan_paths firmware mirror
def test_params_from_fw_inverts_fw_params():
    spec = S.Spec(spp=2, bins=16)
    for name, p in (("spiral_arch", {"turns": 9, "speed": "cav", "direction": "out-in", "sense": -1}),
                    ("spiral_fermat", {"turns": 5, "direction": "out-in", "sense": 1}),
                    ("loops_centre", {"loops": 7, "rotate_per_loop": 12345, "sense": 1}),
                    ("spokes", {"spokes": 33, "stride": 7, "sense": -1}),
                    ("rose", {"loops": 12, "precession_turns_q16": 999})):
        assert S.params_from_fw(name, S.fw_params(S.make_block(name, p, spec))) == p


def test_fw_check_turn_limit():
    spec = S.Spec(spp=1, bins=16)
    for name in ("spiral_arch", "spiral_fermat"):
        assert S.fw_check(S.make_block(name, {"turns": 1024}, spec)) == 0
        assert S.fw_check(S.make_block(name, {"turns": 1025}, spec)) == 2


# ------------------------------------------------------------------ legacy overlap (O(n))
def test_legacy_overlap_matches_brute_force(tmp_path):
    from test_sweep_index import _multi_geometry
    fp = _multi_geometry(tmp_path)
    idx = SI.build_index(fp)
    legacy, _ = R.build_sweeps(SI.load_frames(fp), idx["image_height"])
    for s in idx["sweeps"]:
        assert s["legacy"] == [l["i"] for l in legacy if l["first_record"] <= s["last_record"]
                               and l["last_record"] >= s["first_record"]]


# ------------------------------------------------------------------ FW 5.8: flags 0x10 / 0x08, sequence version
def test_line_flags_count_clamped_and_slewed_lines_per_sweep():
    """sweep_index: 'G' flag 0x10 (X/Y DAC clamped, FW 5.8) counted per sweep like 0x08."""
    flags = [0, R.FLAG_CLAMPED, R.FLAG_SLEW | R.FLAG_CLAMPED, 0, R.FLAG_CLAMPED, 0]
    v2 = [{"flags": f, "seq": k, "torn": False} for k, f in enumerate(flags)]
    sweeps = [{"first_record": 0, "last_record": 2}, {"first_record": 3, "last_record": 5}]
    SI._line_flags(sweeps, v2, skip={4}, lrpt=1)              # record 4 CRC-bad: never counted
    assert sweeps[0]["clamped_lines"] == [1, 2] and sweeps[0]["n_clamped"] == 2
    assert sweeps[0]["slewed_lines"] == [2] and sweeps[0]["n_slewed"] == 1
    assert sweeps[1]["clamped_lines"] == [] and sweeps[1]["n_clamped"] == 0
    assert R.FLAG_CLAMPED == 0x10 and R.FLAG_SLEW == 0x08


def test_resolve_path_sequence_version_follows_the_firmware():
    """FW 5.8 (XORD) transposes before rotating: the recorded VERS decides the sequence version
    when fw_settings rebuild the sequence (and over a block that says otherwise); without a
    usable VERS the block's own version stands (missing = 1: every FW 5.7 sidecar)."""
    spec = S.Spec(spp=4, bins=32, segments=32)
    fw = {"spp": 4, "ppl": 32, "lrpt": 1, "seq": 1, "rot_cos_q15": 28378, "rot_sin_q15": 16384}
    v58 = "QTPANDA-FW 5.8 BUILD:2026-11-05_14:03:59 CAPS:RUN,SPTH,XORD"
    for firmware, block_v, want in ((v58, 1, 2), (v58, 2, 2), ("QTPANDA-FW 5.7 CAPS:RUN,SPTH", 1, 1),
                                    ("QTPANDA-FW 5.7 CAPS:RUN,SPTH", 2, 1), (None, 2, 2), (None, 1, 1)):
        blk = S.make_block("spiral_fermat", {"turns": 8}, spec, sequence="crosshatch",
                           sequence_version=block_v)
        side = {"scan_path": blk, "fw_settings": fw}
        if firmware:
            side["firmware"] = firmware
        got, info = R.resolve_path(side)
        assert got["sequence"] == {"id": "crosshatch", "version": want}, (firmware, block_v)
        assert ("sequence_version_from_fw" in info) == (want != block_v)
        assert (got["transform"]["cos_q15"], got["transform"]["sin_q15"]) == (28378, 16384)
    # no fw_settings at all: the VERS still decides; a legacy block without a version is 1
    legacy = S.make_block("rose", {"loops": 4}, spec, rotation_deg=30.0, sequence="crosshatch")
    legacy["sequence"].pop("version")
    got, _ = R.resolve_path({"scan_path": legacy})
    assert S.sequence_version(got) == 1
    got, _ = R.resolve_path({"scan_path": legacy, "firmware": v58})
    assert got["sequence"]["version"] == 2


def test_path_map_caches_v2_odd_sums_apart_and_ignores_parity_without_crosshatch():
    spec = S.Spec(spp=5, bins=16, segments=16, scan_size=40000, xo=-300, yo=500)
    shp = (spec.segments, spec.bins, spec.spp)
    b2 = S.make_block("spokes", {"spokes": 8, "stride": 3}, spec, rotation_deg=-20.0,
                      sequence="crosshatch", sequence_version=2)
    b1 = dict(b2, sequence={"id": "crosshatch", "version": 1})
    for blk in (b2, b1):
        for fr in (0, 1):
            _, x, y = S.frame_ticks(blk, fr)
            m = R.path_map(blk, fr == 1)
            assert np.array_equal(m["x"], x.reshape(shp).mean(-1)), (blk["sequence"], fr)
            assert np.array_equal(m["y"], y.reshape(shp).mean(-1)), (blk["sequence"], fr)
    # frame-0 sums are shared by both versions; v2's odd sums are their own cache entry
    assert R.path_sums(b1) is R.path_sums(b2) is R.path_sums(b2, False)
    assert R.path_sums(b2, True) is not R.path_sums(b2) and R.path_sums(b1, True) is R.path_sums(b1)
    # no cross-hatch: no transposed frames, so swapped=True never costs a second tick pass
    none = S.make_block("spokes", {"spokes": 8, "stride": 3}, spec, rotation_deg=-20.0,
                        sequence_version=2)
    assert R.path_sums(none, True) is R.path_sums(none)


if __name__ == "__main__":
    plain_pytest.run(globals())
