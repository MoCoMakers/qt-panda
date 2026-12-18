"""Build the outsider-friendly Oct 29 overview (replaces the audit report page, same artifact).

    python build_overview.py  ->  docs/reviews/2026-10-30-oct29-scan-audit/index.html

Inputs (all in out/, written by the scripts next to this one): audit.json (scan_audit.py),
catchup_uncertainty.json, morph_layers.json, same_spot_xy.json, line_profile.json.
The page states observations and open hypotheses only; nothing is presented as decided.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", ".."))
DEST = os.path.join(REPO, "docs", "reviews", "2026-10-30-oct29-scan-audit")
ld = lambda n: json.load(open(os.path.join(OUT, n)))
A, U, M, S, P = (ld("audit.json"), ld("catchup_uncertainty.json"), ld("morph_layers.json"),
                 ld("same_spot_xy.json"), ld("line_profile.json"))
Z = U["z_nm_per_unit"]


def what(rot, T):
    return "cross-hatch, Y-fast" if T else (f"rotated {rot}°" if rot else "standard, X-fast")


frames = [{"t": f["t"], "theta": f["theta"], "what": what(f["rot"], f["transposed"]), "settling": f["settling"],
           "lines": f["lines"], "d": round(f["d"], 2), "dci": [round(v, 2) for v in f["d_ci"]],
           "dsd": round(f["d_line_sd"], 2), "dq": [round(v, 2) for v in f["d_q"]],
           "h": round(-f["s"] * Z, 4), "hci": [round(-v * Z, 4) for v in reversed(f["s_ci"])],
           "hsd": round(f["s_line_sd"] * Z, 4), "hq": [round(-v * Z, 4) for v in reversed(f["s_q"])]}
          for f in U["frames"]]

# correlation of error and climb across settled scans, with a 95% interval (Fisher transform)
import math
import numpy as np
_set = [f for f in frames if not f["settling"]]
_r = float(np.corrcoef([f["h"] for f in _set], [f["d"] for f in _set])[0, 1])
_z, _se = math.atanh(_r), 1 / math.sqrt(len(_set) - 3)
r_stats = {"r": _r, "lo": math.tanh(_z - 1.96 * _se), "hi": math.tanh(_z + 1.96 * _se), "n": len(_set)}
_lr = [L for L in M["layers"]]
_r2 = float(np.corrcoef([L["g_mean"] for L in _lr], [L["E_mean"] for L in _lr])[0, 1])
_z2, _se2 = math.atanh(_r2), 1 / math.sqrt(len(_lr) - 3)
r_sweeps = {"r": _r2, "lo": math.tanh(_z2 - 1.96 * _se2), "hi": math.tanh(_z2 + 1.96 * _se2), "n": len(_lr)}
layers = [{"n": L["n"], "rot": L["rot"], "T": L["transposed"], "dir": L["dir"], "phi": L["phi"],
           "E": L["E_mean"], "g": L["g_mean"], "r_own": L["r_own"], "r_cons": L["r_cons"], "r_null": L["r_null"],
           "E_map": L["E_map"], "pred_map": L["pred_map"]} for L in M["layers"]]
profiles = [{"n": p["n"], "time": p["time"], "rot": p["rot"], "T": p["T"], "dir": p["dir"], "pp": round(p["pp_nm"], 2),
             "para": round(p["parabola_share"], 2), "curv": round(p["curv_nm"], 2), "prof": p["profile_nm"],
             "b25": p["band25"], "b75": p["band75"], "lines": p["lines"]} for p in P]
headers = [{"file": a["file"][5:18], "type": ("spiral" if a["path_id_fw"] == 1 else "spokes" if a["path_id_fw"] == 4 else "raster")
            + (" · cross-hatch" if (a["seq"] == 1 or (not a["fw_settings"] and b["transposed"])) else "")
            + (f" · rotated {a['rot_deg']:g}°" if a["rot_deg"] else ""),
            "mode": "CC" if a["cc"] else "CH", "lines": a["records"], "sweeps": b["sweeps"],
            "ticks": a["tick_per_line_mode"], "lost": a["missing_lines"], "cfg": a["fw_settings"]}
           for a, b in zip(A["A_headers"], A["B_index"])]
data = {"frames": frames, "layers": layers, "morph": M["morph"], "plane": M["plane_map"], "grid": M["grid"],
        "same": S, "profiles": profiles, "headers": headers, "rstats": r_stats, "rsweeps": r_sweeps}
st = U["settled"]

import sys
sys.path.insert(0, HERE)
from overview_template import TEMPLATE           # noqa: E402  (kept as .py: analysis/ tracks only .py)
html = (TEMPLATE.replace("__DATA__", json.dumps(data))
        .replace("__UPZ__", f"{st['up_z']:.0f}")
        .replace("__NFR__", str(st["n"]))
        .replace("__R__", f"{r_stats['r']:.2f}").replace("__RLO__", f"{r_stats['lo']:.2f}")
        .replace("__RHI__", f"{r_stats['hi']:.2f}").replace("__RN__", str(r_stats["n"])))
print("r = %.3f [%.3f, %.3f] n=%d; sweeps r = %.3f [%.3f, %.3f] n=%d" % (
    r_stats["r"], r_stats["lo"], r_stats["hi"], r_stats["n"], r_sweeps["r"], r_sweeps["lo"], r_sweeps["hi"], r_sweeps["n"]))
os.makedirs(DEST, exist_ok=True)
with open(os.path.join(DEST, "index.html"), "w", encoding="utf-8") as f:
    f.write(html)
print("written", os.path.join(DEST, "index.html"), len(html) // 1024, "KB")
