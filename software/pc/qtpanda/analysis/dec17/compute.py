"""Dec 17 Au(111) session, #74 to the end: per-sweep measures, the 25 kHz -> 100 kHz control-rate
fix, registration / drift / up-down offset, feature detection and tracking, repeat against a
registered composite, tilt, spatial FFT (herringbone / lattice), pickup spectra (pixel stream and
raw tap), C8 zoom-series relative scale (when present), 3D viewer data.

    set QTPANDA_DATA=<bundle>/data     (a snapshot copy; never the live day folder)
    python analysis/dec17/compute.py [FIRST] [LAST]

Writes facts.json, viewer_data.json and fig/*.png to docs/reviews/2026-12-17-dec17-au111/;
scratch in tests/_tmp/dec17/.  All lengths nominal (5 nm/V X/Y, 3 nm/V Z; nothing calibrated).
Morphology is judged on the error trace (current).
"""
import os, sys, glob, json, math, base64, datetime
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
REPO = os.path.abspath(os.path.join(QT, "..", "..", ".."))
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
import frame_logger as fl
import raw_logger
import data_paths
import quicklook as ql

DAY = "2026-Dec-17"
FIRST = int(sys.argv[1]) if len(sys.argv) > 1 else 74
LAST = int(sys.argv[2]) if len(sys.argv) > 2 else None
R = os.path.join(REPO, "docs", "reviews", "2026-12-17-dec17-au111")
OUT = os.path.join(R, "fig")
SCR = os.path.join(QT, "tests", "_tmp", "dec17")
for d in (OUT, SCR):
    os.makedirs(d, exist_ok=True)
FOLDER = os.path.join(data_paths.DATA_ROOT, DAY)
if os.path.abspath(data_paths.DATA_ROOT) == os.path.abspath(os.path.join(REPO, "TeamUpdate", "data")):
    sys.exit("refusing to run on the live data folder: set QTPANDA_DATA to a snapshot bundle's data/")
FLOOR_CT, CLIP_CT, VIB_THR = ql.FLOOR_CT, ql.CLIP_CT, ql.VIB_THR
LNF, LNC = math.log(FLOOR_CT), math.log(CLIP_CT)
NM_Z = 0.000305175781 / 16 * 3.0            # nm per 20-bit z_pos unit (nominal)
BLUE, ORANGE, GREY, RED, GREEN = "#2a6fdb", "#e07b1a", "#8a8f98", "#c0392b", "#2e8b57"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})

D = sp.DayData(DAY)
facts = {"day": DAY, "data_root_is_snapshot": True, "data_folder": os.path.relpath(FOLDER, REPO).replace("\\", "/"),
         "built": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
         "nominal": "lengths nominal: X/Y 5 nm/V, Z 3 nm/V; nothing on this piezo is calibrated"}

# ---------------------------------------------------------------- load sweeps
SIDE = {}


def sidecar(fp):
    if fp not in SIDE:
        SIDE[fp] = json.load(open(fp[:-len(".frames")] + ".json", encoding="utf-8"))
    return SIDE[fp]


def row_times(fp, s, H):
    rows, ts = [], []
    for tt, line, z, e in D.records(fp)[s["first_record"]:s["last_record"] + 1]:
        raw = line % (2 * H)
        rows.append(raw if raw < H else 2 * H - 1 - raw); ts.append(tt)
    rows, ts = np.asarray(rows, float), np.asarray(ts, float)
    if len(rows) < 3:
        return np.full(H, float(s["t_start"]))
    a, b = np.polyfit(rows, ts, 1)
    return a * np.arange(H) + b


S = {}
for i, num in enumerate(D.numbers):
    n = int(num[1:])
    if n < FIRST or (LAST is not None and n > LAST):
        continue
    fp, ix, s = D.sweeps[i]
    st = ix["settings"]; sc = sidecar(fp); fw = sc.get("fw_settings") or {}
    H = int(s.get("H") or ix["image_height"])
    d = dict(n=n, i=i, fp=fp, rec=os.path.basename(fp)[5:18], dir=s["dir"], t0=s["t_start"], t1=s["t_end"],
             lines=s["lines"], partial=bool(s.get("partial")), H=H,
             size=float(s.get("scan_size_nm") or st.get("scan_size_nm")), px=int(st.get("pixels_per_line")),
             line_rate=float(s.get("line_rate_hz") or st.get("realised_line_rate_hz")),
             dt_us=int(fw.get("dt_us") or 10), spp=int(fw.get("spp") or 19),
             sp_pa=st.get("setpoint_pa"), ki=st.get("ki"), kp=st.get("kp"),
             bias_mV=(st.get("bias_V") or 0) * 1000, setlog=rc.setlog_of(int(s.get("setpoint_lsb") or 160)))
    d["isr_khz"] = 1000.0 / d["dt_us"]
    for c in ("e_trace", "e_retrace", "z_trace", "z_retrace"):
        d[c] = np.asarray(D.image(i, c)[0], float)
    e, z = d["e_trace"], d["z_trace"]
    I = rc.linearize_err(e, d["setlog"]); d["I"] = I
    meas = np.isfinite(e); d["meas"] = meas
    d["inr"] = meas & (I >= FLOOR_CT) & (I < CLIP_CT) & (np.abs(z) < rc.MAX_Z)
    d["lnI"] = np.where(d["inr"], np.log(np.maximum(I, 1.0)), np.nan)
    Ir = rc.linearize_err(d["e_retrace"], d["setlog"])
    d["inr_r"] = np.isfinite(d["e_retrace"]) & (Ir >= FLOOR_CT) & (Ir < CLIP_CT) & (np.abs(d["z_retrace"]) < rc.MAX_Z)
    d["lnI_r"] = np.where(d["inr_r"], np.log(np.maximum(Ir, 1.0)), np.nan)
    nm_ = max(meas.sum(), 1)
    d["sh_inr"] = d["inr"].sum() / nm_; d["sh_lost"] = ((I < FLOOR_CT) & meas).sum() / nm_; d["sh_clip"] = ((I >= CLIP_CT) & meas).sum() / nm_
    J = ql.d2_rows(d["lnI"]); ok = np.isfinite(J); d["Je"] = J
    d["vib"] = float((J[ok] > VIB_THR).mean()) if ok.any() else float("nan")
    d["zmed"] = float(np.median(z[d["inr"]])) if d["inr"].any() else float("nan")
    d["head"] = (rc.MAX_Z + d["zmed"]) / rc.MAX_Z if np.isfinite(d["zmed"]) else float("nan")
    d["rt"] = row_times(fp, s, H)
    d["full"] = (not d["partial"]) and d["lines"] >= 0.95 * H
    S[n] = d
NS = sorted(S)
LASTN = NS[-1]
facts["range"] = [FIRST, LASTN]
facts["n_sweeps"] = len(NS)
REC = sorted({S[n]["rec"] for n in NS}, key=lambda r: min(S[n]["t0"] for n in NS if S[n]["rec"] == r))
facts["recordings"] = [dict(rec=r, sweeps=[f"#{n}" for n in NS if S[n]["rec"] == r],
                            isr_khz=S[[n for n in NS if S[n]["rec"] == r][0]]["isr_khz"],
                            line_rate_hz=round(S[[n for n in NS if S[n]["rec"] == r][0]]["line_rate"], 3),
                            size_nm=S[[n for n in NS if S[n]["rec"] == r][0]]["size"]) for r in REC]

# blocks: same recording & geometry
BLK = {}
for n in NS:
    BLK.setdefault((S[n]["rec"], S[n]["size"]), []).append(n)
for k, v in BLK.items():
    for n in v:
        S[n]["blk"] = k

# Z creep per block (row medians, DAC counts/s)
for k, v in BLK.items():
    ts, zs = [], []
    for n in v:
        with np.errstate(all="ignore"):
            zr = np.nanmedian(np.where(S[n]["inr"], S[n]["z_trace"], np.nan), 1) / 16
        ts.append(S[n]["rt"]); zs.append(zr)
    t = np.concatenate(ts); zz = np.concatenate(zs); m = np.isfinite(zz)
    if m.sum() > 20:
        a, b = np.polyfit(t[m] - t[m].min(), zz[m], 1)
        for n in v:
            S[n]["creep_blk"] = float(a)
    for j, n in enumerate(v):
        if j == 0 or not np.isfinite(S[n]["zmed"]) or not np.isfinite(S[v[j - 1]]["zmed"]):
            S[n]["dzds"] = float("nan")
        else:
            S[n]["dzds"] = (S[n]["zmed"] - S[v[j - 1]]["zmed"]) / max(S[n]["t0"] - S[v[j - 1]]["t0"], 1e-3) / 16

# tilt: plane fit to ln I and Z over in-range pixels (per nm nominal: 256 px = field)
for n in NS:
    d = S[n]; m = d["inr"]
    yy, xx = np.nonzero(m)
    if len(yy) > 500:
        A = np.c_[xx, yy, np.ones_like(xx)]
        ce, *_ = np.linalg.lstsq(A, d["lnI"][yy, xx], rcond=None)
        cz, *_ = np.linalg.lstsq(A, d["z_trace"][yy, xx], rcond=None)
        px_nm = d["size"] / d["H"]
        d["tilt_e"] = (ce[0] / px_nm, ce[1] / px_nm)              # e-folds per nm (X, Y)
        d["tilt_z"] = (cz[0] / 16 / px_nm, cz[1] / 16 / px_nm)    # DAC counts per nm
        Y_, X_ = np.mgrid[0:d["H"], 0:d["H"]]
        d["lnI_flat"] = d["lnI"] - (ce[0] * X_ + ce[1] * Y_ + ce[2])
    else:
        d["tilt_e"] = d["tilt_z"] = (float("nan"), float("nan"))
        d["lnI_flat"] = d["lnI"] - np.nanmedian(d["lnI"]) if m.any() else d["lnI"]

# ---------------------------------------------------------------- registration, composite, drift
def bp(n):
    return ql.bandpass(S[n]["lnI"])


def shift_img(a, dy, dx, fill=np.nan):
    return ndi.shift(a, (dy, dx), order=0, cval=fill)


def masked_r(a, ma, b, mb):
    m = ma & mb & np.isfinite(a) & np.isfinite(b)
    if m.sum() < 500:
        return float("nan")
    return float(np.corrcoef(a[m], b[m])[0, 1])


MAIN = max(BLK, key=lambda k: (S[BLK[k][0]]["isr_khz"], S[BLK[k][0]]["size"] == 30.0, len(BLK[k]), BLK[k][0]))
# main frame: the FIRST 100 kHz 30 nm block (#90 on: the rate-fix comparison at the same spot;
# later 30 nm blocks are short C8/ladder legs); reference = its best full sweep
cand = [k for k in BLK if S[BLK[k][0]]["isr_khz"] > 50 and S[BLK[k][0]]["size"] == 30.0
        and sum(1 for n in BLK[k] if S[n]["full"]) >= 3]
MAIN = min(cand, key=lambda k: BLK[k][0]) if cand else MAIN
mainN = [n for n in BLK[MAIN] if S[n]["full"]]
REF = max(mainN, key=lambda n: S[n]["sh_inr"])
facts["frame"] = dict(block=f"{MAIN[0]} ({S[REF]['isr_khz']:.0f} kHz, {MAIN[1]:.0f} nm)", reference=f"#{REF}")
B = {n: bp(n) for n in NS}
same30 = [n for n in NS if S[n]["size"] == S[REF]["size"]]


def reg_to(n, img, msk):
    dy, dx, r = ql.register(img, msk, B[n], S[n]["inr"])
    return dy, dx, r


# pass 1: against the reference sweep
OFF = {}
for n in same30:
    if S[n]["sh_inr"] < 0.25:
        continue
    dy, dx, r = reg_to(n, B[REF], S[REF]["inr"])
    OFF[n] = (dy, dx, r)


def composite(ns, off):
    acc = np.zeros((256, 256)); w = np.zeros((256, 256))
    for n in ns:
        if n not in off:
            continue
        dy, dx = off[n][0], off[n][1]
        a = shift_img(np.where(S[n]["inr"], B[n], np.nan), -dy, -dx)
        ok = np.isfinite(a)
        acc[ok] += a[ok]; w[ok] += 1
    with np.errstate(all="ignore"):
        c = np.where(w >= 1.5, acc / np.maximum(w, 1), np.nan)
    return c, w


# pass 2: against the composite of the main block (minus self), all 30 nm sweeps
for it in range(2):
    comp, wc = composite([n for n in mainN if n in OFF and OFF[n][2] > 0.15], OFF)
    newoff = {}
    for n in same30:
        if S[n]["sh_inr"] < 0.25:
            continue
        others = [m for m in mainN if m != n and m in OFF and OFF[m][2] > 0.15]
        c_, w_ = composite(others, OFF)
        cm = np.isfinite(c_)
        dy, dx, r = ql.register(np.nan_to_num(c_), cm, B[n], S[n]["inr"])
        newoff[n] = (dy, dx, r)
    OFF = newoff
# leave-one-out repeat: registered vs unregistered, plus far-offset control
LOO = []
for n in same30:
    if n not in OFF:
        continue
    others = [m for m in mainN if m != n and m in OFF and OFF[m][2] > 0.15]
    c_, w_ = composite(others, OFF)
    dy, dx, _ = OFF[n]
    bn = np.where(S[n]["inr"], B[n], np.nan)
    r_reg = masked_r(c_, np.isfinite(c_), shift_img(bn, -dy, -dx), np.ones_like(S[n]["inr"]))
    r_raw = masked_r(c_, np.isfinite(c_), bn, np.ones_like(S[n]["inr"]))
    r_far = masked_r(c_, np.isfinite(c_), shift_img(bn, -dy + 60, -dx + 80), np.ones_like(S[n]["inr"]))
    LOO.append(dict(n=n, dir=S[n]["dir"], isr=S[n]["isr_khz"], dy=dy, dx=dx, r_reg=r_reg, r_raw=r_raw, r_far=r_far, in_comp=n in mainN))
    S[n]["off"] = (dy, dx); S[n]["r_reg"] = r_reg; S[n]["r_raw"] = r_raw
facts["repeat"] = [dict(n=f"#{x['n']}", dir=x["dir"], isr_khz=x["isr"], shift_rows=x["dy"], shift_cols=x["dx"],
                        r_registered=round(x["r_reg"], 3) if np.isfinite(x["r_reg"]) else None,
                        r_unregistered=round(x["r_raw"], 3) if np.isfinite(x["r_raw"]) else None,
                        r_far_control=round(x["r_far"], 3) if np.isfinite(x["r_far"]) else None,
                        composite_member=x["in_comp"]) for x in LOO]

# drift fit per block: offset = v * (t - t0) + u * [down] + c, per axis, sweeps with r_reg >= 0.2
DRIFT = {}
for k, v in BLK.items():
    pts = [n for n in v if n in OFF and np.isfinite(S[n].get("r_reg", np.nan)) and S[n]["r_reg"] >= 0.2 and S[n]["full"]]
    if len(pts) < 3:
        continue
    t = np.array([S[n]["rt"][128] for n in pts]); t = t - t.min()
    dn = np.array([1.0 if S[n]["dir"] == "down" else 0.0 for n in pts])
    res = {"sweeps": [f"#{n}" for n in pts]}
    for ax_, j in (("rows", 0), ("cols", 1)):
        y = np.array([OFF[n][j] for n in pts], float)
        X = np.c_[t, dn, np.ones_like(t)] if 0 < dn.sum() < len(dn) else np.c_[t, np.ones_like(t)]
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        rr = y - X @ coef; dof = max(len(y) - X.shape[1], 1)
        cov = np.linalg.pinv(X.T @ X) * (rr @ rr / dof); se = np.sqrt(np.abs(np.diag(cov)))
        res[ax_] = dict(v_px_s=round(float(coef[0]), 3), v_se=round(float(se[0]), 3),
                        updown_px=round(float(coef[1]), 2) if X.shape[1] == 3 else None,
                        updown_se=round(float(se[1]), 2) if X.shape[1] == 3 else None,
                        rms_px=round(float(np.sqrt(np.mean(rr ** 2))), 2))
    px_nm = k[1] / 256
    res["speed_px_s"] = round(math.hypot(res["rows"]["v_px_s"], res["cols"]["v_px_s"]), 3)
    res["speed_nm_s_nominal"] = round(res["speed_px_s"] * px_nm, 4)
    res["isr_khz"] = S[v[0]]["isr_khz"]; res["size_nm"] = k[1]
    DRIFT[f"{k[0]} {k[1]:.0f} nm"] = res
facts["drift"] = DRIFT

# ---------------------------------------------------------------- features on the main composite
comp, wc = composite([n for n in mainN if n in OFF], OFF)
compf = np.nan_to_num(comp)
sm = ndi.gaussian_filter(compf, 2.0)
z_ = sm / (np.nanstd(sm[np.isfinite(comp)]) + 1e-9)
HWf = 16
mag = np.abs(z_)
pk = (mag == ndi.maximum_filter(mag, 31)) & (mag > 1.2) & np.isfinite(comp) & (wc >= 2)
py, px_ = np.nonzero(pk)
keep = sorted([(y, x) for y, x in zip(py, px_) if HWf + 2 <= y < 256 - HWf - 2 and HWf + 2 <= x < 256 - HWf - 2],
              key=lambda p: -mag[p])[:10]
lab, _ = ndi.label(np.abs(z_) > 0.6)
FEATS = []
E = {n: (lambda a: (a - np.nanmean(a)) / (np.nanstd(a) + 1e-9))(np.nan_to_num(ndi.gaussian_filter(np.nan_to_num(B[n]), 1.0)))
     for n in same30}


def ncc(tpl, img, cy, cx, rad):
    h = tpl.shape[0] // 2; t = tpl - tpl.mean(); tn = np.sqrt((t * t).sum()) + 1e-9
    sc = np.full((2 * rad + 1, 2 * rad + 1), np.nan)
    for dy in range(-rad, rad + 1):
        y = cy + dy
        if y - h < 0 or y + h + 1 > 256: continue
        for dx in range(-rad, rad + 1):
            x = cx + dx
            if x - h < 0 or x + h + 1 > 256: continue
            w = img[y - h:y + h + 1, x - h:x + h + 1]; w = w - w.mean()
            sc[dy + rad, dx + rad] = float((w * t).sum() / (np.sqrt((w * w).sum()) * tn + 1e-9))
    if not np.isfinite(sc).any():
        return None
    by, bx = np.unravel_index(np.nanargmax(sc), sc.shape); best = sc[by, bx]
    s2 = sc.copy(); s2[max(by - 5, 0):by + 6, max(bx - 5, 0):bx + 6] = np.nan
    return cy + by - rad, cx + bx - rad, float(best), float(np.nanmax(s2)) if np.isfinite(s2).any() else -1.0


tplC = (compf - compf.mean()) / (compf.std() + 1e-9)
for k_, (y0, x0) in enumerate(keep):
    # extent: connected region around the peak above half its value, inside a 61 px window
    wy0, wx0 = max(y0 - 30, 0), max(x0 - 30, 0)
    win = z_[wy0:y0 + 31, wx0:x0 + 31] * np.sign(z_[y0, x0])
    l2, _ = ndi.label(win > 0.5 * abs(z_[y0, x0]))
    L = l2[y0 - wy0, x0 - wx0]
    ys, xs = np.nonzero(l2 == L)
    area = int(len(ys))
    ext = (int(ys.max() - ys.min() + 1), int(xs.max() - xs.min() + 1))
    tpl = tplC[y0 - HWf:y0 + HWf + 1, x0 - HWf:x0 + HWf + 1]
    track = []
    for n in same30:
        if n not in OFF:
            continue
        dy, dx = OFF[n][0], OFF[n][1]
        cy, cx = int(round(y0 + dy)), int(round(x0 + dx))
        if not (HWf <= cy < 256 - HWf and HWf <= cx < 256 - HWf):
            track.append(dict(n=n, ok=False, why="outside the field")); continue
        r_ = ncc(tpl, E[n], cy, cx, 6)
        if r_ is None:
            track.append(dict(n=n, ok=False, why="no overlap")); continue
        y, x, sc_, sc2 = r_
        ok_ = sc_ > 0.45 and sc_ - sc2 > 0.03
        track.append(dict(n=n, y=int(y), x=int(x), dy_res=int(y - cy), dx_res=int(x - cx), score=round(sc_, 3),
                          margin=round(sc_ - sc2, 3), ok=bool(ok_), why="match" if ok_ else "weak"))
    FEATS.append(dict(id=f"F{k_ + 1}", y=int(y0), x=int(x0), sign="high current" if z_[y0, x0] > 0 else "low current",
                      strength_sd=round(float(mag[y0, x0]), 2), area_px=area, extent_rows_cols=ext,
                      extent_nm_nominal=[round(ext[0] * 30 / 256, 2), round(ext[1] * 30 / 256, 2)],
                      track=track, n_ok=sum(t["ok"] for t in track), n_tried=len(track),
                      n_ok_25k=sum(t["ok"] for t in track if S[t["n"]]["isr_khz"] < 50),
                      n_tried_25k=sum(1 for t in track if S[t["n"]]["isr_khz"] < 50)))
facts["features"] = [{k: v for k, v in f.items() if k != "track"} for f in FEATS]
facts["features_method"] = ("peaks of |DoG(1,10 px) ln I| on the registered 100 kHz composite (Gaussian 2 px, >1.2 SD, "
                            "31 px exclusion), patch 33x33 px NCC in every 30 nm sweep at the registered position +-6 px; "
                            "match = score > 0.45 and margin > 0.03 over the next-best peak")

# ---------------------------------------------------------------- rate-fix before / after
def agg(ns):
    ns = [n for n in ns if S[n]["full"]]
    if not ns:
        return None
    f = lambda k: round(float(np.nanmean([S[n][k] for n in ns])), 3)
    out = dict(sweeps=f"#{ns[0]}-#{ns[-1]}", n=len(ns), inr=f("sh_inr"), lost=f("sh_lost"), clip=f("sh_clip"), vib=f("vib"),
               r_registered=round(float(np.nanmean([S[n].get("r_reg", np.nan) for n in ns])), 3))
    je = np.concatenate([S[n]["Je"][np.isfinite(S[n]["Je"])] for n in ns])
    out["row_jitter_median_efolds"] = round(float(np.median(je)), 3) if je.size else None
    return out


pre = [n for n in NS if S[n]["isr_khz"] < 50 and S[n]["size"] == 30.0]
post = [n for n in NS if S[n]["isr_khz"] > 50 and S[n]["size"] == 30.0 and S[n]["rec"] == MAIN[0]]
facts["rate_fix"] = dict(before_all=agg(pre), before_settled=agg(pre[-6:]), after=agg(post),
                         before_line_rate_hz=round(S[pre[0]]["line_rate"], 3) if pre else None,
                         after_line_rate_hz=round(S[post[0]]["line_rate"], 3) if post else None,
                         before_spp=S[pre[0]]["spp"] if pre else None, after_spp=S[post[0]]["spp"] if post else None)
# continuity across the fix: last pre sweep vs first post sweep of the same direction
cont = []
for dname in ("up", "down"):
    a = [n for n in pre if S[n]["dir"] == dname and S[n]["full"]]
    b = [n for n in post if S[n]["dir"] == dname and S[n]["full"]]
    if a and b and a[-1] in OFF and b[0] in OFF:
        cont.append(dict(dir=dname, a=f"#{a[-1]}", b=f"#{b[0]}", dt_s=round(S[b[0]]["t0"] - S[a[-1]]["t0"], 1),
                         d_rows=OFF[b[0]][0] - OFF[a[-1]][0], d_cols=OFF[b[0]][1] - OFF[a[-1]][1],
                         r_a_vs_post_composite=round(S[a[-1]].get("r_reg", float("nan")), 3)))
facts["rate_fix"]["continuity"] = cont

# ---------------------------------------------------------------- spatial FFT (cycles per field = per 30 nm nominal)
def fft_block(ns):
    P = []
    for n in ns:
        d = S[n]
        if not d["full"] or d["sh_inr"] < 0.5:
            continue
        a = d["lnI_flat"].copy(); m = np.isfinite(a)
        a[~m] = 0.0; a = np.where(m, a - a[m].mean(), 0.0)
        a = a - np.where(m, np.nanmean(np.where(m, a, np.nan), 1, keepdims=True), 0)    # line levelling
        a = np.nan_to_num(a)
        w = np.outer(np.hanning(256), np.hanning(256))
        P.append(np.abs(np.fft.fftshift(np.fft.fft2(a * w))) ** 2)
    return np.mean(P, 0) if P else None, len(P)


ky = np.arange(-128, 128)[:, None]; kx = np.arange(-128, 128)[None, :]
KR = np.hypot(ky, kx)


def peaks2d(P, kmin=3, kmax=127, n=8):
    Q = P.copy(); Q[128, :] = 0; Q[:, 128] = 0; Q[(KR < kmin) | (KR > kmax)] = 0
    rad = np.round(KR).astype(int)
    prof = ndi.median(P, rad, index=np.arange(0, 182))
    rel = Q / np.maximum(prof[np.clip(rad, 0, 181)], 1e-30)
    lm = (rel == ndi.maximum_filter(rel, 5)) & (rel > 0)
    ys, xs = np.nonzero(lm & (ky >= 0) | (lm & (ky == 0) & (kx > 0)))
    out = sorted([(float(rel[y, x]), int(y - 128), int(x - 128)) for y, x in zip(ys, xs) if y - 128 >= 0], reverse=True)[:n]
    return out, prof


FFT = {}
for k, v in BLK.items():
    if k[1] != 30.0:
        continue
    P, cnt = fft_block(v)
    if P is None:
        continue
    pk_, prof = peaks2d(P)
    lab_ = f"{S[v[0]]['isr_khz']:.0f} kHz ({S[v[0]]['line_rate']:.2f} lines/s)"
    FFT[lab_] = dict(P=P, prof=prof, n=cnt, peaks=pk_, tp=S[v[0]]["spp"] * S[v[0]]["dt_us"] * 1e-6,
                     T=1 / S[v[0]]["line_rate"], isr=S[v[0]]["isr_khz"])
facts["fft"] = {}
HERR, LAT = 30 / 6.3, 30 / 0.288          # cycles per 30 nm field, nominal


def rel_map(F_):
    rad = np.round(KR).astype(int)
    return F_["P"] / np.maximum(F_["prof"][np.clip(rad, 0, 181)], 1e-30)


RELS = {lab_: rel_map(F_) for lab_, F_ in FFT.items()}
labs = list(FFT)
for lab_, F_ in FFT.items():
    other = [l for l in labs if l != lab_]
    pk_list = []
    # strongest off-axis peaks (|kx| > 3 and |ky| > 3: neither pure row stripes nor pure column stripes)
    KY, KX = np.broadcast_to(ky, KR.shape), np.broadcast_to(kx, KR.shape)
    Q = RELS[lab_].copy(); Q[(np.abs(KY) <= 3) | (np.abs(KX) <= 3) | (KR < 3)] = 0; Q[KY < 0] = 0
    lm = (Q == ndi.maximum_filter(Q, 5)) & (Q > 0)
    ys, xs = np.nonzero(lm)
    offax = sorted([(float(Q[y, x]), int(y - 128), int(x - 128)) for y, x in zip(ys, xs)], reverse=True)[:8]
    for a, b, c in offax:
        same = {o: round(float(RELS[o][max(b + 128 - 1, 0):b + 130, max(c + 128 - 1, 0):c + 130].max()), 1) for o in other}
        pk_list.append(dict(rel=round(a, 1), ky=b, kx=c, period_nm_nominal=round(30 / math.hypot(b, c), 2), same_k_other_rate=same))
    rowstripe = [(round(a, 1), b, c) for a, b, c in F_["peaks"] if abs(c) <= 3]
    facts["fft"][lab_] = dict(sweeps=F_["n"], strongest_peaks_all=[dict(rel=round(a, 1), ky=b, kx=c) for a, b, c in F_["peaks"]],
                              row_stripe_peaks_kx_le_3=len(rowstripe), off_axis_peaks=pk_list,
                              radial_profile_at_herringbone_k4_6=[round(float(v), 1) for v in np.log10(F_["prof"][3:8])],
                              lattice_needs_ky=104, rows_nyquist=128)


def pickup_k(f, tp, T):
    """Image wave-vector (ky, kx) in cycles/field where a pickup at f Hz lands, trace image."""
    kxv = f * 256 * tp
    kyv = ((f * T + 0.5) % 1.0 - 0.5) * 256
    kxv = (kxv + 128) % 256 - 128
    return kyv, kxv


# ---------------------------------------------------------------- pickup: pixel-stream time spectra per block
def pixel_stream(fp, n_lines=None):
    fw = sidecar(fp)["fw_settings"]; spp = int(fw["spp"]); dt = int(fw["dt_us"]) * 1e-6
    xs = []
    for k, r in enumerate(fl.read_records(fp)):
        if r["fmt"] != 2 or r["crc_bad"]:
            continue
        xs.append((r["sum_adc"] / spp).astype(float))
        if n_lines and k >= n_lines:
            break
    x = np.concatenate(xs); x = x - x.mean()
    return x, spp * dt


def welch(x, fs, N):
    if len(x) < N:
        N = 1 << int(math.log2(len(x)))
    segs = [x[i:i + N] * np.hanning(N) for i in range(0, len(x) - N + 1, N // 2)]
    P = np.mean([np.abs(np.fft.rfft(s)) ** 2 for s in segs], 0)
    return np.fft.rfftfreq(N, 1 / fs), P


def snr_at(f, P, fr, w=3):
    i = int(np.argmin(abs(f - fr)))
    pk = P[max(0, i - w):i + w + 1].max()
    fl_ = np.median(np.r_[P[max(1, i - 150):max(1, i - 8)], P[i + 8:i + 150]])
    return float(pk / fl_)


def top_peaks(f, P, fmax=160, n=12):
    out = []
    for k in np.where((f > 1) & (f < fmax))[0][2:-2]:
        if P[k] == P[k - 2:k + 3].max():
            fl_ = np.median(P[max(1, k - 100):k + 100])
            a, b, c = np.log(P[k - 1:k + 2]); dd = 0.5 * (a - c) / (a - 2 * b + c)
            out.append((float(P[k] / fl_), float(f[k] + dd * (f[1] - f[0]))))
    return sorted(out, reverse=True)[:n]


def nearest_line(fr, lr):
    k = max(1, round(fr / lr)); return k, fr - k * lr


SPEC = {}
for r in REC:
    fp = [S[n]["fp"] for n in NS if S[n]["rec"] == r][0]
    x, tp = pixel_stream(fp)
    ticks = [rr["tick"] for rr in fl.read_records(fp) if rr["fmt"] == 2]
    fw = sidecar(fp)["fw_settings"]
    lr = 1.0 / (float(np.median(np.diff(np.array(ticks, np.int64)))) * int(fw["dt_us"]) * 1e-6)
    f, P = welch(x, 1 / tp, 1 << 17)
    SPEC[r] = dict(f=f, P=P, line_rate=lr, isr=S[[n for n in NS if S[n]["rec"] == r][0]]["isr_khz"])
facts["pickup_pixel_stream"] = {}
for r, sp_ in SPEC.items():
    f, P, lr = sp_["f"], sp_["P"], sp_["line_rate"]
    pk_ = top_peaks(f, P)
    on_line = [abs(nearest_line(fr, lr)[1]) < 2 * (f[1] - f[0]) for _, fr in pk_]
    # open-air pickups, checked only where they are not on a line-rate harmonic
    chk = {}
    for name, fr in (("open-air comb 12.335 Hz", 12.3355), ("open-air comb 24.67 Hz", 24.671), ("mains 60 Hz", 60.0), ("mains 180 Hz", 180.0)):
        k, dfr = nearest_line(fr, lr)
        chk[name] = dict(x_over_floor=round(snr_at(f, P, fr, 1), 1),
                         separable_from_line_harmonic=abs(dfr) > 4 * (f[1] - f[0]), nearest_line_harmonic=f"{k}x = {k * lr:.3f} Hz")
    facts["pickup_pixel_stream"][r] = dict(isr_khz=sp_["isr"], line_rate_hz=round(lr, 4), bin_hz=round(float(f[1]), 4),
                                           top_peaks=[dict(hz=round(fr, 3), x_over_floor=round(a), over_line_rate=round(fr / lr, 3)) for a, fr in pk_],
                                           top_peaks_on_line_harmonics=f"{sum(on_line)}/{len(on_line)}", open_air_pickups=chk)
    sp_["line_rate"] = lr

RAWS = {}
for name in sorted(os.listdir(FOLDER)):
    if not (name.startswith("raw_") and name.endswith(".raw")):
        continue
    meta = json.load(open(os.path.join(FOLDER, name[:-4] + ".json"), encoding="utf-8"))
    decim = int(meta.get("meta", {}).get("decim") or 1)
    t_lo, t_hi = S[NS[0]]["t0"], S[NS[-1]]["t1"]
    # true ISR during each block comes from the scans, not the raw sidecar (the sidecar records the GUI's 100 kHz)
    segs, run, last = {}, [], None
    for t, seq, t0_, drop, smp in raw_logger.read_blocks(os.path.join(FOLDER, name)):
        if t < t_lo - 2 or t > t_hi + 2:
            run, last = [], None; continue
        isr = None
        for n in NS:
            if S[n]["t0"] - 1 <= t <= S[n]["t1"] + 1:
                isr = S[n]["isr_khz"]; break
        if isr is None:
            run, last = [], None; continue
        key = isr
        if last is None or seq != ((last[0] + 1) & 0xFFFF) or drop != last[1] or key != last[2]:
            run = []
        last = (seq, drop, key)
        run.append(smp["adc"].astype(float))
        tot = sum(len(a) for a in run)
        N = 1 << 16
        if tot >= N:
            x = np.concatenate(run)[:N]; x = x - x.mean()
            segs.setdefault(key, []).append(np.abs(np.fft.rfft(x * np.hanning(N))) ** 2)
            run = []
    for isr, L in segs.items():
        fs = isr * 1000 / decim
        RAWS[f"{name[4:17]} @ {isr:.0f} kHz ISR, decim {decim}"] = dict(f=np.fft.rfftfreq(1 << 16, 1 / fs), P=np.mean(L, 0), n=len(L), fs=fs)
facts["pickup_raw"] = {}
for k, v in RAWS.items():
    f, P, fs = v["f"], v["P"], v["fs"]
    a18 = abs(((18005.0 + fs / 2) % fs) - fs / 2)
    isr = 25.0 if "@ 25 kHz" in k else 100.0
    lr = [sp_["line_rate"] for sp_ in SPEC.values() if abs(sp_["isr"] - isr) < 1][0]
    pk_ = top_peaks(f, P, fmax=200)
    v["line_rate"] = lr
    facts["pickup_raw"][k] = dict(segments=v["n"], fs_hz=fs, seg_s=round((1 << 16) / fs, 2), line_rate_hz=round(lr, 4),
                                  top_peaks=[dict(hz=round(fr, 2), x_over_floor=round(a), over_line_rate=round(fr / lr, 3)) for a, fr in pk_],
                                  open_air_12_335=dict(x=round(snr_at(f, P, 12.3355, 1), 1),
                                                       separable=abs(12.3355 - round(12.3355 / lr) * lr) > 4 * f[1]),
                                  mains_60=dict(x=round(snr_at(f, P, 60.0, 1), 1), separable=abs(60 - round(60 / lr) * lr) > 4 * f[1]),
                                  alias_18kHz_at_hz=round(a18, 1), alias_18kHz=round(snr_at(f, P, a18, 6), 1),
                                  note="the raw sidecar records 100 kHz; the true sample rate in the 25 kHz block is 25 kHz / decim")

# ---------------------------------------------------------------- C8 zoom series (relative scale)
sizes = sorted({S[n]["size"] for n in NS})
facts["zoom"] = dict(sizes_present=sizes, status="pending refresh" if len(sizes) < 2 else "analysed")
if len(sizes) >= 2:
    # Only the C8 series (journal notes "C8 start" .. "C8 end"), time-adjacent size steps, same direction.
    # Score = true NCC (OpenCV TM_CCOEFF_NORMED: locally normalised); control = the same template rotated
    # 180 deg (same statistics, wrong geometry). A scale counts only if real - control >= 0.10.
    import cv2

    def match_template(img, tpl):
        return cv2.matchTemplate(img.astype(np.float32), np.ascontiguousarray(tpl, np.float32), cv2.TM_CCOEFF_NORMED)
    c8 = []
    for jf in sorted(glob.glob(os.path.join(FOLDER, "session_*.jsonl"))):
        for ln in open(jf, encoding="utf-8"):
            try:
                rj = json.loads(ln)
            except ValueError:
                continue
            tx = (rj.get("data") or {}).get("text", "")
            if rj.get("type") == "note" and tx.startswith(("C8 start", "C8 end")):
                c8.append((rj["t"], tx[:6]))
    t_a = min((t for t, k in c8 if k == "C8 sta"), default=None)
    t_b = max((t for t, k in c8 if k == "C8 end"), default=None)
    seq = [n for n in NS if S[n]["full"] and t_a is not None and t_a <= S[n]["t0"] <= (t_b or 9e18)]
    facts["zoom"]["c8_window"] = [t_a, t_b]
    facts["zoom"]["c8_sweeps"] = [f"#{n} {S[n]['size']:g} nm {S[n]['dir']}" for n in seq]

    def prep(n):
        im = np.nan_to_num(S[n]["lnI"] - np.nanmedian(S[n]["lnI"]))
        im = im - ndi.uniform_filter(im, 64)                        # remove tilt / slow background
        return ndi.gaussian_filter(im, 1.5)

    res = []
    for i, n in enumerate(seq):
        sz = S[n]["size"]
        # the nearest-in-time larger field, same direction, adjacent in the series
        nbr = [m for m in seq if S[m]["size"] > sz and S[m]["dir"] == S[n]["dir"]
               and abs(S[m]["t0"] - S[n]["t0"]) < 120]
        if not nbr:
            continue
        m = min(nbr, key=lambda m: (S[m]["size"], abs(S[m]["t0"] - S[n]["t0"])))
        big = S[m]["size"]
        A = prep(m)
        T0 = prep(n)
        best, ctrl = None, -1.0
        for sx in np.linspace(0.7, 1.4, 15):
            for sy in np.linspace(0.7, 1.4, 15):
                zy, zx = sz / big * sy, sz / big * sx
                t = ndi.zoom(T0, (zy, zx), order=1)
                if min(t.shape) < 16 or t.shape[0] >= A.shape[0] or t.shape[1] >= A.shape[1]:
                    continue
                c = match_template(A, t)
                k = np.unravel_index(np.argmax(c), c.shape)
                if best is None or c[k] > best[0]:
                    best = (float(c[k]), sx, sy, k, t.shape)
        if best is None:
            continue
        zy, zx = sz / big * best[2], sz / big * best[1]
        ctrl = float(match_template(A, ndi.zoom(T0[::-1, ::-1], (zy, zx), order=1)).max())
        res.append(dict(small=f"#{n}", big=f"#{m}", dir=S[n]["dir"], small_nm=sz, big_nm=big,
                        ncc=round(best[0], 3), ncc_control_rot180=round(ctrl, 3),
                        accepted=bool(best[0] - ctrl >= 0.10),
                        scale_x_measured_over_commanded=round(best[1], 3),
                        scale_y_measured_over_commanded=round(best[2], 3),
                        at_rows_cols=[int(best[3][0]), int(best[3][1])], template_px=list(best[4])))
    facts["zoom"]["pairs"] = res
    facts["zoom"]["method"] = ("C8 sweeps only; each small field vs the nearest-in-time larger field of the same direction; "
                               "tilt removed (64 px box), 1.5 px smoothing; NCC (OpenCV TM_CCOEFF_NORMED) over scale 0.7-1.4 "
                               "per axis; control = template rotated 180 deg at the best scale; accepted if NCC - control >= 0.10")

# ---------------------------------------------------------------- figures
t0 = S[NS[0]]["t0"]
tz = lambda t: (np.asarray(t) - t0)
t_fix = min(S[n]["t0"] for n in post) if post else None
blk_col = lambda n: BLUE if S[n]["isr_khz"] > 50 else ORANGE
mark = lambda n: "▲" if S[n]["dir"] == "up" else "▼"

# F1 timeline
fig, ax = plt.subplots(4, 1, figsize=(11, 8.6), sharex=True)
for n in NS:
    d = S[n]
    with np.errstate(all="ignore"):
        zr = np.nanmedian(np.where(d["inr"], d["z_trace"], np.nan), 1) / 16
    ax[0].plot(tz(d["rt"]), zr, ",", color=blk_col(n))
    ax[1].plot(tz(d["rt"]), d["inr"].mean(1), ",", color=blk_col(n))
    ax[2].scatter(tz(d["rt"]), d["Je"], s=1.2, c=np.where(d["Je"] > VIB_THR, RED, GREY), lw=0)
    ax[3].plot(tz(d["rt"]), np.where(d["meas"], (d["I"] >= CLIP_CT), np.nan).mean(1), ",", color=RED)
    ax[3].plot(tz(d["rt"]), np.where(d["meas"], (d["I"] < FLOOR_CT), np.nan).mean(1), ",", color=GREY)
    ax[1].text(tz(d["t0"]), 1.02, f"#{n}", fontsize=6, rotation=90, va="bottom")
ax[0].set_ylabel("Z row median\n(16-bit DAC counts)")
ax[0].set_title(f"#{NS[0]}–#{NS[-1]}: Z, in-range share, row jitter, clipped / lost  (orange 25 kHz loop, blue 100 kHz)", loc="left")
ax[1].set_ylabel("in-range share\nof each row"); ax[1].set_ylim(0, 1.15)
ax[2].axhline(VIB_THR, color="k", lw=1, ls="--"); ax[2].set_yscale("log"); ax[2].set_ylabel("row jitter\n(e-folds of current)")
ax[3].set_ylabel("share per row\nred clipped, grey lost"); ax[3].set_xlabel(f"seconds since #{NS[0]} start ({datetime.datetime.fromtimestamp(t0):%H:%M:%S})")
for a in ax:
    if t_fix: a.axvline(tz(t_fix) - 20, color="k", lw=.8, ls=":")
if t_fix: ax[0].text(tz(t_fix) - 18, ax[0].get_ylim()[1], "SETD 10: 25 → 100 kHz", va="top", fontsize=8)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f1_timeline.png"), dpi=110); plt.close(fig)

# F2 contact sheet (error trace, player convention dark = high current; dim = out of range)
ncol = 7; nrow = int(math.ceil(len(NS) / ncol))
fig, axes = plt.subplots(nrow, ncol, figsize=(ncol * 2.4, nrow * 2.6))
for a in np.ravel(axes): a.axis("off")
for a, n in zip(np.ravel(axes), NS):
    d = S[n]; e = -d["e_trace"]; lo, hi = np.nanpercentile(e, [2, 98]); g = np.nan_to_num(np.clip((e - lo) / (hi - lo + 1e-9), 0, 1))
    rgb = plt.cm.inferno(g)[..., :3]; rgb[~d["inr"]] *= 0.3
    a.imshow(rgb, interpolation="nearest")
    a.set_title(f"#{n}{mark(n)} {d['isr_khz']:.0f}k {d['size']:.0f}nm  in {d['sh_inr']:.0%}", fontsize=8, color=blk_col(n))
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f2_contact.png"), dpi=75); plt.close(fig)

# F3 rate fix
rf = facts["rate_fix"]
fig, ax = plt.subplots(1, 3, figsize=(14, 4), gridspec_kw=dict(width_ratios=[1.2, 1, 1]))
keys = [("inr", "in range"), ("lost", "lost < 30 pA"), ("clip", "clipped ≥ 94 nA"), ("vib", "vibration rows")]
xs = np.arange(len(keys)); wdt = 0.27
for j, (lab_, c) in enumerate((("before_all", "#f2b27a"), ("before_settled", ORANGE), ("after", BLUE))):
    if rf.get(lab_):
        ax[0].bar(xs + (j - 1) * wdt, [rf[lab_][k] for k, _ in keys], wdt, color=c, label=f"{lab_.replace('_', ' ')} {rf[lab_]['sweeps']}")
ax[0].set_xticks(xs); ax[0].set_xticklabels([l for _, l in keys]); ax[0].set_ylabel("share"); ax[0].legend(frameon=False, fontsize=8)
ax[0].set_title("Same spot, same settings: 25 kHz vs 100 kHz loop", loc="left")
pa = [n for n in pre if S[n]["full"]]; pb = [n for n in post if S[n]["full"]]
for a, n, ttl in ((ax[1], pa[-1] if pa else None, "before (25 kHz)"), (ax[2], pb[0] if pb else None, "after (100 kHz)")):
    if n is None: a.axis("off"); continue
    d = S[n]; e = -d["e_trace"]; lo, hi = np.nanpercentile(e, [2, 98]); g = np.nan_to_num(np.clip((e - lo) / (hi - lo + 1e-9), 0, 1))
    rgb = plt.cm.inferno(g)[..., :3]; rgb[~d["inr"]] = rgb[~d["inr"]] * 0.25 + np.array([0.1, 0.3, 0.8]) * 0.35
    a.imshow(rgb, interpolation="nearest"); a.axis("off"); a.set_title(f"{ttl}: #{n}{mark(n)}, in range {d['sh_inr']:.0%} (blue = out of range)", loc="left", fontsize=9)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f3_ratefix.png"), dpi=110); plt.close(fig)

# F4 registration offsets vs time
fig, ax = plt.subplots(1, 2, figsize=(12, 3.8))
for j, axn in enumerate(("rows", "cols")):
    for n in same30:
        if n not in OFF: continue
        ok_ = np.isfinite(S[n].get("r_reg", np.nan)) and S[n]["r_reg"] >= 0.2
        ax[j].plot(tz(S[n]["rt"][128]), OFF[n][j], "^" if S[n]["dir"] == "up" else "v", color=blk_col(n), alpha=1 if ok_ else .3, ms=7)
        ax[j].text(tz(S[n]["rt"][128]), OFF[n][j], f" {n}", fontsize=6)
    for k, v in DRIFT.items():
        pts = [int(s_[1:]) for s_ in v["sweeps"]]
        tt = np.array([S[n]["rt"][128] for n in pts]); tl = np.linspace(tt.min(), tt.max(), 2)
        yy = np.array([OFF[n][j] for n in pts]); dn = np.array([S[n]["dir"] == "down" for n in pts])
        vv = v[axn]["v_px_s"]; c0 = np.mean(yy[~dn] - vv * (tt[~dn] - tt.min())) if (~dn).any() else np.mean(yy - vv * (tt - tt.min()))
        ax[j].plot(tz(tl), c0 + vv * (tl - tt.min()), color=GREY, lw=1)
    ax[j].set_xlabel(f"seconds since #{NS[0]}"); ax[j].set_ylabel(f"shift vs reference #{REF} ({axn}, px)")
    ax[j].set_title(f"{axn}: ▲ up, ▼ down; faded = r < 0.2", loc="left")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f4_offsets.png"), dpi=110); plt.close(fig)

# F5 features on composite + filmstrip
cols = plt.cm.tab10(np.arange(10))
fig = plt.figure(figsize=(15, 5.2)); g = fig.add_gridspec(1, 2, width_ratios=[1, 1.6])
a0 = fig.add_subplot(g[0]); lo, hi = np.nanpercentile(comp, [2, 98])
a0.imshow(comp, cmap="inferno", vmin=lo, vmax=hi, interpolation="nearest"); a0.axis("off")
a0.set_title(f"registered composite, 100 kHz sweeps ({len([n for n in mainN if n in OFF])}), band-passed ln I (bright = high current)", loc="left", fontsize=9)
for f, c in zip(FEATS, cols):
    a0.add_patch(plt.Rectangle((f["x"] - HWf, f["y"] - HWf), 2 * HWf, 2 * HWf, fill=False, ec=c, lw=1.4))
    a0.text(f["x"] - HWf, f["y"] - HWf - 2, f["id"], color=c, fontsize=8, weight="bold")
a1 = fig.add_subplot(g[1])
names = [f["id"] for f in FEATS]; nn_ = [n for n in same30 if n in OFF]
M = np.full((len(FEATS), len(nn_)), np.nan)
for r_, f in enumerate(FEATS):
    tm = {t["n"]: t for t in f["track"]}
    for c_, n in enumerate(nn_):
        if n in tm and "score" in tm[n]:
            M[r_, c_] = tm[n]["score"]
im = a1.imshow(M, cmap="viridis", vmin=0, vmax=1, aspect="auto")
for r_, f in enumerate(FEATS):
    tm = {t["n"]: t for t in f["track"]}
    for c_, n in enumerate(nn_):
        if n in tm and tm[n].get("ok"):
            a1.text(c_, r_, "✓", ha="center", va="center", color="w", fontsize=8)
a1.set_yticks(range(len(FEATS))); a1.set_yticklabels(names)
a1.set_xticks(range(len(nn_))); a1.set_xticklabels([f"#{n}{mark(n)}" for n in nn_], rotation=90, fontsize=7)
for lbl, n in zip(a1.get_xticklabels(), nn_): lbl.set_color(blk_col(n))
a1.set_title("NCC match score of each feature in each sweep (✓ = accepted). Orange = 25 kHz sweeps, blue = 100 kHz", loc="left", fontsize=9)
fig.colorbar(im, ax=a1, fraction=.025)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f5_features.png"), dpi=110); plt.close(fig)

# F6 repeat (leave-one-out)
fig, a = plt.subplots(figsize=(11, 3.4))
xx_ = np.arange(len(LOO))
a.bar(xx_, [x["r_reg"] if np.isfinite(x["r_reg"]) else 0 for x in LOO], color=[blk_col(x["n"]) for x in LOO], label="registered")
a.plot(xx_, [x["r_raw"] for x in LOO], "o", color=GREY, label="not registered (shift 0)")
a.plot(xx_, [x["r_far"] for x in LOO], "x", color="k", label="far-offset control")
a.set_xticks(xx_); a.set_xticklabels([f"#{x['n']}{mark(x['n'])}" for x in LOO], rotation=90, fontsize=7)
a.set_ylabel("r vs composite of the other 100 kHz sweeps"); a.legend(frameon=False, fontsize=8); a.axhline(0, color=GREY, lw=.5)
a.set_title("Feature-scale repeat (band-pass 1–10 px ln I): each sweep against the registered composite of the others", loc="left")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f6_repeat.png"), dpi=110); plt.close(fig)

# F7 tilt
fig, ax = plt.subplots(1, 2, figsize=(12, 3.4))
for n in NS:
    ax[0].plot(tz(S[n]["t0"]), S[n]["tilt_e"][0], "o", color=blk_col(n)); ax[0].plot(tz(S[n]["t0"]), S[n]["tilt_e"][1], "s", color=blk_col(n), mfc="none")
    ax[1].plot(tz(S[n]["t0"]), S[n]["tilt_z"][0], "o", color=blk_col(n)); ax[1].plot(tz(S[n]["t0"]), S[n]["tilt_z"][1], "s", color=blk_col(n), mfc="none")
ax[0].set_ylabel("ln I slope (e-folds per nm, nominal)"); ax[1].set_ylabel("Z slope (DAC counts per nm, nominal)")
for a in ax: a.axhline(0, color=GREY, lw=.5); a.set_xlabel(f"seconds since #{NS[0]}")
ax[0].set_title("current gradient: ● along X (fast), □ along Y (slow)", loc="left"); ax[1].set_title("Z plane: ● X, □ Y", loc="left")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f7_tilt.png"), dpi=110); plt.close(fig)

# F8 spatial FFT with predicted pickup positions and Au(111) rings
fig, ax = plt.subplots(1, len(FFT) + 1, figsize=(5.2 * (len(FFT) + 1), 4.8))
ax = np.atleast_1d(ax)
for a, (lab_, F_) in zip(ax, FFT.items()):
    a.imshow(np.log10(F_["P"] + 1e-9), cmap="magma", extent=[-128, 128, 128, -128])
    for rr, c in ((HERR, "#7fffd4"), (LAT, "#7fffd4")):
        a.add_patch(plt.Circle((0, 0), rr, fill=False, ec=c, lw=.8, ls="--"))
    for k_ in range(1, 7):
        for f0, mk, c in ((12.3355, "o", "#00e5ff"), (60.0, "s", "#ffffff")):
            kyv, kxv = pickup_k(k_ * f0, F_["tp"], F_["T"])
            a.plot([kxv, -kxv], [kyv, -kyv], mk, mfc="none", mec=c, ms=7)
    a.set_title(f"{lab_}, {F_['n']} sweeps\n○ open-air 12.335 Hz comb, □ 60 Hz (where they would land); dashed: 6.3 nm, 0.288 nm", fontsize=8, loc="left")
    a.set_xlabel("kx (cycles per 30 nm field)"); a.set_ylabel("ky")
al = ax[-1]
for lab_, F_ in FFT.items():
    al.semilogy(np.arange(len(F_["prof"])), F_["prof"], label=lab_)
al.axvline(HERR, color=GREY, ls="--", lw=.8); al.axvline(LAT, color=GREY, ls="--", lw=.8)
al.text(HERR, al.get_ylim()[1], " 6.3 nm", fontsize=7, va="top"); al.text(LAT, al.get_ylim()[1], " 0.288 nm", fontsize=7, va="top")
al.set_xlabel("|k| (cycles per field)"); al.set_ylabel("radial median power"); al.legend(frameon=False, fontsize=8)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f8_fft.png"), dpi=100); plt.close(fig)

# F9 pickup spectra
fig, ax = plt.subplots(2, 1, figsize=(12, 7))
for r, sp_ in SPEC.items():
    ax[0].semilogy(sp_["f"], sp_["P"], lw=.7, color=BLUE if sp_["isr"] > 50 else ORANGE, label=f"{r} {sp_['isr']:.0f} kHz, {sp_['line_rate']:.2f} lines/s")
    for k_ in range(1, 7):
        ax[0].axvline(k_ * sp_["line_rate"], color=BLUE if sp_["isr"] > 50 else ORANGE, lw=.5, ls=":")
ax[0].set_xlim(0, 160); ax[0].set_xlabel("Hz (pixel stream, tunnelling)"); ax[0].legend(frameon=False, fontsize=8)
ax[0].set_title("Current per pixel as a time series: dotted = harmonics of that recording's own line rate", loc="left")
for k, v in RAWS.items():
    ax[1].semilogy(v["f"], v["P"], lw=.6, label=k)
ax[1].set_xlim(0, 200); ax[1].set_xlabel("Hz (raw tap ADC)"); ax[1].legend(frameon=False, fontsize=8)
for k_ in range(1, 7): ax[1].axvline(k_ * 12.3355, color=RED, lw=.5, ls=":")
ax[1].set_title("Raw tap during tunnelling; red dotted = open-air comb 12.335 Hz × k", loc="left")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f9_pickup.png"), dpi=100); plt.close(fig)

# F10 composites, up / down / all and the 25 kHz settled composite in the same frame
def comp_of(ns):
    return composite([n for n in ns if n in OFF and OFF[n][2] > 0.15], OFF)[0]


cmp_imgs = [("100 kHz, all", comp_of(mainN)), ("100 kHz, ▲ only", comp_of([n for n in mainN if S[n]["dir"] == "up"])),
            ("100 kHz, ▼ only", comp_of([n for n in mainN if S[n]["dir"] == "down"])),
            ("25 kHz settled, same frame", comp_of([n for n in pre[-6:]]))]
fig, ax = plt.subplots(1, 4, figsize=(17, 4.4))
for a, (t_, c) in zip(ax, cmp_imgs):
    if np.isfinite(c).any():
        lo, hi = np.nanpercentile(c, [2, 98]); a.imshow(c, cmap="inferno", vmin=lo, vmax=hi, interpolation="nearest")
    a.axis("off"); a.set_title(t_, loc="left", fontsize=9)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "f10_composites.png"), dpi=100); plt.close(fig)
cu, cd_ = cmp_imgs[1][1], cmp_imgs[2][1]
facts["composite_up_vs_down_r"] = masked_r(cu, np.isfinite(cu), cd_, np.isfinite(cd_))
c25 = cmp_imgs[3][1]
facts["composite_25k_vs_100k_r"] = masked_r(c25, np.isfinite(c25), cmp_imgs[0][1], np.isfinite(cmp_imgs[0][1]))

# ---------------------------------------------------------------- per-sweep table
facts["sweeps"] = []
for n in NS:
    d = S[n]
    facts["sweeps"].append(dict(n=f"#{n}", time=datetime.datetime.fromtimestamp(d["t0"]).strftime("%H:%M:%S"), dir=d["dir"],
                                partial=d["partial"], lines=d["lines"], rec=d["rec"], size_nm=d["size"], isr_khz=d["isr_khz"], spp=d["spp"],
                                line_rate_hz=round(d["line_rate"], 2), setpoint_pa=d["sp_pa"], ki=d["ki"], kp=d["kp"], bias_mV=round(d["bias_mV"], 1),
                                inr=round(d["sh_inr"], 3), lost=round(d["sh_lost"], 3), clip=round(d["sh_clip"], 3),
                                vib=round(d["vib"], 3) if np.isfinite(d["vib"]) else None,
                                zmed=round(d["zmed"]) if np.isfinite(d["zmed"]) else None, head=round(d["head"], 3) if np.isfinite(d["head"]) else None,
                                dZ_counts_s=round(d["dzds"], 1) if np.isfinite(d.get("dzds", np.nan)) else None,
                                tilt_efolds_per_nm=[round(v, 3) for v in d["tilt_e"]], tilt_z_counts_per_nm=[round(v, 1) for v in d["tilt_z"]],
                                shift=list(OFF[n][:2]) if n in OFF else None,
                                r_registered=round(d["r_reg"], 3) if np.isfinite(d.get("r_reg", np.nan)) else None,
                                r_unregistered=round(d["r_raw"], 3) if np.isfinite(d.get("r_raw", np.nan)) else None))
facts["creep_counts_s_per_block"] = {f"{k[0]} {k[1]:.0f} nm": round(S[v[0]].get("creep_blk", float("nan")), 1) for k, v in BLK.items()}

# ---------------------------------------------------------------- 3D viewer data (Dec 4 viewer format, G = 128)
G = 128


def down(a):
    a = np.asarray(a, float)[:256, :256].reshape(G, 2, G, 2)
    with np.errstate(all="ignore"):
        return np.nanmean(a, (1, 3))


def q8(a, lo_, hi_):
    v = np.clip((a - lo_) / (hi_ - lo_ + 1e-12), 0, 1); o = np.round(v * 254).astype(np.uint8) + 1
    o[~np.isfinite(a)] = 0
    return base64.b64encode(o.tobytes()).decode()


def zheight(n):
    d = S[n]; z = np.where(d["inr"], -d["z_trace"] * NM_Z, np.nan)
    with np.errstate(all="ignore"):
        z = z - np.nanmedian(z, 1, keepdims=True)
    return z


frames = []
for n in NS:
    d = S[n]
    if d["sh_inr"] < 0.15:
        continue
    er = down(np.where(d["inr"], d["lnI"], np.nan))
    hz = down(zheight(n)); zlo, zhi = (np.nanpercentile(hz, [1, 99]) if np.isfinite(hz).any() else (0, 1))
    lab_ = np.zeros((256, 256)); lab_[d["inr"]] = 1; lab_[d["inr"] & np.repeat((d["Je"] > VIB_THR)[:, None], 256, 1)] = 2
    off = S[n].get("off")
    frames.append(dict(n=n, dir=d["dir"], rate=round(d["line_rate"], 2), t=round(float(d["t0"] - t0), 1),
                       inr=round(float(d["sh_inr"]), 3), vib=round(float(d["vib"]) if np.isfinite(d["vib"]) else 0, 3),
                       h=q8(hz, zlo, zhi), hlo=round(float(zlo), 3), hhi=round(float(zhi), 3), hz=q8(hz, zlo, zhi), zlo=round(float(zlo), 3), zhi=round(float(zhi), 3),
                       e=q8(er, LNF, LNC), er=q8(er, LNF, LNC), lab=base64.b64encode(lab_[::2, ::2].astype(np.uint8).tobytes()).decode(),
                       off=[round(off[0] / 2, 2), round(off[1] / 2, 2)] if off else None))
cds = []
for t_, c in cmp_imgs[:3]:
    if not np.isfinite(c).any():
        continue
    cdn = down(c); lo, hi = np.nanpercentile(cdn, [1, 99])
    cds.append(dict(name=f"registered composite, {t_} (all sweeps)" if "all" in t_ else f"registered composite, {t_}",
                    h=q8(cdn, lo, hi), hlo=0.0, hhi=round((LNC - LNF) / 20.5, 3), e=q8(cdn, lo, hi), er=q8(cdn, lo, hi), cover=round(float(np.isfinite(c).mean()), 3)))
json.dump(dict(G=G, nm_px=30 / G, frames=frames, composites=cds, ref=REF, two_kappa=20.5, er_range=[LNF, LNC]),
          open(os.path.join(R, "viewer_data.json"), "w"))

json.dump(facts, open(os.path.join(R, "facts.json"), "w", encoding="utf-8"), indent=1, default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))
print(json.dumps({k: facts[k] for k in ("range", "recordings", "frame", "rate_fix", "drift", "fft", "pickup_pixel_stream", "pickup_raw", "zoom",
                                        "composite_up_vs_down_r", "composite_25k_vs_100k_r")}, indent=1, default=str))
print("features:", [(f["id"], f["sign"], f["strength_sd"], f["extent_nm_nominal"], f"{f['n_ok']}/{f['n_tried']}", f"25k {f['n_ok_25k']}/{f['n_tried_25k']}") for f in facts["features"]])
print("repeat:", [(x["n"], x["r_registered"], x["r_unregistered"], x["r_far_control"]) for x in facts["repeat"]])
