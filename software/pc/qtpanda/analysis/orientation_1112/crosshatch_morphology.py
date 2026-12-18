"""Cross-hatch orientation from morphology (2026-11-12).  Real surface features must sit in the
same place in even and odd frames on screen; per-sweep streaks do not.  Read-only.

Per complete sweep: the displayed image (observer frame), its streaks removed in its own scan
direction (median along the streak direction: rows for un-transposed sweeps, columns for
transposed ones, both measured on screen), then box-blurred so only the large shapes remain.
Averages per parity are compared under the 8 square symmetries; each parity's first half vs its
second half gives the ceiling a true match can reach.

    python analysis/orientation_1112/crosshatch_morphology.py <recording.frames> [channel] [blur]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
sys.path.insert(0, HERE)

import numpy as np
import reconstruct
from check_rot import SYMS, corr
from streak_direction import anisotropy


def destreak(img):
    """Row AND column medians removed from every sweep alike.  (A first version removed only the
    sweep's own streak direction: even sweeps kept only X variation, odd only Y, which by itself
    favours the 90-degree symmetries; corrected 2026-11-12.)  What is left is the 2D shape."""
    a = np.asarray(img, float).copy()
    for _ in range(2):
        a -= np.nanmedian(a, axis=1, keepdims=True)
        a -= np.nanmedian(a, axis=0, keepdims=True)
    return a


def blur(a, k):
    a = np.nan_to_num(a)
    c = np.cumsum(np.cumsum(np.pad(a, ((k, k), (k, k)), mode="edge"), 0), 1)
    c = np.pad(c, ((1, 0), (1, 0)))
    n = 2 * k + 1
    s = c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
    return s[:a.shape[0], :a.shape[1]] / (n * n)


def best(a, b, top=3):
    s = sorted(((corr(a, f(b)), k) for k, f in SYMS.items()), reverse=True)
    return ", ".join(f"{k} {v:+.2f}" for v, k in s[:top])


def main(path, chan="err_trace", k=8):
    k = int(k)
    run = reconstruct.Run(path)
    par = {False: [], True: []}
    for i, s in enumerate(run.sweeps):
        if s.get("partial"):
            continue
        img = np.asarray(run.sweep(i, chan)[0], float)
        if img.ndim != 2 or img.shape[0] != img.shape[1] or np.isfinite(img).mean() < 0.8:
            continue
        par[bool(s.get("transposed"))].append(blur(destreak(img), k))
    ev, od = par[False], par[True]
    print(f"{os.path.basename(path)} {chan}: even sweeps {len(ev)}, odd (transposed) {len(od)}, blur {2*k+1} px")
    if len(ev) < 2 or len(od) < 2:
        print("  not enough complete sweeps of each parity yet")
        return
    E, O = np.mean(ev, 0), np.mean(od, 0)
    print("  odd vs even (on screen):          " + best(E, O))
    for name, lst in (("even", ev), ("odd", od)):
        h = len(lst) // 2
        print(f"  ceiling: {name} 1st half vs 2nd half: " + best(np.mean(lst[:h], 0), np.mean(lst[h:], 0)))
    # per-pair check: each odd sweep against the mean of the even sweeps
    wins = {}
    for o in od:
        k_best = max(SYMS, key=lambda n: corr(E, SYMS[n](o)))
        wins[k_best] = wins.get(k_best, 0) + 1
    print("  each odd sweep's best symmetry vs the even mean: " + ", ".join(f"{k} x{v}" for k, v in sorted(wins.items(), key=lambda t: -t[1])))


if __name__ == "__main__":
    main(*sys.argv[1:])
