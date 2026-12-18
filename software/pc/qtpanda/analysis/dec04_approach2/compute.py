"""Dec 4 approach-2 window (#17-#51): vibration domains, Z creep, lateral drift, feature
tracking and 3D morphology data.  Writes facts.json, figures (PNG) and viewer data
(viewer_data.json) to the report folder; heavy scratch goes to tests/_tmp/inv_1204/.

    python compute.py            (reuses the fiducial_drift JSONs in tests/_tmp/inv_1204/)

Sizes are nominal (5 nm/V X/Y, 3 nm/V Z; nothing on this piezo is calibrated).
Morphology is judged on the error channel (current); Z is shown as -Z (height, nominal).
"""
import os, sys, json, math, base64
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
REPO = os.path.abspath(os.path.join(QT, "..", "..", ".."))
for p in (QT, os.path.join(QT, "replay")):
    if p not in sys.path:
        sys.path.insert(0, p)
import numpy as np
from scipy import ndimage as ndi
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import sweep_player as sp
import reconstruct as rc

DAY = "2026-Dec-04"
FIRST, LAST = 17, 51
FAST = list(range(17, 35))         # 90 Hz request (97.7 lines/s realised)
SLOW = list(range(35, 52))         # 10 Hz request (10.3 lines/s realised)
OUT = os.path.join(REPO, "docs", "reviews", "2026-12-08-dec04-approach2", "fig")
SCR = os.path.join(QT, "tests", "_tmp", "inv_1204")
os.makedirs(OUT, exist_ok=True)
NPX = 256
NM_PX = 30.0 / NPX                                   # nominal
NM_Z = 0.000305175781 / 16 * 3.0                     # nm per 20-bit z_pos unit (nominal)
LOST, CLIP = rc.err_levels(160)
LOG_K = rc.LOG_K
SETLOG = rc.setlog_of(160)
FLOOR_CT = 9.6          # 30 pA: the floor seen in the Nov 20 review (10-50 pA)
CLIP_CT = 30000         # ~94 nA, just under the ADC clip
T_BACKOFF = None

D = sp.DayData(DAY)
BY = {l: k for k, l in enumerate(D.numbers)}


def row_times(i):
    """PC time of each image row, fitted linear (PC arrival is bursty)."""
    fp, idx, s = D.sweeps[i]
    H = int(s.get("H") or idx["image_height"])
    rows, ts = [], []
    for tt, line, z, e in D.records(fp)[s["first_record"]:s["last_record"] + 1]:
        raw = line % (2 * H)
        rows.append(raw if raw < H else 2 * H - 1 - raw); ts.append(tt)
    rows, ts = np.asarray(rows, float), np.asarray(ts, float)
    a, b = np.polyfit(rows, ts, 1)
    return a * np.arange(H) + b


S = {}
for n in range(FIRST, LAST + 1):
    i = BY[f"#{n}"]; fp, ix, s = D.sweeps[i]
    st = ix["settings"]
    d = dict(n=n, dir=s["dir"], t0=s["t_start"], t1=s["t_end"], lines=s["lines"],
             rate=st["realised_line_rate_hz"], rt=row_times(i))
    for c in ("e_trace", "e_retrace", "z_trace", "z_retrace"):
        d[c] = np.asarray(D.image(i, c)[0], float)
    e, z = d["e_trace"], d["z_trace"]
    I = rc.linearize_err(e, SETLOG)                      # ADC counts (3.125 pA each at 1X)
    d["I"] = I
    d["inr"] = (I >= FLOOR_CT) & (I < CLIP_CT) & (np.abs(z) < rc.MAX_Z) & np.isfinite(e)
    d["lost"] = I < FLOOR_CT
    d["clip"] = I >= CLIP_CT
    d["lnI"] = np.where(d["inr"], np.log(np.maximum(I, 1.0)), np.nan)
    S[n] = d


# ---------------------------------------------------------------- vibration index per row
def d2_resid(x):
    """|x[r] - (x[r-1] + x[r+1]) / 2| per pixel (cancels smooth slow-axis gradients); NaN-safe."""
    out = np.full_like(x, np.nan)
    out[1:-1] = np.abs(x[1:-1] - 0.5 * (x[:-2] + x[2:]))
    return out


for n, d in S.items():
    re = d2_resid(d["lnI"]); rz = d2_resid(np.where(d["inr"], d["z_trace"], np.nan)) * NM_Z
    cnt = np.isfinite(re).sum(1)
    with np.errstate(all="ignore"):
        d["Je"] = np.where(cnt >= 40, np.nanmedian(re, 1), np.nan)      # e-folds of current
        d["Jz"] = np.where(cnt >= 40, np.nanmedian(rz, 1), np.nan)      # nm
    d["re"] = re; d["rz"] = rz
    d["inr_row"] = d["inr"].mean(1)


def hist_mode(v):
    v = np.log10(v[np.isfinite(v) & (v > 0)]); h, ed = np.histogram(v, 40)
    h = np.convolve(h, np.ones(3) / 3, "same"); k = np.argmax(h)
    return float(10 ** ((ed[k] + ed[k + 1]) / 2))


facts = {"day": DAY, "range": [FIRST, LAST], "nominal": "X/Y 5 nm/V, Z 3 nm/V, 30 nm field; nothing calibrated"}
VIB = {}
SLOW_MODE = hist_mode(np.concatenate([S[n]["Je"] for n in SLOW]))
THR = 2.0 * SLOW_MODE
facts["vib_threshold"] = dict(slow_clean_mode_efolds=round(SLOW_MODE, 3), threshold_efolds=round(THR, 3),
                              threshold_factor=round(math.exp(THR), 3))
for name, blk in (("fast", FAST), ("slow", SLOW)):
    thr = THR
    VIB[name] = thr
    for n in blk:
        d = S[n]
        d["vib_row"] = d["Je"] > thr
        # per-pixel domain map: local residual (smoothed along the line) above the same threshold
        r = np.nan_to_num(d["re"], nan=0.0); w = np.isfinite(d["re"]).astype(float)
        num = ndi.uniform_filter(r, (5, 25)); den = ndi.uniform_filter(w, (5, 25))
        with np.errstate(all="ignore"):
            loc = num / den
        d["vib_px"] = (loc > thr) & d["inr"]
        d["clean_px"] = (loc <= thr) & d["inr"]
    rows_all = np.concatenate([S[n]["Je"] for n in blk]); ok = np.isfinite(rows_all)
    vr = np.concatenate([S[n]["vib_row"] for n in blk])[ok]
    # row share of vibration pixels (temporal bands -> bimodal 0/1)
    share = np.concatenate([np.where(S[n]["inr"].sum(1) >= 20,
                                     S[n]["vib_px"].sum(1) / np.maximum(S[n]["inr"].sum(1), 1), np.nan)
                            for n in blk])
    sh = share[np.isfinite(share)]
    facts[f"vib_{name}"] = dict(
        rows_scored=int(ok.sum()), vib_row_share=round(float(vr.mean()), 3),
        Je_clean_median=round(float(np.nanmedian(rows_all[ok][~vr])), 3), Je_vib_median=round(float(np.nanmedian(rows_all[ok][vr])), 3),
        Jz_clean_median_nm=round(float(np.nanmedian(np.concatenate([S[n]["Jz"][~S[n]["vib_row"]] for n in blk]))), 4),
        Jz_vib_median_nm=round(float(np.nanmedian(np.concatenate([S[n]["Jz"][S[n]["vib_row"]] for n in blk]))), 4),
        row_share_lt20=round(float((sh < 0.2).mean()), 3), row_share_gt80=round(float((sh > 0.8).mean()), 3))

# episodes in time (trace rows, both blocks, real times)
T = np.concatenate([S[n]["rt"] for n in range(FIRST, LAST + 1)])
V = np.concatenate([S[n]["vib_row"].astype(float) + np.where(np.isfinite(S[n]["Je"]), 0, np.nan) for n in range(FIRST, LAST + 1)])
JE = np.concatenate([S[n]["Je"] for n in range(FIRST, LAST + 1)])
o = np.argsort(T); T, V, JE = T[o], V[o], JE[o]


def episodes(t, v, maxgap):
    """Runs of vibration rows (gaps over maxgap s split runs; NaN rows ignored)."""
    ok = np.isfinite(v); t, v = t[ok], v[ok] > 0.5
    eps, cur = [], None
    for k in range(len(t)):
        if v[k]:
            if cur and t[k] - cur[1] <= maxgap: cur[1] = t[k]
            else:
                if cur: eps.append(cur)
                cur = [t[k], t[k]]
    if cur: eps.append(cur)
    return eps


ep = {}
for name, blk in (("fast", FAST), ("slow", SLOW)):
    t0, t1 = S[blk[0]]["t0"], S[blk[-1]]["t1"]; m = (T >= t0) & (T <= t1)
    dt_row = 1 / S[blk[0]]["rate"]
    e = episodes(T[m], V[m], 3 * dt_row)
    dur = np.array([b - a + dt_row for a, b in e]); gaps = np.array([e[k + 1][0] - e[k][1] for k in range(len(e) - 1)])
    long_ = dur >= 10 * dt_row
    ep[name] = e
    # periodicity of the vibration indicator (autocorrelation of the 0/1 row series on a uniform grid)
    g = np.arange(t0, t1, dt_row); vv = np.interp(g, T[m][np.isfinite(V[m])], V[m][np.isfinite(V[m])])
    vv = vv - vv.mean(); ac = np.correlate(vv, vv, "full")[len(vv) - 1:]; ac /= ac[0]
    lag = np.arange(len(ac)) * dt_row
    pk = [(round(float(lag[k]), 2), round(float(ac[k]), 3)) for k in range(2, len(ac) - 1)
          if ac[k] > ac[k - 1] and ac[k] >= ac[k + 1] and ac[k] > 0.1 and lag[k] > 5 * dt_row][:5]
    facts[f"episodes_{name}"] = dict(
        n=len(e), n_long=int(long_.sum()), dur_median_s=round(float(np.median(dur)), 3) if len(dur) else None,
        long_dur_median_s=round(float(np.median(dur[long_])), 2) if long_.any() else None,
        long_dur_max_s=round(float(dur.max()), 2) if len(dur) else None,
        clean_gap_median_s=round(float(np.median(gaps[gaps > 10 * dt_row])), 2) if (gaps > 10 * dt_row).any() else None,
        autocorr_peaks_lag_s=pk)
    np.savez(os.path.join(SCR, f"ac_{name}.npz"), lag=lag, ac=ac)

# ---------------------------------------------------------------- spectra: vibration vs clean rows
SPEC = {}
for name, blk in (("fast", FAST), ("slow", SLOW)):
    Pv, Pc = [], []
    for n in blk:
        d = S[n]; pxs = d["rate"] * 512
        for r in range(NPX):
            if not np.isfinite(d["Je"][r]) or d["inr"][r].mean() < 0.8: continue
            x = d["lnI"][r].copy(); ok_ = np.isfinite(x)
            x = np.interp(np.arange(NPX), np.flatnonzero(ok_), x[ok_])
            x = x - np.polyval(np.polyfit(np.arange(NPX), x, 2), np.arange(NPX))
            p = np.abs(np.fft.rfft(x * np.hanning(NPX))) ** 2
            (Pv if d["vib_row"][r] else Pc).append(p)
    f = np.fft.rfftfreq(NPX) * S[blk[0]]["rate"] * 512
    SPEC[name] = dict(f=f, Pv=np.mean(Pv, 0) if Pv else None, Pc=np.mean(Pc, 0) if Pc else None,
                      nv=len(Pv), nc=len(Pc))
    if Pv and Pc:
        ratio = SPEC[name]["Pv"] / SPEC[name]["Pc"]
        top = np.argsort(ratio[2:])[::-1][:6] + 2
        facts[f"spec_{name}"] = dict(rows_vib=len(Pv), rows_clean=len(Pc), hz_per_bin=round(float(f[1]), 2),
                                     top_ratio_hz=[(round(float(f[k]), 1), round(float(ratio[k]), 2)) for k in top],
                                     broadband_ratio_median=round(float(np.median(ratio[2:])), 2))

# ---------------------------------------------------------------- Z creep (sweep and row medians)
ZC = []
for n in range(FIRST, LAST + 1):
    d = S[n]
    with np.errstate(all="ignore"):
        zr = np.nanmedian(np.where(np.abs(d["z_trace"]) < rc.MAX_Z, d["z_trace"], np.nan), 1) / 16   # DAC counts
    ZC.append((d["rt"], zr))
zt = np.concatenate([a for a, _ in ZC]); zz = np.concatenate([b for _, b in ZC]); o = np.argsort(zt); zt, zz = zt[o], zz[o]
creep = {}
for name, blk in (("fast", FAST), ("slow_pre_backoff", list(range(35, 50)))):
    t0, t1 = S[blk[0]]["t0"], S[blk[-1]]["t1"]; m = (zt >= t0) & (zt <= t1) & np.isfinite(zz)
    a, b = np.polyfit(zt[m] - t0, zz[m], 1)
    creep[name] = dict(counts_per_s=round(float(a), 1), nm_per_s_nominal=round(float(a * 0.000305175781 * 3), 4))
facts["z_creep"] = creep
facts["z_dac_range"] = [round(float(np.nanmin(zz))), round(float(np.nanmax(zz)))]

# ---------------------------------------------------------------- lateral drift (joint fit of locked fiducial pairs)
FD = {"fast": os.path.join(SCR, "fd_mixed", "fiducial_drift_2026-Dec-04_17-33.json"),
      "slow": os.path.join(SCR, "fd", "fiducial_drift_2026-Dec-04_35-51.json")}
DRIFT = {}
for name, path in FD.items():
    J = json.load(open(path))
    P = [p for p in J["pairs"] + J.get("diagnostic_pairs", []) if p.get("locked") and np.isfinite(p.get("dt") or np.nan)]
    seen = set(); P = [p for p in P if not ((p["a"], p["b"]) in seen or seen.add((p["a"], p["b"])))]
    A, yr, yc = [], [], []
    for p in P:
        da, db = S[int(p["a"][1:])]["dir"], S[int(p["b"][1:])]["dir"]
        s = 0 if da == db else (1 if da == "down" else -1)      # +1 down->up, -1 up->down
        A.append([p["dt"], s]); yr.append(p["dy"]); yc.append(p["dx"])
    A = np.asarray(A, float); yr = np.asarray(yr); yc = np.asarray(yc)
    res = {}
    for ax, y in (("rows", yr), ("cols", yc)):
        X = A if (A[:, 1] != 0).any() else A[:, :1]
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        r = y - X @ coef; dof = max(len(y) - X.shape[1], 1)
        cov = np.linalg.pinv(X.T @ X) * (r @ r / dof); se = np.sqrt(np.diag(cov))
        res[ax] = dict(v_px_s=round(float(coef[0]), 3), v_se=round(float(se[0]), 3),
                       updown_px=round(float(coef[1]), 2) if X.shape[1] > 1 else None,
                       updown_se=round(float(se[1]), 2) if X.shape[1] > 1 else None,
                       rms_px=round(float(np.sqrt(np.mean(r ** 2))), 2))
    res["pairs"] = [dict(a=p["a"], b=p["b"], dt=round(p["dt"], 2), dy=p["dy"], dx=p["dx"]) for p in P]
    res["n_pairs"] = len(P)
    res["speed_nm_s_nominal"] = round(math.hypot(res["rows"]["v_px_s"], res["cols"]["v_px_s"]) * NM_PX, 3)
    DRIFT[name] = res
facts["drift"] = DRIFT

# ---------------------------------------------------------------- feature tracking (ln current, chained, drift-predicted)
LNF, LNC = math.log(FLOOR_CT), math.log(CLIP_CT)


def prep_e(n):
    """ln current clipped to [floor, clip] (floor/clip pixels keep their level: they are
    shape too), band-passed (DoG 2 / 25 px), normalised."""
    x = np.log(np.maximum(np.nan_to_num(S[n]["I"], nan=FLOOR_CT), 1.0))
    x = np.clip(x, LNF, LNC)
    x = ndi.gaussian_filter(x, 2.0) - ndi.gaussian_filter(x, 25.0)
    return (x - x.mean()) / (x.std() + 1e-9)


def ncc_search(tpl, img, cy, cx, rad):
    h = tpl.shape[0] // 2
    t = tpl - tpl.mean(); tn = np.sqrt((t * t).sum())
    scores = np.full((2 * rad + 1, 2 * rad + 1), np.nan)
    for dy in range(-rad, rad + 1):
        y = cy + dy
        if y - h < 0 or y + h + 1 > NPX: continue
        for dx in range(-rad, rad + 1):
            x = cx + dx
            if x - h < 0 or x + h + 1 > NPX: continue
            w = img[y - h:y + h + 1, x - h:x + h + 1]; w = w - w.mean()
            scores[dy + rad, dx + rad] = float((w * t).sum() / (np.sqrt((w * w).sum()) * tn + 1e-9))
    if not np.isfinite(scores).any():
        return None
    by, bx = np.unravel_index(np.nanargmax(scores), scores.shape); best = scores[by, bx]
    sc2 = scores.copy(); sc2[max(by - 6, 0):by + 7, max(bx - 6, 0):bx + 7] = np.nan
    second = np.nanmax(sc2) if np.isfinite(sc2).any() else -1.0
    return cy + by - rad, cx + bx - rad, float(best), float(second)


HW = 20
RAD = 22


def model_shift(fit, na, nb, y):
    """Predicted (drow, dcol) of a sample point seen at row y in sweep na, in sweep nb."""
    ta = S[na]["rt"][int(np.clip(y, 0, NPX - 1))]; tb = S[nb]["rt"][int(np.clip(y, 0, NPX - 1))]
    da, db = S[na]["dir"], S[nb]["dir"]
    sgn = 0 if da == db else (1 if da == "down" else -1)
    return (fit["rows"]["v_px_s"] * (tb - ta) + (fit["rows"]["updown_px"] or 0) * sgn,
            fit["cols"]["v_px_s"] * (tb - ta) + (fit["cols"]["updown_px"] or 0) * sgn)


def track_block(blk, ref, fit, nfeat=8):
    blk = [n for n in blk if S[n]["lines"] >= 0.95 * NPX]
    E = {n: prep_e(n) for n in blk}
    cand = ndi.gaussian_filter(E[ref], 3)
    mag = np.abs(cand)
    pk = (mag == ndi.maximum_filter(mag, 45)) & (mag > 0.6)
    py, px = np.nonzero(pk)
    keep = [(y, x) for y, x in zip(py, px) if HW + 4 <= y < NPX - HW - 4 and HW + 4 <= x < NPX - HW - 4]
    keep = sorted(keep, key=lambda p: -mag[p])[:nfeat]
    feats = []
    for k, (y0, x0) in enumerate(keep):
        ref_tpl = E[ref][y0 - HW:y0 + HW + 1, x0 - HW:x0 + HW + 1]
        tr = {ref: dict(n=ref, dir=S[ref]["dir"], y=int(y0), x=int(x0), score=1.0, ref_score=1.0, margin=1.0,
                        t=float(S[ref]["rt"][y0]), ok=True, why="reference")}
        iref = blk.index(ref)
        for order in (blk[iref + 1:], blk[:iref][::-1]):
            last_n, ly, lx, tpl = ref, y0, x0, ref_tpl
            for n in order:
                dy, dx = model_shift(fit, last_n, n, ly)
                py_, px_ = int(round(ly + dy)), int(round(lx + dx))
                if not (HW <= py_ < NPX - HW and HW <= px_ < NPX - HW):
                    tr[n] = dict(n=n, dir=S[n]["dir"], ok=False, why="left the frame (predicted)",
                                 y=py_, x=px_, t=float(S[n]["rt"][int(np.clip(py_, 0, NPX - 1))]))
                    break
                r = ncc_search(tpl, E[n], py_, px_, RAD)
                if r is None:
                    break
                y, x, sc, sc2 = r
                rs = ncc_search(ref_tpl, E[n], y, x, 0)
                ok = sc > 0.5 and sc - sc2 > 0.05
                tr[n] = dict(n=n, dir=S[n]["dir"], y=int(y), x=int(x), score=round(sc, 3), margin=round(sc - sc2, 3),
                             ref_score=round(rs[2], 3) if rs else None, pred=[py_, px_],
                             t=float(S[n]["rt"][int(np.clip(y, 0, NPX - 1))]), ok=bool(ok), why="match" if ok else "weak match")
                if ok:
                    last_n, ly, lx = n, y, x
                    tpl = E[n][y - HW:y + HW + 1, x - HW:x + HW + 1]
        feats.append(dict(id=k + 1, y0=int(y0), x0=int(x0), sign="bright (low current)" if cand[y0, x0] < 0 else "dark (high current)",
                          track=[tr[n] for n in blk if n in tr]))
    return feats, E


FEAT = {}
for name, blk, ref in (("slow", SLOW, 46), ("fast", FAST, 22)):
    feats, E_ = track_block(blk, ref, DRIFT[name])
    OFFb = {}
    for n in blk:
        sh = [(t["y"] - f["y0"], t["x"] - f["x0"]) for f in feats for t in f["track"] if t["n"] == n and t["ok"]]
        if len(sh) >= 2:
            OFFb[n] = (float(np.median([a for a, _ in sh])), float(np.median([b for _, b in sh])), len(sh))
    # per-feature velocity, direction-split (the up/down offset cancels within one direction)
    lines = []
    for f in feats:
        for dname in ("up", "down"):
            pts = [t for t in f["track"] if t["ok"] and t["dir"] == dname]
            if len(pts) >= 3:
                tt = np.array([p["t"] for p in pts]); yy = np.array([p["y"] for p in pts], float); xx = np.array([p["x"] for p in pts], float)
                cy_ = np.polyfit(tt, yy, 1); cx_ = np.polyfit(tt, xx, 1)
                ry = yy - np.polyval(cy_, tt); rx = xx - np.polyval(cx_, tt)
                lines.append(dict(feature=f["id"], dir=dname, n=len(pts), v_rows_px_s=round(float(cy_[0]), 3), v_cols_px_s=round(float(cx_[0]), 3),
                                  rms_resid_px=round(float(np.sqrt(np.mean(ry ** 2 + rx ** 2))), 2)))
    FEAT[name] = dict(feats=feats, E=E_, off=OFFb, ref=ref, lines=lines, blk=blk)
    facts[f"features_{name}"] = dict(
        reference=f"#{ref}", n=len(feats), patch_px=2 * HW + 1, search_px=RAD,
        per_feature=[dict(id=f["id"], sign=f["sign"], at=[f["y0"], f["x0"]],
                          accepted=sum(t["ok"] for t in f["track"]) - 1, tried=len(f["track"]) - 1,
                          span=[min(t["n"] for t in f["track"] if t["ok"]), max(t["n"] for t in f["track"] if t["ok"])],
                          ended=[t["why"] for t in f["track"] if not t["ok"]][:2]) for f in feats],
        per_sweep_offset={f"#{n}": [round(a, 1), round(b, 1), c] for n, (a, b, c) in OFFb.items()},
        velocity_lines=lines)
    vr = [l["v_rows_px_s"] for l in lines if l["n"] >= 4]; vc = [l["v_cols_px_s"] for l in lines if l["n"] >= 4]
    if vr:
        facts[f"features_{name}"]["median_velocity_px_s"] = [round(float(np.median(vr)), 3), round(float(np.median(vc)), 3)]
REF = FEAT["slow"]["ref"]; FEATS = FEAT["slow"]["feats"]; OFF = FEAT["slow"]["off"]; E = FEAT["slow"]["E"]

# ---------------------------------------------------------------- is vibration tied to time, to place, or to the gap?
def vib_tests(blk, off):
    out = {}
    # (a) rows vs columns: variance of vibration share along rows (time) vs along columns (fast-axis place)
    rv, cv = [], []
    for n in blk:
        v = S[n]["vib_px"].astype(float); m = S[n]["inr"]
        with np.errstate(all="ignore"):
            r = (v * m).sum(1) / m.sum(1); c = (v * m).sum(0) / m.sum(0)
        rv.append(np.nanvar(r)); cv.append(np.nanvar(c))
    out["row_profile_var"] = round(float(np.mean(rv)), 4); out["col_profile_var"] = round(float(np.mean(cv)), 4)
    # (b) vibration share by current level (does it follow the gap?)
    bins = [9.6, 32, 96, 320, 960, 3200, 30000]
    vs, nn = [], []
    for k in range(len(bins) - 1):
        a = np.concatenate([S[n]["vib_px"][(S[n]["I"] >= bins[k]) & (S[n]["I"] < bins[k + 1])] for n in blk])
        vs.append(round(float(a.mean()), 3) if a.size else None); nn.append(int(a.size))
    out["vib_share_by_current_pA"] = dict(edges_pA=[round(b * 3.125) for b in bins], share=vs, n=nn)
    # (c) place on the sample: overlap of registered vibration masks, same-direction sweep pairs,
    #     vs the same pairs with one mask shifted by a random row offset (temporal null)
    rng = np.random.default_rng(1); jac, null = [], []
    ns = [n for n in blk if n in off]
    for a_ in ns:
        for b_ in ns:
            if b_ <= a_ or S[a_]["dir"] != S[b_]["dir"]: continue
            dy, dx = off[b_][0] - off[a_][0], off[b_][1] - off[a_][1]
            A = S[a_]["vib_px"]; B = ndi.shift(S[b_]["vib_px"].astype(float), (-dy, -dx), order=0, cval=np.nan)
            M = S[a_]["inr"] & np.isfinite(B)
            if M.sum() < 3000: continue
            Bb = B > 0.5
            jac.append(((A & Bb & M).sum()) / max(((A | Bb) & M).sum(), 1))
            Bn = np.roll(Bb, int(rng.integers(40, 200)), 0)
            null.append(((A & Bn & M).sum()) / max(((A | Bn) & M).sum(), 1))
    out["registered_overlap_jaccard"] = round(float(np.mean(jac)), 3) if jac else None
    out["row_shifted_null_jaccard"] = round(float(np.mean(null)), 3) if null else None
    out["pairs"] = len(jac)
    return out


facts["vib_tests_slow"] = vib_tests(SLOW, OFF)
facts["vib_tests_fast"] = vib_tests(FAST, FEAT["fast"]["off"])

# ---------------------------------------------------------------- figures
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
BLUE, ORANGE, GREY, RED = "#2a6fdb", "#e07b1a", "#8a8f98", "#c0392b"
tz = lambda t: (np.asarray(t) - S[FIRST]["t0"])
t_back = None
for line in open(os.path.join(REPO, "TeamUpdate", "data", DAY, "session_1796430775431.jsonl"), encoding="utf-8", errors="ignore"):
    if '"MTMV -40' in line or "MTMV -40" in line:
        try:
            j = json.loads(line); tb = j.get("t") or j.get("pc_time") or j.get("time")
            if tb and S[35]["t0"] < float(tb) < S[51]["t1"]:
                t_back = float(tb); break
        except Exception:
            pass
facts["backoff_t"] = t_back

# F1 overview timeline
fig, ax = plt.subplots(4, 1, figsize=(11, 8.2), sharex=True)
ax[0].plot(tz(zt), zz, ",", color="k", alpha=.5); ax[0].set_ylabel("Z row median\n(DAC counts)")
ax[0].set_title("Approach 2 window, #17–#51: Z creep, tracking share, vibration index", loc="left")
for n in range(FIRST, LAST + 1):
    d = S[n]; ax[1].plot(tz(d["rt"]), d["inr_row"], ",", color=BLUE if n in FAST else ORANGE)
ax[1].set_ylabel("in-range share\nof each row")
for n in range(FIRST, LAST + 1):
    d = S[n]; c = np.where(d["vib_row"], RED, GREY)
    ax[2].scatter(tz(d["rt"]), d["Je"], s=1.2, c=c, lw=0)
ax[2].axhline(THR, color="k", lw=1, ls="--")
ax[2].set_yscale("log"); ax[2].set_ylabel("row jitter\n(e-folds of current)")
for n in range(FIRST, LAST + 1):
    d = S[n]; ax[3].scatter(tz(d["rt"]), d["Jz"], s=1.2, c=np.where(d["vib_row"], RED, GREY), lw=0)
ax[3].set_yscale("log"); ax[3].set_ylabel("row Z jitter\n(nm, nominal)"); ax[3].set_xlabel("seconds since #17 start (19:45:31)")
for a in ax:
    a.axvline(tz(S[35]["t0"]), color="k", lw=.8, ls=":")
    if t_back: a.axvline(tz(t_back), color=RED, lw=.8, ls=":")
ax[0].text(tz(S[35]["t0"]) + 3, ax[0].get_ylim()[1] * 0.95, "90 Hz → 10 Hz", va="top", fontsize=8)
if t_back: ax[0].text(tz(t_back) - 3, ax[0].get_ylim()[1] * 0.95, "−40 back-off", va="top", ha="right", fontsize=8, color=RED)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f1_timeline.png"), dpi=110); plt.close(fig)

# F2 contact sheet with domains (error trace; red tint = vibration, blue tint = clean in range, black = out of range)
fig, axes = plt.subplots(5, 7, figsize=(17, 12.6))
for a, n in zip(axes.flat, range(FIRST, LAST + 1)):
    d = S[n]; e = d["e_trace"]; lo, hi = np.nanpercentile(e, [2, 98]); g = np.clip((e - lo) / (hi - lo + 1e-9), 0, 1)
    g = np.nan_to_num(g); rgb = np.stack([g, g, g], -1) * 0.85
    rgb[d["vib_px"]] = rgb[d["vib_px"]] * 0.55 + np.array([0.9, 0.15, 0.1]) * 0.45
    rgb[d["clean_px"]] = rgb[d["clean_px"]] * 0.65 + np.array([0.1, 0.45, 0.95]) * 0.35
    rgb[~d["inr"]] *= 0.35
    a.imshow(rgb, interpolation="nearest"); a.axis("off")
    a.set_title(f"#{n} {'▲' if d['dir']=='up' else '▼'}  vib {d['vib_px'].sum()/max(d['inr'].sum(),1):.0%}", fontsize=9)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f2_domains.png"), dpi=70); plt.close(fig)

# F3 vibration character: row-share histogram, episodes, autocorr, spectra
fig, ax = plt.subplots(1, 4, figsize=(15, 3.4))
for name, blk, c in (("fast", FAST, BLUE), ("slow", SLOW, ORANGE)):
    share = np.concatenate([np.where(S[n]["inr"].sum(1) >= 20, S[n]["vib_px"].sum(1) / np.maximum(S[n]["inr"].sum(1), 1), np.nan) for n in blk])
    ax[0].hist(share[np.isfinite(share)], bins=20, range=(0, 1), histtype="step", color=c, lw=1.5, density=True, label=f"{name}")
    dt_row = 1 / S[blk[0]]["rate"]; dur = [b - a + dt_row for a, b in ep[name]]
    ax[1].hist(np.log10(dur), bins=25, histtype="step", color=c, lw=1.5, label=name)
    z = np.load(os.path.join(SCR, f"ac_{name}.npz")); ax[2].plot(z["lag"], z["ac"], color=c, lw=1, label=name)
    sp_ = SPEC[name]
    if sp_["Pv"] is not None:
        ax[3].loglog(sp_["f"][1:], (sp_["Pv"] / sp_["Pc"])[1:], color=c, lw=1.2, label=f"{name} ({sp_['nv']} vib / {sp_['nc']} clean rows)")
ax[0].set_xlabel("share of a row's in-range pixels flagged vibration"); ax[0].set_ylabel("density"); ax[0].legend(frameon=False)
ax[0].set_title("Rows are all-or-nothing → temporal", loc="left")
ax[1].set_xlabel("log10 episode length (s)"); ax[1].set_title("Vibration episode lengths", loc="left")
ax[2].set_xlim(0, 60); ax[2].set_xlabel("lag (s)"); ax[2].set_ylabel("autocorr of vib flag"); ax[2].set_title("Any period?", loc="left"); ax[2].legend(frameon=False)
ax[3].axhline(1, color=GREY, lw=.8); ax[3].set_xlabel("frequency along the line (Hz)"); ax[3].set_ylabel("ln I power, vib / clean rows")
ax[3].set_title("Which frequencies the vibration adds", loc="left"); ax[3].legend(frameon=False, fontsize=7)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f3_vibration.png"), dpi=110); plt.close(fig)

# F4 drift: pair shifts vs model, both blocks
fig, ax = plt.subplots(1, 2, figsize=(11, 3.8))
for k, (name, c) in enumerate((("fast", BLUE), ("slow", ORANGE))):
    R = DRIFT[name]
    for p in R["pairs"]:
        da, db = S[int(p["a"][1:])]["dir"], S[int(p["b"][1:])]["dir"]
        s = 0 if da == db else (1 if da == "down" else -1)
        mr = R["rows"]["v_px_s"] * p["dt"] + (R["rows"]["updown_px"] or 0) * s
        mc = R["cols"]["v_px_s"] * p["dt"] + (R["cols"]["updown_px"] or 0) * s
        ax[k].annotate("", (p["dx"], p["dy"]), (0, 0), arrowprops=dict(arrowstyle="->", color=c, lw=1))
        ax[k].plot(mc, mr, "x", color="k", ms=5)
        ax[k].text(p["dx"], p["dy"], f" {p['a']}→{p['b']}", fontsize=7, color=c)
    ax[k].axhline(0, color=GREY, lw=.5); ax[k].axvline(0, color=GREY, lw=.5); ax[k].invert_yaxis()
    ax[k].set_xlabel("Δ columns (px)"); ax[k].set_ylabel("Δ rows (px, down = +)")
    ax[k].set_title(f"{name}: measured pair shifts (arrows) vs fit (×)", loc="left")
    ax[k].set_aspect("equal", "datalim")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f4_drift_pairs.png"), dpi=110); plt.close(fig)

# F5 feature tracking: reference with features, trajectories
cols = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42d4f4", "#f032e6", "#9a6324"]
fig = plt.figure(figsize=(14, 4.6)); g = fig.add_gridspec(1, 3, width_ratios=[1, 1.3, 1.3])
a0 = fig.add_subplot(g[0]); e = S[REF]["e_trace"]; lo, hi = np.nanpercentile(e, [2, 98])
a0.imshow(e, cmap="inferno", vmin=lo, vmax=hi, interpolation="nearest"); a0.axis("off"); a0.set_title(f"reference #{REF} (error trace) and tracked features", loc="left")
for f, c in zip(FEATS, cols):
    a0.add_patch(plt.Rectangle((f["x0"] - HW, f["y0"] - HW), 2 * HW, 2 * HW, fill=False, ec=c, lw=1.5)); a0.text(f["x0"] - HW, f["y0"] - HW - 3, f"F{f['id']}", color=c, fontsize=9, weight="bold")
a1 = fig.add_subplot(g[1]); a2 = fig.add_subplot(g[2])
for f, c in zip(FEATS, cols):
    for dname, mk in (("up", "^"), ("down", "v")):
        pts = [t for t in f["track"] if t["ok"] and t["dir"] == dname]
        if not pts: continue
        tt = tz([p["t"] for p in pts])
        a1.plot(tt, [p["y"] - f["y0"] for p in pts], mk + "-", color=c, ms=4, lw=.8, alpha=.9)
        a2.plot(tt, [p["x"] - f["x0"] for p in pts], mk + "-", color=c, ms=4, lw=.8, alpha=.9)
for a, lab in ((a1, "Δ row vs #%d (px)" % REF), (a2, "Δ column vs #%d (px)" % REF)):
    a.set_xlabel("seconds since #17 start"); a.set_ylabel(lab); a.axhline(0, color=GREY, lw=.5)
    if t_back: a.axvline(tz(t_back), color=RED, lw=.8, ls=":")
a1.set_title("rows: ▲ and ▼ sweeps sit on two lines (up/down offset)", loc="left"); a2.set_title("columns: steady drift to the left", loc="left")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f5_features.png"), dpi=110); plt.close(fig)

# F6 feature filmstrips
fig, ax = plt.subplots(len(FEATS), len(SLOW), figsize=(len(SLOW) * 0.95, len(FEATS) * 1.05))
for r, f in enumerate(FEATS):
    tmap = {t["n"]: t for t in f["track"]}
    for c, n in enumerate(SLOW):
        a = ax[r, c]; a.set_xticks([]); a.set_yticks([])
        if n in tmap and "score" in tmap[n]:
            t = tmap[n]; y, x = t["y"], t["x"]; crop = E[n][max(y - HW, 0):y + HW + 1, max(x - HW, 0):x + HW + 1]
            a.imshow(crop, cmap="inferno", vmin=-2.5, vmax=2.5, interpolation="nearest")
            for s_ in a.spines.values(): s_.set_edgecolor(cols[r] if t["ok"] else "#bbbbbb"); s_.set_linewidth(1.6 if t["ok"] else .6)
        if r == 0: a.set_title(f"#{n}{'▲' if S[n]['dir']=='up' else '▼'}", fontsize=7)
        if c == 0: a.set_ylabel(f"F{f['id']}", color=cols[r], fontsize=9)
fig.subplots_adjust(0.02, 0.01, 0.995, 0.95, 0.05, 0.05); fig.savefig(os.path.join(OUT, "f6_filmstrip.png"), dpi=100); plt.close(fig)

# F7 spectra absolute
fig, ax = plt.subplots(1, 1, figsize=(7, 3.4))
for name, c in (("fast", BLUE), ("slow", ORANGE)):
    sp_ = SPEC[name]
    if sp_["Pv"] is None: continue
    ax.loglog(sp_["f"][1:], sp_["Pv"][1:], color=c, lw=1.3, label=f"{name}: vibration rows")
    ax.loglog(sp_["f"][1:], sp_["Pc"][1:], color=c, lw=1.0, ls="--", label=f"{name}: clean rows")
ax.set_xlabel("frequency along the line (Hz)"); ax.set_ylabel("ln I power along the line (a.u.)"); ax.legend(frameon=False, fontsize=8)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f7_spectra.png"), dpi=110); plt.close(fig)

# ---------------------------------------------------------------- 3D viewer data
# height = -Z (nm, nominal), line-levelled over in-range pixels, plane removed; NaN outside range.
DS = 2; G = NPX // DS
TWO_KAPPA = 20.5          # 1/nm, assumed (barrier ~4 eV); NOT measured on this tip
def height(n, which="z_trace", apparent=True):
    """-Z (nm, nominal), plus ln I / 2kappa when apparent (the gap change the current implies)."""
    d = S[n]; z = -d[which] * NM_Z
    if apparent:
        z = z + d["lnI"] / TWO_KAPPA
    m = d["inr"] & np.isfinite(z)
    zz_ = np.where(m, z, np.nan)
    with np.errstate(all="ignore"):
        zz_ = zz_ - np.nanmedian(zz_, 1, keepdims=True)
    yy, xx = np.nonzero(np.isfinite(zz_))
    if len(yy) > 50:
        A = np.c_[xx, yy, np.ones_like(xx)]; c, *_ = np.linalg.lstsq(A, zz_[yy, xx], rcond=None)
        Y_, X_ = np.mgrid[0:NPX, 0:NPX]; zz_ = zz_ - (c[0] * X_ + c[1] * Y_ + c[2])
    return zz_


def down(a):
    a = a[:G * DS, :G * DS].reshape(G, DS, G, DS)
    with np.errstate(all="ignore"):
        return np.nanmean(a, (1, 3))


def q8(a, lo, hi):
    v = np.clip((a - lo) / (hi - lo + 1e-12), 0, 1); out = np.round(v * 254).astype(np.uint8) + 1
    out[~np.isfinite(a)] = 0
    return base64.b64encode(out.tobytes()).decode()


frames = []
for n in range(FIRST, LAST + 1):
    d = S[n]; h = down(height(n)); e = d["lnI"].copy()
    lab = np.zeros((NPX, NPX)); lab[d["clean_px"]] = 1; lab[d["vib_px"]] = 2
    lab_d = lab[::DS, ::DS]
    hz = down(height(n, apparent=False))
    hlo, hhi = np.nanpercentile(h, [1, 99]) if np.isfinite(h).any() else (0, 1)
    zlo, zhi = np.nanpercentile(hz, [1, 99]) if np.isfinite(hz).any() else (0, 1)
    off = OFF.get(n)
    frames.append(dict(n=n, dir=d["dir"], rate=round(d["rate"], 2), t=round(float(d["t0"] - S[FIRST]["t0"]), 1),
                       inr=round(float(d["inr"].mean()), 3), vib=round(float(d["vib_px"].sum() / max(d["inr"].sum(), 1)), 3),
                       hlo=round(float(hlo), 3), hhi=round(float(hhi), 3),
                       h=q8(h, hlo, hhi), hz=q8(hz, zlo, zhi), zlo=round(float(zlo), 3), zhi=round(float(zhi), 3), e=q8(down(e), math.log(FLOOR_CT), math.log(CLIP_CT)),
                       lab=base64.b64encode(lab_d.astype(np.uint8).tobytes()).decode(),
                       off=[round(off[0] / DS, 2), round(off[1] / DS, 2)] if off else None))
# registered composite of the slow block: clean pixels only, direction-split, shifted into #REF frame
comp = {}
for dname in ("up", "down", "all"):
    acc = np.zeros((NPX, NPX)); w = np.zeros((NPX, NPX)); acce = np.zeros((NPX, NPX))
    for n, (oy, ox, _) in OFF.items():
        if dname != "all" and S[n]["dir"] != dname: continue
        h = height(n); m = S[n]["clean_px"] & np.isfinite(h)
        hs = ndi.shift(np.where(m, h, 0.0), (-oy, -ox), order=1, cval=0.0); ws = ndi.shift(m.astype(float), (-oy, -ox), order=1, cval=0.0)
        es = ndi.shift(np.where(m, S[n]["lnI"], 0.0), (-oy, -ox), order=1, cval=0.0)
        acc += hs; w += ws; acce += es
    with np.errstate(all="ignore"):
        c = np.where(w > 1.5, acc / w, np.nan); ce = np.where(w > 1.5, acce / w, np.nan)
    comp[dname] = (c, w, ce)
cd = []
for dname in ("all", "up", "down"):
    c, w, ce = comp[dname]; cdn = down(c); lo, hi = np.nanpercentile(cdn, [1, 99])
    cd.append(dict(name=f"composite of {dname} sweeps, clean px, registered to #{REF}", h=q8(cdn, lo, hi), hlo=round(float(lo), 3), hhi=round(float(hi), 3),
                   e=q8(down(ce), math.log(FLOOR_CT), math.log(CLIP_CT)),
                   cover=round(float((w > 1.5).mean()), 3)))
json.dump(dict(G=G, nm_px=NM_PX * DS, frames=frames, composites=cd, ref=REF, two_kappa=TWO_KAPPA), open(os.path.join(OUT, "..", "viewer_data.json"), "w"))
# composite 2D figure
fig, ax = plt.subplots(1, 4, figsize=(17, 4.6))
for a, dname in zip(ax[:3], ("all", "up", "down")):
    c, w, _ = comp[dname]; lo, hi = np.nanpercentile(c, [2, 98])
    a.imshow(c, cmap="cividis", vmin=lo, vmax=hi, interpolation="nearest"); a.axis("off")
    a.set_title(f"apparent height, {dname} sweeps (clean px, registered)", loc="left", fontsize=9)
cu, cdn_ = comp["up"][0], comp["down"][0]
ok = np.isfinite(cu) & np.isfinite(cdn_)
r_ud = None
for dy in range(-25, 26):
    sh = np.roll(cdn_, dy, 0); ok2 = np.isfinite(cu) & np.isfinite(sh)
    if ok2.sum() > 2000:
        r = np.corrcoef(cu[ok2], sh[ok2])[0, 1]
        if r_ud is None or r > r_ud[1]: r_ud = (dy, r)
r0 = float(np.corrcoef(cu[ok], cdn_[ok])[0, 1]) if ok.sum() > 2000 else None
facts["composite"] = dict(all_cover=cd[0]["cover"], up_cover=cd[1]["cover"], down_cover=cd[2]["cover"], two_kappa_per_nm=TWO_KAPPA, r_up_down_as_is=round(r0, 3) if r0 else None,
                          r_up_down_best_shift=dict(rows=r_ud[0], r=round(float(r_ud[1]), 3)) if r_ud else None)
e = S[REF]["e_trace"]; lo, hi = np.nanpercentile(e, [2, 98])
ax[3].imshow(e, cmap="inferno", vmin=lo, vmax=hi, interpolation="nearest"); ax[3].axis("off"); ax[3].set_title(f"error trace #{REF} (same frame)", loc="left", fontsize=9)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f8_composite.png"), dpi=110); plt.close(fig)

facts["sweeps"] = [dict(n=n, dir=S[n]["dir"], rate=round(S[n]["rate"], 1), lines=S[n]["lines"], inr=round(float(S[n]["inr"].mean()), 3),
                        lost=round(float(S[n]["lost"].mean()), 3), clip=round(float(S[n]["clip"].mean()), 3),
                        vib_share_of_inrange=round(float(S[n]["vib_px"].sum() / max(S[n]["inr"].sum(), 1)), 3),
                        clean_share_total=round(float(S[n]["clean_px"].mean()), 3)) for n in range(FIRST, LAST + 1)]
json.dump(facts, open(os.path.join(OUT, "..", "facts.json"), "w"), indent=1, default=float)
print(json.dumps({k: v for k, v in facts.items() if k not in ("sweeps", "drift")}, indent=1, default=float)[:6000])
print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "pairs"} for k, v in DRIFT.items()}, indent=1))

# ---------------------------------------------------------------- state for slices.py (scratch, gitignored)
import pickle
KEEP = ("dir", "rt", "I", "lnI", "inr", "vib_row", "vib_px", "z_trace", "rate", "t0", "t1", "lines", "clip")
pickle.dump(dict(S={n: {k: S[n][k] for k in KEEP} for n in S}, OFF_SLOW=OFF, OFF_FAST=FEAT["fast"]["off"],
                 REF_SLOW=REF, REF_FAST=FEAT["fast"]["ref"], DRIFT=DRIFT, FIRST_T0=S[FIRST]["t0"], T_BACK=t_back),
            open(os.path.join(SCR, "state.pkl"), "wb"), protocol=4)
