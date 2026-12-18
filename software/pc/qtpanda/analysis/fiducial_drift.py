"""fiducial_drift — automatic drift measurement by fiducial hopping (no starting feature needed).

For a run of sweeps with the same scan geometry:
  1. every sweep is cut into a grid of 96 x 96 px candidate fiducials (stride 32);
  2. each candidate is searched for in the other sweep of a pair (normalized cross-
     correlation), separately in the error and Z channels, and scored against a null
     (the same search in a flipped frame);
  3. a pair locks when the fiducials agreeing on one displacement form a consensus in each
     channel and the two channels' consensuses agree (independent confirmation);
  4. pairs (D64, default): sweeps scanned the same way only — up with up, down with down, 2 and
     4 sweeps apart — with Z on forward lines only, so the repeatable distortion between scan
     directions cancels.  `--pairing mixed --z-lines both` restores the pre-D64 pairing
     (consecutive up<->down pairs plus skip-one, forward+back Z);
  5. fit  displacement(a->b) = v*dt + jump*(restarts between)  with dt from each fiducial's own
     row times (strict raster timing); up<->down pairs are matched as a check of the recorded
     up/down calibration, not fitted (drift_chains.solve);
  6. the example reference: the strongest supporting fiducial, followed from pair to pair;
     when it leaves scope or stops supporting the consensus, hop to the supporting
     fiducial nearest to it (fiducial hopping).

Displacement sign: where a feature moved within the frame, new - old position (rows, cols).
Sweep numbers are the day's display numbers (#20, #1808), not list positions.
Indexes are built in memory: nothing is written next to the recordings.
Usage:  python fiducial_drift.py <day> <first_sweep> <last_sweep> [--pairing mixed] [--z-lines both]
"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
for _p in (_QT, _os.path.join(_QT, "replay")):
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
import os, json, argparse
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np

import reconstruct
import sweep_index
sweep_index.write_index = lambda fp, image_height=None: sweep_index.build_index(fp, image_height)
import sweep_player as sp                                  # noqa: E402
import drift_chains as dc                                  # noqa: E402
# the matcher lives in drift_chains (D64); re-exported for the oct22 scripts that import it here
from drift_chains import TPL, STRIDE, TOL, AGREE, fill_rows, rowlev, prep, ncc_map, match_pair, consensus  # noqa: E402,F401


def run(day, first, last, outdir, opts=None):
    opts = opts or dc.DriftOptions()
    D = sp.DayData(day)
    by_label = {lab: k for k, lab in enumerate(D.numbers)}
    idx = [by_label[f"#{n}"] for n in range(first, last + 1) if f"#{n}" in by_label]
    idx = [i for i in idx if D.sweeps[i][2]["lines"] >= 0.95 * D.sweeps[i][1]["image_height"]]
    # Audit 2026-11-05: solve() refuses cross-hatch and scan paths only when given a block, and
    # the replay index keeps no block for rasters, so the refusal never fired here and
    # transposed or rotated frames were matched as plain rasters.  Check every sweep instead.
    bad = [D.numbers[i] for i in idx
           if D.sweeps[i][2]["dir"] == "frame" or D.sweeps[i][2].get("transposed")
           or D.orientation(i).quarter_turns != 0]
    if bad:
        raise NotImplementedError(
            "fiducial drift: plain unrotated raster sweeps only (D64; cross-hatch, rotated "
            f"rasters and scan paths are not solved yet): {', '.join(bad[:8])}"
            + (" …" if len(bad) > 8 else ""))
    sweeps, imgs = [], {"e_trace": [], "z_trace": [], "z_retrace": []}
    for i in idx:
        fp, ix, s = D.sweeps[i]
        sweeps.append(dict(label=D.numbers[i], dir=s["dir"], t_start=s["t_start"], t_end=s["t_end"],
                           H=int(s.get("H") or ix["image_height"]), recording=fp, seq=int(s["i"])))
        for ch in imgs:
            imgs[ch].append(D.image(i, ch)[0])
    cals = {reconstruct.recorded_updown(ix.get("settings")) for _, ix, _ in (D.sweeps[i] for i in idx)}
    cal = None
    if len(cals) == 1 and next(iter(cals)) is not None and next(iter(cals))[2]:
        cal = next(iter(cals))[:2]
    r = dc.solve(sweeps, imgs, opts, updown_cal=cal)
    full = r.pop("_pairs_full")
    lab = [s["label"] for s in sweeps]
    # example reference with hopping: walk forward through locked pairs, nearest in time first
    ref = []; cur = None; lockd = {}
    for p in full:
        if p["locked"] and p.get("used_in_fit", True): lockd.setdefault(p["a"], []).append(p)
    walk = []; s_ = 0
    while True:
        nxt = sorted(lockd.get(s_, []), key=lambda q: q["b"])
        if nxt: walk.append(nxt[0]); s_ = nxt[0]["b"]; continue
        later = [k for k in range(len(sweeps)) if k > s_ and k in lockd]
        if not later: break
        walk.append(dict(a=s_, b=later[0], locked=False)); s_ = later[0]
    for p in walk:
        if not p["locked"]: cur = None; ref.append(dict(a=lab[p["a"]], b=lab[p["b"]], hop="chain broken")); continue
        fid = p["_fid"]
        if cur is not None:
            near = min(fid, key=lambda q: np.hypot(q["y"] - cur[0], q["x"] - cur[1]))
            hop = np.hypot(near["y"] - cur[0], near["x"] - cur[1]) > STRIDE
        else:
            near = max(fid, key=lambda q: q["peak"] - q["null"]); hop = True
        ref.append(dict(a=lab[p["a"]], b=lab[p["b"]], y=near["y"], x=near["x"], ny=near["ny"], nx=near["nx"],
                        peak=near["peak"], null=near["null"], hop=("start" if cur is None else ("hop" if hop else "same"))))
        cur = (near["ny"], near["nx"])
    for key in ("pairs", "diagnostic_pairs"):
        for p in r[key]:
            p["a"], p["b"] = lab[p["a"]], lab[p["b"]]
    res = dict(day=day, sweeps=lab, reference=ref, **r,
               scan_size_nm=D.sweeps[idx[0]][2].get("scan_size_nm"),
               pixels=int(np.asarray(imgs["e_trace"][0]).shape[1]))
    os.makedirs(outdir, exist_ok=True)
    tag = f"{day}_{first}-{last}"
    json.dump(res, open(os.path.join(outdir, f"fiducial_drift_{tag}.json"), "w"), indent=1, default=float)
    figure(D, idx, imgs["e_trace"], res, os.path.join(outdir, f"fiducial_drift_{tag}.png"))
    return res


def figure(D, idx, E, res, path):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    n = len(idx); cols = min(n, 6); rows = (n + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(3.1 * cols, 3.5 * rows), squeeze=False)
    colors = ["#39ff14", "#00e5ff", "#ff4fd8", "#ffd400", "#ff7a00", "#ffffff"]
    seg = 0; boxes = {}
    for r in res["reference"]:
        if r["hop"] in ("start", "hop", "chain broken"): seg += 1
        if "y" in r:
            boxes.setdefault(r["a"], []).append((r["y"], r["x"], colors[seg % len(colors)], r["hop"]))
            boxes.setdefault(r["b"], []).append((r["ny"], r["nx"], colors[seg % len(colors)], ""))
    for k, i in enumerate(idx):
        ax = axes.flat[k]; a = prep(rowlev(fill_rows(np.asarray(E[k], float)))); lab = D.numbers[i]
        ax.imshow(a, cmap="inferno", vmin=np.percentile(a, 1), vmax=np.percentile(a, 99)); ax.set_xticks([]); ax.set_yticks([])
        for (y, x, col, hop) in boxes.get(lab, []):
            ax.add_patch(plt.Rectangle((x, y), TPL, TPL, fill=False, ec=col, lw=2, ls="-" if hop != "hop" else "--"))
        p = next((q for q in res["reference"] if q["b"] == lab and "y" in q), None)
        step = "" if p is None else f"from {p['a']}: {p['ny'] - p['y']:+d},{p['nx'] - p['x']:+d} px"
        ax.set_title(f"{lab} {'▲' if D.sweeps[i][2]['dir'] == 'up' else '▼'}  {step}", fontsize=8)
    for k in range(n, rows * cols): axes.flat[k].axis("off")
    f = res["fit"]
    if not f:
        ftxt = "not enough locked pairs to fit"
    else:
        chk = res.get("updown_check")
        ctxt = ("" if not chk else f" · up/down check {chk['measured_rows_cols'][0]:+.1f},{chk['measured_rows_cols'][1]:+.1f} px"
                + ("" if "agrees" not in chk else (" (agrees with recorded)" if chk["agrees"] else " (DISAGREES with recorded)")))
        ftxt = (f"drift {f['v_rows_px_s']['value']:+.3f} px/s rows, {f['v_cols_px_s']['value']:+.3f} px/s cols · "
                f"rms {f['rms_px'][0]:.1f}/{f['rms_px'][1]:.1f} px · {res['options']['pairing']}, Z {res['options']['z_lines']}{ctxt}")
    fig.suptitle(f"{res['day']} {res['sweeps'][0]}–{res['sweeps'][-1]} · example drift reference: coloured square followed sweep to sweep (colour changes at a hop) · {ftxt}", fontsize=9)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.9, bottom=0.01, wspace=0.05, hspace=0.2)
    fig.savefig(path, dpi=80); plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("day"); ap.add_argument("first", type=int); ap.add_argument("last", type=int)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "morph_report"))
    ap.add_argument("--pairing", choices=dc.PAIRINGS, default="same_direction")
    ap.add_argument("--z-lines", choices=dc.Z_LINES, default="forward")
    a = ap.parse_args()
    r = run(a.day, a.first, a.last, a.out, dc.DriftOptions(pairing=a.pairing, z_lines=a.z_lines))
    for p in r["pairs"] + r["diagnostic_pairs"]:
        e, z = p["err"] or {}, p["Z"] or {}
        print(f"{p['a']}->{p['b']} dt {p['dt'] if p['dt'] is not None else float('nan'):6.1f}s  "
              f"err {e.get('dy', 0):+.0f},{e.get('dx', 0):+.0f} ({e.get('agree', '-')})  "
              f"Z {z.get('dy', 0):+.0f},{z.get('dx', 0):+.0f} ({z.get('agree', '-')})  "
              + (f"LOCK ({p['dy']:+.1f},{p['dx']:+.1f})" if p["locked"] else "no lock"))
    print("fit:", json.dumps(r["fit"])); print("up/down check:", json.dumps(r["updown_check"]))
    print("closure:", r["closure_miss_px"]); print("reference:", [(q['a'], q['b'], q['hop']) for q in r["reference"]])
