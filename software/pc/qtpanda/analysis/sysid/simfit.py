"""Which INPUT puts the simulated loop into the real regime?  (sysid, 2026-10-24)

The loop model is exact (loop_identity.py, dome.py), so the simulator's missing dome (OI-18) and
its too-high usable current (A12) must come from what the loop is fed.  At #1802-#1812-like
settings (Sep 24: 1 tick/pixel, 512 px, ~200 lines/s, 27.1 nm, KIGA 1.1444, 1000 pA) this sweeps
two candidate inputs on the synthetic gold truth (step, mounds, hollow, roughness):
  relief  scale factor on the truth heights
  vib     amplitude (Å) of a 158.7 Hz Z vibration in the gap (the measured Z resonance)
and scores each run on the same metrics as the real sweeps (pixel-mean thresholds as in
catalogue.py): share of mostly-no-current / mostly-clipped pixels, dome peak-to-peak of the Z lag
profile, line-locked share.  Lateral piezo off (commanded positions) to isolate the junction.
Output: simfit.json
"""
import itertools
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
SIM = os.path.join(QT, "analysis", "sim")
sys.path.insert(0, QT); sys.path.insert(0, SIM); sys.path.insert(0, HERE)
import scan_paths as SP  # noqa: E402
import scan_sim as M  # noqa: E402
import truths as T  # noqa: E402
from catalogue import _err_levels  # noqa: E402

SPEC = SP.Spec(spp=1, bins=512, segments=512, scan_size=262144)
SCAN_NM = 27.1
LOOP = dict(M.LOOP, kiga=1.1444, setpoint_pa=1000.0)
REAL = {"lost_px": 0.50, "clip_px": 0.27, "dome_pp_z": 145.0}   # #1802-#1812 (dome.json)


def run(truth, relief, vib, f_vib=158.7, seed=1, phys_over=None):
    phys = dict(M.PHYS, **(phys_over or {}))
    blk = SP.default_block(SPEC)
    n, x, y = SP.frame_ticks(blk, 0)
    upn = M.nm_per_unit(SCAN_NM, SPEC)
    xc = (x - SPEC.xo) * upn; yc = (y - SPEC.yo) * upn
    t = n * phys["tick_us"] * 1e-6
    rng = np.random.default_rng(seed)
    h = truth.at(xc, yc) * relief + vib * np.sin(2 * math.pi * f_vib * t + rng.uniform(0, 6.28))
    g = M.LS.z_gain_A_per_unit(phys["kappa"])
    zo, eo, _ = M.run_loop(h, phys, LOOP, g, seed)
    shp = (SPEC.segments, SPEC.bins)
    Z = zo.reshape(shp + (SPEC.spp,)).mean(-1); E = eo.reshape(shp + (SPEC.spp,)).mean(-1)
    e_lost, e_clip = _err_levels(LOOP["setpoint_pa"])
    lost = float((E > 0.5 * e_lost).mean()); clip = float((E < 0.5 * e_clip).mean())
    H, half = 256, 256
    up = Z[:H]
    tr, re = up[:, :half], up[:, half:][:, ::-1]
    L = (tr - re) / 2; L = L - L.mean(1, keepdims=True)
    prof = L.mean(0)
    return {"relief": relief, "vib_A": vib, "lost_px": lost, "clip_px": clip,
            "dome_pp_z": float(np.ptp(prof)), "locked": float(prof.var() / L.var()) if L.var() > 0 else None,
            "L_rms": float(L.std())}


def main():
    truth = T.synthetic()
    res = []
    for relief, vib in itertools.product((0.25, 0.5, 1.0, 2.0, 4.0), (0.0, 0.1, 0.3, 0.6, 1.0)):
        r = run(truth, relief, vib)
        d = math.sqrt(((r["lost_px"] - REAL["lost_px"]) / 0.05) ** 2 + ((r["clip_px"] - REAL["clip_px"]) / 0.05) ** 2
                      + (math.log(max(r["dome_pp_z"], 1) / REAL["dome_pp_z"]) / 0.5) ** 2)
        r["distance"] = d
        res.append(r)
        print({k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()}, flush=True)
    res.sort(key=lambda r: r["distance"])
    json.dump({"real_target": REAL, "runs": res}, open(os.path.join(HERE, "simfit.json"), "w"), indent=1)
    print("best:", res[:3])


if __name__ == "__main__":
    main()
