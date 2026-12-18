"""OI-18: where does the Sep 24 trace/retrace dome come from?  (sysid, 2026-10-24; read-only)

The loop identity (loop_identity.py) shows z_pos is exactly the running sum of the recorded
error (a = spp*KIGA/65536).  So the dome in Z is the integral of whatever line-locked,
direction-dependent pattern the ERROR carries.  This script, on Sep 24 #1586-#1599
(CC-active, 32.5 lines/s, 24.8 nm, KIGA 1.1444) and on #1802-#1812 (202 lines/s):
  1. rebuilds each line's Z from the error alone (cumulative sum x a) and compares the lag part
     L = (trace - retrace)/2 of real Z with that of the rebuilt Z (identity at image level);
  2. splits each line's ticks into classes by the error value per pixel (mostly no-current,
     in range, mostly clipped) and measures, along X, the share of each class in trace vs retrace;
  3. measures the X tilt the loop is following (fold S slope along X in Z units per pixel).
Output: dome.json + dome.png
"""
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, QT)
sys.path.insert(0, os.path.join(QT, "analysis", "sim"))
import frame_logger  # noqa: E402
import reconstruct as R  # noqa: E402
from catalogue import _err_levels  # noqa: E402

DAY = os.path.abspath(os.path.join(QT, "..", "..", "..", "TeamUpdate", "data", "2026-Sep-24"))


def player_sweeps():
    out = []
    for ix in sorted(glob.glob(os.path.join(DAY, "*.sweeps.json"))):
        d = json.load(open(ix))
        fp = ix[:-len(".sweeps.json")] + ".frames"
        out += [(s["t_start"], fp, s, d["image_height"]) for s in d["sweeps"]]
    out.sort(key=lambda a: a[0])
    return out


def load_sweep(fp, s, H, recs_cache):
    if fp not in recs_cache:
        recs_cache[fp] = list(frame_logger.read_frames(fp))
    recs = recs_cache[fp]
    stamps = [r[1] for r in recs]
    light = [(0, stamps[i], recs[i][2], None) for i in range(len(recs))]
    lines, _ = R.line_indices(light, H, "slip_corrected")
    half = len(recs[s["first_record"]][2]) // 2
    Z = np.full((H, 2 * half), np.nan); E = np.full((H, 2 * half), np.nan)
    for i in range(s["first_record"], s["last_record"] + 1):
        raw = lines[i] % (2 * H)
        if R.direction(raw, H) != s["dir"]:
            continue
        r = R.fold_row(raw, H)
        Z[r] = recs[i][2]; E[r] = recs[i][3]
    return Z, E, half


def lag(A, half):
    tr, re = A[:, :half], A[:, half:2 * half][:, ::-1]
    L = (tr - re) / 2
    L = L - np.nanmean(L, axis=1, keepdims=True)
    return L, (tr + re) / 2


def study(nums, spp, kiga, sp_pa, label):
    sw = player_sweeps()
    cache = {}
    e_lost, e_clip = _err_levels(sp_pa)
    a = spp * kiga / 65536.0
    res = {"label": label, "sweeps": [], "a": a}
    prof_real, prof_rebuilt, cls_tr, cls_re, tilts = [], [], [], [], []
    for n in nums:
        ts, fp, s, H = sw[n]
        if s["partial"]:
            continue
        Z, E, half = load_sweep(fp, s, H, cache)
        Zr = np.cumsum(E * a, axis=1)                    # Z rebuilt from the error alone (per line)
        Zr = Zr - np.nanmean(Zr, axis=1, keepdims=True) + np.nanmean(Z, axis=1, keepdims=True)
        Lz, Sz = lag(Z, half)
        Lr, _ = lag(Zr, half)
        pz, pr = np.nanmean(Lz, 0), np.nanmean(Lr, 0)
        prof_real.append(pz); prof_rebuilt.append(pr)
        lost = (E > 0.5 * e_lost).astype(float); clip = (E < 0.5 * e_clip).astype(float)
        cls_tr.append([np.nanmean(lost[:, :half], 0), np.nanmean(clip[:, :half], 0)])
        cls_re.append([np.nanmean(lost[:, half:2 * half][:, ::-1], 0), np.nanmean(clip[:, half:2 * half][:, ::-1], 0)])
        tilts.append(float(np.nanmedian(np.diff(np.nanmean(Sz, 0)))))
        res["sweeps"].append({"n": n, "dome_pp_real": float(np.ptp(pz)), "dome_pp_rebuilt": float(np.ptp(pr)),
                              "profile_corr": float(np.corrcoef(pz, pr)[0, 1]),
                              "lost_share": float(lost.mean()), "clip_share": float(clip.mean())})
    P = np.mean(prof_real, 0); Q = np.mean(prof_rebuilt, 0)
    tr = np.mean(cls_tr, 0); re = np.mean(cls_re, 0)
    res.update(mean_profile_real=P[::8].tolist(), mean_profile_rebuilt=Q[::8].tolist(),
               lost_trace=tr[0][::8].tolist(), lost_retrace=re[0][::8].tolist(),
               clip_trace=tr[1][::8].tolist(), clip_retrace=re[1][::8].tolist(),
               x_tilt_units_per_px=float(np.median(tilts)))
    # direction asymmetry of the classes, as a line-locked pattern
    res["lost_asym_rms"] = float(np.sqrt(np.mean((tr[0] - re[0]) ** 2)))
    res["clip_asym_rms"] = float(np.sqrt(np.mean((tr[1] - re[1]) ** 2)))
    res["profile_corr_mean"] = float(np.corrcoef(P, Q)[0, 1])
    return res, (P, Q, tr, re)


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out = []
    fig, ax = plt.subplots(2, 2, figsize=(12, 7))
    for k, (nums, spp, lab) in enumerate(((range(1586, 1600), 6, "#1586-#1599, 32.5 lines/s"),
                                          (range(1802, 1813), 1, "#1802-#1812, 202 lines/s"))):
        r, (P, Q, tr, re) = study(nums, spp, 1.1444, 1000.0, lab)
        out.append(r)
        x = np.arange(len(P))
        ax[0, k].plot(x, P, label="real Z lag profile"); ax[0, k].plot(x, Q, "--", label="rebuilt from error only")
        ax[0, k].set_title(lab); ax[0, k].legend(fontsize=8); ax[0, k].set_ylabel("Z units")
        ax[1, k].plot(x, tr[0], label="no-current share, trace"); ax[1, k].plot(x, re[0], label="no-current, retrace")
        ax[1, k].plot(x, tr[1], label="clipped, trace"); ax[1, k].plot(x, re[1], label="clipped, retrace")
        ax[1, k].legend(fontsize=7); ax[1, k].set_xlabel("pixel along X (retrace mapped to the same X)")
        print(lab, {kk: (round(v, 3) if isinstance(v, float) else None) for kk, v in r.items()
                    if isinstance(v, float)})
        for sw in r["sweeps"][:4]:
            print("   ", sw)
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "dome.png"), dpi=110)
    json.dump(out, open(os.path.join(HERE, "dome.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
