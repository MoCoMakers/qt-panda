"""Is the Y-heavy Z slope (Oct 29) a fixed property of the instrument?  Every day with
constant-current .frames, read-only (indexes are read, never rebuilt or written).

Per up/down pair of a tracking sweep (Z drift cancels, D48): plane slope of raw Z along X and Y per
nm, and its direction theta = atan2(slope_y, slope_x) (unit-free, so firmware Z-unit changes do not
matter).  Quality gate: >= 90% of rows present, < 5% of pixels pinned at the sweep's own min/max.
Statistics: circular mean, mean resultant length R, Rayleigh test; per pair (pairs of one scan are
not independent, so this overstates) and per scan file (the honest unit), per day and across days;
binomial sign tests on the slope components.
    python slope_history.py
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, QT)
sys.path.insert(0, os.path.join(QT, "replay"))
import data_paths      # noqa: E402
import reconstruct as R   # noqa: E402
import sweep_index     # noqa: E402

DAYS = ["2026-Sep-17", "2026-Sep-24", "2026-Oct-08", "2026-Oct-22", "2026-Oct-29"]


def rayleigh(theta):
    n = len(theta)
    if n < 2:
        return None, None, None
    C, S = np.cos(theta).sum(), np.sin(theta).sum()
    Rn = math.hypot(C, S)
    Rbar = Rn / n
    # Zar's approximation of the Rayleigh p-value
    p = math.exp(math.sqrt(1 + 4 * n + 4 * (n * n - Rn * Rn)) - (1 + 2 * n))
    return math.degrees(math.atan2(S, C)), Rbar, min(1.0, p)


def binom_p(k, n):
    """two-sided exact binomial test against 0.5"""
    from math import comb
    pk = [comb(n, i) * 0.5 ** n for i in range(n + 1)]
    obs = pk[k]
    return min(1.0, sum(p for p in pk if p <= obs + 1e-15))


def sweep_slope(recs, idx, s):
    half = next(e["pixels_per_direction"] for e in idx["epochs"] if e["epoch"] == s["epoch"])
    H = s.get("H", idx["image_height"])
    z = R.sweep_image(recs, s, H, half, "z_trace", transpose=False)
    fin = np.isfinite(z)
    if fin.any(axis=1).mean() < 0.9:
        return None
    v = z[fin]
    pinned = np.mean((v <= v.min()) | (v >= v.max()))
    if pinned > 0.05:
        return None
    p = R.plane_fit(z)
    size = s.get("scan_size_nm") or (idx.get("settings") or {}).get("scan_size_nm")
    if not p or not size:
        return None
    return p[0] / (size / half), p[1] / (size / H)         # Z units per nm along X (cols), Y (rows)


out = {"days": {}, "files": []}
for day in DAYS:
    folder = os.path.join(data_paths.DATA_ROOT, day)
    if not os.path.isdir(folder):
        continue
    pairs = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".frames"):
            continue
        fp = os.path.join(folder, name)
        ip = fp[:-len(".frames")] + ".sweeps.json"
        if not os.path.exists(ip):
            continue
        idx = json.load(open(ip))
        st = idx.get("settings") or {}
        fw = idx.get("fw_settings") or {}
        if (idx.get("scan_path") or {}).get("id") not in (None, "raster"):
            continue                                    # non-raster paths: no plane per sweep
        # SROT: scan axes are the physical axes rotated by rot; the gradient turns back by +rot
        rot = math.atan2(fw.get("rot_sin_q15", 0), fw.get("rot_cos_q15", 32768)) if fw else 0.0
        # the sidecar's cc_engaged is the state when recording STARTED (feedback is often switched
        # on later), so select per sweep by the index's own Z classification instead
        sw = [s for s in idx["sweeps"] if s["dir"] in ("up", "down") and not s["partial"]
              and not s.get("transposed") and s.get("z_state", "tracking") == "tracking"]
        # (indexes before z_state: every sweep is a candidate; constant-height sweeps have pinned or
        # flat Z and fail the quality gate in sweep_slope / the |slope| < 1 check)
        if len(sw) < 2:
            continue
        recs, _ = sweep_index.load_records(fp)
        sl = {s["i"]: (sweep_slope(recs, idx, s), s["dir"]) for s in sw}
        fp_pairs = []
        for s in sw:
            a, b = s["i"], s["i"] + 1
            if a in sl and b in sl and sl[a][1] == "up" and sl[b][1] == "down" and sl[a][0] and sl[b][0]:
                gx = 0.5 * (sl[a][0][0] + sl[b][0][0])          # scan axes: x fast, y slow
                gy = 0.5 * (sl[a][0][1] + sl[b][0][1])
                drift = 0.5 * (sl[a][0][1] - sl[b][0][1])        # slow-axis term that flips up/down
                if math.hypot(gx, gy) < 1:                       # Z pinned / flat: no slope to read
                    continue
                px = gx * math.cos(rot) - gy * math.sin(rot)     # physical axes
                py = gx * math.sin(rot) + gy * math.cos(rot)
                fp_pairs.append((px, py, gx, abs(drift), abs(gy)))
        if fp_pairs:
            g = np.array(fp_pairs)
            th = np.arctan2(g[:, 1], g[:, 0])
            md, Rb, p = rayleigh(th) if len(th) > 1 else (math.degrees(th[0]), 1.0, None)
            out["files"].append({"day": day, "file": name[5:18], "pairs": len(fp_pairs),
                                 "rot_deg": round(math.degrees(rot)),
                                 "theta_deg": md, "R": Rb, "p": p,
                                 "fast_slope_med": float(np.median(g[:, 2])),
                                 "slow_tilt_med": float(np.median(g[:, 4])),
                                 "slow_drift_med": float(np.median(g[:, 3])),
                                 "z_abs_med": float(np.nanmedian(np.abs(np.concatenate([np.asarray(r[2], float)
                                                                                      for r in recs[:50]])))),
                                 "gx_med": float(np.median(g[:, 0])), "gy_med": float(np.median(g[:, 1]))})
            pairs += fp_pairs
    if not pairs:
        print(f"{day}: no usable tracking pairs")
        continue
    g = np.array(pairs)
    th = np.arctan2(g[:, 1], g[:, 0])
    md, Rb, p = rayleigh(th)
    files = [f for f in out["files"] if f["day"] == day]
    fth = np.radians([f["theta_deg"] for f in files])
    fmd, fR, fp_ = rayleigh(fth) if len(fth) > 1 else (files[0]["theta_deg"], 1.0, None)
    ky = int((g[:, 1] < 0).sum()); kx = int((g[:, 0] > 0).sum()); kyx = int((np.abs(g[:, 1]) > np.abs(g[:, 0])).sum())
    drift_ratio = float(np.median(g[:, 3] / np.maximum(g[:, 4], 1e-9)))
    out["days"][day] = {"pairs": len(pairs), "files": len(files), "theta_deg": md, "R": Rb, "p_pairs": p,
                        "drift_over_tilt_slow": drift_ratio,
                        "fast_slope_abs_med": float(np.median(np.abs(g[:, 2]))),
                        "theta_files_deg": fmd, "R_files": fR, "p_files": fp_,
                        "gy_neg": [ky, len(pairs)], "gx_pos": [kx, len(pairs)], "y_steeper": [kyx, len(pairs)],
                        "p_y_steeper": binom_p(kyx, len(pairs)),
                        "gx_med": float(np.median(g[:, 0])), "gy_med": float(np.median(g[:, 1]))}

# across days: one direction per day (independent setups / sessions)
dth = np.radians([v["theta_deg"] for v in out["days"].values()])
out["across_days"] = dict(zip(("theta_deg", "R", "p"), rayleigh(dth))) if len(dth) > 1 else None
allf = np.radians([f["theta_deg"] for f in out["files"]])
out["across_files"] = dict(zip(("theta_deg", "R", "p"), rayleigh(allf))) if len(allf) > 1 else None
json.dump(out, open(os.path.join(HERE, "out", "slope_history.json"), "w"), indent=1)

f = lambda v, d=0: "—" if v is None else (f"{v:.{d}f}" if isinstance(v, float) else str(v))
print("direction theta = atan2(slope_Y, slope_X); -90 deg = steepest along -Y, 0 = along +X")
for day, v in out["days"].items():
    print(f"{day}: {v['pairs']:3d} pairs in {v['files']} files | pairs: theta {v['theta_deg']:7.1f}  R {v['R']:.2f}  "
          f"p {v['p_pairs']:.1e} | files: theta {f(v['theta_files_deg'], 1)}  R {f(v['R_files'], 2)}  p {f(v['p_files'], 3)}"
          f" | Y steeper {v['y_steeper'][0]}/{v['y_steeper'][1]} (p {v['p_y_steeper']:.1e})  slopeY<0 {v['gy_neg'][0]}/{v['gy_neg'][1]}"
          f"  slopeX>0 {v['gx_pos'][0]}/{v['gx_pos'][1]}  med X {v['gx_med']:.0f} Y {v['gy_med']:.0f}"
          f" | slow-axis drift/tilt {v['drift_over_tilt_slow']:.2f}  |fast slope| {v['fast_slope_abs_med']:.0f}")
print("per file:")
for x in out["files"]:
    print(f"   {x['day']} {x['file']} rot {x['rot_deg']:4d} pairs {x['pairs']:3d}  theta {x['theta_deg']:7.1f}  R {f(x['R'], 2)}  "
          f"phys X {x['gx_med']:8.1f} Y {x['gy_med']:8.1f} | fast {x['fast_slope_med']:8.1f} slow tilt {x['slow_tilt_med']:8.1f}"
          f" drift {x['slow_drift_med']:8.1f} | |z| {x['z_abs_med']:.0f}")
print("across days :", {k: round(v, 3) for k, v in (out["across_days"] or {}).items()})
print("across files:", {k: round(v, 4) for k, v in (out["across_files"] or {}).items()})
