"""The stable X-fast pattern (Oct 29): fixed to the sample or to the scan?

0-degree X-fast sweeps 19:42-19:50, same window, no re-approach (#94 #95 #103 #104 #105 #109 #110
#113 #114).  Images as the player shows them in spirit: raw Z (and the error channel), only the
plane removed, light smoothing, nothing masked.
  1. forward vs reverse inside each sweep: trace vs retrace of the same pixels
  2. across minutes: best match and its shift (masked NCC, +-60 px search) between sweeps, and the
     match at zero shift.  A sample-fixed pattern slides with stage drift over minutes (shift grows
     with time); a scan-fixed one stays at zero shift.  Up and down sweeps are compared within their
     own direction so the up/down offset does not enter.
    python pattern_lock.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan_audit as SA                          # noqa: E402

R = SA.R
d = SA.SP.DayData(SA.FOLDER)
num = {d.number(i): i for i in range(len(d.sweeps))}
NAMES = ["#94", "#95", "#103", "#104", "#105", "#109", "#110", "#113", "#114"]


def img(n, ch):
    i = num[n]
    a = np.asarray(d.image(i, ch)[0], float)
    p = R.plane_fit(a)
    if p:
        H, W = a.shape
        a = a - (p[2] + p[0] * np.arange(W)[None, :] + p[1] * np.arange(H)[:, None])
    return SA.lowpass(np.nan_to_num(a), np.isfinite(a), 1.0), np.isfinite(a), d.sweeps[i][2]


def corr(a, b, m):
    return float(np.corrcoef(a[m], b[m])[0, 1])


print("1. forward vs reverse, same pixels (r)")
for n in NAMES:
    zt, mt, s = img(n, "z_trace"); zr, mr, _ = img(n, "z_retrace")
    et, me, _ = img(n, "e_trace"); er, mr2, _ = img(n, "e_retrace")
    print(f"   {n:5s} {s['dir']:4s}  height {corr(zt, zr, mt & mr):+.2f}   error channel {corr(et, er, me & mr2):+.2f}")

print("2. across minutes, same direction: match at zero shift / best match @ shift (rows, cols)")
for ch in ("z_trace", "e_trace"):
    print(f"   channel {ch}")
    data = {n: img(n, ch) for n in NAMES}
    for dirn in ("up", "down"):
        ns = [n for n in NAMES if data[n][2]["dir"] == dirn]
        for a_i, a in enumerate(ns):
            for b in ns[a_i + 1:]:
                A, B = data[a], data[b]
                dt = (B[2]["t_start"] - A[2]["t_start"]) / 60
                m0 = A[1] & B[1]
                r0 = corr(A[0], B[0], m0)
                best, sh, _ = SA.masked_ncc(A[0], A[1], B[0], B[1], 60)
                flip = SA.masked_ncc(A[0], A[1], B[0][::-1, ::-1], B[1][::-1, ::-1], 60)[0]
                print(f"     {a:5s}-{b:5s} {dirn:4s} {dt:4.1f} min   zero shift {r0:+.2f}   best {best:+.2f} @ {sh}   (rotated 180, chance-level search: {flip:+.2f})")
