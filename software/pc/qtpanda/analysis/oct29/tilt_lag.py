"""Oct 29: is the loud/quiet split a slope along the fast axis that the loop cannot follow?

For every CC frame from 19:39 on (rotation series, spokes excluded, cross-hatch): the fast-axis
direction in sample axes (SROT angle, +90 deg for a transposed cross-hatch frame), the measured slope
along the fast axis (sweep index tilt pairs, scan frame), trace-minus-retrace current, and the share
of pixels with current lost or clipped.  If the loop lags on a sample tilt, the trace/retrace
asymmetry and the bad-pixel share follow |slope along the fast axis|, and the slope itself follows
tx*cos(a) + ty*sin(a) from the 0-degree tilt.
    python tilt_lag.py
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan_audit as SA                          # noqa: E402

R = SA.R
PA_PER_LSB = 3.125
rows = []
for name in sorted(os.listdir(SA.FOLDER)):
    if not (name.startswith("scan_") and name.endswith(".frames")):
        continue
    fp = os.path.join(SA.FOLDER, name)
    side = SA.fw_settings(fp)
    fw = side.get("fw_settings") or {}
    if not fw.get("cc") or fw.get("path_id") or side["t_start"] < 1793317140:      # CC rasters from 19:39
        continue
    rot = math.degrees(math.atan2(fw.get("rot_sin_q15", 0), fw.get("rot_cos_q15", 32768)))
    idx = json.load(open(fp[:-len(".frames")] + ".sweeps.json"))
    tilts = idx.get("tilt_pairs") or []
    recs = list(SA.frame_logger.read_records(fp))
    by_frame = {}
    for r in recs:
        n = np.asarray(r["n_valid"], float) + np.asarray(r["n_clip"], float) + np.asarray(r["n_lost"], float)
        cur = np.asarray(r["sum_adc"], float) / np.maximum(n, 1) * PA_PER_LSB
        tr, rt = R.split_line(cur, len(cur) // 2)
        o = by_frame.setdefault(r["frame"], {"T": bool(r["flags"] & R.FLAG_TRANSPOSED), "d": [], "lost": [], "clip": []})
        o["d"].append(np.nanmean(tr) - np.nanmean(rt))
        o["lost"].append(np.mean(np.asarray(r["n_lost"]) > 0)); o["clip"].append(np.mean(np.asarray(r["n_clip"]) > 0))
    for f, o in sorted(by_frame.items()):
        if len(o["d"]) < 100:
            continue
        # tilt pair for this frame: pairs are (up, down) sweep indices; frame k holds sweeps 2k, 2k+1
        tp = next((t for t in tilts if t.get("up") in (2 * f, 2 * f + 1) or t.get("down") in (2 * f, 2 * f + 1)), None)
        fast_deg = (rot + (90 if o["T"] else 0)) % 360
        rows.append({"file": name[5:18], "frame": f, "rot": round(rot), "transposed": o["T"],
                     "fast_axis_deg": round(fast_deg), "slope_fast": tp["tilt_x"] if tp else None,
                     "slope_slow": tp["tilt_y"] if tp else None,
                     "trace_minus_retrace_nA": round(float(np.mean(o["d"])) / 1000, 2),
                     "lost": round(float(np.mean(o["lost"])), 2), "clip": round(float(np.mean(o["clip"])), 2),
                     "bad": round(float(np.mean(o["lost"]) + np.mean(o["clip"])), 2)})

# reference tilt in sample axes from the 0-degree, untransposed frames
ref = [r for r in rows if r["fast_axis_deg"] == 0 and r["slope_fast"] is not None]
tx = float(np.mean([r["slope_fast"] for r in ref])) if ref else None
ty = float(np.mean([r["slope_slow"] for r in ref])) if ref else None
for r in rows:
    a = math.radians(r["fast_axis_deg"])
    r["slope_fast_predicted"] = round(tx * math.cos(a) + ty * math.sin(a), 1) if tx is not None else None

ok = [r for r in rows if r["slope_fast"] is not None]
c_meas = np.corrcoef([r["slope_fast"] for r in ok], [r["trace_minus_retrace_nA"] for r in ok])[0, 1] if len(ok) > 2 else None
c_bad = np.corrcoef([abs(r["slope_fast"]) for r in ok], [r["bad"] for r in ok])[0, 1] if len(ok) > 2 else None
c_pred = np.corrcoef([r["slope_fast_predicted"] for r in ok], [r["slope_fast"] for r in ok])[0, 1] if len(ok) > 2 else None
out = {"tilt_0deg": {"tx": tx, "ty": ty}, "rows": rows,
       "corr_slope_vs_trace_minus_retrace": c_meas, "corr_abs_slope_vs_bad_pixels": c_bad,
       "corr_predicted_vs_measured_slope": c_pred}
with open(os.path.join(SA.OUT, "tilt_lag.json"), "w") as f:
    json.dump(out, f, indent=1)

print("0-degree tilt (Z units/px): along X %.1f, along Y %.1f" % (tx, ty))
print("%-14s %2s %4s %5s %8s %8s %8s %7s %5s %5s" % ("file", "fr", "rot", "fast", "slope", "pred", "tr-rt nA", "", "lost", "clip"))
for r in rows:
    print("%-14s %2d %4d %5d %8s %8s %8.2f %7s %5.2f %5.2f" % (r["file"], r["frame"], r["rot"], r["fast_axis_deg"],
          None if r["slope_fast"] is None else round(r["slope_fast"], 1), r["slope_fast_predicted"],
          r["trace_minus_retrace_nA"], "T" if r["transposed"] else "", r["lost"], r["clip"]))
print("corr(slope along fast axis, trace-retrace current) = %s" % (None if c_meas is None else round(c_meas, 2)))
print("corr(|slope|, lost+clipped share)                    = %s" % (None if c_bad is None else round(c_bad, 2)))
print("corr(predicted slope from 0-deg tilt, measured)       = %s" % (None if c_pred is None else round(c_pred, 2)))
