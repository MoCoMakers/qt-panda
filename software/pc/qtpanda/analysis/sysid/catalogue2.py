"""Per-sweep, regime-aware artifact catalogue (sysid, 2026-10-24).  Read-only on the data.

Sweep numbers are the day player's (existing <file>.sweeps.json indexes, read only; a file
without one is segmented in memory).  For every sweep:
  regime      CC-active (Z moves), CC-saturated (Z clamped at +524287: tip out of reach, loop
              railed), CH (Z frozen: feedback off), retracted (Z at -524287)
  timing      real line rate from the sweep's own start/end times
  current     share of pixels mostly no-current / mostly clipped (error channel thresholds)
For up to K sweeps per (file, regime, rate) group, image metrics on slip-corrected rows:
  L = (trace - retrace)/2 line-levelled: dome p-p, line-locked share; lag share of variance
  S = fold, plane + line levelled: row/column gradient anisotropy (streakiness), rms
  repeat correlation with the previous same-direction sweep of the group (error channel)
  in-line spectrum (time order) of Z and error, scaled to Hz by the sweep's line rate
Output: catalogue2.json
"""
import glob
import json
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, QT)
sys.path.insert(0, os.path.join(QT, "analysis", "sim"))
import frame_logger  # noqa: E402
import reconstruct as R  # noqa: E402
import loop_sim as LS  # noqa: E402
from catalogue import _err_levels, _plane, _tones  # noqa: E402

DATA = os.path.abspath(os.path.join(QT, "..", "..", "..", "TeamUpdate", "data"))
MAXZ = 524287
K = 6


def zclass(z):
    if (z == MAXZ).all():
        return "CC-saturated"
    if (z == -MAXZ).all():
        return "retracted"
    if (z == z[0]).all():
        return "CH"
    return "CC-active"


def day_sweeps(day):
    """[(t_start, frames_path, sweep dict, H)] in the day player's order."""
    out = []
    for fp in sorted(glob.glob(os.path.join(DATA, day, "*.frames"))):
        ix = fp[:-len(".frames")] + ".sweeps.json"
        if os.path.exists(ix):
            d = json.load(open(ix))
            out += [(s["t_start"], fp, s, d["image_height"]) for s in d["sweeps"]]
        else:
            st = frame_logger.read_sidecar(fp).get("settings", {})
            recs = [(t, ln, np.empty(len(z)), None) for t, ln, z, e in frame_logger.read_frames(fp)]
            H = R.derive_height(st, recs)
            sw, _ = R.build_sweeps(recs, H)
            out += [(s["t_start"], fp, s, H) for s in sw]
    out.sort(key=lambda a: a[0])
    return out


def analyse_day(day):
    sweeps = day_sweeps(day)
    by_file = defaultdict(list)
    for num, (ts, fp, s, H) in enumerate(sweeps):
        by_file[fp].append((num, s, H))
    rows = []
    for fp, items in by_file.items():
        side = frame_logger.read_sidecar(fp)
        st = side.get("settings", {})
        sp_pa = float(st.get("setpoint_pa") or 1000.0)
        e_lost, e_clip = _err_levels(sp_pa)
        cls, lost, clip, npx = [], [], [], []
        stamps = []
        for t, ln, z, e in frame_logger.read_frames(fp):
            cls.append(zclass(z)); stamps.append(ln); npx.append(len(z))
            ef = e.astype(np.float64)
            lost.append(float((ef > 0.5 * e_lost).mean())); clip.append(float((ef < 0.5 * e_clip).mean()))
        recs = [(0.0, stamps[i], np.empty(npx[i]), None) for i in range(len(stamps))]
        H0 = items[0][2]
        lines, _ = R.line_indices(recs, H0, "slip_corrected", firmware=side.get("firmware"))
        groups = defaultdict(list)
        for num, s, H in items:
            a, b = s["first_record"], s["last_record"]
            c = cls[a:b + 1]
            reg = max(set(c), key=c.count)
            dur = s["t_end"] - s["t_start"]
            lr = (s["lines"] - 1) / dur if dur > 0 and s["lines"] > 1 else None
            row = {"day": day, "sweep": num, "file": os.path.basename(fp)[:18], "dir": s["dir"],
                   "partial": s["partial"], "regime": reg, "regime_share": c.count(reg) / len(c),
                   "t": s["t_start"], "line_rate": lr, "scan_nm": s.get("scan_size_nm") or st.get("scan_size_nm"),
                   "kiga": st.get("ki"), "setpoint_pa": sp_pa, "H": H, "px": npx[a],
                   "lost_px": float(np.mean(lost[a:b + 1])), "clip_px": float(np.mean(clip[a:b + 1]))}
            rows.append(row)
            if not s["partial"] and lr:
                key = (reg, round(lr), row["scan_nm"], row["kiga"], sp_pa, npx[a])
                groups[key].append((row, s, H))
        # choose up to K sweeps per group, spread in time; image metrics in one more pass
        pick = {}
        for key, g in groups.items():
            for row, s, H in g[:: max(1, len(g) // K)][:K]:
                pick[row["sweep"]] = (row, s, H)
        want = {}
        for num, (row, s, H) in pick.items():
            for i in range(s["first_record"], s["last_record"] + 1):
                want[i] = num
        imgs = {num: {k: np.full((H, row["px"] // 2), np.nan) for k in ("zt", "zr", "et", "er")}
                for num, (row, s, H) in pick.items()}
        specs = defaultdict(lambda: [None, None, 0])
        for i, (t, ln, z, e) in enumerate(frame_logger.read_frames(fp)):
            num = want.get(i)
            if num is None:
                continue
            row, s, H = pick[num]
            if len(z) != row["px"]:
                continue
            raw = lines[i] % (2 * H)
            if R.direction(raw, H) != s["dir"]:
                continue
            r = R.fold_row(raw, H)
            half = len(z) // 2
            im = imgs[num]
            im["zt"][r] = z[:half]; im["zr"][r] = z[half:2 * half][::-1]
            im["et"][r] = e[:half]; im["er"][r] = e[half:2 * half][::-1]
            x = np.arange(len(z))
            sp = specs[num]
            for j, arr in enumerate((z.astype(float), e.astype(float))):
                d = arr - np.polyval(np.polyfit(x, arr, 1), x)
                p = np.abs(np.fft.rfft(d * np.hanning(len(d)))) ** 2
                sp[j] = p if sp[j] is None else sp[j] + p
            sp[2] += 1
        prev = {}
        for num in sorted(pick):
            row, s, H = pick[num]
            im = imgs[num]
            if np.isnan(im["et"]).mean() > 0.3:
                continue
            m = {}
            for name, a, b in (("z", im["zt"], im["zr"]), ("e", im["et"], im["er"])):
                L = (a - b) / 2.0
                L = L - np.nanmean(L, axis=1, keepdims=True)
                prof = np.nanmean(L, axis=0)
                tot = np.nanmean(np.nanvar(L, axis=1))
                S = _plane((a + b) / 2.0)
                S = S - np.nanmean(S, axis=1, keepdims=True)
                vL, vS = np.nanvar(L), np.nanvar(S)
                dr = np.nanmean(np.diff(S, axis=0) ** 2); dc = np.nanmean(np.diff(S, axis=1) ** 2)
                m[name] = {"dome_pp": float(np.nanmax(prof) - np.nanmin(prof)) if np.isfinite(prof).any() else None,
                           "locked": float(np.nanvar(prof) / tot) if tot > 0 else None,
                           "lag_share": float(vL / (vL + vS)) if vL + vS > 0 else None,
                           "anisotropy": float(dr / dc) if dc > 0 else None,
                           "S_rms": float(np.sqrt(vS)), "L_rms": float(np.sqrt(vL)),
                           "x_slope_per_px": float(np.nanmedian(np.nanmean(np.diff((a + b) / 2, axis=1), axis=1)))}
                if name == "e":
                    key = (row["regime"], s["dir"], row["file"])
                    pv = prev.get(key)
                    if pv is not None and pv.shape == S.shape:
                        ok = np.isfinite(S) & np.isfinite(pv)
                        m["e"]["repeat"] = float(np.corrcoef(S[ok], pv[ok])[0, 1]) if ok.sum() > 100 else None
                    prev[key] = S
            sp = specs[num]
            if sp[2]:
                f = np.arange(len(sp[0])) * row["line_rate"]
                m["tones_z"] = _tones(f, sp[0] / sp[2], 2 * row["line_rate"], f[-1])
                m["tones_e"] = _tones(f, sp[1] / sp[2], 2 * row["line_rate"], f[-1])
            row["img"] = m
    return rows


def main():
    days = sorted(d for d in os.listdir(DATA) if glob.glob(os.path.join(DATA, d, "*.frames")))
    allrows = []
    for d in days:
        print("..", d, flush=True)
        allrows += analyse_day(d)
    json.dump(allrows, open(os.path.join(HERE, "catalogue2.json"), "w"), indent=1)
    print("sweeps", len(allrows), "with images", sum("img" in r for r in allrows))


if __name__ == "__main__":
    main()
