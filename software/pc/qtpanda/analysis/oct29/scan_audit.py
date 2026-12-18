"""Oct 29 scan-type audit + "real morphology?" + cross-hatch X-vs-Y case study (sweeps #84-#115).

    python scan_audit.py            # writes out/audit.json and out/*.png

Part A  header audit of every .frames file of the day against its firmware settings report.
Part B  replay index audit (sweep segmentation, partial / transposed flags vs headers).
Part C  image tests on the Z channel, pixels with tracked current only:
        C1 repeatability (masked NCC, shift search) vs a wrong-orientation baseline,
        C2 rotation test: a rotated scan must match the 0-degree reference only after rotating
           back by its own angle (real surface rotates with the sample, scan artifacts do not),
        C3 cross-hatch X-fast vs Y-fast: orientation (8 dihedral ops), axis scale, low-pass,
           anisotropy, and the 90-degree SROT scan as an independent Y-fast reference,
        C4 spokes (path frame) vs the raster just before it,
        C5 up/down calibration check.
Outputs under out/ are gitignored (analysis/.gitignore); this script is the record.
"""
import json
import math
import os
import sys

import numpy as np
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
QTPANDA = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, QTPANDA)
sys.path.insert(0, os.path.join(QTPANDA, "replay"))
import data_paths                      # noqa: E402
import frame_logger                    # noqa: E402
import reconstruct as R                # noqa: E402
import sweep_player as SP              # noqa: E402

DAY = "2026-Oct-29"
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
FOLDER = os.path.join(data_paths.DATA_ROOT, DAY)


# ----------------------------------------------------------------------------- Part A
def fw_settings(fp):
    with open(fp[:-len(".frames")] + ".json") as f:
        return json.load(f)


def header_audit(fp):
    side = fw_settings(fp)
    fw = side.get("fw_settings") or {}
    st = side.get("settings") or {}
    recs = list(frame_logger.read_records(fp))
    seq = np.array([r["seq"] for r in recs], np.int64)
    tick = np.array([r["tick"] for r in recs], np.int64)
    frame = np.array([r["frame"] for r in recs], np.int64)
    flags = np.array([r["flags"] for r in recs], np.int64)
    pid = np.array([r["path_id"] for r in recs], np.int64)
    dseq = np.diff(seq) % 65536
    missing = int((dseq - 1).clip(0).sum())
    spp = fw.get("spp") or st.get("derived_samples_per_pixel")
    ppl = fw.get("ppl") or st.get("pixels_per_line")
    lrpt = fw.get("lrpt") or 1
    exp_dt = int(spp * ppl * lrpt) if spp and ppl else None
    dt = np.diff(tick)
    clean = dt[dseq == 1]
    vals, cnt = np.unique(clean, return_counts=True)
    mode = int(vals[cnt.argmax()]) if len(vals) else None
    off_mode = int((clean != mode).sum()) if mode else None
    # lines per frame (complete frames only: not the first or the last)
    fr_ids, fr_n = np.unique(frame, return_counts=True)
    inner = fr_n[1:-1] if len(fr_n) > 2 else fr_n[:0]
    seqmode = fw.get("seq")
    rot = (fw.get("rot_cos_q15", 32768), fw.get("rot_sin_q15", 0))
    rotated = rot != (32768, 0)
    exp_t = ((frame % 2 == 1) if seqmode == 1 else np.zeros_like(frame, bool))
    bad_t = int((((flags & R.FLAG_TRANSPOSED) > 0) != exp_t).sum()) if fw else None
    bad_r = int((((flags & R.FLAG_ROTATED) > 0) != rotated).sum()) if fw else None
    bad_pid = int((pid != fw.get("path_id", pid[0])).sum()) if fw else None
    # per-pixel sample bookkeeping: valid + clipped + lost == spp (per pass)
    tot = np.concatenate([np.asarray(r["n_valid"]) + np.asarray(r["n_clip"]) + np.asarray(r["n_lost"])
                          for r in recs[:200]])
    tv, tc = np.unique(tot, return_counts=True)
    rt = np.array([r["t"] for r in recs])
    host_rate = (len(recs) - 1) / (rt[-1] - rt[0]) if len(recs) > 1 else None
    return {
        "file": os.path.basename(fp), "records": len(recs),
        "fw_settings": bool(fw), "path_id_fw": fw.get("path_id"), "params": fw.get("path_params"),
        "rot_deg": round(math.degrees(math.atan2(rot[1], rot[0])), 2), "seq": seqmode,
        "cc": fw.get("cc"), "missing_lines": missing,
        "torn": int(sum(r["torn"] for r in recs)), "crc_bad": int(sum(r["crc_bad"] for r in recs)),
        "tick_per_line_expected": exp_dt, "tick_per_line_mode": mode, "tick_off_mode": off_mode,
        "tick_off_values": [int(v) for v in vals[(vals != mode)][:6]] if mode else [],
        "frames": int(len(fr_ids)), "lines_per_inner_frame": sorted(set(int(x) for x in inner)),
        "flag_transposed_mismatch": bad_t, "flag_rotated_mismatch": bad_r,
        "path_id_mismatch": bad_pid,
        "samples_per_pixel_totals": {int(a): int(b) for a, b in zip(tv, tc)},
        "spp": spp, "line_rate_tick_hz": (1e5 / mode) if mode else None,
        "line_rate_host_hz": host_rate,
        "line_index": side.get("line_index"), "stamp_disagree":
            sum(r.get("stamp_disagree", 0) for r in (side.get("line_index_info") or {}).get("runs", [])),
        "dropped_detected_by_logger": side.get("dropped_lines"),
    }


# ----------------------------------------------------------------------------- image helpers
def masked_ncc(f, mf, g, mg, maxshift=40, min_frac=0.15):
    """Masked normalised cross-correlation (Padfield 2012) over shifts |dy|,|dx| <= maxshift.
    Returns (best, (dy, dx), overlap): content of f at (y, x) sits in g at (y+dy, x+dx)."""
    H, W = f.shape
    sz = (2 * H, 2 * W)
    mf = mf.astype(np.float64); mg = mg.astype(np.float64)
    f = np.where(mf > 0, f, 0.0); g = np.where(mg > 0, g, 0.0)
    Ff = lambda a: np.fft.rfft2(a, s=sz)
    c = lambda A, B: np.fft.irfft2(np.conj(A) * B, s=sz)
    Mf, Mg = Ff(mf), Ff(mg)
    N = c(Mf, Mg)
    Sf, Sg = c(Ff(f), Mg), c(Mf, Ff(g))
    Sfg = c(Ff(f), Ff(g))
    Sff, Sgg = c(Ff(f * f), Mg), c(Mf, Ff(g * g))
    with np.errstate(invalid="ignore", divide="ignore"):
        num = Sfg - Sf * Sg / N
        den = np.sqrt((Sff - Sf ** 2 / N) * (Sgg - Sg ** 2 / N))
        ncc = num / den
    need = min_frac * min(mf.sum(), mg.sum())
    best, arg, ov = -2.0, (0, 0), 0
    ys = np.arange(-maxshift, maxshift + 1)
    sub = ncc[np.ix_(ys % sz[0], ys % sz[1])]
    subN = N[np.ix_(ys % sz[0], ys % sz[1])]
    sub = np.where((subN >= need) & np.isfinite(sub), sub, -2.0)
    k = np.unravel_index(np.argmax(sub), sub.shape)
    best = float(sub[k]); arg = (int(ys[k[0]]), int(ys[k[1]])); ov = float(subN[k])
    return best, arg, ov


def lowpass(a, m, sigma):
    if not sigma:
        return a
    w = ndimage.gaussian_filter(m.astype(float), sigma)
    v = ndimage.gaussian_filter(np.where(m, a, 0.0), sigma)
    with np.errstate(invalid="ignore", divide="ignore"):
        return v / w


class Img:
    """One sweep: levelled Z (peaks bright) and the tracked-current mask, physical axes."""

    def __init__(self, d, i, opts):
        fp, idx, s = d.sweeps[i]
        self.num, self.s, self.idx = d.number(i), s, idx
        z, _, _ = d.image(i, "z_trace")
        e, _, _ = d.image(i, "e_trace")
        tr = bool(s.get("transposed"))
        z = R.display(z, "z_trace", opts, s["dir"], tr)            # down-sweep cal, -Z
        e = R.display(e, "e_trace", R.RunOptions(drift_dx=opts.drift_dx, drift_dy=opts.drift_dy,
                                                  peaks_bright=False), s["dir"], tr)
        lost, clip = R.err_levels(s.get("setpoint_lsb") or 160)
        valid = np.isfinite(z) & np.isfinite(e) & (e <= 0.5 * lost) & (e >= 0.5 * clip)
        self.valid_frac = float(valid.mean())
        self.fast_axis = 0 if tr else 1           # axis along which one scan line runs
        self.raw = z
        self.z = self.level(z, valid)
        self.m = np.isfinite(self.z)

    def level(self, z, valid):
        a = np.where(valid, z, np.nan).astype(np.float64)
        lines = a if self.fast_axis == 1 else a.T
        good = np.sum(np.isfinite(lines), axis=1) >= 20
        with np.errstate(all="ignore"):
            med = np.nanmedian(lines, axis=1)
        lines = lines - med[:, None]
        lines[~good] = np.nan
        a = lines if self.fast_axis == 1 else lines.T
        p = R.plane_fit(a)
        if p:
            gx, gy, c = p
            H, W = a.shape
            a = a - (c + gx * np.arange(W)[None, :] + gy * np.arange(H)[:, None])
        return a

    def arr(self, sigma=0):
        return lowpass(np.nan_to_num(self.z), self.m, sigma), self.m


def ncc(a, b, sigma=0, maxshift=40, op=None):
    fa, ma = a.arr(sigma)
    fb, mb = b.arr(sigma)
    if op is not None:
        fb, mb = op(fb), op(mb)
    return masked_ncc(fa, ma, fb, mb, maxshift)


DIHEDRAL = {
    "identity": lambda x: x, "rot90": lambda x: np.rot90(x, 1), "rot180": lambda x: np.rot90(x, 2),
    "rot270": lambda x: np.rot90(x, 3), "flip_lr": lambda x: x[:, ::-1], "flip_ud": lambda x: x[::-1, :],
    "transpose": lambda x: x.T, "anti_transpose": lambda x: np.rot90(x, 2).T,
}


def rotated(img, deg):
    f, m = img.arr()
    fr = ndimage.rotate(f, deg, reshape=False, order=1, cval=0.0)
    mr = ndimage.rotate(m.astype(float), deg, reshape=False, order=1, cval=0.0) > 0.999
    return fr, mr


def autocorr_lengths(img):
    """Lag (px) where the masked autocorrelation falls to 0.5 along x (columns) and y (rows)."""
    f, m = img.arr()
    H, W = f.shape
    out = {}
    for axis, name in ((1, "x"), (0, "y")):
        val = []
        for lag in range(0, 40):
            if axis == 1:
                a, b, ma, mb = f[:, :W - lag], f[:, lag:], m[:, :W - lag], m[:, lag:]
            else:
                a, b, ma, mb = f[:H - lag], f[lag:], m[:H - lag], m[lag:]
            k = ma & mb
            if k.sum() < 100:
                break
            val.append(float(np.corrcoef(a[k], b[k])[0, 1]))
        lag05 = next((i for i, v in enumerate(val) if v < 0.5), len(val))
        out[name] = {"lag_at_0.5": lag05, "r1": val[1] if len(val) > 1 else None}
    return out


def to_png(name, panels, titles, cols=4, vmin_pct=2, vmax_pct=98):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = int(math.ceil(len(panels) / cols))
    fig, axs = plt.subplots(rows, cols, figsize=(3.2 * cols, 3.3 * rows))
    for ax in np.ravel(axs):
        ax.axis("off")
    for ax, p, t in zip(np.ravel(axs), panels, titles):
        fin = p[np.isfinite(p)]
        lo, hi = (np.percentile(fin, [vmin_pct, vmax_pct]) if fin.size else (0, 1))
        ax.imshow(p, cmap="viridis", vmin=lo, vmax=hi, interpolation="nearest")
        ax.set_title(t, fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name), dpi=110)
    plt.close(fig)


# ----------------------------------------------------------------------------- main
def main():
    res = {"day": DAY}
    files = sorted(os.path.join(FOLDER, n) for n in os.listdir(FOLDER) if n.endswith(".frames"))
    res["A_headers"] = [header_audit(fp) for fp in files]
    print("A done")

    d = SP.DayData(FOLDER)
    num2i = {d.number(i): i for i in range(len(d.sweeps))}
    # Part B: index vs headers
    B = []
    for fp in files:
        idx = next(ix for f, ix, _ in d.sweeps if f == fp)
        ss = [s for f, _, s in d.sweeps if f == fp]
        B.append({"file": os.path.basename(fp), "sweeps": len(ss),
                  "full": sum(not s["partial"] for s in ss),
                  "dirs": "".join({"up": "U", "down": "D", "frame": "F"}[s["dir"]] for s in ss),
                  "transposed": [d.number(d.sweeps.index((f, i2, s))) for f, i2, s in
                                 ((fp, idx, s) for s in ss) if s.get("transposed")],
                  "z_state": sorted({s.get("z_state") for s in ss}),
                  "raster": idx.get("raster"), "scan_path": (idx.get("scan_path") or {}).get("id")})
    res["B_index"] = B
    print("B done")

    cal = (d.sweeps[0][1].get("settings") or {}).get("updown_cal") or {}
    opts = R.RunOptions(peaks_bright=True, drift_dx=cal.get("dx", 0), drift_dy=cal.get("dy", 0),
                        updown="recorded")
    load = {}

    def I(n):
        if n not in load:
            load[n] = Img(d, num2i[n], opts)
        return load[n]

    # C1 repeatability, rotation 0, X-fast, full sweeps
    rot0 = ["#84", "#85", "#94", "#95", "#103", "#104", "#105", "#109", "#110", "#113", "#114"]
    rot0 = [n for n in rot0 if n in num2i and not d.sweeps[num2i[n]][2]["partial"]]
    C1 = {"sweeps": rot0, "valid_frac": {n: I(n).valid_frac for n in rot0}, "pairs": []}
    for a in range(len(rot0)):
        for b in range(a + 1, len(rot0)):
            A, Bm = I(rot0[a]), I(rot0[b])
            dt = Bm.s["t_start"] - A.s["t_start"]
            ms = 40 if dt < 120 else 90
            row = {"a": rot0[a], "b": rot0[b], "dt_s": round(dt, 1)}
            for sig in (0, 2, 4):
                v, sh, _ = ncc(A, Bm, sig, ms)
                nulls = [ncc(A, Bm, sig, ms, DIHEDRAL[k])[0] for k in ("rot90", "flip_lr", "flip_ud")]
                row[f"s{sig}"] = {"ncc": round(v, 3), "shift": sh, "null_max": round(max(nulls), 3)}
            C1["pairs"].append(row)
    res["C1_repeat"] = C1
    print("C1 done")

    # C2 rotation test
    C2 = []
    for n, deg, ref in (("#87", 45, "#84"), ("#91", 90, "#94"), ("#97", 15, "#94"),
                        ("#100", 180, "#103"), ("#88", 45, "#85"), ("#98", 15, "#95")):
        if n not in num2i:
            continue
        A, X = I(ref), I(n)
        fa, ma = A.arr(2)
        curve = []
        for phi in range(-180, 180, 5):
            fr, mr = rotated(X, phi)
            fr = lowpass(fr, mr, 2)
            v = masked_ncc(fa, ma, np.nan_to_num(fr), mr, 50)[0]
            curve.append((phi, round(v, 3)))
        vals = np.array([c[1] for c in curve])
        best = curve[int(vals.argmax())]
        at = {p: v for p, v in curve}
        C2.append({"scan": n, "rot_deg": deg, "ref": ref, "best_phi": best[0], "best": best[1],
                   "at_plus": at.get(deg if deg < 180 else -180), "at_minus": at.get(-deg),
                   "median": float(np.median(vals)), "p90": float(np.percentile(vals, 90)),
                   "curve": curve})
    res["C2_rotation"] = C2
    print("C2 done")

    # C3 cross-hatch
    X = [n for n in ("#109", "#110", "#113", "#114") if n in num2i]
    Y = [n for n in ("#111", "#112", "#115") if n in num2i]
    C3 = {"X": X, "Y": Y, "valid_frac": {n: I(n).valid_frac for n in X + Y},
          "transposed_flag": {n: bool(d.sweeps[num2i[n]][2].get("transposed")) for n in X + Y},
          "pairs": [], "orient": [], "scale": [], "aniso": {}, "rot90_ref": []}
    allp = X + Y
    for a in range(len(allp)):
        for b in range(a + 1, len(allp)):
            A, Bm = I(allp[a]), I(allp[b])
            kind = ("XX" if allp[a] in X and allp[b] in X else
                    "YY" if allp[a] in Y and allp[b] in Y else "XY")
            row = {"a": allp[a], "b": allp[b], "kind": kind}
            for sig in (0, 2, 4, 8):
                v, sh, _ = ncc(A, Bm, sig, 40)
                row[f"s{sig}"] = {"ncc": round(v, 3), "shift": sh}
            row["null_s0"] = round(max(ncc(A, Bm, 0, 40, DIHEDRAL[k])[0]
                                       for k in ("rot180", "flip_lr", "flip_ud")), 3)
            C3["pairs"].append(row)
    for xa, yb in (("#109", "#111"), ("#110", "#112"), ("#113", "#111"), ("#114", "#112")):
        if xa in num2i and yb in num2i:
            A, Bm = I(xa), I(yb)
            C3["orient"].append({"a": xa, "b": yb, **{k: round(ncc(A, Bm, 2, 40, op)[0], 3)
                                                     for k, op in DIHEDRAL.items()}})
            fa, ma = A.arr(2)
            fb, mb = Bm.arr(2)
            for sx in (0.9, 0.95, 1.0, 1.05, 1.1):
                for sy in (0.9, 0.95, 1.0, 1.05, 1.1):
                    zf = ndimage.affine_transform(fb, [1 / sy, 1 / sx], order=1)
                    zm = ndimage.affine_transform(mb.astype(float), [1 / sy, 1 / sx], order=1) > 0.999
                    C3["scale"].append({"a": xa, "b": yb, "sx": sx, "sy": sy,
                                        "ncc": round(masked_ncc(fa, ma, zf, zm, 40)[0], 3)})
    for n in allp + ["#103", "#91"]:
        if n in num2i:
            C3["aniso"][n] = autocorr_lengths(I(n))
    # the 90-degree SROT scan, rotated back (sign from C2), as an independent Y-fast frame
    r90 = next((c for c in C2 if c["scan"] == "#91"), None)
    if r90 and "#109" in num2i:
        phi = r90["best_phi"]
        fr, mr = rotated(I("#91"), phi)
        for n in allp:
            fa, ma = I(n).arr(2)
            C3["rot90_ref"].append({"vs": n, "phi": phi,
                                    "ncc": round(masked_ncc(fa, ma, lowpass(fr, mr, 2), mr, 60)[0], 3)})
    res["C3_crosshatch"] = C3
    print("C3 done")

    # C4 spokes vs raster before it
    C4 = {}
    if "#107" in num2i and "#105" in num2i:
        sp_i = num2i["#107"]
        z, idx, s = d.image(sp_i, "z_trace")
        C4["finite_frac"] = float(np.isfinite(z).mean())
        C4["shape"] = list(z.shape)
        A = I("#105")
        fa, ma = A.arr(2)
        zz = -np.asarray(z, float)
        m = np.isfinite(zz)
        if m.sum() > 100:
            p = R.plane_fit(np.where(m, zz, np.nan))
            if p:
                H, W = zz.shape
                zz = zz - (p[2] + p[0] * np.arange(W)[None, :] + p[1] * np.arange(H)[:, None])
            if zz.shape != fa.shape:
                fy, fx = fa.shape[0] / zz.shape[0], fa.shape[1] / zz.shape[1]
                zz = ndimage.zoom(np.nan_to_num(zz), (fy, fx), order=1)
                m = ndimage.zoom(m.astype(float), (fy, fx), order=1) > 0.999
            zl = lowpass(np.nan_to_num(zz), m, 2)
            C4["orient"] = {k: round(masked_ncc(fa, ma, op(zl), op(m), 40)[0], 3)
                            for k, op in DIHEDRAL.items()}
    res["C4_spokes"] = C4
    print("C4 done")

    # C5 up/down calibration: residual shift between up and down of the same frame
    C5 = []
    for u, dn in (("#84", "#85"), ("#94", "#95"), ("#103", "#104"), ("#109", "#110"), ("#111", "#112"),
                  ("#113", "#114"), ("#87", "#88"), ("#97", "#98"), ("#100", "#101")):
        if u in num2i and dn in num2i:
            v, sh, _ = ncc(I(u), I(dn), 2, 20)
            C5.append({"up": u, "down": dn, "ncc": round(v, 3), "residual_shift_dy_dx": sh})
    res["C5_updown"] = {"cal": cal, "pairs": C5}
    print("C5 done")

    # C6 row-pair test: line r of the up sweep vs line r+k of the down sweep of the same frame.
    # A real surface peaks at k ~ 0 (the same physical row); time-domain noise is flat in k.
    C6 = []
    for u, dn in (("#94", "#95"), ("#103", "#104"), ("#113", "#114"), ("#111", "#112"),
                  ("#97", "#98"), ("#100", "#101"), ("#91", "#92")):
        if u not in num2i or dn not in num2i:
            continue
        A, Bm = I(u), I(dn)
        fa, fb = A.z, Bm.z
        if A.fast_axis == 0:                       # Y-fast: lines are columns
            fa, fb = fa.T, fb.T
        curve = []
        for k in range(-30, 31):
            vals = []
            for r in range(fa.shape[0]):
                r2 = r + k
                if not 0 <= r2 < fb.shape[0]:
                    continue
                best = None
                for dx in range(-8, 9):
                    a = fa[r, max(0, -dx):fa.shape[1] - max(0, dx)]
                    b = fb[r2, max(0, dx):fb.shape[1] - max(0, -dx)]
                    ok = np.isfinite(a) & np.isfinite(b)
                    if ok.sum() < 60:
                        continue
                    c = np.corrcoef(a[ok], b[ok])[0, 1]
                    best = c if best is None or c > best else best
                if best is not None:
                    vals.append(best)
            curve.append((k, float(np.mean(vals)) if vals else None, len(vals)))
        ks = [c for c in curve if c[1] is not None]
        base = [c[1] for c in ks if abs(c[0]) >= 10]
        near = max((c for c in ks if abs(c[0]) <= 3), key=lambda c: c[1], default=None)
        C6.append({"up": u, "down": dn, "peak_near_0": near, "base_mean": float(np.mean(base)) if base else None,
                   "base_sd": float(np.std(base)) if base else None, "curve": curve})
    res["C6_rowpair"] = C6
    print("C6 done")

    # C7 anisotropy for every sweep #84-#115, Z and error channel, with and without line levelling
    C7 = {}
    for i in range(len(d.sweeps)):
        n = d.number(i)
        try:
            k = int(n.strip("#"))
        except ValueError:
            continue
        if not 84 <= k <= 115 or d.sweeps[i][2]["dir"] == "frame" or d.sweeps[i][2]["partial"]:
            continue
        im = I(n)
        row = {"fast": "y" if im.fast_axis == 0 else "x", "valid": round(im.valid_frac, 2),
               "z_levelled": autocorr_lengths(im)}
        raw = Img.__new__(Img)
        raw.fast_axis, raw.z = im.fast_axis, np.where(np.isfinite(im.raw), im.raw, np.nan)
        raw.m = np.isfinite(raw.z)
        row["z_raw"] = autocorr_lengths(raw)
        e, _, s = d.image(i, "e_trace")
        if s.get("transposed"):
            pass                                    # already physical axes
        er = Img.__new__(Img)
        er.fast_axis, er.z = im.fast_axis, np.where(np.isfinite(e), e, np.nan).astype(float)
        er.m = np.isfinite(er.z)
        row["err_raw"] = autocorr_lengths(er)
        C7[n] = row
    res["C7_aniso_all"] = C7
    print("C7 done")

    # figures
    show = [n for n in ("#84", "#85", "#94", "#103", "#105", "#109", "#110", "#111", "#112",
                        "#113", "#114", "#115", "#87", "#91", "#97", "#100") if n in num2i]
    to_png("montage_z.png", [I(n).z for n in show],
           [f"{n} {'Y-fast' if I(n).fast_axis == 0 else 'X-fast'} valid {I(n).valid_frac:.0%}"
            for n in show])
    to_png("crosshatch_lowpass.png",
           [I(n).arr(s)[0] * np.where(I(n).m, 1, np.nan) for n in ("#109", "#111", "#113")
            for s in (0, 4)] if all(n in num2i for n in ("#109", "#111", "#113")) else [],
           [f"{n} sigma {s}px" for n in ("#109", "#111", "#113") for s in (0, 4)], cols=2)
    with open(os.path.join(OUT, "audit.json"), "w") as f:
        json.dump(res, f, indent=1, default=float)
    print("written", os.path.join(OUT, "audit.json"))


if __name__ == "__main__":
    main()
