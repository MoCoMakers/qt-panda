"""RV6 (re-validation, 2026-10-25): the simulator re-run in the CORRECTED regime.

Earlier path comparison / ladder (analysis/sim) used truths whose relief sat inside the junction
window (sysid A14: too gentle) and had no sample tilt.  Here:
  truth   = analysis/sim/truths.synthetic() (Au(111)-like: 2.35 Å monatomic step, lattice patch,
            mounds, hollow, roughness) with every feature EXCEPT the step scaled x2 (the study's
            fitted relief; relief x kappa is degenerate, A14), the step kept at 2.35 Å;
  tilt    = Oct 22 measured (D48 pairs, tracking sweeps): -95 Z units/px across rows, +22 along X
            at 30 nm / 256 px, converted with the simulator's Z gain (loop_sim z_gain, placeholder
            calibration: STATED ASSUMPTION) -> Å per nm;
  drift   = X-Y stage drift 66 pm/s (Oct 22), Z drift 0.39 Å/s (compare_paths' value).
Parts (outputs rv6.json):
  A  settings sweep on the raster (partial frames, 64 lines x 256 px, 14 nm): setpoint x KIGA x
     line rate -> valid-tick share, per-pixel no-current / clipped, morphology correlation of
     Z, error and combined height vs the truth along the path; plus the OLD regime for contrast.
  B  scan-path comparison, full frames (256 x 256 px, 14 nm), at the best two settings of A.
  C  (S4) tilt vs Z-drift separation (D48 up/down pairs) in-range vs out-of-range regime.
  D  (S5) Au(111) lattice (0.288 nm) and herringbone (~6.3 nm) detectability per frame.
"""
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
SIM = os.path.join(QT, "analysis", "sim")
sys.path.insert(0, QT); sys.path.insert(0, SIM)
import reconstruct as R  # noqa: E402
import scan_paths as SP  # noqa: E402
import scan_sim as M  # noqa: E402
import truths as T  # noqa: E402

ISR = 1e5
G = M.LS.z_gain_A_per_unit(M.PHYS["kappa"])            # Å per Z unit (placeholder Z calibration)
PX_OCT22 = 30.0 / 256
TILT = (22 * G / PX_OCT22, -95 * G / PX_OCT22)          # Å/nm along x, y (Oct 22, D48)
OUT = {"assumptions": {"z_gain_A_per_unit": G, "tilt_A_per_nm": TILT,
                       "relief_scale": 2.0, "stage_drift_nm_s": (0.0, -0.066), "zdrift_A_s": 0.39}}


def truth(relief=2.0, lattice_all=False, herringbone=False):
    base = T.synthetic()
    n = base.h.shape[0]; px = base.px
    u = (np.arange(n) - (n - 1) / 2) * px
    X, Y = np.meshgrid(u, u)
    step = 2.35 * (X * 0.8 + Y * 0.6 > 3.0)
    h = (base.h - step) * relief + step
    if lattice_all:
        a = 0.288; k = 4 * np.pi / (np.sqrt(3) * a)
        h += 0.3 * sum(np.cos(k * (X * np.cos(t) + Y * np.sin(t))) for t in (0, 2 * np.pi / 3, 4 * np.pi / 3)) / 3
    if herringbone:
        h += 0.15 * np.cos(2 * np.pi * X / 6.3)          # ridge pairs simplified to one period
    return M.Truth(h - np.median(h), px, f"synthetic corrected relief x{relief}")


def phys(regime="corrected"):
    p = dict(M.PHYS, drift_nm_s=(0.0, -0.066), zdrift_A_s=0.39)
    if regime == "corrected":
        p["tilt_A_per_nm"] = TILT
    return p


def _corr(a, b):
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < 10 or np.std(a[m]) == 0 or np.std(b[m]) == 0:
        return float("nan")
    return float(np.corrcoef(a[m], b[m])[0, 1])


def _detrend_rows(a):
    """Remove each line's mean (the per-line offset any display row-aligns away)."""
    return a - np.nanmean(a, axis=1, keepdims=True)


def path_metrics(fo, setpoint_pa):
    f = fo[0]
    sp = int(round(setpoint_pa / M.PHYS["pa_per_count"]))
    lost, clip = R.current_shares(f["err"], sp)
    half = f["z_A"].shape[1] // 2
    ht = _detrend_rows(f["h_true"][:, :half])
    z = _detrend_rows(f["z_A"][:, :half])
    e = _detrend_rows(-f["err"][:, :half].astype(float))
    hc = _detrend_rows(f["h_comb"][:, :half])
    return {"valid_ticks": float(np.nanmean(f["h_valid"])), "no_current_px": lost, "clipped_px": clip,
            "corr_z": _corr(z, ht), "corr_err": _corr(e, ht), "corr_combined": _corr(hc, ht)}


def part_a():
    res = []
    tr2, tr1 = truth(2.0), truth(1.0)
    for regime, tr in (("corrected", tr2), ("old", tr1)):
        for rate in (2.0, 10.0, 30.0):
            spp = max(1, int(ISR / (rate * 256)))
            spec = SP.Spec(spp=spp, bins=256, segments=64, scan_size=262144)
            for kiga in (1.1444, 4.6):
                for sp_pa in (200.0, 500.0, 1000.0, 2000.0):
                    if regime == "old" and (kiga, sp_pa) != (4.6, 500.0):
                        continue
                    t0 = time.time()
                    loop = dict(M.LOOP, kiga=kiga, setpoint_pa=sp_pa)
                    fo = M.simulate(tr, SP.default_block(spec), 14.0, phys(regime), loop, verbose=False)
                    r = dict(regime=regime, line_rate_hz=rate, spp=spp, kiga=kiga, setpoint_pa=sp_pa,
                             **path_metrics(fo, sp_pa), sim_s=round(time.time() - t0, 1))
                    res.append(r)
                    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}, flush=True)
    OUT["A_settings"] = res
    return res


def techniques(spec):
    return [("raster", SP.default_block(spec), (0,)),
            ("raster45", SP.make_block("raster", {}, spec, rotation_deg=45.0), (0,)),
            ("crosshatch_pair", SP.make_block("raster", {}, spec, sequence="crosshatch"), (0, 1)),
            ("raster_x2", SP.default_block(spec), (0, 1)),
            ("spiral_arch", SP.make_block("spiral_arch", {"speed": "clv", "turns": 128}, spec), (0,)),
            ("spiral_fermat", SP.make_block("spiral_fermat", {"turns": 128}, spec), (0,)),
            ("loops_centre", SP.make_block("loops_centre", {"loops": 96}, spec), (0,)),
            ("spokes", SP.make_block("spokes", {"spokes": 256}, spec), (0,)),
            ("rose", SP.make_block("rose", {"loops": 256}, spec), (0,))]


def part_b(settings):
    res = []
    tr = truth(2.0)
    p = phys("corrected")
    npx = 128
    for st in settings:
        spp = max(1, int(ISR / (st["line_rate_hz"] * 256)))
        spec = SP.Spec(spp=spp, bins=256, segments=256, scan_size=262144)
        loop = dict(M.LOOP, kiga=st["kiga"], setpoint_pa=st["setpoint_pa"])
        for key, blk, frames in techniques(spec):
            t0 = time.time()
            fo = M.simulate(tr, blk, 14.0, p, loop, frames=frames, verbose=False)
            t_ref = float(np.concatenate([f["t_s"].ravel() for f in fo]).mean())
            ref = M.truth_grid(tr, 14.0, npx, t_ref, p["drift_nm_s"])
            _, cnt = M.grid(fo, 14.0, npx, drift=p["drift_nm_s"], t_ref=t_ref)
            for f in fo:
                f["z_dc"] = f["z_A"] + p["zdrift_A_s"] * (f["t_s"] - t_ref)
                f["h_dc"] = f["h_comb"] + p["zdrift_A_s"] * (f["t_s"] - t_ref)
            kw = dict(drift=p["drift_nm_s"], t_ref=t_ref)
            reg, _ = M.grid(fo, 14.0, npx, channel="h_dc", pos=("xa_nm", "ya_nm"), method="hybrid", **kw)
            raw, _ = M.grid(fo, 14.0, npx, channel="z_dc", **kw)
            fs = 1e6 / p["tick_us"]
            sc = M.scores(reg, cnt, ref, blk, fo, 14.0, fs)
            sc_raw = M.scores(raw, cnt, ref, blk, fo, 14.0, fs)
            valid = float(np.nanmean(np.concatenate([f["h_valid"].ravel() for f in fo])))
            r = dict(setting=st, path=key, frames=len(frames), seconds=len(frames) * spec.ticks_per_frame / ISR,
                     corr_registered=sc["corr"], corr_z_only=sc_raw["corr"], rmse_A=sc["rmse_A"],
                     coverage=sc["coverage"], largest_hole_nm=sc["largest_hole_nm"],
                     drive_100_300Hz=sc["drive_100_300Hz"], valid_ticks=valid, sim_s=round(time.time() - t0, 1))
            res.append(r)
            print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k != "setting"},
                  st["line_rate_hz"], st["kiga"], st["setpoint_pa"], flush=True)
    OUT["B_paths"] = res
    return res


def part_c():
    """S4: up/down pairs on the raster, known tilt + Z drift; recovered vs true."""
    res = []
    for relief in (0.5, 2.0):                         # 0.5: current mostly in range; 2.0: real regime
        spec = SP.Spec(spp=39, bins=256, segments=256, scan_size=262144)
        p = phys("corrected"); p["drift_nm_s"] = (0.0, 0.0)
        fo = M.simulate(truth(relief), SP.default_block(spec), 14.0, p, dict(M.LOOP), verbose=False)
        f = fo[0]
        H, half = 128, 128
        z = f["z_A"]; t = f["t_s"]
        up = z[:H, :half]
        down = z[H:, :half][::-1]                     # fold the down sweep onto physical rows
        dt_row = float(np.mean(np.diff(t[:H, 0])))
        pu, pd = R.plane_fit(up), R.plane_fit(down)
        est = R.tilt_and_zdrift({"gx": pu[0], "gy": pu[1], "dt_row": dt_row},
                                {"gx": pd[0], "gy": pd[1], "dt_row": dt_row})
        px = 14.0 / half
        sp = int(round(M.LOOP["setpoint_pa"] / M.PHYS["pa_per_count"]))
        lost, clip = R.current_shares(f["err"], sp)
        r = {"relief": relief, "no_current_px": lost, "clipped_px": clip,
             "true_tilt_x_A_per_px": TILT[0] * px, "true_tilt_y_A_per_px": TILT[1] * px,
             "true_zdrift_A_s": -p["zdrift_A_s"],
             "est_tilt_x": est["tilt_x"], "est_tilt_y": est["tilt_y"], "est_zdrift_A_s": est["zdrift_per_s"]}
        res.append(r)
        print({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()}, flush=True)
    OUT["C_tilt_zdrift"] = res
    return res


def part_d():
    """S5: lattice / herringbone peak SNR per frame from the simulated Z (and error) image."""
    res = []
    tr = truth(2.0, lattice_all=True, herringbone=True)
    p = phys("corrected"); p["drift_nm_s"] = (0.0, 0.0)
    for scan_nm in (8.0, 14.0, 30.0):
        spec = SP.Spec(spp=39, bins=256, segments=256, scan_size=262144)
        fo = M.simulate(tr, SP.default_block(spec), scan_nm, p, dict(M.LOOP), verbose=False)
        f = fo[0]; half = 128
        for ch, img in (("z", f["z_A"][:128, :half]), ("err", -f["err"][:128, :half].astype(float))):
            a = img - np.nanmean(img, axis=1, keepdims=True)
            a = np.nan_to_num(a - np.nanmean(a))
            P = np.abs(np.fft.fftshift(np.fft.fft2(a * np.outer(np.hanning(128), np.hanning(128))))) ** 2
            fr = np.fft.fftshift(np.fft.fftfreq(128, scan_nm / half))      # cycles per nm
            FX, FY = np.meshgrid(fr, fr); kr = np.hypot(FX, FY)

            def snr(k0, tol):
                ring = np.abs(kr - k0) < tol
                bg = (np.abs(kr - k0) > 2 * tol) & (np.abs(kr - k0) < 6 * tol)
                if not ring.any() or not bg.any():
                    return None
                return float(P[ring].max() / np.median(P[bg]))
            nyq = half / (2 * scan_nm)
            k_lat = 2 / (math.sqrt(3) * 0.288)                              # first-order spot (1/nm)
            res.append({"scan_nm": scan_nm, "px_nm": scan_nm / half, "channel": ch,
                        "nyquist_per_nm": nyq, "lattice_resolvable": bool(k_lat < nyq),
                        "lattice_peak_snr": snr(k_lat, 0.15) if k_lat < nyq else None,
                        "herringbone_peak_snr": snr(1 / 6.3, 0.03)})
            print(res[-1], flush=True)
    OUT["D_lattice"] = res
    return res


def main():
    a = part_a()
    corr = [r for r in a if r["regime"] == "corrected"]
    best = sorted(corr, key=lambda r: -(r["corr_err"] if np.isfinite(r["corr_err"]) else -1))[:2]
    part_b([{k: b[k] for k in ("line_rate_hz", "kiga", "setpoint_pa")} for b in best])
    part_c()
    part_d()
    json.dump(OUT, open(os.path.join(HERE, "rv6.json"), "w"), indent=1, default=float)
    print("written rv6.json")


if __name__ == "__main__":
    main()
