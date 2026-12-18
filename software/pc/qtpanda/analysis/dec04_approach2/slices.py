"""Two additions to the Dec 4 #17-#51 page (run after compute.py, before build_report.py):

1. Net X-Y drift: the direction-corrected path of the sample (as seen in the image) over the
   whole window, with one arrow from the first to the last sweep.
2. Z drift by slice stacking (the Oct 22 contour-map model, analysis/oct22/contour_stack.py,
   mound_v*_data.py): with a slow loop each sweep's current image is close to a constant-
   height slice of the surface; drift moves the slice level.  Stacking the registered high-
   current outlines of the clean sweeps #40-#48 builds the surface as terraces.  New here:
   each slice's level comes from the measured current change between registered sweeps
   (ln I / 2kappa), not from assumed time order; the stack is tested for nesting against
   shuffled orders, and compared with the registered apparent-height composite.

Only clean (blue) measured pixels and clipped pixels outside vibration rows are used.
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
S, DR = st["S"], st["DRIFT"]
NPX = 256; NMPX = 30.0 / NPX; NM_Z = 0.000305175781 / 16 * 3.0
TWO_KAPPA = 20.5
T0 = st["FIRST_T0"]
facts = json.load(open(os.path.join(R, "facts.json")))
BLUE, ORANGE, GREY, RED = "#2a6fdb", "#e07b1a", "#8a8f98", "#c0392b"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})

# ============================================================== 1. net X-Y drift
def path(off, fit, ref_dir):
    """Feature displacement per sweep vs the block reference, up/down offset removed
    (positions expressed as if every sweep ran in the reference's direction)."""
    ud = np.array([fit["rows"]["updown_px"] or 0.0, fit["cols"]["updown_px"] or 0.0])
    out = []
    for n, (r, c, k) in sorted(off.items()):
        p = np.array([r, c], float)
        if S[n]["dir"] != ref_dir:
            p = p - ud * (1 if ref_dir == "down" else -1)
        out.append((n, float(np.mean(S[n]["rt"])), p))
    return out


pf = path(st["OFF_FAST"], DR["fast"], S[st["REF_FAST"]]["dir"])
ps = path(st["OFF_SLOW"], DR["slow"], S[st["REF_SLOW"]]["dir"])
ps = [q for q in ps if q[0] <= 49]                       # before the -40 back-off (19:52:36, in #50)
# bridge the two blocks: linear fits near the boundary, evaluated at the mid time between them
tb = 0.5 * (S[34]["t1"] + S[35]["t0"])
def at(pts, t, k, first):
    sel = pts[:k] if first else pts[-k:]
    tt = np.array([q[1] for q in sel]); P = np.array([q[2] for q in sel])
    return np.array([np.polyval(np.polyfit(tt, P[:, j], 1), t) for j in (0, 1)])
shift = at(ps, tb, 6, True) - at(pf, tb, 6, False)
pf = [(n, t, p + shift) for n, t, p in pf]
allp = pf + ps
P = np.array([q[2] for q in allp]); TT = np.array([q[1] for q in allp])
xy = np.c_[P[:, 1], -P[:, 0]] * NMPX                     # image frame: x = right, y = up (nm nominal)
net = xy[-1] - xy[0]; dt_tot = TT[-1] - TT[0]
# robust per-block net from the linear fits (less sensitive to one noisy end point)
def blockfit(pts):
    tt = np.array([q[1] for q in pts]); Q = np.array([q[2] for q in pts])
    v = np.array([np.polyfit(tt, Q[:, j], 1)[0] for j in (0, 1)])
    return v, tt[-1] - tt[0]
vf, dtf = blockfit(pf); vs, dts = blockfit(ps)
facts["net_xy"] = dict(
    first=f"#{allp[0][0]}", last=f"#{allp[-1][0]}", seconds=round(dt_tot, 1),
    net_nm=[round(float(net[0]), 2), round(float(net[1]), 2)], net_len_nm=round(float(np.hypot(*net)), 2),
    direction_deg=round(float(np.degrees(np.arctan2(net[1], net[0]))), 1),
    mean_speed_nm_s=round(float(np.hypot(*net) / dt_tot), 4),
    path_len_nm=round(float(np.sum(np.hypot(*np.diff(xy, axis=0).T))), 2),
    fast_block=dict(v_nm_s=[round(float(vf[1] * NMPX), 4), round(float(-vf[0] * NMPX), 4)], seconds=round(dtf, 1)),
    slow_block=dict(v_nm_s=[round(float(vs[1] * NMPX), 4), round(float(-vs[0] * NMPX), 4)], seconds=round(dts, 1)),
    bridge="blocks joined by linear fits extrapolated to the 19:46:17 boundary (no direct match across the rate change)")

fig, ax = plt.subplots(1, 2, figsize=(12.5, 5.2), gridspec_kw=dict(width_ratios=[1.25, 1]))
a = ax[0]
nf = len(pf)
a.plot(xy[:nf, 0], xy[:nf, 1], "-o", color=BLUE, ms=3.5, lw=1, label="90 Hz block (#17–#33)")
a.plot(xy[nf - 1:nf + 1, 0], xy[nf - 1:nf + 1, 1], ":", color=GREY, lw=1.2, label="bridge (modelled)")
a.plot(xy[nf:, 0], xy[nf:, 1], "-o", color=ORANGE, ms=3.5, lw=1, label="10 Hz block (#35–#49)")
for k in (0, nf - 1, nf, len(allp) - 1):
    a.annotate(f"#{allp[k][0]}", xy[k], textcoords="offset points", xytext=(5, 4), fontsize=8)
a.annotate("", xy[-1], xy[0], arrowprops=dict(arrowstyle="-|>,head_width=0.5,head_length=1.0", color="k", lw=2.6))
mid = (xy[0] + xy[-1]) / 2
a.text(mid[0], mid[1], f"  net {np.hypot(*net):.1f} nm\n  in {dt_tot:.0f} s", fontsize=10, weight="bold", va="bottom")
a.set_aspect("equal", "datalim"); a.axhline(0, color=GREY, lw=.4); a.axvline(0, color=GREY, lw=.4)
a.set_xlabel("x: image right (nm, nominal)"); a.set_ylabel("y: image up (nm, nominal)")
a.set_title("Where a surface feature went: whole window, tip to tip", loc="left"); a.legend(frameon=False, fontsize=8, loc="best")
b = ax[1]
tt = TT - T0
b.plot(tt, xy[:, 0], "o-", color="k", ms=3, lw=.8, label="x (right)")
b.plot(tt, xy[:, 1], "s-", color=RED, ms=3, lw=.8, label="y (up)")
b.axvline(tb - T0, color=GREY, ls=":", lw=1)
b.set_xlabel("seconds since #17 start"); b.set_ylabel("displacement (nm, nominal)"); b.legend(frameon=False)
b.set_title("Same path against time: fast at first, then slower", loc="left")
fig.tight_layout(); fig.savefig(os.path.join(R, "fig", "f9_net_xy.png"), dpi=110); plt.close(fig)

# ============================================================== 2. slice stacking, #40-#48
SL = [n for n in range(40, 49) if n in st["OFF_SLOW"]]
T_HI = 960.0                                               # 3 nA: the dark (high-current) features
def reg(a, n, order=0, cval=np.nan):
    oy, ox, _ = st["OFF_SLOW"][n]
    return ndi.shift(a.astype(float), (-oy, -ox), order=order, mode="constant", cval=cval)

ABOVE, BELOW, LNI, ZR = {}, {}, {}, {}
for n in SL:
    d = S[n]; vibrow = d["vib_row"][:, None]
    clean = d["inr"] & ~d["vib_px"]
    clip_ok = d["clip"] & ~vibrow
    known = clean | clip_ok
    above = known & ((d["I"] >= T_HI) | d["clip"])
    above = ndi.binary_opening(above, np.ones((3, 3)))     # drop single-pixel speckle
    below = known & ~above
    ABOVE[n] = reg(above, n, cval=0) > 0.5
    BELOW[n] = reg(below, n, cval=0) > 0.5
    LNI[n] = reg(np.where(clean, d["lnI"], np.nan), n, order=0)
    ZR[n] = reg(np.where(clean, -d["z_trace"] * NM_Z, np.nan), n, order=0)

# slice level steps from the current: median change of ln I at the same sample points
steps, zsteps, dts_ = [], [], []
for a_, b_ in zip(SL, SL[1:]):
    m = np.isfinite(LNI[a_]) & np.isfinite(LNI[b_])
    dl = float(np.median(LNI[b_][m] - LNI[a_][m])) if m.sum() > 500 else 0.0
    dz = float(np.median(ZR[b_][m] - ZR[a_][m])) if m.sum() > 500 else 0.0
    steps.append(dl / TWO_KAPPA); zsteps.append(dz)
    dts_.append(float(np.mean(S[b_]["rt"]) - np.mean(S[a_]["rt"])))
# a rise in current = gap closed by dl/2k: the slice cuts that much lower into the surface
lev = np.concatenate([[0.0], -np.cumsum(steps)])            # slice level, nm, relative to #40's
loop = np.concatenate([[0.0], np.cumsum(zsteps)])          # loop's -Z change at the same points
# same-direction check (k -> k+2): lag differences between up and down cancel
sd = []
for a_, b_ in zip(SL, SL[2:]):
    m = np.isfinite(LNI[a_]) & np.isfinite(LNI[b_])
    if m.sum() > 500:
        sd.append(float(np.median(LNI[b_][m] - LNI[a_][m])) / TWO_KAPPA / (np.mean(S[b_]["rt"]) - np.mean(S[a_]["rt"])))


def terrace(levels):
    lo = np.full((NPX, NPX), -np.inf); hi = np.full((NPX, NPX), np.inf)
    for n, s in zip(SL, levels):
        lo = np.where(ABOVE[n], np.maximum(lo, s), lo)
        hi = np.where(BELOW[n], np.minimum(hi, s), hi)
    both = np.isfinite(lo) & np.isfinite(hi)
    cons = float((lo[both] <= hi[both] + 1e-9).mean()) if both.any() else float("nan")
    return lo, hi, both, cons


lo, hi, both, cons = terrace(lev)
rng = np.random.default_rng(7)
null = [terrace(rng.permutation(lev))[3] for _ in range(200)]
cons_time = terrace(-np.arange(len(SL), dtype=float))[3]    # Oct 22 reading: later = lower, equal steps
cons_rev = terrace(np.arange(len(SL), dtype=float))[3]
# height estimate: highest slice a point is above; points never above sit just under the lowest slice
step0 = float(np.median(np.abs(np.diff(lev)))) if len(lev) > 1 else 0.01
H = np.where(np.isfinite(lo), lo, np.where(np.isfinite(hi), np.min(lev) - step0, np.nan))
H = ndi.median_filter(np.nan_to_num(H, nan=np.nanmin(H)), 3) * np.where(np.isfinite(H), 1, np.nan)
first_above = np.full((NPX, NPX), np.nan)                  # time of the first slice that contains the point
for k, n in enumerate(SL):
    first_above = np.where(np.isnan(first_above) & ABOVE[n], k, first_above)
# compare with the registered apparent-height composite of compute.py (same frame, same sweeps' kind)
comp = None
vd = json.load(open(os.path.join(R, "viewer_data.json")))
c0 = next(c for c in vd["composites"] if "all" in c["name"])
G = vd["G"]; cq = np.frombuffer(base64.b64decode(c0["h"]), np.uint8).reshape(G, G).astype(float)
cq = np.where(cq > 0, c0["hlo"] + (cq - 1) / 254 * (c0["hhi"] - c0["hlo"]), np.nan)
Hd = H[:G * 2, :G * 2].reshape(G, 2, G, 2)
with np.errstate(all="ignore"):
    Hd = np.nanmean(Hd, (1, 3))
m = np.isfinite(Hd) & np.isfinite(cq)
r_comp = float(np.corrcoef(Hd[m], cq[m])[0, 1]) if m.sum() > 500 else None
areas = [round(float(ABOVE[n].sum() * NMPX ** 2), 1) for n in SL]
nest = []
for a_, b_ in zip(SL, SL[1:]):
    A = ABOVE[a_]; B = ABOVE[b_]; known_b = ABOVE[b_] | BELOW[b_]
    sel = A & known_b
    if sel.sum() > 50:
        inside = float((B & sel).sum() / sel.sum())
        chance = float(B[known_b].mean())
        nest.append(dict(pair=f"#{a_}→#{b_}", inside=round(inside, 2), chance=round(chance, 2)))
facts["slices"] = dict(
    sweeps=[f"#{n}" for n in SL], threshold_pA=round(T_HI * 3.125), two_kappa_per_nm=TWO_KAPPA,
    level_nm=[round(float(x), 3) for x in lev], loop_minusZ_nm=[round(float(x), 3) for x in loop],
    slice_rate_nm_s=round(float(-sum(steps) / sum(dts_)), 4) if dts_ else None,
    slice_rate_same_dir_nm_s=round(float(-np.median(sd)), 4) if sd else None,
    loop_rate_nm_s=round(float(sum(zsteps) / sum(dts_)), 4) if dts_ else None,
    total_vertical_rate_nm_s=round(float((sum(zsteps) + sum(steps)) / sum(dts_)), 4) if dts_ else None,
    outline_area_nm2=areas, nesting=nest,
    consistency=round(cons, 3), consistency_shuffled_median=round(float(np.median(null)), 3),
    consistency_shuffled_p95=round(float(np.percentile(null, 95)), 3),
    consistency_time_order=round(cons_time, 3), consistency_reverse_time=round(cons_rev, 3),
    points_bracketed=round(float(both.mean()), 3), height_span_nm=round(float(np.nanmax(H) - np.nanmin(H)), 3),
    r_vs_apparent_height_composite=round(r_comp, 3) if r_comp is not None else None)

# figure
fig = plt.figure(figsize=(16, 4.8)); g = fig.add_gridspec(1, 4)
a0 = fig.add_subplot(g[0]); a1 = fig.add_subplot(g[1]); a2 = fig.add_subplot(g[2]); a3 = fig.add_subplot(g[3])
cm = plt.get_cmap("viridis")
a0.set_facecolor("#f2f2ef")
for k, n in enumerate(SL):
    if ABOVE[n].sum() > 20:
        a0.contour(ABOVE[n].astype(float), levels=[0.5], colors=[cm(k / max(len(SL) - 1, 1))], linewidths=1.1)
a0.set_xlim(0, NPX); a0.set_ylim(NPX, 0); a0.set_xticks([]); a0.set_yticks([]); a0.set_aspect("equal")
a0.set_title(f"High-current outlines (≥{T_HI*3.125/1000:.0f} nA), registered\n#{SL[0]} (purple) → #{SL[-1]} (yellow)", loc="left")
im = a1.imshow(H, cmap="cividis", interpolation="nearest"); a1.set_xticks([]); a1.set_yticks([])
a1.set_title("Terrace height from the stacked slices (nm)", loc="left"); fig.colorbar(im, ax=a1, fraction=.046)
tt = np.array([np.mean(S[n]["rt"]) for n in SL]) - T0
a2.plot(tt, lev, "o-", color="k", label="slice level from current (ln I / 2κ)")
a2.plot(tt, loop, "s--", color=BLUE, label="loop −Z at the same points")
a2.plot(tt, np.array(loop) + np.array(lev) * 0 - (np.array(lev) - 0) * 0 + 0, alpha=0)  # keep axes tidy
a2.set_xlabel("seconds since #17 start"); a2.set_ylabel("nm (nominal / assumed 2κ)"); a2.legend(frameon=False, fontsize=8)
a2.set_title("Two parts of the vertical drift", loc="left")
a3.hist(null, bins=20, color=GREY, alpha=.8, label="shuffled slice order")
a3.axvline(cons, color="k", lw=2, label="levels from current")
a3.axvline(cons_time, color=ORANGE, lw=1.5, ls="--", label="equal steps, time order")
a3.set_xlabel("share of points whose bounds agree"); a3.legend(frameon=False, fontsize=8)
a3.set_title("Do the slices nest?", loc="left")
fig.tight_layout(); fig.savefig(os.path.join(R, "fig", "f10_slices.png"), dpi=110); plt.close(fig)

# 3D viewer item: terrace height, coloured by the first slice that contains each point
def down(a):
    a = a[:G * 2, :G * 2].reshape(G, 2, G, 2)
    with np.errstate(all="ignore"):
        return np.nanmean(a, (1, 3))
def q8(a, lo_, hi_):
    v = np.clip((a - lo_) / (hi_ - lo_ + 1e-12), 0, 1); out = np.round(v * 254).astype(np.uint8) + 1
    out[~np.isfinite(a)] = 0
    return base64.b64encode(out.tobytes()).decode()
Hd2 = down(H); hl, hh = float(np.nanmin(Hd2)), float(np.nanmax(Hd2))
fa = down(np.where(np.isfinite(first_above), first_above, len(SL)))
vd["composites"] = [c for c in vd["composites"] if not c["name"].startswith("drift-stacked")]
vd["composites"].insert(0, dict(name=f"drift-stacked terraces, #{SL[0]}–#{SL[-1]} (slice model)", h=q8(Hd2, hl, hh),
                                hlo=round(hl, 3), hhi=round(hh, 3), e=q8(fa, 0, len(SL)),
                                elabel=[f"#{SL[0]} first", f"#{SL[-1]} / never"], cover=round(float(np.isfinite(H).mean()), 3)))
json.dump(vd, open(os.path.join(R, "viewer_data.json"), "w"))
json.dump(facts, open(os.path.join(R, "facts.json"), "w"), indent=1, default=float)
print(json.dumps(facts["net_xy"], indent=1)); print(json.dumps(facts["slices"], indent=1))
