"""Periodicity hunt on the error trace (ln I): Au(111) herringbone (~6.3 nm) and lattice (0.288 nm).

    python analysis/dec17/periodicity.py 2026-Dec-17 --sweeps 180-200 --band 3 12 [--tag hb]
    python analysis/dec17/periodicity.py 2026-Dec-17 --sweeps 167-185 --band 0.15 0.6 --tag atoms

Per sweep: in-range ln I (quicklook definitions), quadratic plane removed, Hann window, 2D power
spectrum in cycles per field.  Fields are square (size x size): k cycles/field -> period = size/|k|
nm (NOMINAL, 5 nm/V; the C8 series says the relative scale holds to ~5-10 %).  Spectra are averaged
per group (size, line rate); peaks in the band are listed with their strength over the median at
the same |k| (an isotropic background reference), the share of single sweeps that show the peak
(> 4x their own ring median within +-1 bin), and the up/down split.  A sample periodicity keeps its
period in nm across line rates; pickup keeps its time frequency instead (the time frequency of each
peak is printed so the two can be told apart).  Reads recordings read-only (safe while recording).
Lengths nominal; morphology judged on the error trace (D27/D35).
"""
import os, sys, argparse, json
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
for p in (QT, os.path.join(QT, "replay"), os.path.join(QT, "analysis")):
    if p not in sys.path:
        sys.path.insert(0, p)
import numpy as np
from scipy import ndimage as ndi
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import sweep_player as sp
import reconstruct as rc
import quicklook as ql

ap = argparse.ArgumentParser()
ap.add_argument("day")
ap.add_argument("--sweeps", required=True, help="a-b quicklook numbers (inclusive)")
ap.add_argument("--band", nargs=2, type=float, required=True, help="period band, nm nominal")
ap.add_argument("--tag", default="hunt")
ap.add_argument("--out", default=os.path.join(QT, "tests", "_tmp", "dec17", "periodicity"))
a = ap.parse_args()
lo_n, hi_n = (int(x) for x in a.sweeps.split("-"))
os.makedirs(a.out, exist_ok=True)

D = sp.DayData(a.day)
rows = []
for i, (fp, ix, s) in enumerate(D.sweeps):
    n = int(str(D.numbers[i]).lstrip("#"))
    if not (lo_n <= n <= hi_n) or s.get("partial"):
        continue
    st = ix["settings"]
    e = np.asarray(D.image(i, "e_trace")[0], float)
    z = np.asarray(D.image(i, "z_trace")[0], float)
    I = rc.linearize_err(e, rc.setlog_of(int(s.get("setpoint_lsb") or st.get("setpoint_lsb") or 160)))
    inr = np.isfinite(e) & (I >= ql.FLOOR_CT) & (I < ql.CLIP_CT) & (np.abs(z) < rc.MAX_Z)
    if inr.mean() < 0.6:
        continue
    lnI = np.where(inr, np.log(np.maximum(I, 1.0)), np.nan)
    H, W = lnI.shape
    yy, xx = np.mgrid[0:H, 0:W] / np.array([H, W])[:, None, None]
    A = np.stack([np.ones_like(xx), xx, yy, xx * xx, yy * yy, xx * yy], -1)[inr]
    c, *_ = np.linalg.lstsq(A, lnI[inr], rcond=None)
    flat = lnI - (np.stack([np.ones_like(xx), xx, yy, xx * xx, yy * yy, xx * yy], -1) @ c)
    flat = np.where(inr, flat, 0.0)
    flat -= np.median(flat, axis=1, keepdims=True) * 0    # keep rows: herringbone may lie along rows
    win = np.outer(np.hanning(H), np.hanning(W))
    P = np.abs(np.fft.fftshift(np.fft.fft2(flat * win))) ** 2
    rows.append(dict(n=n, dir=s["dir"], size=float(st["scan_size_nm"]), rate=float(st.get("realised_line_rate_hz") or st["line_rate_hz"]),
                     H=H, W=W, P=P, flat=flat, t=s["t_start"]))
if not rows:
    sys.exit("no usable sweeps in range")

groups = {}
for r in rows:
    groups.setdefault((r["size"], round(r["rate"], 1), r["H"], r["W"]), []).append(r)

out = {}
fig, axs = plt.subplots(len(groups), 3, figsize=(16, 4.6 * len(groups)), squeeze=False)
for gi, (key, rs) in enumerate(sorted(groups.items())):
    size, rate, H, W = key
    P = np.mean([r["P"] for r in rs], 0)
    ky = (np.arange(H) - H // 2)[:, None] * np.ones((1, W))     # cycles per field along rows (slow axis)
    kx = np.ones((H, 1)) * (np.arange(W) - W // 2)[None, :]     # cycles per field along columns (fast axis)
    kr = np.hypot(kx, ky)
    kmin, kmax = size / a.band[1], size / a.band[0]
    ring = np.zeros_like(P)
    for k in np.unique(np.round(kr[(kr >= kmin - 1) & (kr <= kmax + 1)])):
        m = np.round(kr) == k
        ring[m] = np.median(P[m])
    rel = np.where((kr >= kmin) & (kr <= kmax) & (ky >= 0), P / np.maximum(ring, 1e-30), 0)
    # exclude the k-axes (row/column stripes from line-to-line offsets) from the 'sample' peak list
    axis = (np.abs(kx) <= 1) | (np.abs(ky) <= 1)
    cand = []
    relc = np.where(axis, 0, rel)
    for _ in range(8):
        k = np.unravel_index(np.argmax(relc), relc.shape)
        if relc[k] <= 3:
            break
        y, x = k
        kyv, kxv = int(ky[y, x]), int(kx[y, x])
        per = size / max(np.hypot(kxv, kyv), 1e-9)
        ang = float(np.degrees(np.arctan2(kyv, kxv)))
        hits, hu, hd = 0, 0, 0
        for r in rs:
            Pr = r["P"]; sl = (slice(max(0, y - 1), y + 2), slice(max(0, x - 1), x + 2))
            if Pr[sl].max() > 4 * ring[y, x]:
                hits += 1; hu += r["dir"] == "up"; hd += r["dir"] != "up"
        f_time = abs(kxv) * rate               # cycles per line x lines per second
        cand.append(dict(ky=kyv, kx=kxv, period_nm_nominal=round(per, 3), angle_deg=round(ang, 1), x_over_ring=round(float(relc[k]), 1),
                         sweeps_with_peak=f"{hits}/{len(rs)}", up=hu, down=hd, fast_axis_time_freq_hz=round(f_time, 2)))
        relc[max(0, y - 2):y + 3, max(0, x - 2):x + 3] = 0
    axis_peaks = []
    rela = np.where(axis, rel, 0)
    for _ in range(3):
        k = np.unravel_index(np.argmax(rela), rela.shape)
        if rela[k] <= 3:
            break
        axis_peaks.append(dict(ky=int(ky[k]), kx=int(kx[k]), period_nm_nominal=round(size / max(np.hypot(kx[k], ky[k]), 1e-9), 3), x_over_ring=round(float(rela[k]), 1)))
        rela[max(0, k[0] - 2):k[0] + 3, max(0, k[1] - 2):k[1] + 3] = 0
    # 6-fold check among the off-axis candidates (lattice): pairs of similar |k| separated by ~60 deg
    hexa = []
    for i1, c1 in enumerate(cand):
        for c2 in cand[i1 + 1:]:
            if abs(c1["period_nm_nominal"] - c2["period_nm_nominal"]) / c1["period_nm_nominal"] < 0.12:
                d = abs((c1["angle_deg"] - c2["angle_deg"] + 180) % 180)
                if abs(d - 60) < 10 or abs(d - 120) < 10:
                    hexa.append((c1["period_nm_nominal"], c1["angle_deg"], c2["angle_deg"]))
    gname = f"{size:g} nm @ {rate:g} Hz ({len(rs)} sweeps #{rs[0]['n']}-#{rs[-1]['n']})"
    out[gname] = dict(off_axis_peaks=cand, axis_peaks=axis_peaks, sixfold_pairs=hexa)
    # figure: one flattened sweep, the mean of the flattened sweeps (unregistered), the band spectrum
    for j, (img, ttl) in enumerate(((rs[0]["flat"], f"#{rs[0]['n']} flattened ln I"),
                                    (ndi.gaussian_filter(rs[0]["flat"], 1.0), "same, 1 px smoothing"))):
        v = np.percentile(img[img != 0], [2, 98]) if (img != 0).any() else (0, 1)
        axs[gi, j].imshow(img, cmap="gray", vmin=v[0], vmax=v[1], aspect=H / W * W / H, extent=[0, size, size, 0])
        axs[gi, j].set_title(f"{gname}: {ttl}", fontsize=8); axs[gi, j].set_xlabel("nm (nominal)")
    m = (np.abs(kx) <= kmax * 1.3) & (np.abs(ky) <= kmax * 1.3)
    yi = np.where(m.any(1))[0]; xi = np.where(m.any(0))[0]
    sub = np.log10(P[yi[0]:yi[-1] + 1, xi[0]:xi[-1] + 1] + 1e-30)
    axs[gi, 2].imshow(sub, cmap="magma", extent=[kx[0, xi[0]], kx[0, xi[-1]], ky[yi[-1], 0], ky[yi[0], 0]])
    for r_ in (kmin, kmax):
        axs[gi, 2].add_patch(plt.Circle((0, 0), r_, fill=False, color="c", lw=0.6))
    for cnd in cand[:6]:
        axs[gi, 2].plot([cnd["kx"], -cnd["kx"]], [cnd["ky"], -cnd["ky"]], "co", mfc="none", ms=9)
    axs[gi, 2].set_title(f"mean power, band {a.band[0]}-{a.band[1]} nm (rings); circles = peaks", fontsize=8)
    axs[gi, 2].set_xlabel("kx cycles/field (fast axis)"); axs[gi, 2].set_ylabel("ky cycles/field (slow axis)")
plt.tight_layout()
png = os.path.join(a.out, f"{a.tag}_{lo_n}-{hi_n}.png")
plt.savefig(png, dpi=70)
js = os.path.join(a.out, f"{a.tag}_{lo_n}-{hi_n}.json")
json.dump(out, open(js, "w"), indent=1)
for g, v in out.items():
    print("==", g)
    for c in v["off_axis_peaks"][:6]:
        print(f"   period {c['period_nm_nominal']:7.3f} nm  angle {c['angle_deg']:6.1f}  x{c['x_over_ring']:6.1f} ring  sweeps {c['sweeps_with_peak']} (up {c['up']}, dn {c['down']})  k=({c['ky']},{c['kx']})")
    for c in v["axis_peaks"]:
        print(f"   [axis] period {c['period_nm_nominal']:7.3f} nm  x{c['x_over_ring']:6.1f}  k=({c['ky']},{c['kx']})")
    if v["sixfold_pairs"]:
        print("   six-fold pairs:", v["sixfold_pairs"][:4])
print("figure", png)
