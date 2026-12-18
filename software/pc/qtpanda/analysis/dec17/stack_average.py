"""Registered average of a sweep group (same size, rate, recording) on the error trace (ln I).

    python analysis/dec17/stack_average.py 2026-Dec-17 --sweeps 256-259 [--sweeps2 251-254] --tag patch

Each full sweep is band-passed (quicklook.bandpass) and registered against the first full sweep
of its direction (masked FFT cross-correlation, quicklook.register); up and down are averaged
separately (up/down offset not assumed), then together after registering the two averages.
Output: PNG with the single reference, the averages and their 2D spectra; JSON with the lattice
vectors (the two strongest non-collinear spectral peaks of the combined average, period nm
nominal and angle) and leave-one-out repeat r against the average.  Lengths nominal (5 nm/V).
Reads recordings read-only (safe while recording).  Morphology judged on the error trace.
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
ap.add_argument("--sweeps", required=True)
ap.add_argument("--tag", default="stack")
ap.add_argument("--out", default=os.path.join(QT, "tests", "_tmp", "dec17", "stack"))
a = ap.parse_args()
lo, hi = (int(x) for x in a.sweeps.split("-"))
os.makedirs(a.out, exist_ok=True)
D = sp.DayData(a.day)
S = []
for i, (fp, ix, s) in enumerate(D.sweeps):
    n = int(str(D.numbers[i]).lstrip("#"))
    if not (lo <= n <= hi) or s.get("partial"):
        continue
    st = ix["settings"]
    e = np.asarray(D.image(i, "e_trace")[0], float)
    z = np.asarray(D.image(i, "z_trace")[0], float)
    I = rc.linearize_err(e, rc.setlog_of(160))
    inr = np.isfinite(e) & (I >= ql.FLOOR_CT) & (I < ql.CLIP_CT) & (np.abs(z) < rc.MAX_Z)
    lnI = np.where(inr, np.log(np.maximum(I, 1.0)), np.nan)
    S.append(dict(n=n, dir=s["dir"], size=float(st["scan_size_nm"]), rate=float(st.get("realised_line_rate_hz", 0)),
                  ln=lnI, m=inr, b=ql.bandpass(lnI), t=s["t_start"]))
size = S[0]["size"]
H, W = S[0]["ln"].shape


def shift(img, dy, dx):
    return ndi.shift(np.where(np.isfinite(img), img, 0.0), (-dy, -dx), order=1, mode="constant", cval=np.nan)


def avg(group):
    ref = group[0]
    acc = np.zeros((H, W)); cnt = np.zeros((H, W)); shifts = []
    for g in group:
        dy, dx, r = (0, 0, 1.0) if g is ref else ql.register(ref["b"], ref["m"], g["b"], g["m"])
        img = shift(np.where(g["m"], g["b"], np.nan), dy, dx)
        mk = shift(g["m"].astype(float), dy, dx)
        ok = np.isfinite(img) & (mk > 0.5)
        acc[ok] += img[ok]; cnt[ok] += 1
        shifts.append((g["n"], dy, dx, round(r, 3)))
    out = np.where(cnt >= max(1, len(group) // 2), acc / np.maximum(cnt, 1), np.nan)
    return out, cnt, shifts


ups = [g for g in S if g["dir"] == "up"]; dns = [g for g in S if g["dir"] != "up"]
res = {}
Au, cu, su = avg(ups) if ups else (None, None, [])
Ad, cd, sd = avg(dns) if dns else (None, None, [])
res["shifts_up"] = su; res["shifts_down"] = sd
if Au is not None and Ad is not None:
    mu, md = np.isfinite(Au), np.isfinite(Ad)
    dy, dx, r = ql.register(np.nan_to_num(Au), mu, np.nan_to_num(Ad), md)
    res["up_vs_down"] = dict(dy=dy, dx=dx, r=round(r, 3))
    Ad2 = shift(Ad, dy, dx)
    both = np.nanmean(np.stack([Au, Ad2]), 0)
else:
    both = Au if Au is not None else Ad
# leave-one-out repeat against the average of the others (same direction)
loo = []
for grp in (ups, dns):
    for g in grp:
        others = [x for x in grp if x is not g]
        if len(others) < 2:
            continue
        A_, _, _ = avg(others)
        dy, dx, r = ql.register(np.nan_to_num(A_), np.isfinite(A_), g["b"], g["m"])
        loo.append((g["n"], g["dir"], round(r, 3)))
res["leave_one_out_r"] = loo
# lattice vectors from the combined average
B = np.where(np.isfinite(both), both, 0.0)
B = B - ndi.gaussian_filter(B, 16)
win = np.outer(np.hanning(H), np.hanning(W))
P = np.abs(np.fft.fftshift(np.fft.fft2(B * win))) ** 2
ky = (np.arange(H) - H // 2)[:, None] * np.ones((1, W)); kx = np.ones((H, 1)) * (np.arange(W) - W // 2)[None, :]
kr = np.hypot(kx, ky)
Pm = np.where((kr >= 2.5) & (kr <= size / 0.25) & (ky >= 0) & ~((np.abs(kx) <= 1) | (np.abs(ky) <= 1)), P, 0)
peaks = []
for _ in range(6):
    k = np.unravel_index(np.argmax(Pm), Pm.shape)
    if Pm[k] <= 0:
        break
    peaks.append(dict(ky=int(ky[k]), kx=int(kx[k]), period_nm=round(size / kr[k], 3),
                      angle_deg=round(float(np.degrees(np.arctan2(ky[k], kx[k]))), 1), rel=round(float(Pm[k] / np.median(P[kr > 2])), 1)))
    Pm[max(0, k[0] - 2):k[0] + 3, max(0, k[1] - 2):k[1] + 3] = 0
res["peaks"] = peaks
v1 = peaks[0] if peaks else None
v2 = next((p for p in peaks[1:] if abs(((p["angle_deg"] - v1["angle_deg"]) + 90) % 180 - 90) > 25), None) if v1 else None
res["lattice"] = dict(v1=v1, v2=v2, angle_between_deg=(round(abs(((v2["angle_deg"] - v1["angle_deg"]) + 90) % 180 - 90), 1) if v2 else None))
res["n_sweeps"] = dict(up=len(ups), down=len(dns)); res["size_nm"] = size; res["rate_hz"] = S[0]["rate"]
# figure
fig, ax = plt.subplots(1, 4, figsize=(20, 5.4))
for j, (img, ttl) in enumerate(((S[0]["b"], f"single #{S[0]['n']} ({S[0]['dir']})"),
                                (Au, f"up average ({len(ups)})"), (both, f"up+down average ({len(S)})"))):
    if img is None:
        continue
    v = np.nanpercentile(img, [1.5, 98.5])
    ax[j].imshow(ndi.gaussian_filter(np.nan_to_num(img, nan=np.nanmedian(img)), 0.8), cmap="afmhot", vmin=v[0], vmax=v[1], extent=[0, size, size, 0])
    ax[j].set_title(f"{size:g} nm @ {S[0]['rate']:.1f} Hz: {ttl}", fontsize=9); ax[j].set_xlabel("nm (nominal)")
lim = int(min(W // 2, size / 0.4))
sub = np.log10(P[H // 2 - lim // 2:H // 2 + lim // 2, W // 2 - lim:W // 2 + lim] + 1e-12)
ax[3].imshow(sub, cmap="magma", extent=[-lim, lim, lim // 2, -lim // 2], aspect="auto")
for p in peaks[:4]:
    ax[3].plot([p["kx"], -p["kx"]], [p["ky"], -p["ky"]], "co", mfc="none", ms=10)
ax[3].set_title("spectrum of the average; circles = top peaks", fontsize=9)
plt.tight_layout()
png = os.path.join(a.out, f"{a.tag}_{lo}-{hi}.png"); plt.savefig(png, dpi=80)
json.dump(res, open(os.path.join(a.out, f"{a.tag}_{lo}-{hi}.json"), "w"), indent=1, default=float)
print(json.dumps({k: res[k] for k in ("n_sweeps", "size_nm", "rate_hz", "up_vs_down", "leave_one_out_r", "lattice") if k in res}, default=float))
print("figure", png)
