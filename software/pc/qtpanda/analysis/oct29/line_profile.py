"""The stable along-line height profile (Oct 29): real relief or scanner bow?

Each sweep: raw Z trace, each line's own mean removed, then averaged over all lines -> the profile
along the fast axis (scan coordinates, trace direction).  Compared across minutes (same scan angle)
and across scan angles (SROT 0/15/90/180, cross-hatch Y-fast), plus a parabola fit (bow is smooth
and parabolic in the piezo deflection; real relief need not be).
    python line_profile.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan_audit as SA                          # noqa: E402

d = SA.SP.DayData(SA.FOLDER)
num = {d.number(i): i for i in range(len(d.sweeps))}
Z_NM = 0.000305175781 * 3.0
NAMES = ["#91", "#92", "#94", "#95", "#97", "#98", "#100", "#101", "#103", "#104", "#105",
         "#109", "#110", "#111", "#112", "#113", "#114"]
prof, info = {}, {}
for n in NAMES:
    i = num[n]
    fp, idx, s = d.sweeps[i]
    fw = idx.get("fw_settings") or {}
    import math
    rot = round(math.degrees(math.atan2(fw.get("rot_sin_q15", 0), fw.get("rot_cos_q15", 32768))))
    a = np.asarray(d.image(i, "z_trace")[0], float) * -Z_NM          # height, nm
    if s.get("transposed"):
        a = a.T                                                     # lines as rows
    a = a - np.nanmean(a, axis=1, keepdims=True)
    p = np.nanmean(a, axis=0)
    x = np.linspace(-1, 1, len(p))
    lin = np.polyfit(x, p, 1)
    p = p - np.polyval(lin, x)                                      # tilt along the line removed
    a = a - np.polyval(lin, x)[None, :]
    band = np.nanpercentile(a, [25, 75], axis=0)                    # spread of single lines
    q = np.polyfit(x, p, 2)
    para = np.polyval(q, x)
    prof[n] = p
    info[n] = {"band25": [round(float(v), 3) for v in band[0][::4]], "band75": [round(float(v), 3) for v in band[1][::4]],
               "lines": int(np.isfinite(a).any(axis=1).sum()), "rot": rot, "T": bool(s.get("transposed")), "dir": s["dir"], "t": s["t_start"],
               "pp_nm": float(np.nanmax(p) - np.nanmin(p)), "parabola_share": float(1 - np.nanvar(p - para) / np.nanvar(p)),
               "curv_nm": float(q[0])}
    print(f"{n:5s} SROT {rot:4d} {'Y' if info[n]['T'] else 'X'}-fast {s['dir']:4s}  profile peak-to-peak {info[n]['pp_nm']:.2f} nm,"
          f" parabola explains {100 * info[n]['parabola_share']:.0f}%, curvature {q[0]:+.2f} nm")

import datetime as _dt
import json as _json
_json.dump([{"n": n, "time": _dt.datetime.fromtimestamp(info[n]["t"]).strftime("%H:%M"), **{k: v for k, v in info[n].items() if k != "t"},
             "profile_nm": [round(float(v), 3) for v in prof[n][::4]]} for n in NAMES],
           open(os.path.join(SA.OUT, "line_profile.json"), "w"), indent=1)
print("\nprofile correlation (scan coordinates):")
print("      " + " ".join(f"{n[1:]:>5s}" for n in NAMES))
for a in NAMES:
    print(f"{a:5s} " + " ".join(f"{np.corrcoef(prof[a], prof[b])[0, 1]:+5.2f}" for b in NAMES))
