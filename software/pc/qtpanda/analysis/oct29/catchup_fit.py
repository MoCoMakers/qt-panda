"""Error catch-up vs slope: one tilted plane, every scan angle (Oct 29, 19:39-19:50).

Model: the Z slope a scan feels along its fast axis, at fast-axis angle theta (sample axes),
    s(theta) = gx cos(theta) + gy sin(theta)                      (a tilted plane)
and the loop's catch-up error (trace minus retrace current) follows it,
    d(theta) = k s(theta) + c.
Fit A: the plane from the Z slopes alone.  Fit B: a cosine to the current asymmetry alone (no Z
data): it implies its own downhill direction.  The two directions must agree if the error is the
catch-up on the slope.  Frames in the first two minutes after the approach (still settling) are
fitted separately and reported.
    python catchup_fit.py        (needs out/tilt_lag.json from tilt_lag.py)
"""
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
tl = json.load(open(os.path.join(HERE, "out", "tilt_lag.json")))
NM_PER_PX = 50.0 / 256                       # 50 nm field, 256 px per direction (all these frames)
Z_NM_PER_UNIT = 0.000305175781 * 3.0         # DAC V/LSB x piezo Z nm/V (nominal, unverified)
SETTLING = ("1793317140600", "1793317210279")  # 19:39 and 19:40, within two minutes of the approach

frames = []
for r in tl["rows"]:
    if r["slope_fast"] is None:
        continue
    frames.append({"id": f"{r['file']}-f{r['frame']}", "file": r["file"], "frame": r["frame"], "rot": r["rot"],
                   "transposed": r["transposed"], "theta": r["fast_axis_deg"],
                   "slope": r["slope_fast"] / NM_PER_PX,            # Z units per nm along the fast axis
                   "d": r["trace_minus_retrace_nA"], "lost": r["lost"], "clip": r["clip"],
                   "settling": r["file"] in SETTLING})


def fit_cos(th_deg, y, with_c=False):
    th = np.radians(th_deg)
    M = np.c_[np.cos(th), np.sin(th)] if not with_c else np.c_[np.cos(th), np.sin(th), np.ones_like(th)]
    coef, *_ = np.linalg.lstsq(M, y, rcond=None)
    pred = M @ coef
    ss = ((y - y.mean()) ** 2).sum()
    r2 = 1 - ((y - pred) ** 2).sum() / ss if ss > 0 else None
    return coef, pred, r2


out = {"frames": frames, "nm_per_px": NM_PER_PX, "z_nm_per_unit": Z_NM_PER_UNIT}
for label, sel in (("settled", [f for f in frames if not f["settling"]]), ("all", frames)):
    th = np.array([f["theta"] for f in sel], float)
    s = np.array([f["slope"] for f in sel], float)
    d = np.array([f["d"] for f in sel], float)
    (gx, gy), s_pred, r2s = fit_cos(th, s)
    (A, B, c), d_pred, r2d = fit_cos(th, d, with_c=True)
    dir_z = math.degrees(math.atan2(gy, gx))              # uphill direction of the plane
    dir_e = math.degrees(math.atan2(-B, -A))              # d = k s with k < 0 (r = -0.96): uphill = -(A, B)
    k = float(np.polyfit(s, d, 1)[0])
    corr = float(np.corrcoef(s, d)[0, 1])
    mag = math.hypot(gx, gy)
    out[label] = {"n": len(sel), "gx": gx, "gy": gy, "uphill_deg_from_Z": dir_z, "uphill_deg_from_error": dir_e,
                  "angle_between_deg": (dir_e - dir_z + 180) % 360 - 180, "r2_slope": r2s, "r2_error": r2d,
                  "k_nA_per_unit_nm": k, "corr_slope_error": corr, "A": A, "B": B, "c": c,
                  "slope_mag_units_per_nm": mag, "slope_mag_nm_per_nm": mag * Z_NM_PER_UNIT,
                  "slope_deg_nominal": math.degrees(math.atan(mag * Z_NM_PER_UNIT))}
    print(f"[{label}] n={len(sel)}  plane from Z: gx {gx:.0f} gy {gy:.0f} units/nm, uphill {dir_z:.0f} deg, R2 {r2s:.2f} |"
          f" from error alone: uphill {dir_e:.0f} deg, R2 {r2d:.2f} | between {out[label]['angle_between_deg']:.0f} deg |"
          f" k {k:.3f} nA per unit/nm, r {corr:.2f} | magnitude {mag:.0f} units/nm = {mag * Z_NM_PER_UNIT:.2f} nm/nm"
          f" ({out[label]['slope_deg_nominal']:.0f} deg, nominal calibration)")
for f in frames:
    print("  %-18s rot %4d fast %4d %s slope %7.0f  d %6.2f nA%s" % (f["id"], f["rot"], f["theta"],
          "T" if f["transposed"] else " ", f["slope"], f["d"], "  (settling)" if f["settling"] else ""))
json.dump(out, open(os.path.join(HERE, "out", "catchup_fit.json"), "w"), indent=1)
