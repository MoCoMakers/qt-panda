"""Why do up and down sweeps of one frame look alike?  (Oct 29, follow-up to scan_audit.py)

Three candidate causes, each with its own fingerprint:
  1. a line shape shared by every line (same trace direction in both sweeps): the mean profile along
     the fast axis is the same in every sweep, and removing it removes the match;
  2. a slow process in time: up and down rows near the turnaround are scanned seconds apart, so the
     match is strong near that edge and fades away from it;
  3. the surface: the match is the same at every row band and survives removing the line shape.
    python updown_repeat.py
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan_audit as SA                          # noqa: E402  (Img, masked_ncc, loaders)

d = SA.SP.DayData(SA.FOLDER)
num2i = {d.number(i): i for i in range(len(d.sweeps))}
cal = (d.sweeps[0][1].get("settings") or {}).get("updown_cal") or {}
opts = SA.R.RunOptions(peaks_bright=True, drift_dx=cal.get("dx", 0), drift_dy=cal.get("dy", 0))
cache = {}


def I(n):
    if n not in cache:
        cache[n] = SA.Img(d, num2i[n], opts)
    return cache[n]


def lines_of(im):
    """Levelled Z as (lines, pixels along the line): rows, or columns for a Y-fast frame."""
    return im.z if im.fast_axis == 1 else im.z.T


def profile(im):
    with np.errstate(all="ignore"):
        return np.nanmedian(lines_of(im), axis=0)


def corr(a, b):
    ok = np.isfinite(a) & np.isfinite(b)
    return float(np.corrcoef(a[ok], b[ok])[0, 1]) if ok.sum() > 20 else None


def ncc_arrays(a, b, maxshift=8):
    ma, mb = np.isfinite(a), np.isfinite(b)
    return SA.masked_ncc(np.nan_to_num(a), ma, np.nan_to_num(b), mb, maxshift, min_frac=0.1)[0]


res = {}
# 1. line shape: mean profile along the fast axis, compared across sweeps of all kinds
sweeps = [n for n in ("#94", "#95", "#97", "#98", "#100", "#101", "#103", "#104", "#105",
                      "#109", "#110", "#111", "#112", "#113", "#114") if n in num2i]
prof = {n: profile(I(n)) for n in sweeps}
res["profile_corr"] = {f"{a}~{b}": corr(prof[a], prof[b]) for k, a in enumerate(sweeps)
                       for b in sweeps[k + 1:]}
res["profile_share"] = {}        # how much of each image's variance the shared line shape explains
for n in sweeps:
    L = lines_of(I(n))
    tot = np.nanvar(L)
    res["profile_share"][n] = float(np.nanvar(np.broadcast_to(prof[n], L.shape)[np.isfinite(L)]) / tot)

# 2/3. up vs down of the same frame: whole image, with the line shape removed, and per row band
pairs = [("#94", "#95"), ("#103", "#104"), ("#104", "#105"), ("#113", "#114"), ("#111", "#112"),
         ("#97", "#98"), ("#100", "#101"), ("#109", "#110")]
res["pairs"] = []
for a, b in pairs:
    if a not in num2i or b not in num2i:
        continue
    A, B = lines_of(I(a)), lines_of(I(b))
    sa, sb = d.sweeps[num2i[a]][2], d.sweeps[num2i[b]][2]
    # the rows scanned closest in time: the end of the first sweep meets the start of the second
    first = sa if sa["t_start"] < sb["t_start"] else sb
    turn = "high rows" if first["dir"] == "up" else "low rows"
    Ar, Br = A - prof[a][None, :], B - prof[b][None, :]
    H = A.shape[0]
    bands = []
    for k in range(4):
        sl = slice(k * H // 4, (k + 1) * H // 4)
        bands.append({"rows": f"{sl.start}-{sl.stop - 1}",
                      "with_shape": round(ncc_arrays(A[sl], B[sl]), 3),
                      "shape_removed": round(ncc_arrays(Ar[sl], Br[sl]), 3)})
    # time separation of each band's rows between the two sweeps
    res["pairs"].append({"pair": f"{a}/{b}", "turnaround_at": turn,
                         "whole_with_shape": round(ncc_arrays(A, B), 3),
                         "whole_shape_removed": round(ncc_arrays(Ar, Br), 3),
                         "profile_corr": corr(prof[a], prof[b]), "bands": bands})

with open(os.path.join(SA.OUT, "updown_repeat.json"), "w") as f:
    json.dump(res, f, indent=1)

pc = list(res["profile_corr"].values())
print("line-shape correlation between sweeps: median %.2f, min %.2f, max %.2f (n=%d)"
      % (np.median(pc), min(pc), max(pc), len(pc)))
print("share of image variance in the shared line shape:",
      {k: round(v, 2) for k, v in res["profile_share"].items()})
for p in res["pairs"]:
    print(p["pair"], "turnaround", p["turnaround_at"], "| whole", p["whole_with_shape"], "->",
          p["whole_shape_removed"], "| profile r", round(p["profile_corr"], 2))
    for bnd in p["bands"]:
        print("    rows", bnd["rows"], bnd["with_shape"], "->", bnd["shape_removed"])
