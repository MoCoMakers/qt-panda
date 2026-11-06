"""Oct 29: (1) is any of the up/down match spatial?  (2) does the current carry scan pickup that
depends on which axis is fast (Y-fast cross-hatch frames look 'loud')?

Part 1  per row band: same band (same place) vs other bands and flipped bands (other places), so a
        match that survives a whole frame of path is told apart from chance.
Part 2  mean current per pixel from the raw ADC sums (sum_adc / n_valid), trace vs retrace, X-fast vs
        Y-fast frames, for the air scan at 0 V (18:44, nothing but pickup and offset can reach the
        preamp) and the CC cross-hatch (19:48), plus Z level per frame.
    python pickup.py
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan_audit as SA                          # noqa: E402

R = SA.R
PA_PER_LSB = 0.0003125 * 1e-8 * 1e12             # adc 0.3125 mV/LSB, preamp 1e-8 A/V -> 3.125 pA
res = {}

# ----------------------------------------------------------------------------- part 1
d = SA.SP.DayData(SA.FOLDER)
num2i = {d.number(i): i for i in range(len(d.sweeps))}
cal = (d.sweeps[0][1].get("settings") or {}).get("updown_cal") or {}
opts = R.RunOptions(peaks_bright=True, drift_dx=cal.get("dx", 0), drift_dy=cal.get("dy", 0))
cache = {}


def I(n):
    if n not in cache:
        cache[n] = SA.Img(d, num2i[n], opts)
    return cache[n]


def lines_of(im):
    return im.z if im.fast_axis == 1 else im.z.T


def ncc(a, b, ms=8):
    ma, mb = np.isfinite(a), np.isfinite(b)
    return SA.masked_ncc(np.nan_to_num(a), ma, np.nan_to_num(b), mb, ms, min_frac=0.1)[0]


P1 = []
for a, b in (("#94", "#95"), ("#103", "#104"), ("#104", "#105"), ("#113", "#114"), ("#111", "#112"),
             ("#97", "#98"), ("#100", "#101"), ("#109", "#110")):
    if a not in num2i or b not in num2i:
        continue
    A, B = lines_of(I(a)), lines_of(I(b))
    H = A.shape[0]
    q = H // 4
    rows = []
    for k in range(4):
        sa = A[k * q:(k + 1) * q]
        same = ncc(sa, B[k * q:(k + 1) * q])
        others = [ncc(sa, B[j * q:(j + 1) * q]) for j in range(4) if j != k]
        flips = [ncc(sa, B[k * q:(k + 1) * q][:, ::-1]), ncc(sa, B[k * q:(k + 1) * q][::-1])]
        null = [v for v in others + flips if v > -1]
        rows.append({"band": k, "same_place": round(same, 3),
                     "other_places_mean": round(float(np.mean(null)), 3) if null else None,
                     "other_places_max": round(float(np.max(null)), 3) if null else None})
    P1.append({"pair": f"{a}/{b}", "bands": rows})
res["part1"] = P1

# ----------------------------------------------------------------------------- part 2
def frame_currents(fname, label):
    fp = os.path.join(SA.FOLDER, fname)
    recs = list(SA.frame_logger.read_records(fp))
    out = {}
    for r in recs:
        if r.get("crc_bad"):
            continue
        # sum_adc is over ALL ticks of the pixel (binary_frame.hpp: "offset removed, all ticks")
        n = (np.asarray(r["n_valid"], float) + np.asarray(r["n_clip"], float)
             + np.asarray(r["n_lost"], float))
        s = np.asarray(r["sum_adc"], float)
        with np.errstate(all="ignore"):
            cur = np.where(n > 0, s / n, np.nan) * PA_PER_LSB         # pA per pixel
        half = len(cur) // 2
        tr, rt = R.split_line(cur, half)
        zt, zr = R.split_line(np.asarray(r["z"], float), half)
        f = r["frame"]
        o = out.setdefault(f, {"fast": "Y" if r["flags"] & R.FLAG_TRANSPOSED else "X",
                               "trace": [], "retrace": [], "z": [], "lost": [], "clip": []})
        o["trace"].append(tr); o["retrace"].append(rt); o["z"].append(np.nanmean(zt))
        o["lost"].append(np.mean(np.asarray(r["n_lost"]) > 0)); o["clip"].append(np.mean(np.asarray(r["n_clip"]) > 0))
    rows = []
    for f, o in sorted(out.items()):
        T, Rt = np.array(o["trace"]), np.array(o["retrace"])
        if len(T) < 50:
            continue
        rows.append({"scan": label, "frame": f, "fast": o["fast"], "lines": len(T),
                     "trace_pA": round(float(np.nanmean(T)), 1), "retrace_pA": round(float(np.nanmean(Rt)), 1),
                     "trace_minus_retrace_pA": round(float(np.nanmean(T) - np.nanmean(Rt)), 1),
                     "spread_pA": round(float(np.nanstd(T)), 1),
                     "abs_mean_pA": round(float(np.nanmean(np.abs(np.r_[T.ravel(), Rt.ravel()]))), 1),
                     "trace_profile_pA": [round(float(v), 1) for v in np.nanmean(T, axis=0)[::16]],
                     "retrace_profile_pA": [round(float(v), 1) for v in np.nanmean(Rt, axis=0)[::16]],
                     "z_mean": round(float(np.nanmean(o["z"])), 1),
                     "px_lost": round(float(np.mean(o["lost"])), 3), "px_clip": round(float(np.mean(o["clip"])), 3)})
    return rows


res["part2"] = (frame_currents("scan_1793313859649_s1793313752869.frames", "18:44 air CH 0 V")
                + frame_currents("scan_1793317684373_s1793314905163.frames", "19:48 CC -6.96 mV"))
# plain raster in air (no cross-hatch) as the X-only reference at 0 V
res["part2"] += frame_currents("scan_1793314770830_s1793313752869.frames", "18:59 air CH 0 V raster")

with open(os.path.join(SA.OUT, "pickup.json"), "w") as f:
    json.dump(res, f, indent=1)

print("PART 1  same place vs other places (row bands, up vs down)")
for p in P1:
    print(" ", p["pair"], "  ".join(f"b{b['band']}: {b['same_place']:+.2f} vs {b['other_places_mean']:+.2f}"
                                     f"(max {b['other_places_max']:+.2f})" for b in p["bands"]))
print("PART 2  mean current per frame (pA), trace / retrace")
for r in res["part2"]:
    print("  %-24s f%d %s-fast n=%4d  trace %7.1f  retrace %7.1f  diff %7.1f  |I| %6.1f  spread %6.1f  Z %8.1f  lost %.2f clip %.2f"
          % (r["scan"], r["frame"], r["fast"], r["lines"], r["trace_pA"], r["retrace_pA"],
             r["trace_minus_retrace_pA"], r["abs_mean_pA"], r["spread_pA"], r["z_mean"], r["px_lost"], r["px_clip"]))
    print("      trace profile  ", r["trace_profile_pA"])
    print("      retrace profile", r["retrace_profile_pA"])
