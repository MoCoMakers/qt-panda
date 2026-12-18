"""Artifact catalogue over every recorded .frames file (sysid study, 2026-10-24).

Read-only on TeamUpdate/data: streams each recording twice (frame_logger.read_frames), builds
sweeps in memory (reconstruct.build_sweeps; nothing is written next to the data), and measures
per recording:

  timing      real line rate from record times (largest gap-free run)
  current     share of pixels that are mostly no-current / mostly clipped, from the error channel
  spectra     mean power spectrum of each line (time order), Z and error -> tones in Hz
  wobble      spectrum of the per-line mean Z (slow axis, sampled at the line rate)
  drift       Z drift: slope of line-mean Z against time (units/s), per gap-free run
  per sweep   (up to N_SWEEPS complete sweeps, slip-corrected rows)
              lag part L = (trace - retrace)/2 per row: dome peak-to-peak, line-locked share
              fold S = (trace + retrace)/2: row-to-row / column-to-column gradient energy
              the same for the error channel
              repeat correlation of S with the previous same-direction sweep (tip changes)

Output: catalogue.json (one entry per recording).  Deterministic; ~minutes for all days.
"""
import glob
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, QT)
sys.path.insert(0, os.path.join(QT, "analysis", "sim"))
import frame_logger                       # noqa: E402
import reconstruct as R                   # noqa: E402
import loop_sim as LS                     # noqa: E402

DATA = os.path.abspath(os.path.join(QT, "..", "..", "..", "TeamUpdate", "data"))
N_SWEEPS = 30
PA_PER_COUNT = 3.125                      # 1X preamp (PHYSICS_MODELS section 2)
SCAN_OFFSET = 55                          # phantom no-current reading while scanning (OI-3)


def _err_levels(setpoint_pa):
    sp = int(round(setpoint_pa / PA_PER_COUNT))
    setlog = int(LS.LT[sp])
    return setlog - int(LS.LT[SCAN_OFFSET]), setlog - int(LS.LT[32767])   # lost (+), clipped (-)


def _runs(t, gap=1.0):
    """Index ranges of gap-free stretches of record times."""
    cut = np.flatnonzero(np.diff(t) > gap) + 1
    edges = np.concatenate([[0], cut, [len(t)]])
    return [(a, b) for a, b in zip(edges[:-1], edges[1:]) if b - a >= 8]


def _plane(a):
    m = np.isfinite(a)
    if m.sum() < 10:
        return a
    yy, xx = np.nonzero(m)
    A = np.c_[np.ones(len(xx)), xx, yy]
    c, *_ = np.linalg.lstsq(A, a[m], rcond=None)
    Y, X = np.indices(a.shape)
    return a - (c[0] + c[1] * X + c[2] * Y)


def _tones(freqs, psd, fmin, fmax, k=6):
    """Peaks standing out of their neighbourhood (ratio to the local median)."""
    sel = (freqs >= fmin) & (freqs <= fmax)
    f, p = freqs[sel], psd[sel]
    out = []
    for i in range(1, len(p) - 1):
        lo, hi = max(0, i - 6), min(len(p), i + 7)
        nb = np.median(np.r_[p[lo:i - 1], p[i + 2:hi]]) if hi - lo > 4 else np.median(p)
        if p[i] >= p[i - 1] and p[i] >= p[i + 1] and nb > 0 and p[i] / nb > 3:
            out.append((float(f[i]), float(p[i] / nb)))
    out.sort(key=lambda v: -v[1])
    return out[:k]


def _sweep_metrics(Z, E):
    zt, zr = Z
    et, er = E
    res = {}
    for name, (a, b) in (("z", (zt, zr)), ("e", (et, er))):
        L = (a - b) / 2.0
        L = L - np.nanmean(L, axis=1, keepdims=True)
        prof = np.nanmean(L, axis=0)
        tot = np.nanmean(np.nanvar(L, axis=1))
        S = _plane((a + b) / 2.0)
        S = S - np.nanmean(S, axis=1, keepdims=True)           # line-levelled (Oct 15 practice)
        dr = np.nanmean(np.diff(S, axis=0) ** 2)
        dc = np.nanmean(np.diff(S, axis=1) ** 2)
        res[name] = {"dome_pp": float(np.nanmax(prof) - np.nanmin(prof)),
                     "dome_rms": float(np.sqrt(np.nanmean(prof ** 2))),
                     "locked_share": float(np.nanvar(prof) / tot) if tot > 0 else None,
                     "lag_share": float(np.nanvar(L) / (np.nanvar(L) + np.nanvar(S)))
                     if np.nanvar(L) + np.nanvar(S) > 0 else None,
                     "anisotropy": float(dr / dc) if dc > 0 else None,
                     "S_rms": float(np.sqrt(np.nanmean(S ** 2)))}
        res[name + "_profile"] = [float(v) for v in prof[:: max(1, len(prof) // 32)]]
        res[name + "_S"] = S
    return res


def analyse(fp):
    side = frame_logger.read_sidecar(fp)
    st = side.get("settings", {})
    # pass 1: per-record statistics (streamed)
    t, line, npx = [], [], []
    zmean, emean, lost, clip = [], [], [], []
    sp_pa = float(st.get("setpoint_pa") or 1000.0)
    e_lost, e_clip = _err_levels(sp_pa)
    spec_z = spec_e = None
    nspec = 0
    for tt, ln, z, e in frame_logger.read_frames(fp):
        n = len(z)
        t.append(tt); line.append(ln); npx.append(n)
        zf = z.astype(np.float64); ef = e.astype(np.float64)
        zmean.append(zf[: n // 2].mean()); emean.append(ef.mean())
        lost.append(float((ef > 0.5 * e_lost).mean())); clip.append(float((ef < 0.5 * e_clip).mean()))
        if n == (npx[0]) and n >= 64:
            x = np.arange(n)
            for arr, key in ((zf, "z"), (ef, "e")):
                d = arr - np.polyval(np.polyfit(x, arr, 1), x)
                p = np.abs(np.fft.rfft(d * np.hanning(n))) ** 2
                if key == "z":
                    spec_z = p if spec_z is None else spec_z + p
                else:
                    spec_e = p if spec_e is None else spec_e + p
            nspec += 1
    if len(t) < 50:
        return None
    t = np.array(t); npx = np.array(npx)
    runs = _runs(t)
    big = max(runs, key=lambda ab: ab[1] - ab[0])
    lr = (big[1] - big[0] - 1) / (t[big[1] - 1] - t[big[0]])
    n0 = int(npx[0])
    H = R.derive_height(st, [(0, 0, np.zeros(n0), None)])
    recs_light = [(t[i], line[i], np.empty(npx[i]), None) for i in range(len(t))]
    sweeps, _ = R.build_sweeps(recs_light, H)
    lines, _ = R.line_indices(recs_light, H, "slip_corrected", firmware=side.get("firmware"))
    out = {"file": os.path.relpath(fp, DATA), "n_records": len(t), "px_per_line": n0, "H": H,
           "line_rate_req": st.get("line_rate_hz"), "line_rate_real": float(lr),
           "kiga": st.get("ki", st.get("kiga")), "setpoint_pa": sp_pa,
           "scan_nm": st.get("scan_size_nm"), "duration_s": float(t[-1] - t[0]),
           "frac_lost_px": float(np.mean(lost)), "frac_clip_px": float(np.mean(clip))}
    # spectra: line spectrum bins are multiples of the line rate (one line = 1/lr s)
    if nspec:
        f = np.arange(len(spec_z)) * lr
        out["line_tones_z"] = _tones(f, spec_z / nspec, lr * 2, f[-1])
        out["line_tones_e"] = _tones(f, spec_e / nspec, lr * 2, f[-1])
    # slow axis: per-line mean Z within the longest run, sampled at the line rate
    zm = np.array(zmean)[big[0]:big[1]]
    if len(zm) > 256:
        zm = zm - np.polyval(np.polyfit(np.arange(len(zm)), zm, 2), np.arange(len(zm)))
        seg = 256
        P = None
        for k in range(0, len(zm) - seg + 1, seg // 2):
            p = np.abs(np.fft.rfft(zm[k:k + seg] * np.hanning(seg))) ** 2
            P = p if P is None else P + p
        fw = np.fft.rfftfreq(seg, 1.0 / lr)
        out["slow_tones_z"] = _tones(fw, P, 0.3, lr / 2)
    # Z drift per gap-free run (units/s): robust slope of line-mean Z
    rates = []
    zmean = np.array(zmean)
    for a, b in runs:
        if t[b - 1] - t[a] > 20:
            rates.append(float(np.polyfit(t[a:b] - t[a], zmean[a:b], 1)[0]))
    out["z_drift_units_s"] = rates
    # pass 2: images of N_SWEEPS complete sweeps, spread through the recording
    full = [s for s in sweeps if not s["partial"]]
    pick = full[:: max(1, len(full) // N_SWEEPS)][:N_SWEEPS]
    want = {}
    for s in pick:
        for i in range(s["first_record"], s["last_record"] + 1):
            want[i] = s["i"]
    imgs = {s["i"]: {k: np.full((H, n0 // 2), np.nan) for k in ("zt", "zr", "et", "er")} for s in pick}
    dirs = {s["i"]: s["dir"] for s in pick}
    for i, (_, _, z, e) in enumerate(frame_logger.read_frames(fp)):
        si = want.get(i)
        if si is None or len(z) != n0:
            continue
        raw = lines[i] % (2 * H)
        if R.direction(raw, H) != dirs[si]:
            continue                       # D39: rows of the other direction are not placed
        row = R.fold_row(raw, H)
        half = n0 // 2
        img = imgs[si]
        img["zt"][row] = z[:half]; img["zr"][row] = z[half:2 * half][::-1]
        img["et"][row] = e[:half]; img["er"][row] = e[half:2 * half][::-1]
    per, prev = [], {}
    for s in pick:
        im = imgs[s["i"]]
        if np.isnan(im["zt"]).mean() > 0.3:
            continue
        m = _sweep_metrics((im["zt"], im["zr"]), (im["et"], im["er"]))
        rep = None
        p = prev.get(s["dir"])
        if p is not None:
            a, b = m["e_S"], p
            ok = np.isfinite(a) & np.isfinite(b)
            if ok.sum() > 100:
                rep = float(np.corrcoef(a[ok], b[ok])[0, 1])
        prev[s["dir"]] = m["e_S"]
        per.append({"sweep": s["i"], "dir": s["dir"], "t": s["t_start"] - t[0], "repeat_e": rep,
                    **{k: v for k, v in m.items() if not k.endswith("_S")}})
    out["sweeps"] = per
    return out


def main():
    files = sorted(glob.glob(os.path.join(DATA, "*", "*.frames")))
    res = []
    for fp in files:
        print("..", os.path.relpath(fp, DATA), flush=True)
        try:
            r = analyse(fp)
        except MemoryError:
            r = None
        if r:
            res.append(r)
    with open(os.path.join(HERE, "catalogue.json"), "w") as f:
        json.dump(res, f, indent=1)
    print("wrote catalogue.json", len(res))


if __name__ == "__main__":
    main()
