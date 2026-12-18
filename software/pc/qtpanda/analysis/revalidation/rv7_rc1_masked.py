"""RV7 (re-validation of RC1): is the combined height (tip(Z) - gap(current)) still no better than
the error channel on v1 frames once the journaled per-sweep setpoint and per-pixel in-range masks
are used?

Method: RC1's channels and metrics (analysis/rc1/rc1_combined.py: line-levelled, trace+retrace
folded; repeat = neighbouring same-direction sweeps, up/down = neighbours; Sep 24 phase-correlation
on the unmasked error channel, Oct 22 the v2 line-by-line drift registration), recomputed with
  * setpoint = each sweep's journaled SETP/CCON (index v6 `setpoint_lsb`), not a hand constant;
  * in-range mask per pixel with reconstruct.py's thresholds (no current: error past half-way to
    the 55-count phantom level; clipped: past half-way to the ADC rail), applied to EVERY channel
    (Z, Err, Combined on the same pixels) AFTER alignment, so masking no longer breaks alignment;
  * extra row: Sep 24 #1586-#1599 restricted to z_state == tracking sweeps (index v6).
The 'old' columns re-run RC1's own definitions on today's index, to check reproduction.
Assumptions: RC1's A5 (mean of logs ~ log of current), kappa/g/bias as RC1; positional sweep
indices remapped to the frozen day numbers (D39/D47) because the v6 index re-splits earlier
geometry stretches (position 1802 is now #1725).  Read-only: indexes built in memory.
Output: rv7.json
"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import json, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTPANDA_SETTINGS", os.path.join(os.environ.get("TEMP", HERE), "rv7_scratch.ini"))
sys.path.insert(0, os.path.join(QT, "replay")); sys.path.insert(0, QT); sys.path.insert(0, os.path.join(QT, "analysis", "rc1"))
import numpy as np
import sweep_index as SI
SI.load_or_build = lambda fp, h=None: SI.build_index(fp, h)
import sweep_player as sp
import reconstruct as RE
import rc1_combined as R

_Base = sp.DayData


class LegacyDay(_Base):
    """sweeps[n] = the sweep displayed as '#n' (RC1 and v2_core index sweeps by old number)."""
    def __init__(self, target, height=None):
        _Base.__init__(self, target, height)
        lab = {n: k for k, n in enumerate(self.numbers)}
        top = max(int(n[1:]) for n in self.numbers if n[1:].isdigit())
        sw, nums = [], []
        for n in range(top + 1):
            k = lab.get(f"#{n}", lab.get(f"#{n}a"))
            sw.append(self.sweeps[k] if k is not None else None); nums.append(f"#{n}")
        self.sweeps, self.numbers = sw, nums


sp.DayData = LegacyDay
OLD_SP = {"2026-Sep-24": 320, "2026-Oct-22": 160}


def channels(D, i, day, bias=-0.0496):
    s = D.sweeps[i][2]
    sp_new = int(s["setpoint_lsb"]); sp_old = OLD_SP[day]
    lost, clip = RE.err_levels(sp_new)
    zt, zr = R.fill_rows(D.image(i, "z_trace")[0]), R.fill_rows(D.image(i, "z_retrace")[0])
    et, er = R.fill_rows(D.image(i, "e_trace")[0]), R.fill_rows(D.image(i, "e_retrace")[0])
    lnVR = math.log(abs(bias) / R.RC)

    def comb(z, cnt):
        I = np.clip(cnt, 1e-3, None) * R.PPC
        return -z * R.G - (lnVR - np.log(I)) / (2 * R.KAPPA)
    halves = {}
    for nm, z, e in (("t", zt, et), ("r", zr, er)):
        c_old = R.counts_from_err(e, sp_old); c_new = R.counts_from_err(e, sp_new)
        m_old = (c_old > 64) & (c_old < 32000)
        m_new = ~((e > 0.5 * lost) | (e < 0.5 * clip))
        nan = lambda a, m: np.where(m, a, np.nan)
        cn = comb(z, c_new)
        halves[nm] = dict(Z=-z, Err=-e, Combined=comb(z, c_old), Combined_masked=nan(comb(z, c_old), m_old),
                          Combined_new=cn, Z_m=nan(-z, m_new), Err_m=nan(-e, m_new), Combined_m=nan(cn, m_new),
                          u_old=m_old.mean(), u_new=m_new.mean())
    out = {}
    for k in KEYS:
        a, b = R.rowlev(halves["t"][k]), R.rowlev(halves["r"][k])
        with np.errstate(all="ignore"):
            out[k] = np.nanmean(np.stack([a, b]), 0)
    out["_u_old"] = float((halves["t"]["u_old"] + halves["r"]["u_old"]) / 2)
    out["_u_new"] = float((halves["t"]["u_new"] + halves["r"]["u_new"]) / 2)
    out["_sp"] = sp_new; out["_z_state"] = s.get("z_state"); out["_label"] = D.numbers[i]
    out["_in_range_index"] = 1 - s["no_current"] - s["clipped"]
    return out


KEYS = ["Z", "Err", "Combined", "Combined_masked", "Combined_new", "Z_m", "Err_m", "Combined_m"]


def sep24(D, ids, tracking_only=False):
    ids = [i for i in ids if not D.sweeps[i][2]["partial"]
           and (not tracking_only or D.sweeps[i][2].get("z_state") == "tracking")]
    C = {i: channels(D, i, "2026-Sep-24") for i in ids}
    dirs = {i: D.sweeps[i][2]["dir"] for i in ids}
    rep = {k: [] for k in KEYS}; ud = {k: [] for k in KEYS}
    for a in ids:
        for b in ids:
            if b <= a: continue
            same = dirs[a] == dirs[b]
            if same and b != min([x for x in ids if x > a and dirs[x] == dirs[a]], default=-1): continue
            if not same and b != a + 1: continue
            dy, dx = R.shift_pc(C[a]["Err"], C[b]["Err"])
            if abs(dy) > 60 or abs(dx) > 60: continue
            for k in KEYS:
                A, B = R.overlap(C[a][k], C[b][k], dy, dx)
                (rep if same else ud)[k].append(R.corr(A, B))
    return C, rep, ud


def oct22():
    sys.path.insert(0, _os.path.join(_QT, "analysis", "oct22"))
    import v2_core as V
    C = {i: channels(V.D, i, "2026-Oct-22") for i in V.SEQ}
    Rg = {i: {k: V.register(C[i][k], i, True) for k in KEYS} for i in V.SEQ}
    rep = {k: [] for k in KEYS}; ud = {k: [] for k in KEYS}
    for a, b in zip(V.SEQ, V.SEQ[2:]):
        if V.S_(a)["dir"] != V.S_(b)["dir"] or V.RUNG[a] != V.RUNG[b]: continue
        for k in KEYS: rep[k].append(R.corr(Rg[a][k], Rg[b][k]))
    for a, b in zip(V.SEQ, V.SEQ[1:]):
        if V.RUNG[a] != V.RUNG[b]: continue
        for k in KEYS: ud[k].append(R.corr(Rg[a][k], Rg[b][k]))
    return C, rep, ud


def med(v):
    v = [x for x in v if np.isfinite(x)]
    return (round(float(np.median(v)), 3), len(v)) if v else (None, 0)


if __name__ == "__main__":
    old = json.load(open(os.path.join(QT, "analysis", "rc1", "rc1_results.json")))
    D = LegacyDay("2026-Sep-24")
    sets = [("Sep 24 #1802-#1812 (27.1 nm)", lambda: sep24(D, range(1802, 1813))),
            ("Sep 24 #1586-#1599 (24.8 nm)", lambda: sep24(D, range(1586, 1600))),
            ("Sep 24 #1586-#1599 tracking only", lambda: sep24(D, range(1586, 1600), True)),
            ("Oct 22 #20-#31 (30 nm, drift-registered)", oct22)]
    res = {}
    for name, fn in sets:
        C, rep, ud = fn()
        o = old.get(name, {})
        r = {"sweeps": {C[i]["_label"]: {"setpoint_lsb": C[i]["_sp"], "z_state": C[i]["_z_state"],
                                         "usable_old_mask": round(C[i]["_u_old"], 3), "in_range_new_mask": round(C[i]["_u_new"], 3),
                                         "in_range_index": round(C[i]["_in_range_index"], 3)} for i in sorted(C)},
             "setpoint_old_assumed": OLD_SP[name.split(" #")[0].replace("Sep 24", "2026-Sep-24").replace("Oct 22", "2026-Oct-22")],
             "usable_old_mask_median": round(float(np.median([C[i]["_u_old"] for i in C])), 3),
             "in_range_new_mask_median": round(float(np.median([C[i]["_u_new"] for i in C])), 3),
             "repeat": {k: med(rep[k]) for k in KEYS}, "updown": {k: med(ud[k]) for k in KEYS},
             "rc1_old_repeat": {k: (o["repeat"][k]["median"] if o and k in o["repeat"] else None) for k in KEYS},
             "rc1_old_updown": {k: (o["updown"][k]["median"] if o and k in o["updown"] else None) for k in KEYS}}
        res[name] = r
        print(name, "usable old %.2f new %.2f" % (r["usable_old_mask_median"], r["in_range_new_mask_median"]))
        for k in KEYS:
            print(f"   {k:16s} repeat {r['repeat'][k]}  (RC1 {r['rc1_old_repeat'][k]})   updown {r['updown'][k]}  (RC1 {r['rc1_old_updown'][k]})")
    res["_notes"] = {"Z_m/Err_m/Combined_m": "all three on the same in-range pixels (reconstruct.py thresholds), masked after alignment",
                     "Combined_new": "unmasked, journaled setpoint", "Combined/Combined_masked/Z/Err": "RC1 definitions re-run on index v6"}
    json.dump(res, open(os.path.join(HERE, "rv7.json"), "w"), indent=1)
