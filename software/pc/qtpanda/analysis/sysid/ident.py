"""Identifiability of the simulator's parameters from what v1 recordings can measure.
(sysid, 2026-10-24)

Around the regime that matches Sep 24 #1802-#1812 (simfit.py: synthetic truth, relief x2), each
parameter is moved by a fixed factor and the change of every v1-observable is recorded:
  lost_px, clip_px            share of pixels mostly no-current / mostly clipped (error channel)
  dome_pp_z, locked, L_rms    Z lag-profile size, line-locked share, lag rms
  tr_shift_px                 trace vs retrace X shift of the error channel (cross-correlation)
  S_e_rms                     error-channel fold (surface-like) rms
Sensitivities are scaled by the real sweep-to-sweep spread of each observable (dome.json /
catalogue), giving a matrix J (observables x parameters).  Its singular values and vectors show
which parameter combinations v1 data constrain and which are degenerate.
Output: ident.json
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import simfit as F  # noqa: E402

BASE_RELIEF = 2.0
# parameter: (how to apply, factor)
PARAMS = {
    "relief":     ("relief", 1.5),
    "kappa":      ("phys", 1.5),
    "preamp_hz":  ("phys", 0.33),
    "scan_offset": ("phys", 1.5),
    "adc_noise":  ("phys", 2.0),
    "kiga":       ("loop", 2.0),
    "setpoint_pa": ("loop", 0.5),
    "vib":        ("vib", None),          # 0 -> 0.5 Å
}
OBS = ["lost_px", "clip_px", "dome_pp_z", "locked", "L_rms", "tr_shift_px", "S_e_rms"]
# real sweep-to-sweep spread (1 sigma) used to scale the sensitivities (dome.json, #1802-#1812)
SPREAD = {"lost_px": 0.03, "clip_px": 0.03, "dome_pp_z": 35.0, "locked": 0.1, "L_rms": 15.0,
          "tr_shift_px": 1.0, "S_e_rms": 0.1}          # S_e_rms in relative (log) terms


def extra_metrics(r, E):
    """trace/retrace shift and fold rms of the error image (up sweep)."""
    H, half = 256, 256
    up = E[:H]
    tr, re = up[:, :half], up[:, half:][:, ::-1]
    sh = []
    for a, b in zip(tr[::8], re[::8]):
        a = a - a.mean(); b = b - b.mean()
        c = np.correlate(a, b, mode="full")
        k = int(np.argmax(c)) - (half - 1)
        if abs(k) < 40:
            sh.append(k)
    r["tr_shift_px"] = float(np.median(sh)) if sh else 0.0
    S = (tr + re) / 2
    S = S - S.mean(1, keepdims=True)
    r["S_e_rms"] = float(S.std())


def run(truth, relief=BASE_RELIEF, vib=0.0, phys_over=None, loop_over=None):
    loop_saved = dict(F.LOOP)
    if loop_over:
        F.LOOP.update(loop_over)
    try:
        cap = {}
        orig = F.M.run_loop

        def spy(h, phys, loop, g, seed=1):
            zo, eo, hc = orig(h, phys, loop, g, seed)
            cap["E"] = eo.reshape(F.SPEC.segments, F.SPEC.bins, F.SPEC.spp).mean(-1)
            return zo, eo, hc
        F.M.run_loop = spy
        r = F.run(truth, relief, vib, phys_over=phys_over)
        F.M.run_loop = orig
        extra_metrics(r, cap["E"])
        return r
    finally:
        F.LOOP.clear(); F.LOOP.update(loop_saved)


def main():
    truth = F.T.synthetic()
    base = run(truth)
    print("base", {k: round(base[k], 3) for k in OBS})
    J, rows = [], {}
    for name, (kind, fac) in PARAMS.items():
        if kind == "relief":
            r = run(truth, relief=BASE_RELIEF * fac)
        elif kind == "phys":
            r = run(truth, phys_over={name: F.M.PHYS[name] * fac})
        elif kind == "loop":
            r = run(truth, loop_over={name: F.LOOP[name] * fac})
        else:
            r = run(truth, vib=0.5)
        col = []
        for o in OBS:
            if o == "S_e_rms":
                d = math.log(max(r[o], 1e-9) / max(base[o], 1e-9)) / SPREAD[o]
            else:
                d = (r[o] - base[o]) / SPREAD[o]
            col.append(d)
        J.append(col)
        rows[name] = {"run": {k: r[k] for k in OBS}, "z": dict(zip(OBS, col))}
        print(f"{name:12s}", " ".join(f"{o}:{c:+6.2f}" for o, c in zip(OBS, col)), flush=True)
    J = np.array(J).T                                       # observables x parameters
    U, s, Vt = np.linalg.svd(J, full_matrices=False)
    names = list(PARAMS)
    combos = [{"singular": float(sv), "params": {n: round(float(v), 3) for n, v in zip(names, Vt[k])}}
              for k, sv in enumerate(s)]
    # pairwise degeneracy: |cosine| between parameter columns
    Jn = J / np.maximum(np.linalg.norm(J, axis=0), 1e-12)
    cos = Jn.T @ Jn
    pairs = sorted(((abs(cos[i, j]), names[i], names[j]) for i in range(len(names))
                    for j in range(i + 1, len(names))), reverse=True)[:8]
    out = {"base": base, "params": rows, "singular_values": s.tolist(), "combos": combos,
           "most_degenerate_pairs": [{"cos": round(c, 3), "a": a, "b": b} for c, a, b in pairs],
           "column_norms": {n: float(np.linalg.norm(J[:, i])) for i, n in enumerate(names)}}
    json.dump(out, open(os.path.join(HERE, "ident.json"), "w"), indent=1)
    print("singular values", np.round(s, 2))
    print("column norms", {k: round(v, 2) for k, v in out["column_norms"].items()})
    print("degenerate pairs", out["most_degenerate_pairs"][:5])


if __name__ == "__main__":
    main()
