"""Slope catch-up grounded in the per-line data, with uncertainty (Oct 29, 19:39-19:50).

For every constant-current frame (same frames as tilt_lag.py), from the recorded lines themselves:
  - per line: catch-up error d = mean(trace current) - mean(retrace current)  [nA]
              slope s = least-squares slope of the trace Z along the line      [Z units per nm]
  - profiles: mean trace and retrace current along the line (32 bins), mean trace Z along the line
  - frame value and 95% interval by block bootstrap over lines (blocks of 16 consecutive lines,
    because neighbouring lines are not independent)
Then the plane / error-cosine fit (catchup_fit.py model) is bootstrapped by resampling lines inside
every frame (B = 1000), giving intervals for both uphill directions and for their difference, and
each frame is left out once to show how far it alone moves the angle.
    python catchup_uncertainty.py
"""
import datetime as D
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
NM_PER_PX = 50.0 / 256
Z_NM = 0.000305175781 * 3.0                      # nominal, unverified
SETTLING = ("1793317140600", "1793317210279")
BLOCK, B, BINS = 16, 1000, 32
rng = np.random.default_rng(29)

frames = []
for name in sorted(os.listdir(SA.FOLDER)):
    if not (name.startswith("scan_") and name.endswith(".frames")):
        continue
    fp = os.path.join(SA.FOLDER, name)
    side = SA.fw_settings(fp)
    fw = side.get("fw_settings") or {}
    if not fw.get("cc") or fw.get("path_id") or side["t_start"] < 1793317140:
        continue
    rot = math.degrees(math.atan2(fw.get("rot_sin_q15", 0), fw.get("rot_cos_q15", 32768)))
    by = {}
    for r in SA.frame_logger.read_records(fp):
        if r.get("crc_bad"):
            continue
        n = np.asarray(r["n_valid"], float) + np.asarray(r["n_clip"], float) + np.asarray(r["n_lost"], float)
        cur = np.asarray(r["sum_adc"], float) / np.maximum(n, 1) * PA_PER_LSB / 1000.0     # nA
        half = len(cur) // 2
        tr, rt = R.split_line(cur, half)
        zt, _ = R.split_line(np.asarray(r["z"], float), half)
        x = np.arange(half) * NM_PER_PX
        ok = np.isfinite(zt)
        s = np.polyfit(x[ok], zt[ok], 1)[0] if ok.sum() > 20 else np.nan
        o = by.setdefault(r["frame"], {"T": bool(r["flags"] & R.FLAG_TRANSPOSED), "d": [], "s": [], "tr": [], "rt": [], "z": []})
        o["d"].append(np.nanmean(tr) - np.nanmean(rt)); o["s"].append(s)
        o["tr"].append(tr); o["rt"].append(rt); o["z"].append(zt)
    for f, o in sorted(by.items()):
        if len(o["d"]) < 100:
            continue
        d, s = np.array(o["d"]), np.array(o["s"])
        good = np.isfinite(d) & np.isfinite(s)
        d, s = d[good], s[good]
        tr = np.array(o["tr"])[good]; rt = np.array(o["rt"])[good]; z = np.array(o["z"])[good]
        nb = len(d) // BLOCK
        blocks = [slice(k * BLOCK, (k + 1) * BLOCK) for k in range(nb)]
        def bmean(v, idx):
            return float(np.mean(np.concatenate([v[blocks[k]] for k in idx])))
        bd, bs, boot_idx = [], [], []
        for _ in range(B):
            idx = rng.integers(0, nb, nb)
            boot_idx.append(idx)
            bd.append(bmean(d, idx)); bs.append(bmean(s, idx))
        prof = lambda a: [round(float(v), 3) for v in np.nanmean(a.reshape(len(a), BINS, -1), axis=2).mean(axis=0)]
        frames.append({
            "id": f"{name[5:18]}-f{f}", "file": name[5:18], "frame": f, "rot": round(rot), "transposed": o["T"],
            "t": D.datetime.fromtimestamp(int(name[5:18]) / 1000).strftime("%H:%M"),
            "theta": round((rot + (90 if o["T"] else 0)) % 360), "settling": name[5:18] in SETTLING,
            "lines": int(len(d)),
            "d": float(d.mean()), "d_ci": [float(np.percentile(bd, 2.5)), float(np.percentile(bd, 97.5))],
            "d_line_sd": float(d.std()), "d_line_p10_p90": [float(np.percentile(d, 10)), float(np.percentile(d, 90))],
            "s": float(s.mean()), "s_ci": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
            "s_line_sd": float(s.std()),
            # per-line distributions for box plots: 5th, 25th, 50th, 75th, 95th percentile
            "d_q": [float(v) for v in np.percentile(d, [5, 25, 50, 75, 95])],
            "s_q": [float(v) for v in np.percentile(s, [5, 25, 50, 75, 95])],
            "trace_profile_nA": prof(tr), "retrace_profile_nA": prof(rt),
            "z_profile_nm": [round(float(v) * Z_NM, 3) for v in np.nanmean(z.reshape(len(z), BINS, -1), axis=2).mean(axis=0)],
            "_bd": bd, "_bs": bs,
        })
        print(f"{frames[-1]['id']} rot {rot:4.0f} fast {frames[-1]['theta']:4d} lines {len(d)}  d {d.mean():6.2f} nA "
              f"[{frames[-1]['d_ci'][0]:6.2f},{frames[-1]['d_ci'][1]:6.2f}]  line SD {d.std():5.2f}   s {s.mean():7.0f} "
              f"[{frames[-1]['s_ci'][0]:7.0f},{frames[-1]['s_ci'][1]:7.0f}]")


def fit(th_deg, s, d):
    th = np.radians(th_deg)
    C, S = np.cos(th), np.sin(th)
    gx, gy = np.linalg.lstsq(np.c_[C, S], -np.asarray(s) * Z_NM, rcond=None)[0]       # surface = -Z
    A, Bc, c = np.linalg.lstsq(np.c_[C, S, np.ones_like(C)], np.asarray(d), rcond=None)[0]
    up_z = math.degrees(math.atan2(gy, gx)) % 360
    up_e = math.degrees(math.atan2(Bc, A)) % 360
    return up_z, up_e, gx, gy, A, Bc, c


def circ_ci(a):
    a = np.radians(a)
    m = math.degrees(math.atan2(np.sin(a).mean(), np.cos(a).mean())) % 360
    dev = (np.degrees(a) - m + 180) % 360 - 180
    return m, [float(m + np.percentile(dev, 2.5)), float(m + np.percentile(dev, 97.5))], float(np.std(dev))


out = {"frames": [{k: v for k, v in f.items() if not k.startswith("_")} for f in frames], "block": BLOCK, "B": B,
       "z_nm_per_unit": Z_NM}
for label, sel in (("settled", [f for f in frames if not f["settling"]]), ("all", frames)):
    th = [f["theta"] for f in sel]
    up_z, up_e, gx, gy, A, Bc, c = fit(th, [f["s"] for f in sel], [f["d"] for f in sel])
    bz, be, bdiff = [], [], []
    for b in range(B):
        uz, ue, *_ = fit(th, [f["_bs"][b] for f in sel], [f["_bd"][b] for f in sel])
        bz.append(uz); be.append(ue); bdiff.append((ue - uz + 180) % 360 - 180)
    mz, ciz, sdz = circ_ci(bz)
    me, cie, sde = circ_ci(be)
    loo = []
    for i, f in enumerate(sel):
        rest = [g for j, g in enumerate(sel) if j != i]
        uz, ue, *_ = fit([g["theta"] for g in rest], [g["s"] for g in rest], [g["d"] for g in rest])
        loo.append({"id": f["id"], "t": f["t"], "theta": f["theta"],
                    "dz": round((uz - up_z + 180) % 360 - 180, 1), "de": round((ue - up_e + 180) % 360 - 180, 1)})
    # misfit: residuals of each frame against the fitted cosines, in units of its own bootstrap error
    res = []
    for f in sel:
        t = math.radians(f["theta"])
        s_pred = (gx * math.cos(t) + gy * math.sin(t)) / -Z_NM
        d_pred = A * math.cos(t) + Bc * math.sin(t) + c
        s_se = (f["s_ci"][1] - f["s_ci"][0]) / 3.92
        d_se = (f["d_ci"][1] - f["d_ci"][0]) / 3.92
        res.append({"id": f["id"], "s_resid_se": round((f["s"] - s_pred) / s_se, 1),
                    "d_resid_se": round((f["d"] - d_pred) / d_se, 1)})
    out[label] = {"n": len(sel), "up_z": up_z, "up_e": up_e, "gx": gx, "gy": gy, "A": A, "B": Bc, "c": c,
                  "up_z_ci": ciz, "up_e_ci": cie, "up_z_sd": sdz, "up_e_sd": sde,
                  "diff": (up_e - up_z + 180) % 360 - 180,
                  "diff_ci": [float(np.percentile(bdiff, 2.5)), float(np.percentile(bdiff, 97.5))],
                  "boot_z": [round(v, 1) for v in bz], "boot_e": [round(v, 1) for v in be],
                  "loo": loo, "resid": res}
    print(f"[{label}] n={len(sel)}  uphill from Z {up_z:.1f} (95% {ciz[0]:.1f}..{ciz[1]:.1f}, sd {sdz:.1f})  "
          f"from error {up_e:.1f} (95% {cie[0]:.1f}..{cie[1]:.1f}, sd {sde:.1f})  "
          f"difference {out[label]['diff']:.1f} (95% {out[label]['diff_ci'][0]:.1f}..{out[label]['diff_ci'][1]:.1f})")
    print("   leave one out (shift of Z / error angle):", [(l["t"], l["theta"], l["dz"], l["de"]) for l in loo])
    print("   residual / own error (slope, error):", [(r["id"][-6:], r["s_resid_se"], r["d_resid_se"]) for r in res])
json.dump(out, open(os.path.join(SA.OUT, "catchup_uncertainty.json"), "w"), indent=1)
