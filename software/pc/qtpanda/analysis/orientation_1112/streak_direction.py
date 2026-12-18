"""Which way do the Err streaks run, per sweep, in the raw scan frame and on screen (observer
frame)?  Cross-hatch check (2026-11-12): fast-axis artifacts (loop lag) run along each frame's
fast axis, so on a correct screen they turn 90 degrees between even and odd frames while the raw
scan frame (fast axis always horizontal) shows them one way.  Read-only on the recording.

Direction measure: structure anisotropy A = (Gy^2 - Gx^2) / (Gy^2 + Gx^2) of the image gradient
energy.  Streaks running horizontally (along columns' index) change fast vertically: A > 0;
vertical streaks: A < 0.

    python analysis/orientation_1112/streak_direction.py <recording.frames> [channel]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))

import numpy as np
import reconstruct


def anisotropy(img):
    a = np.nan_to_num(np.asarray(img, float) - np.nanmean(img))
    gy, gx = np.gradient(a)
    ey, ex = float((gy * gy).sum()), float((gx * gx).sum())
    return (ey - ex) / (ey + ex + 1e-12)


def main(path, chan="err_trace"):
    run = reconstruct.Run(path)
    rows = []
    for i, s in enumerate(run.sweeps):
        if s.get("partial"):
            continue
        raw = run.sweep_raw(i, chan)
        disp, prov = run.sweep(i, chan)
        if np.isfinite(np.asarray(raw, float)).mean() < 0.5:
            continue
        rows.append((i, s.get("frame"), bool(s.get("transposed")), s["dir"],
                     anisotropy(raw), anisotropy(disp), s.get("clipped"), s.get("no_current")))
    print(f"{os.path.basename(path)}  sequence {run.sidecar['scan_path']['sequence']}  "
          f"{len(rows)} complete sweeps   A>0 = streaks horizontal, A<0 = vertical")
    print(" sweep frame transposed dir   raw_A  screen_A  clipped  no_cur")
    for r in rows[-16:]:
        print(f" {r[0]:5} {r[1]!s:>5} {r[2]!s:>10} {r[3]:5} {r[4]:+6.2f}  {r[5]:+7.2f}   "
              f"{(r[6] or 0):.2f}    {(r[7] or 0):.2f}")
    for t in (False, True):
        sel = [r for r in rows if r[2] == t]
        if sel:
            print(f" transposed={t!s:5}: n={len(sel):3}  raw_A median {np.median([r[4] for r in sel]):+.2f}"
                  f"  screen_A median {np.median([r[5] for r in sel]):+.2f}")


if __name__ == "__main__":
    main(sys.argv[1], *(sys.argv[2:3]))
