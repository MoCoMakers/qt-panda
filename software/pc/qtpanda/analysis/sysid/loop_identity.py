"""Loop identity check on every recording (sysid, 2026-10-24).  Read-only on the data.

The firmware's PI (FW 5.6, stm_firmware.hpp step 3) is z_pos = (Kp_isr*err + iTerm) >> 32 with
iTerm += Ki_isr*err every tick and Ki_isr = KIGA*65536.  Each recorded pixel is the mean of
z_pos and of err over `spp` consecutive ticks.  So, between consecutive pixels k and k+1 of a
line (contiguous in time, trace then retrace):

    dZ_k = z[k+1] - z[k] ~= a * (e[k] + e[k+1]) / 2  +  b * (e[k+1] - e[k])
    a = spp * KIGA / 65536,   b = Kp_isr / 2^32 (0 when KPGA = 0)

This is an exact consequence of the firmware arithmetic (no physics), up to the curvature of err
inside a pixel.  Fitting a and b per recording tests: the loop model itself, the effective
samples per pixel (hence the real ISR rate / timing), the gain the loop really ran with, and any
proportional term.  Pixels near the Z rails (clamped) are excluded.

Output: loop_identity.json.
"""
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, QT)
import frame_logger  # noqa: E402

DATA = os.path.abspath(os.path.join(QT, "..", "..", "..", "TeamUpdate", "data"))
RAIL = 500_000
MAX_LINES = 4000


def fit(fp):
    side = frame_logger.read_sidecar(fp)
    st = side.get("settings", {})
    kiga = float(st.get("ki") or st.get("kiga") or 0) or None
    X1, X2, Y, ts = [], [], [], []
    n_lines = 0
    t0 = None
    for t, ln, z, e in frame_logger.read_frames(fp):
        t0 = t if t0 is None else t0
        n_lines += 1
        if n_lines > MAX_LINES:
            break
        z = z.astype(np.float64); e = e.astype(np.float64)
        ok = (np.abs(z[:-1]) < RAIL) & (np.abs(z[1:]) < RAIL)
        dz = np.diff(z)[ok]
        X1.append(((e[:-1] + e[1:]) / 2)[ok]); X2.append(np.diff(e)[ok]); Y.append(dz)
        ts.append(t)
    if not Y:
        return None
    x1, x2, y = np.concatenate(X1), np.concatenate(X2), np.concatenate(Y)
    keep = np.isfinite(y)
    A = np.c_[x1[keep], x2[keep]]
    coef, *_ = np.linalg.lstsq(A, y[keep], rcond=None)
    pred = A @ coef
    vy = np.var(y[keep])
    if vy == 0:                            # Z never moved: feedback off (constant height)
        return {"file": os.path.relpath(fp, DATA), "kiga": kiga, "feedback": "off (Z constant)"}
    r2 = 1 - np.var(y[keep] - pred) / vy
    a_only = float(np.dot(x1[keep], y[keep]) / np.dot(x1[keep], x1[keep]))
    r2a = 1 - np.var(y[keep] - a_only * x1[keep]) / vy
    px = None
    for _, _, z, _ in frame_logger.read_frames(fp):
        px = len(z); break
    tt = np.array(ts)
    dt = np.diff(tt)
    lr = 1.0 / np.median(dt[dt > 0]) if (dt > 0).any() else None
    big = tt[-1] - tt[0]
    lr_mean = (len(tt) - 1) / big if big > 0 else None
    out = {"file": os.path.relpath(fp, DATA), "kiga": kiga, "px": px, "lines_used": len(ts),
           "a": float(coef[0]), "b": float(coef[1]), "r2": float(r2) if r2 is not None else None,
           "a_only": a_only, "r2_a_only": float(r2a), "line_rate_mean": lr_mean}
    if kiga:
        out["spp_est"] = float(coef[0] * 65536 / kiga)
        out["spp_est_a_only"] = float(a_only * 65536 / kiga)
        if lr_mean and px:
            out["isr_hz_est"] = float(out["spp_est"] * lr_mean * px)
    out["kp_isr_est"] = float(coef[1] * 2 ** 32)
    return out


def main():
    res = []
    for fp in sorted(glob.glob(os.path.join(DATA, "*", "*.frames"))):
        r = fit(fp)
        if r and "a" not in r:
            res.append(r); print(r["file"][:40], r["feedback"]); continue
        if r:
            res.append(r)
            print(f"{r['file'][:40]:40s} KIGA {r['kiga']} px {r['px']} a {r['a']:.5f} b {r['b']:.3g} "
                  f"R2 {r['r2']:.4f} spp_est {r.get('spp_est', float('nan')):.2f} "
                  f"isr~{r.get('isr_hz_est', float('nan')):.0f} Hz", flush=True)
    json.dump(res, open(os.path.join(HERE, "loop_identity.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
