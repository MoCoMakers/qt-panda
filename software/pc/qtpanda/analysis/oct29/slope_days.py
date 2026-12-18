"""Slope along X and Y per day, read-only (no index is rebuilt or written).

Hypotheses for the Y-heavy slope of Oct 29: sample tilt on the new base plate, or a tip off the
scanner's flex axis (Z coupled to lateral motion).  A tilt from the new plate is new on Oct 29; a
scanner/tip coupling was there on earlier days too (if the tip was not changed).  Per up/down pair
of a tracking sweep: plane fit of raw Z, tilt = mean of the two (Z drift cancels, D48), in Z DAC
units per nm, so days with different scan sizes compare.
    python slope_days.py 2026-Oct-22 2026-Oct-29
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, QT)
sys.path.insert(0, os.path.join(QT, "replay"))
import data_paths      # noqa: E402
import reconstruct as R   # noqa: E402
import sweep_index     # noqa: E402

out = {}
for day in sys.argv[1:] or ["2026-Oct-22", "2026-Oct-29"]:
    folder = os.path.join(data_paths.DATA_ROOT, day)
    rows = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".frames"):
            continue
        fp = os.path.join(folder, name)
        ip = fp[:-len(".frames")] + ".sweeps.json"
        if not os.path.exists(ip):
            continue
        idx = json.load(open(ip))                  # read-only: never rebuilt here
        st = idx.get("settings") or {}
        fw = idx.get("fw_settings") or {}
        # rotated scans are skipped: their slopes are in scan axes.  Test the full rotation, not
        # sin alone (audit 2026-11-05: a 180-degree scan has sin 0 and was included unrotated,
        # its slope sign flipped)
        if ((fw.get("rot_cos_q15", 32768), fw.get("rot_sin_q15", 0)) != (32768, 0)
                or not st.get("cc_engaged")):
            continue
        size = st.get("scan_size_nm")
        recs, _ = sweep_index.load_records(fp)
        sw = [s for s in idx["sweeps"] if s["dir"] in ("up", "down") and not s["partial"]
              and s.get("z_state", "tracking") == "tracking" and not s.get("transposed")]
        fits = {}
        for s in sw:
            half = next(e["pixels_per_direction"] for e in idx["epochs"] if e["epoch"] == s["epoch"])
            H = s.get("H", idx["image_height"])
            z = R.sweep_image(recs, s, H, half, "z_trace")
            p = R.plane_fit(z)
            nm = (s.get("scan_size_nm") or size)
            if p and nm:
                fits[s["i"]] = (p[0] / (nm / half), p[1] / (nm / H), s["dir"], s["t_start"])
        keys = sorted(fits)
        for a, b in zip(keys, keys[1:]):
            if fits[a][2] == "up" and fits[b][2] == "down" and b == a + 1:
                rows.append({"file": name[5:18], "t": fits[a][3],
                             "x": 0.5 * (fits[a][0] + fits[b][0]), "y": 0.5 * (fits[a][1] + fits[b][1])})
    if rows:
        x = np.array([r["x"] for r in rows]); y = np.array([r["y"] for r in rows])
        out[day] = {"pairs": len(rows), "x_median": float(np.median(x)), "y_median": float(np.median(y)),
                    "x_iqr": [float(v) for v in np.percentile(x, [25, 75])],
                    "y_iqr": [float(v) for v in np.percentile(y, [25, 75])], "rows": rows}
        print(f"{day}: {len(rows)} up/down pairs   slope X median {np.median(x):7.1f} "
              f"(IQR {np.percentile(x, 25):6.1f}..{np.percentile(x, 75):6.1f})   "
              f"slope Y median {np.median(y):7.1f} (IQR {np.percentile(y, 25):6.1f}..{np.percentile(y, 75):6.1f})"
              f"   |Y|/|X| {abs(np.median(y)) / max(abs(np.median(x)), 1e-9):.1f}   [Z units per nm]")
    else:
        print(f"{day}: no tracking up/down pairs with an index")
json.dump(out, open(os.path.join(HERE, "out", "slope_days.json"), "w"), indent=1)
