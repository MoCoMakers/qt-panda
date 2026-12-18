"""RV8 (re-validation): are the Sep 24 horizontal streaks explained better by the in-range share
per sweep (saturated, relay-like regime driving the integrated error) than by loop lag?

Method: every complete Sep 24 sweep (index v6 in memory; non-tracking states subsampled).  Streak
statistic = sysid catalogue2's anisotropy: fold (trace+retrace)/2, plane + line levelled, mean
squared row-to-row difference / mean squared in-row difference (the codified form of the Oct 1
"row-to-row ~40x in-row" diagnosis, whose own script is not in the repo).  Also catalogue2's lag
share (trace-retrace variance share) and a per-pixel split: anisotropy of the error channel on
pixel pairs that are both in range vs pairs that include a no-current / clipped pixel
(reconstruct.py thresholds, journaled setpoint).  Loop-lag proxy = tail length in px
~ pixel rate / KIGA = line_rate * px_per_line / KIGA (tau ~ 1/KIGA).  KIGA from the journaled KIGA
commands in force at sweep start (sidecar `ki` if none).  Spearman correlations, partial Spearman
(rank residuals) and rank-regression R^2 for lag-only vs in-range-only vs both.
Assumptions: v1 error-channel thresholds (no per-tick counts); one KIGA per sweep; rows
slip-corrected (player default).  Read-only.  Output: rv8.json
"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import glob, json, os, sys
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTPANDA_SETTINGS", os.path.join(os.environ.get("TEMP", HERE), "rv8_scratch.ini"))
sys.path.insert(0, os.path.join(QT, "replay")); sys.path.insert(0, QT)
import numpy as np
from scipy.stats import spearmanr, rankdata
import sweep_index as SI
SI.load_or_build = lambda fp, h=None: SI.build_index(fp, h)
import sweep_player as sp
import reconstruct as RE

DAY = (data_paths.DATA_ROOT + "/2026-Sep-24")
OTHER_MAX = 120

kiga = []
for jp in sorted(glob.glob(DAY + "/session_*.jsonl")):
    for ln in open(jp, errors="replace"):
        try: r = json.loads(ln)
        except ValueError: continue
        if r.get("type") == "command" and str(r.get("data", {}).get("cmd", "")).startswith("KIGA"):
            try: kiga.append((r["t"], float(r["data"]["cmd"].split()[1])))
            except (IndexError, ValueError): pass
kiga.sort()


def k_at(t, fallback):
    v = None
    for tt, kk in kiga:
        if tt <= t: v = kk
        else: break
    return v if v is not None else fallback


def plane(a):
    m = np.isfinite(a)
    yy, xx = np.nonzero(m)
    c, *_ = np.linalg.lstsq(np.c_[np.ones(len(xx)), xx, yy], a[m], rcond=None)
    Y, X = np.indices(a.shape)
    return a - (c[0] + c[1] * X + c[2] * Y)


def metrics(a, b):
    L = (a - b) / 2.0; L = L - np.nanmean(L, axis=1, keepdims=True)
    S = plane((a + b) / 2.0); S = S - np.nanmean(S, axis=1, keepdims=True)
    vL, vS = np.nanvar(L), np.nanvar(S)
    dr, dc = np.diff(S, axis=0) ** 2, np.diff(S, axis=1) ** 2
    return (S, dr, dc, float(np.nanmean(dr) / np.nanmean(dc)) if np.nanmean(dc) > 0 else None,
            float(vL / (vL + vS)) if vL + vS > 0 else None)


def sweep_row(D, i):
    s = D.sweeps[i][2]; st = (D.sweeps[i][1].get("settings") or {})
    im = {c: D.image(i, c)[0].astype(float) for c in ("z_trace", "z_retrace", "e_trace", "e_retrace")}
    if np.isnan(im["e_trace"]).mean() > 0.3: return None
    _, _, _, az, lz = metrics(im["z_trace"], im["z_retrace"])
    S, dr, dc, ae, le = metrics(im["e_trace"], im["e_retrace"])
    lost, clip = RE.err_levels(s["setpoint_lsb"])
    ok = np.ones_like(S, bool)
    for e in (im["e_trace"], im["e_retrace"]):
        ok &= ~((e > 0.5 * lost) | (e < 0.5 * clip)) & np.isfinite(e)
    okr, okc = ok[1:] & ok[:-1], ok[:, 1:] & ok[:, :-1]
    def ratio(mr, mc):
        if mr.sum() < 200 or mc.sum() < 200: return None
        return float(np.nanmean(dr[mr]) / np.nanmean(dc[mc]))
    dur = s["t_end"] - s["t_start"]
    lr = s.get("line_rate_hz") or ((s["lines"] - 1) / dur if dur > 0 else None)
    px = 2 * S.shape[1]
    k = k_at(s["t_start"], st.get("ki"))
    return {"sweep": D.numbers[i], "dir": s["dir"], "z_state": s.get("z_state"), "setpoint_lsb": s["setpoint_lsb"],
            "in_range": 1 - s["no_current"] - s["clipped"], "no_current": s["no_current"], "clipped": s["clipped"],
            "kiga": k, "line_rate": lr, "px_per_line": px, "scan_nm": s.get("scan_size_nm"),
            "lag_px_proxy": (lr * px / k) if (lr and k) else None,
            "aniso_z": az, "aniso_e": ae, "lag_share_z": lz, "lag_share_e": le,
            "aniso_e_inrange": ratio(okr, okc), "aniso_e_outrange": ratio(~okr, ~okc)}


def spear(rows, x, y):
    p = [(r[x], r[y]) for r in rows if r.get(x) is not None and r.get(y) is not None
         and np.isfinite(r[x]) and np.isfinite(r[y])]
    if len(p) < 10: return None
    rho, pv = spearmanr(*zip(*p))
    return {"rho": round(float(rho), 3), "p": float(pv), "n": len(p)}


def rank_r2(rows, y, xs):
    rr = [r for r in rows if all(r.get(k) is not None and np.isfinite(r[k]) for k in xs + [y])]
    if len(rr) < 20: return None
    Y = rankdata([r[y] for r in rr]); X = np.c_[np.ones(len(rr)), *[rankdata([r[k] for r in rr]) for k in xs]]
    c, *_ = np.linalg.lstsq(X, Y, rcond=None); res = Y - X @ c
    return {"r2": round(float(1 - res.var() / Y.var()), 3), "n": len(rr)}


def partial(rows, x, y, ctrl):
    rr = [r for r in rows if all(r.get(k) is not None and np.isfinite(r[k]) for k in [x, y] + ctrl)]
    if len(rr) < 20: return None
    C = np.c_[np.ones(len(rr)), *[rankdata([r[k] for r in rr]) for k in ctrl]]
    res = lambda v: v - C @ np.linalg.lstsq(C, v, rcond=None)[0]
    a, b = res(rankdata([r[x] for r in rr])), res(rankdata([r[y] for r in rr]))
    return {"rho": round(float(np.corrcoef(a, b)[0, 1]), 3), "n": len(rr), "controls": ctrl}


if __name__ == "__main__":
    D = sp.DayData(DAY)
    full = [i for i, (_, _, s) in enumerate(D.sweeps) if not s["partial"]]
    by = {}
    for i in full: by.setdefault(D.sweeps[i][2].get("z_state"), []).append(i)
    pick = []
    for st, ids in by.items():
        pick += ids if st == "tracking" else ids[:: max(1, len(ids) // OTHER_MAX)][:OTHER_MAX]
    rows = []
    for n, i in enumerate(sorted(pick)):
        try:
            r = sweep_row(D, i)
        except Exception as ex:          # noqa: BLE001 (report and continue)
            r = None; print("skip", D.numbers[i], ex)
        if r: rows.append(r)
        if n % 200 == 0: print(n, len(pick), flush=True)
    trk = [r for r in rows if r["z_state"] == "tracking"]
    out = {"n_full_sweeps": len(full), "z_state_census_full": dict(Counter(D.sweeps[i][2].get("z_state") for i in full)),
           "n_analysed": len(rows), "n_tracking": len(trk),
           "kiga_values_tracking": dict(Counter(r["kiga"] for r in trk)),
           "line_rate_bins_tracking": dict(Counter(int(round(r["line_rate"] or 0)) for r in trk)),
           "by_z_state": {}, "spearman_tracking": {}, "partial_tracking": {}, "rank_r2_tracking": {}}
    for st in sorted({r["z_state"] for r in rows}):
        g = [r for r in rows if r["z_state"] == st]
        md = lambda k: (round(float(np.nanmedian([r[k] for r in g if r[k] is not None])), 3)
                        if any(r[k] is not None for r in g) else None)
        out["by_z_state"][st] = {"n": len(g), **{k: md(k) for k in ("aniso_z", "aniso_e", "lag_share_z", "in_range",
                                                                    "aniso_e_inrange", "aniso_e_outrange")}}
    for y in ("aniso_z", "aniso_e"):
        out["spearman_tracking"][y] = {x: spear(trk, x, y) for x in
                                       ("in_range", "no_current", "clipped", "kiga", "line_rate", "lag_px_proxy", "lag_share_z", "scan_nm")}
        out["partial_tracking"][y] = {"in_range|lag": partial(trk, "in_range", y, ["line_rate", "kiga"]),
                                      "lag_px_proxy|in_range": partial(trk, "lag_px_proxy", y, ["in_range"]),
                                      "line_rate|in_range,kiga": partial(trk, "line_rate", y, ["in_range", "kiga"]),
                                      "in_range|line_rate,scan_nm,px": partial(trk, "in_range", y, ["line_rate", "scan_nm", "px_per_line"]),
                                      "lag_px_proxy|in_range,scan_nm": partial(trk, "lag_px_proxy", y, ["in_range", "scan_nm"])}
        out["rank_r2_tracking"][y] = {"lag (line_rate, kiga)": rank_r2(trk, y, ["line_rate", "kiga"]),
                                      "in_range only": rank_r2(trk, y, ["in_range"]),
                                      "no_current + clipped": rank_r2(trk, y, ["no_current", "clipped"]),
                                      "both": rank_r2(trk, y, ["line_rate", "kiga", "in_range"])}
    inr = [(r["aniso_e_inrange"], r["aniso_e_outrange"]) for r in trk if r["aniso_e_inrange"] and r["aniso_e_outrange"]]
    out["pixel_split_tracking"] = {"n": len(inr), "median_aniso_e_inrange_pairs": round(float(np.median([a for a, _ in inr])), 3) if inr else None,
                                   "median_aniso_e_outrange_pairs": round(float(np.median([b for _, b in inr])), 3) if inr else None,
                                   "share_sweeps_out_gt_in": round(float(np.mean([b > a for a, b in inr])), 3) if inr else None}
    out["rows"] = rows
    json.dump(out, open(os.path.join(HERE, "rv8.json"), "w"), indent=1, default=float)
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1, default=float))
