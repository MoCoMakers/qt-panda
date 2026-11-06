"""RV2/RV3 (re-validation): in-range quality of the sweeps that carry HY1 and PR1's conclusions.
Read-only (indexes built in memory).  Output: rv2_rv3.json"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(QT, "replay")); sys.path.insert(0, QT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sweep_index as SI
SI.load_or_build = lambda fp, h=None: SI.build_index(fp, h)
import sweep_player as sp
DATA = (data_paths.DATA_ROOT + "/")
SETS = {"HY1 constant-height #931-#932 (Sep 24)": ("2026-Sep-24", [931, 932]),
        "HY1 CC error dome #1572-#1586 (Sep 24)": ("2026-Sep-24", list(range(1572, 1587))),
        "HY1 CC error dome #12/#23/#27 (Oct 22)": ("2026-Oct-22", [12, 23, 27])}
pr1 = json.load(open(os.path.join(QT, "analysis", "pr1", "pr1_results.json")))
out = {}
days = {}
for name, (day, nums) in SETS.items():
    D = days.setdefault(day, sp.DayData(DATA + day))
    rows = []
    for n in nums:
        lab = f"#{n}"
        if lab not in D.numbers:
            rows.append({"sweep": lab, "missing": True}); continue
        s = D.sweeps[D.numbers.index(lab)][2]
        rows.append({"sweep": lab, "z_state": s.get("z_state"), "no_current": round(s["no_current"], 3),
                     "clipped": round(s["clipped"], 3), "in_range": round(1 - s["no_current"] - s["clipped"], 3),
                     "setpoint_lsb": s.get("setpoint_lsb"), "partial": s["partial"]})
    out[name] = rows
    print(name); [print("  ", r) for r in rows]
out["pr1_groups"] = {k: (v if not isinstance(v, dict) else {kk: vv for kk, vv in v.items() if kk in ("sweeps", "label", "mode", "n")})
                     for k, v in (pr1.items() if isinstance(pr1, dict) else [])}
json.dump(out, open(os.path.join(HERE, "rv2_rv3.json"), "w"), indent=1, default=str)
