"""Regime map: when does the junction stay in range, and how faithful is the error channel?
(sysid, 2026-10-24)

The fitted regime (simfit.py) has the real Sep 24 #1802-#1812 statistics at relief x2 on the
synthetic gold truth.  Holding that surface, vary what the operator controls:
  line rate (spp 1 / 3 / 10 at 512 px, 100 kHz: 196 / 65 / 20 lines per s)
  KIGA      1.1444 / 4.6
  offset    -55 (FW 5.6 scan-time phantom, abs()) / 0 (F4: offset removed, signed current)
Scores per run:
  valid_ticks   share of ticks whose current is neither lost nor clipped (what the combined
                height estimate can use; the ladder recreates the truth at >= 0.99 where valid)
  lost_px/clip_px, dome_pp_z
  err_vs_truth  correlation of the error image (up sweep, -err) with the truth sampled at the
                pixel positions (how much morphology the error channel itself carries)
Plus the junction window: heights the current stays measurable over, from the noise / offset
floor to the clip, for each setpoint (pure arithmetic, kappa as assumed).
Output: regime.json
"""
import itertools
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import simfit as F  # noqa: E402

M, SP = F.M, F.SP


def window_table(kappa=1.025, pa_per_count=3.125, noise=4.0):
    rows = []
    for sp_pa in (100, 200, 500, 1000):
        spc = sp_pa / pa_per_count
        for name, floor in (("FW 5.6 (offset 55, abs)", 55.0), ("F4 (offset removed, 5 sigma)", 5 * noise)):
            up = math.log(spc / floor) / (2 * kappa) if spc > floor else float("nan")
            down = math.log(32767 / spc) / (2 * kappa)
            rows.append({"setpoint_pa": sp_pa, "case": name, "farther_A": up, "closer_A": down,
                         "window_A": (up + down) if up == up else float("nan")})
    return rows


def run(truth, spp, kiga, offset, relief=2.0):
    spec = SP.Spec(spp=spp, bins=512, segments=512, scan_size=262144)
    phys = dict(M.PHYS, scan_offset=float(-abs(offset)) if offset else 0.0)
    loop = dict(F.LOOP, kiga=kiga)
    blk = SP.default_block(spec)
    n, x, y = SP.frame_ticks(blk, 0)
    upn = M.nm_per_unit(F.SCAN_NM, spec)
    xc = (x - spec.xo) * upn; yc = (y - spec.yo) * upn
    h = truth.at(xc, yc) * relief
    g = M.LS.z_gain_A_per_unit(phys["kappa"])
    zo, eo, hc = M.run_loop(h, phys, loop, g, 1)
    shp = (spec.segments, spec.bins, spec.spp)
    Z = zo.reshape(shp).mean(-1); E = eo.reshape(shp).mean(-1); Ht = h.reshape(shp).mean(-1)
    e_lost, e_clip = F._err_levels(loop["setpoint_pa"])
    valid = float(np.isfinite(hc).mean())
    up = slice(0, 256)
    et = -E[up, :256]; ht = Ht[up, :256]
    et = et - et.mean(1, keepdims=True); ht = ht - ht.mean(1, keepdims=True)
    corr = float(np.corrcoef(et.ravel(), ht.ravel())[0, 1])
    tr, re = Z[up, :256], Z[up, 256:][:, ::-1]
    L = (tr - re) / 2; L = L - L.mean(1, keepdims=True)
    return {"spp": spp, "lines_per_s": 1e5 / (spp * 512), "kiga": kiga, "offset": offset,
            "valid_ticks": valid, "lost_px": float((E > 0.5 * e_lost).mean()),
            "clip_px": float((E < 0.5 * e_clip).mean()), "dome_pp_z": float(np.ptp(L.mean(0))),
            "err_vs_truth": corr}


def main():
    truth = F.T.synthetic()
    win = window_table()
    for w in win:
        print(w)
    res = []
    for spp, kiga, off in itertools.product((1, 3, 10), (1.1444, 4.6), (55, 0)):
        r = run(truth, spp, kiga, off)
        res.append(r)
        print({k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()}, flush=True)
    json.dump({"window": win, "runs": res}, open(os.path.join(HERE, "regime.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
