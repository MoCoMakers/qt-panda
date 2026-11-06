"""RV4/RV5 (re-validation): Oct 22 per KIGA step - quality (in range / no current / clipped,
Z state), tilt and Z drift separated with up/down pairs (D48).  KIGA steps from the journaled KIGA
commands.  Read-only.  Output rv4_rv5.json"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import glob, json, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(QT, "replay")); sys.path.insert(0, QT)
import sweep_index as SI
DAY = (data_paths.DATA_ROOT + "/2026-Oct-22")
G = 6.27e-4                       # Å per Z unit (simulator placeholder Z calibration, stated)
kiga = []
for jp in sorted(glob.glob(DAY + "/session_*.jsonl")):
    for ln in open(jp, errors="replace"):
        r = json.loads(ln)
        if r.get("type") == "command" and str(r["data"].get("cmd", "")).startswith("KIGA"):
            try: kiga.append((r["t"], float(r["data"]["cmd"].split()[1])))
            except (IndexError, ValueError): pass
kiga.sort()
def k_at(t):
    v = None
    for tt, kk in kiga:
        if tt <= t: v = kk
        else: break
    return v
steps = {}
for fp in sorted(glob.glob(DAY + "/*.frames")):
    idx = SI.build_index(fp)
    sw = {s["i"]: s for s in idx["sweeps"]}
    for s in idx["sweeps"]:
        if s["partial"]: continue
        k = k_at(s["t_start"])
        st = steps.setdefault(k, {"sweeps": 0, "tracking": 0, "in_range": [], "no_current": [], "clipped": [],
                                  "tilt_x": [], "tilt_y": [], "zdrift": []})
        st["sweeps"] += 1; st["tracking"] += s["z_state"] == "tracking"
        st["in_range"].append(1 - s["no_current"] - s["clipped"]); st["no_current"].append(s["no_current"]); st["clipped"].append(s["clipped"])
    for p in idx["tilt_pairs"]:
        k = k_at(sw[p["up"]]["t_start"])
        st = steps[k]
        st["tilt_x"].append(p["tilt_x"]); st["tilt_y"].append(p["tilt_y"]); st["zdrift"].append(p["zdrift_per_s"])
out = []
for k, st in sorted(steps.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
    med = lambda a: (round(float(np.median(a)), 3) if a else None)
    r = {"kiga": k, "sweeps": st["sweeps"], "tracking": st["tracking"], "in_range": med(st["in_range"]),
         "no_current": med(st["no_current"]), "clipped": med(st["clipped"]), "pairs": len(st["zdrift"]),
         "tilt_y_units_px": med(st["tilt_y"]), "tilt_x_units_px": med(st["tilt_x"]),
         "zdrift_units_s": med(st["zdrift"]),
         "zdrift_A_s_placeholder_cal": (round(float(np.median(st["zdrift"])) * G, 4) if st["zdrift"] else None)}
    out.append(r); print(r)
json.dump({"kiga_steps": out, "z_gain_A_per_unit_assumed": G}, open(os.path.join(HERE, "rv4_rv5.json"), "w"), indent=1)
