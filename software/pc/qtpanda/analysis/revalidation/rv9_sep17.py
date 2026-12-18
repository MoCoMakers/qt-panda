"""RV9 (re-validation): the discovery study's Sep 17 current shares with the journaled setpoint.

The study (analysis/sysid/catalogue2.py) took each file's setpoint from the sidecar
(setpoint_pa, default 1000 pA at the 1X scale = 320 counts); Q1 found Sep 17 ran 5X (1600 counts,
from the journaled SETP/CCON).  Z-state classes do not depend on the setpoint; the no-current and
clipped shares do.  Here: index v6 (built in memory, journaled setpoint per sweep) vs the study's
rows for the same sweeps (matched on start time).  Read-only.  Output rv9.json"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import glob, json, os, sys
from collections import Counter
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(QT, "replay")); sys.path.insert(0, QT)
import sweep_index as SI
DAY = "2026-Sep-17"
DATA = (data_paths.DATA_ROOT + "/") + DAY
old = [r for r in json.load(open(os.path.join(QT, "analysis", "sysid", "catalogue2.json")))
       if r["day"] == DAY]
new = []
for fp in sorted(glob.glob(DATA + "/*.frames")):
    for s in SI.build_index(fp)["sweeps"]:
        new.append(s)
pairs = []
for r in old:
    s = min(new, key=lambda s: abs(s["t_start"] - r["t"]))
    if abs(s["t_start"] - r["t"]) < 0.5:
        pairs.append((r, s))
def med(v):
    v = [x for x in v if x is not None]
    return round(float(np.median(v)), 3) if v else None
by = {}
for r, s in pairs:
    k = r["regime"]
    b = by.setdefault(k, {"old_lost": [], "old_clip": [], "new_lost": [], "new_clip": [], "sp_old": [], "sp_new": []})
    b["old_lost"].append(r["lost_px"]); b["old_clip"].append(r["clip_px"])
    b["new_lost"].append(s.get("no_current")); b["new_clip"].append(s.get("clipped"))
    b["sp_old"].append(round(r["setpoint_pa"] / 3.125)); b["sp_new"].append(s.get("setpoint_lsb"))
out = {"day": DAY, "study_rows": len(old), "matched": len(pairs),
       "by_regime": {k: {"n": len(v["old_lost"]), "setpoint_lsb_study": dict(Counter(v["sp_old"])),
                         "setpoint_lsb_journal": dict(Counter(v["sp_new"])),
                         "no_current_study": med(v["old_lost"]), "no_current_v6": med(v["new_lost"]),
                         "clipped_study": med(v["old_clip"]), "clipped_v6": med(v["new_clip"])}
                     for k, v in by.items()},
       "z_state_v6": dict(Counter(s.get("z_state") for _, s in pairs))}
print(json.dumps(out, indent=1))
json.dump(out, open(os.path.join(HERE, "rv9.json"), "w"), indent=1)
