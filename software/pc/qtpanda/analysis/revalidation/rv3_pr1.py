"""RV3 (re-validation): PR1 groups' quality labels (Z state, in-range share).  Output rv3.json"""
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
groups = json.load(open(os.path.join(QT, "analysis", "pr1", "pr1_results.json")))
days, out = {}, []
for g in groups:
    D = days.setdefault(g["day"], sp.DayData((data_paths.DATA_ROOT + "/") + g["day"]))
    rows = []
    for n in g["sweeps"]:
        s = D.sweeps[D.numbers.index(f"#{n}")][2] if f"#{n}" in D.numbers else None
        if s:
            rows.append((s["z_state"], s["no_current"], s["clipped"]))
    states = sorted({r[0] for r in rows})
    inr = [1 - r[1] - r[2] for r in rows]
    r = {"label": g["label"], "mode": g["mode"], "sweeps": g["sweeps"], "z_states": states,
         "in_range_median": round(sorted(inr)[len(inr) // 2], 3) if inr else None,
         "shift_px_median": g.get("shift_px_median")}
    out.append(r); print(r)
json.dump(out, open(os.path.join(HERE, "rv3.json"), "w"), indent=1)
