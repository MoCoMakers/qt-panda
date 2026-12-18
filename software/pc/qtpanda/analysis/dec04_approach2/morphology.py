"""Morphology verdict from the ERROR TRACE (D27, D35: the error channel is the morphology
channel on this rig; combined height is secondary).  Run after compute.py and slices.py.

- Error trace per sweep = ln I clipped to [30 pA floor, ~94 nA clip] (a linear transform of the
  recorded error: error = setlog - K ln(I + 1)), every pixel, no levelling.
- Registered composite over the 10 Hz block #35-#49 (before the back-off), vibration pixels and
  vibration rows left out; up-only and down-only composites and leave-one-out repeatability.
- Persistent features: points that read high current (>= 3 nA) in at least half of the sweeps
  that covered them; size, length, width and orientation of each.
- Viewer: adds the error-trace relief ('er') to every sweep and to the composites.
"""
import os, json, math, pickle, base64
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
REPO = os.path.abspath(os.path.join(QT, "..", "..", ".."))
import numpy as np
from scipy import ndimage as ndi
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SCR = os.path.join(QT, "tests", "_tmp", "inv_1204")
R = os.path.join(REPO, "docs", "reviews", "2026-12-08-dec04-approach2")
st = pickle.load(open(os.path.join(SCR, "state.pkl"), "rb"))
S = st["S"]; OFF = st["OFF_SLOW"]; REF = st["REF_SLOW"]
NPX = 256; NMPX = 30.0 / NPX
FLOOR, CLIPC, T_HI = 9.6, 30000.0, 960.0                  # counts (3.125 pA each): 30 pA, ~94 nA, 3 nA
LNF, LNC, LNT = math.log(FLOOR), math.log(CLIPC), math.log(T_HI)
facts = json.load(open(os.path.join(R, "facts.json")))
vd = json.load(open(os.path.join(R, "viewer_data.json")))
G = vd["G"]


def err_trace(n):
    """ln I, every pixel, clipped to the measurable band (floor and clip keep their limit values)."""
    I = np.nan_to_num(S[n]["I"], nan=FLOOR)
    return np.clip(np.log(np.maximum(I, 1.0)), LNF, LNC)


def known(n):
    d = S[n]
    return (d["inr"] & ~d["vib_px"]) | (~d["inr"] & ~d["vib_row"][:, None])


def reg(a, n, order=0, cval=np.nan):
    oy, ox, _ = OFF[n]
    return ndi.shift(np.asarray(a, float), (-oy, -ox), order=order, mode="constant", cval=cval)


SET = [n for n in range(35, 50) if n in OFF]
RE, RK = {}, {}
for n in SET:
    RE[n] = reg(np.where(known(n), err_trace(n), np.nan), n)
    RK[n] = np.isfinite(RE[n])


def composite(ns):
    st_ = np.stack([RE[n] for n in ns])
    with np.errstate(all="ignore"):
        return np.nanmean(st_, 0), np.isfinite(st_).sum(0)


def r_(a, b, need=3000):
    m = np.isfinite(a) & np.isfinite(b)
    return float(np.corrcoef(a[m], b[m])[0, 1]) if m.sum() >= need else None


def bp(a, s1=2.0, s2=20.0):
    """Band-pass 2-20 px with NaN-aware (normalised) smoothing: keeps feature-sized structure,
    drops pixel noise and the scan-tied large-scale gradient."""
    w = np.isfinite(a).astype(float); x = np.nan_to_num(a)
    with np.errstate(all="ignore"):
        f1 = ndi.gaussian_filter(x, s1) / ndi.gaussian_filter(w, s1)
        f2 = ndi.gaussian_filter(x, s2) / ndi.gaussian_filter(w, s2)
    return np.where(w > 0, f1 - f2, np.nan)


C, N = composite(SET)
Cu, Nu = composite([n for n in SET if S[n]["dir"] == "up"])
Cd, Nd = composite([n for n in SET if S[n]["dir"] == "down"])
m2 = (Nu >= 2) & (Nd >= 2)
r_ud_full = r_(np.where(m2, Cu, np.nan), np.where(m2, Cd, np.nan))
r_ud = r_(np.where(m2, bp(Cu), np.nan), np.where(m2, bp(Cd), np.nan))
# leave-one-out: each sweep against the composite of the others, band-passed (feature scale)
# and unfiltered; and the same without registration (raw frames) as the control
loo, loo_raw, loo_full, loo_full_raw = [], [], [], []
for n in SET:
    rest, Nr = composite([k for k in SET if k != n]); b = np.where(Nr >= 3, rest, np.nan)
    rr = r_(bp(RE[n]), bp(b)); loo.append(dict(n=n, dir=S[n]["dir"], r=None if rr is None else round(rr, 3)))
    rf = r_(RE[n], b); loo_full.append(None if rf is None else round(rf, 3))
    others = [np.where(known(k), err_trace(k), np.nan) for k in SET if k != n]
    with np.errstate(all="ignore"):
        braw = np.nanmean(np.stack(others), 0)
    a_raw = np.where(known(n), err_trace(n), np.nan)
    rr = r_(bp(a_raw), bp(braw)); loo_raw.append(None if rr is None else round(rr, 3))
    rf = r_(a_raw, braw); loo_full_raw.append(None if rf is None else round(rf, 3))
# persistence of high current
hi_cnt = np.zeros((NPX, NPX)); cov = np.zeros((NPX, NPX))
for n in SET:
    k = RK[n]; cov += k; hi_cnt += k & (RE[n] >= LNT)
with np.errstate(all="ignore"):
    P = np.where(cov >= 4, hi_cnt / cov, np.nan)
lo_cnt = np.zeros((NPX, NPX))
for n in SET:
    lo_cnt += RK[n] & (RE[n] <= math.log(32))              # <= 100 pA: no or little current
with np.errstate(all="ignore"):
    PL = np.where(cov >= 4, lo_cnt / cov, np.nan)
mask = np.nan_to_num(P) >= 0.5
mask = ndi.binary_opening(mask, np.ones((3, 3)))
lab, k = ndi.label(mask)
feats = []
yy, xx = np.mgrid[0:NPX, 0:NPX]
for i in range(1, k + 1):
    m = lab == i
    area = m.sum() * NMPX ** 2
    if area < 4.0:                                          # nm^2; smaller blobs are not reported
        continue
    pts = np.c_[yy[m], xx[m]].astype(float); c = pts.mean(0); cv_ = np.cov((pts - c).T)
    ev, evec = np.linalg.eigh(cv_); L = 4 * np.sqrt(np.maximum(ev[::-1], 0)) * NMPX
    v = evec[:, 1]                                          # long axis (rows, cols)
    ang = math.degrees(math.atan2(-v[0], v[1]))             # from image right, counter-clockwise = up
    ang = (ang + 90) % 180 - 90
    with np.errstate(all="ignore"):
        lnI_med = float(np.nanmedian(C[m]))
    feats.append(dict(area_nm2=round(float(area), 1), length_nm=round(float(L[0]), 1), width_nm=round(float(L[1]), 1),
                      angle_deg=round(ang, 0), centre_rc=[int(round(c[0])), int(round(c[1]))],
                      persistence=round(float(np.nanmean(P[m])), 2), median_current_pA=round(math.exp(lnI_med) * 3.125),
                      sweeps_covering=int(np.median(cov[m]))))
feats.sort(key=lambda f: -f["area_nm2"])
for j, f in enumerate(feats):
    f["id"] = f"M{j + 1}"
cover = cov >= 4
facts["morphology"] = dict(
    sweeps=[f"#{n}" for n in SET], reference=f"#{REF}", channel="error trace (ln I, 30 pA-94 nA)",
    r_up_vs_down_bandpass=round(r_ud, 3) if r_ud is not None else None, r_up_vs_down_full=round(r_ud_full, 3) if r_ud_full is not None else None,
    loo_registered=loo, loo_bp_registered_median=round(float(np.median([x["r"] for x in loo if x["r"] is not None])), 3),
    loo_bp_unregistered_median=round(float(np.median([x for x in loo_raw if x is not None])), 3),
    loo_full_registered_median=round(float(np.median([x for x in loo_full if x is not None])), 3),
    loo_full_unregistered_median=round(float(np.median([x for x in loo_full_raw if x is not None])), 3),
    area_covered_frac=round(float(cover.mean()), 3),
    high_persistent_frac=round(float(mask[cover].mean()), 3),
    low_persistent_frac=round(float((np.nan_to_num(PL) >= 0.5)[cover].mean()), 3),
    features=feats,
    current_span_efolds=round(LNC - LNF, 2),
    current_span_nm_if_2k_20_5=round((LNC - LNF) / 20.5, 3))

# ---------------------------------------------------------------- figure
fig, ax = plt.subplots(1, 4, figsize=(17, 4.8))
show = lambda a: -a                                          # player convention: error, dark = high current
lo, hi = np.nanpercentile(show(C), [2, 98])
for a, img, t in ((ax[0], C, f"error-trace composite #{SET[0]}–#{SET[-1]}"), (ax[1], Cu, "up sweeps only"), (ax[2], Cd, "down sweeps only")):
    a.imshow(show(img), cmap="inferno", vmin=lo, vmax=hi, interpolation="nearest"); a.set_xticks([]); a.set_yticks([])
    a.set_title(t + (f"  (r up/down {r_ud:.2f} feature scale)" if a is ax[2] and r_ud else ""), loc="left", fontsize=9)
im = ax[3].imshow(P, cmap="Greys", vmin=0, vmax=1, interpolation="nearest"); ax[3].set_xticks([]); ax[3].set_yticks([])
for f in feats:
    m = lab == lab[f["centre_rc"][0], f["centre_rc"][1]]
    ax[3].contour(m.astype(float), levels=[0.5], colors=["#e0a800"], linewidths=1.3)
    ax[3].text(f["centre_rc"][1] + 6, f["centre_rc"][0], f["id"], color="#c0392b", fontsize=9, weight="bold")
ax[3].set_title("share of sweeps reading ≥ 3 nA; persistent features outlined", loc="left", fontsize=9)
fig.colorbar(im, ax=ax[3], fraction=.046)
fig.tight_layout(); fig.savefig(os.path.join(R, "fig", "f11_morphology.png"), dpi=110); plt.close(fig)
fig, a = plt.subplots(figsize=(7.5, 3))
xs = [f"#{x['n']}{'▲' if x['dir']=='up' else '▼'}" for x in loo]
a.bar(range(len(loo)), [x["r"] or 0 for x in loo], color="#2a6fdb", label="registered (feature scale, 2–20 px)")
a.plot(range(len(loo)), [x or 0 for x in loo_raw], "o", color="#8a8f98", label="not registered (same filter)")
a.set_xticks(range(len(loo))); a.set_xticklabels(xs, fontsize=7, rotation=90); a.set_ylabel("r vs the other sweeps")
a.set_title("Each sweep's error trace against the composite of the rest", loc="left"); a.legend(frameon=False, fontsize=8)
fig.tight_layout(); fig.savefig(os.path.join(R, "fig", "f12_repeat.png"), dpi=110); plt.close(fig)

# ---------------------------------------------------------------- viewer: error-trace relief everywhere
def down(a):
    a = np.asarray(a, float)[:G * 2, :G * 2].reshape(G, 2, G, 2)
    with np.errstate(all="ignore"):
        return np.nanmean(a, (1, 3))
def q8(a, lo_, hi_):
    v = np.clip((a - lo_) / (hi_ - lo_ + 1e-12), 0, 1); out = np.round(v * 254).astype(np.uint8) + 1
    out[~np.isfinite(a)] = 0
    return base64.b64encode(out.tobytes()).decode()
for fr in vd["frames"]:
    fr["er"] = q8(down(err_trace(fr["n"])), LNF, LNC)
for c in vd["composites"]:
    for dname, img in (("all", C), ("up", Cu), ("down", Cd)):
        if c["name"].startswith(f"composite of {dname} sweeps"):
            c["er"] = q8(down(img), LNF, LNC)
            c["name"] = f"registered composite, {dname} sweeps #{SET[0]}–#{SET[-1]}"
vd["er_range"] = [LNF, LNC]
json.dump(vd, open(os.path.join(R, "viewer_data.json"), "w"))
json.dump(facts, open(os.path.join(R, "facts.json"), "w"), indent=1, default=float)
print(json.dumps({k: v for k, v in facts["morphology"].items() if k not in ("loo_registered",)}, indent=1))
print([x["r"] for x in loo]); print(loo_raw); print(loo_full); print(loo_full_raw)
