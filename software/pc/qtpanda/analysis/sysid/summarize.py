"""Summaries of catalogue2.json for SYSID_RESULTS.md (sysid, 2026-10-24).

1. Regime census per day (complete sweeps).
2. CC-active sweeps in coarse line-rate bins: current shares, Z lag, streakiness, repeat.
3. Rank correlations that test the regime picture:
     lost/clip share vs line rate     (tracking: faster lines should lose more current)
     Z dome vs KIGA and line period   (dome = integral of saturated error: grows with gain and time)
     error repeat vs lost share       (morphology needs in-range current)
Output: summary.json (and printed).
"""
import json
import os
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def spearman(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 5:
        return None, int(ok.sum())
    ra = np.argsort(np.argsort(a[ok])); rb = np.argsort(np.argsort(b[ok]))
    return float(np.corrcoef(ra, rb)[0, 1]), int(ok.sum())


def med(v):
    v = [x for x in v if x is not None and np.isfinite(x)]
    return float(np.median(v)) if v else None


def main():
    C = json.load(open(os.path.join(HERE, "catalogue2.json")))
    full = [r for r in C if not r["partial"]]
    census = Counter((r["day"], r["regime"]) for r in full)
    out = {"census": {f"{d} {g}": n for (d, g), n in sorted(census.items())}}
    print("census", out["census"])
    bins = [(0, 15), (15, 45), (45, 90), (90, 400)]
    cc = [r for r in full if r["regime"] == "CC-active" and r["line_rate"]]
    tab = []
    for lo, hi in bins:
        g = [r for r in cc if lo <= r["line_rate"] < hi]
        gi = [r for r in g if "img" in r]
        row = {"line_rate_bin": f"{lo}-{hi}", "n_sweeps": len(g), "n_imaged": len(gi),
               "lost_px": med([r["lost_px"] for r in g]), "clip_px": med([r["clip_px"] for r in g]),
               "z_dome_pp": med([r["img"]["z"]["dome_pp"] for r in gi]),
               "z_locked": med([r["img"]["z"]["locked"] for r in gi]),
               "z_lag_share": med([r["img"]["z"]["lag_share"] for r in gi]),
               "z_anisotropy": med([r["img"]["z"]["anisotropy"] for r in gi]),
               "e_lag_share": med([r["img"]["e"]["lag_share"] for r in gi]),
               "e_anisotropy": med([r["img"]["e"]["anisotropy"] for r in gi]),
               "e_repeat": med([r["img"]["e"].get("repeat") for r in gi])}
        tab.append(row)
        print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()})
    out["cc_active_by_rate"] = tab
    gi = [r for r in cc if "img" in r]
    tests = {
        "lost_px vs line_rate": spearman([r["line_rate"] for r in cc], [r["lost_px"] for r in cc]),
        "clip_px vs line_rate": spearman([r["line_rate"] for r in cc], [r["clip_px"] for r in cc]),
        "valid (1-lost-clip) vs line_rate": spearman([r["line_rate"] for r in cc],
                                                     [1 - r["lost_px"] - r["clip_px"] for r in cc]),
        "z_dome_pp vs kiga*line_period": spearman([float(r["kiga"] or 0) / r["line_rate"] for r in gi],
                                                  [r["img"]["z"]["dome_pp"] for r in gi]),
        "e_repeat vs valid share": spearman([1 - r["lost_px"] - r["clip_px"] for r in gi],
                                            [r["img"]["e"].get("repeat") for r in gi]),
        "z_anisotropy vs line_rate": spearman([r["line_rate"] for r in gi], [r["img"]["z"]["anisotropy"] for r in gi]),
    }
    out["rank_tests"] = {k: {"rho": v[0], "n": v[1]} for k, v in tests.items()}
    for k, v in out["rank_tests"].items():
        print(k, v)
    # tones in Hz seen in imaged CC-active sweeps (in-line spectra), counted across sweeps
    tz = Counter()
    for r in gi:
        for f, q in r["img"].get("tones_z", [])[:3]:
            tz[int(round(f / 10.0) * 10)] += 1
    out["line_tones_z_hz_counts"] = dict(tz.most_common(12))
    print("tones", out["line_tones_z_hz_counts"])
    # CC-saturated / CH: what the error channel holds there
    for reg in ("CC-saturated", "CH"):
        g = [r for r in full if r["regime"] == reg]
        out[f"{reg}_current"] = {"n": len(g), "lost_px": med([r["lost_px"] for r in g]),
                                 "clip_px": med([r["clip_px"] for r in g]),
                                 "share_no_signal(lost>0.95 or clip>0.95)":
                                     float(np.mean([(r["lost_px"] > 0.95) or (r["clip_px"] > 0.95) for r in g])) if g else None}
        print(reg, out[f"{reg}_current"])
    json.dump(out, open(os.path.join(HERE, "summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
