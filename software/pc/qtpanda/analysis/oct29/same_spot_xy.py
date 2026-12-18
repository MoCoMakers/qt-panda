"""Same spot, same minute: do X-fast and Y-fast frames agree on one surface?  (Oct 29)

Cross-hatch run 19:48-19:50 (#109-#114) scans one area back to back without re-approach: X-fast
frames (#109/#110, #113/#114) then a Y-fast frame (#111/#112).  Each sweep's raw Z (images in
sample axes; cross-hatch odd frames are transposed back by the replay) gets a plane fit: slope along
X and along Y in nm/nm (height = -Z, nominal calibration).  Along a sweep's fast axis the slope is
measured within one 0.1 s line; along its slow axis it builds up over 25 s, so up and down sweeps
are averaged to cancel steady Z drift.  One tilted surface means: the Y slope from the X-fast frames
(slow axis) equals the Y slope from the Y-fast frame (fast axis), and the same for X.
The 90 deg SROT pair (#91/#92, 19:41) and the 0 deg pair before it are checked the same way.
    python same_spot_xy.py
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan_audit as SA                          # noqa: E402

R = SA.R
Z_NM = 0.000305175781 * 3.0
d = SA.SP.DayData(SA.FOLDER)
num = {d.number(i): i for i in range(len(d.sweeps))}


def slopes(n):
    i = num[n]
    fp, idx, s = d.sweeps[i]
    fw = idx.get("fw_settings") or {}
    z, _, _ = d.image(i, "z_trace")
    half = next(e["pixels_per_direction"] for e in idx["epochs"] if e["epoch"] == s["epoch"])
    px = 50.0 / half
    gx, gy, _ = R.plane_fit(-np.asarray(z, float) * Z_NM)       # image axes, per px
    gx, gy = gx / px, gy / px
    rot = math.atan2(fw.get("rot_sin_q15", 0), fw.get("rot_cos_q15", 32768))
    X = gx * math.cos(rot) - gy * math.sin(rot)                  # image (scan) axes -> sample axes
    Y = gx * math.sin(rot) + gy * math.cos(rot)
    fast = "Y" if (s.get("transposed") or abs(math.degrees(rot) - 90) < 1) else "X"
    return {"n": n, "dir": s["dir"], "fast": fast, "X": X, "Y": Y, "t": s["t_start"]}


def per_line_slopes(n):
    """Distributions behind the plane fit, in sample axes (unrotated scans only: cross-hatch and
    0 deg; the SROT 90 pair is mapped by swapping axes).  Along the fast axis: one slope per scan
    line.  Along the slow axis: one slope per column (pixels across the lines)."""
    i = num[n]
    fp, idx, s = d.sweeps[i]
    z = -np.asarray(d.image(i, "z_trace")[0], float) * Z_NM
    half = next(e["pixels_per_direction"] for e in idx["epochs"] if e["epoch"] == s["epoch"])
    px = 50.0 / half

    def fit_rows(a):
        x = np.arange(a.shape[1]) * px
        out = []
        for r in a:
            ok = np.isfinite(r)
            if ok.sum() > 20:
                out.append(np.polyfit(x[ok], r[ok], 1)[0])
        return np.array(out)
    return fit_rows(z), fit_rows(z.T)               # along image X (cols), along image Y (rows)


def dist(v):
    return {"n": int(len(v)), "mean": float(np.mean(v)), "sd": float(np.std(v)),
            "q": [float(x) for x in np.percentile(v, [5, 25, 50, 75, 95])]}


def pair(a, b):
    A, B = slopes(a), slopes(b)
    ax_a, ay_a = per_line_slopes(a)
    ax_b, ay_b = per_line_slopes(b)
    rot90 = A["fast"] == "Y" and not d.sweeps[num[a]][2].get("transposed")
    if rot90:                                       # SROT 90: image X is sample +Y, image Y is sample -X
        ax_a, ay_a, ax_b, ay_b = -ay_a, ax_a, -ay_b, ax_b
    # slow axis: up and down columns averaged one to one, so a steady drift cancels column by column
    fast_is_x = A["fast"] == "X"
    sx = np.r_[ax_a, ax_b] if fast_is_x else 0.5 * (ax_a[:min(len(ax_a), len(ax_b))] + ax_b[:min(len(ax_a), len(ax_b))])
    sy = np.r_[ay_a, ay_b] if not fast_is_x else 0.5 * (ay_a[:min(len(ay_a), len(ay_b))] + ay_b[:min(len(ay_a), len(ay_b))])
    return {"pair": f"{a}/{b}", "fast": A["fast"], "X": (A["X"] + B["X"]) / 2, "Y": (A["Y"] + B["Y"]) / 2,
            "X_updown": (A["X"], B["X"]), "Y_updown": (A["Y"], B["Y"]), "X_dist": dist(sx), "Y_dist": dist(sy)}


import json
saved = []
for group, pairs in (("cross-hatch 19:48-19:50", [("#109", "#110"), ("#111", "#112"), ("#113", "#114")]),
                     ("SROT 90 vs 0, 19:41-19:43", [("#91", "#92"), ("#94", "#95")])):
    print(group)
    for a, b in pairs:
        p = pair(a, b)
        saved.append({"group": group, "pair": p["pair"], "fast": p["fast"], "X": p["X"], "Y": p["Y"],
                      "X_dist": p["X_dist"], "Y_dist": p["Y_dist"],
                      "t": __import__("datetime").datetime.fromtimestamp(slopes(a)["t"]).strftime("%H:%M")})
        tag = lambda ax: "fast" if ax == p["fast"] else "slow"
        print(f"  {p['pair']:9s} {p['fast']}-fast:  slope X {p['X']:+.3f} ({tag('X')}, up/down {p['X_updown'][0]:+.3f}/{p['X_updown'][1]:+.3f})"
              f"   slope Y {p['Y']:+.3f} ({tag('Y')}, up/down {p['Y_updown'][0]:+.3f}/{p['Y_updown'][1]:+.3f})   [nm/nm]")
json.dump(saved, open(os.path.join(SA.OUT, "same_spot_xy.json"), "w"), indent=1)
