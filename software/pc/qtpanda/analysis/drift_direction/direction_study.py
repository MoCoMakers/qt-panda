"""direction_study — does fiducial drift measurement improve if it only compares frames scanned in
the same direction?  (operator question 2026-10-25)

fiducial_drift.py today pairs consecutive sweeps (always up <-> down) plus skip-one sweeps (same Y
direction), fits  displacement = v*dt + offset*(down_b - down_a) + jump*restarts,  matches the
error channel on forward lines only (e_trace) and the Z channel on forward+back averaged.  So both
the slow-axis direction (up/down) and the fast-axis direction (trace/retrace) are mixed, and the
up/down offset (scanner hysteresis + FW 5.6 line slip) is re-fitted on every run.

Variants (same matcher, same consensus rules as fiducial_drift):
  A  all pairs (consecutive + skip-one), Z = (trace+retrace)/2, offset fitted       [today]
  B  same-Y-direction pairs only (lag 2 and 4), Z = (trace+retrace)/2, no offset term
  C  as B, Z = trace only (fast axis one direction too)
  D  up sweeps only (lag 2 and 4), Z = trace only

Reads recordings through sweep_player.DayData with indexes built IN MEMORY (sweep_index.write_index
is replaced for this process), so nothing is written next to the recordings.
Usage:  python direction_study.py            (Oct 22 #20-31 and Sep 24 #1586-1599)
"""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_QT = _os.path.abspath(_os.path.join(_HERE, "..", ".."))
for _p in (_QT, _os.path.join(_QT, "replay"), _os.path.join(_QT, "analysis")):
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
_os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json
import numpy as np

import sweep_index
sweep_index.write_index = lambda fp, image_height=None: sweep_index.build_index(fp, image_height)
import sweep_player as sp            # noqa: E402
import fiducial_drift as fd          # noqa: E402

RUNS = [("2026-Oct-22", 20, 31), ("2026-Sep-24", 1586, 1599)]
OUT = _HERE


def load(day, first, last):
    D = sp.DayData(day)
    # day numbers (#20, #1586) are display labels (D39/D47), not list positions
    by_label = {lab: k for k, lab in enumerate(D.numbers)}
    idx = [by_label[f"#{n}"] for n in range(first, last + 1) if f"#{n}" in by_label]
    idx = [i for i in idx if D.sweeps[i][2]["lines"] >= 0.95 * D.sweeps[i][1]["image_height"]]
    labels = {i: D.numbers[i] for i in idx}
    E, Smix, Str = {}, {}, {}
    for i in idx:
        E[i] = fd.prep(fd.rowlev(fd.fill_rows(D.image(i, "e_trace")[0])))
        zt = fd.rowlev(fd.fill_rows(D.image(i, "z_trace")[0]))
        zr = fd.rowlev(fd.fill_rows(D.image(i, "z_retrace")[0]))
        Smix[i] = fd.prep((zt + zr) / 2)
        Str[i] = fd.prep(zt)
    sw = {i: D.sweeps[i][2] for i in idx}
    t = {i: (sw[i]["t_start"] + sw[i]["t_end"]) / 2 for i in idx}
    down = {i: 1.0 if sw[i]["dir"] == "down" else 0.0 for i in idx}
    restarts, k = {}, 0
    for a, b in zip(idx, idx[1:]):
        restarts[a] = k
        if D.sweeps[a][0] != D.sweeps[b][0] or t[b] - t[a] > 1.6 * (sw[b]["t_end"] - sw[b]["t_start"]):
            k += 1
    restarts[idx[-1]] = k
    frame_s = float(np.median([sw[i]["t_end"] - sw[i]["t_start"] for i in idx]))
    return dict(idx=idx, labels=labels, E=E, Smix=Smix, Str=Str, t=t, down=down, restarts=restarts,
                frame_s=frame_s, pixels=int(E[idx[0]].shape[1]),
                scan_nm=sw[idx[0]].get("scan_size_nm"))


_cache = {}


def match(R, a, b, zkey):
    key = (id(R), a, b, zkey)
    if key not in _cache:
        ce = fd.consensus(fd.match_pair(R["E"][a], R["E"][b]))
        cs = fd.consensus(fd.match_pair(R[zkey][a], R[zkey][b]))
        joint = (ce and cs and abs(ce["dy"] - cs["dy"]) <= fd.AGREE and abs(ce["dx"] - cs["dx"]) <= fd.AGREE
                 and ce["n_agree"] >= 5 and cs["n_agree"] >= 5)
        _cache[key] = dict(a=a, b=b, locked=bool(joint),
                           dy=(ce["dy"] + cs["dy"]) / 2 if joint else None,
                           dx=(ce["dx"] + cs["dx"]) / 2 if joint else None,
                           agree_e=(ce or {}).get("n_agree", 0), agree_z=(cs or {}).get("n_agree", 0))
    return _cache[key]


def pairs_for(R, variant):
    idx, down = R["idx"], R["down"]
    if variant == "A":
        return list(zip(idx, idx[1:])) + [(a, c) for a, c in zip(idx, idx[2:]) if down[a] == down[c]]
    out = []
    for lag in (2, 4):
        for a, c in zip(idx, idx[lag:]):
            if down[a] != down[c]:
                continue
            if variant == "D" and down[a] != 0.0:
                continue
            out.append((a, c))
    return out


def fit(R, P, with_offset):
    L = [p for p in P if p["locked"]]
    cols = ["dt"] + (["ddown"] if with_offset else []) + ["restarts"]
    def row(p):
        r = [R["t"][p["b"]] - R["t"][p["a"]]]
        if with_offset:
            r.append(R["down"][p["b"]] - R["down"][p["a"]])
        r.append(R["restarts"][p["b"]] - R["restarts"][p["a"]])
        return r
    if len(L) < 3:
        return None
    A = np.array([row(p) for p in L], float)
    Y = np.array([[p["dy"], p["dx"]] for p in L], float)
    used = np.any(A != 0, axis=0)                     # drop columns with no information
    A, names = A[:, used], [c for c, u in zip(cols, used) if u]
    keep = np.ones(len(L), bool)
    for _ in range(5):
        C, *_ = np.linalg.lstsq(A[keep], Y[keep], rcond=None)
        r = np.linalg.norm(A @ C - Y, axis=1)
        new = r <= max(6.0, 3.0 * np.median(r[keep]))
        if (new == keep).all():
            break
        keep = new
    n, k = int(keep.sum()), A.shape[1]
    res = Y[keep] - A[keep] @ C
    dof = max(1, n - k)
    cov = np.linalg.pinv(A[keep].T @ A[keep])
    out = dict(n_used=n, n_locked=len(L), rejected=int((~keep).sum()))
    for j, ax in enumerate(("y", "x")):
        s2 = float((res[:, j] ** 2).sum() / dof)
        se = np.sqrt(np.diag(cov) * s2)
        out[ax] = {nm: dict(value=float(C[q, j]), se=float(se[q])) for q, nm in enumerate(names)}
        out[ax]["rms_px"] = float(np.sqrt(np.mean(res[:, j] ** 2)))
    return out


def chain_misses(P):
    """Closure check: a->b + b->c vs a->c over every locked triangle (px)."""
    D = {(p["a"], p["b"]): p for p in P if p["locked"]}
    miss = []
    for (a, b), p in D.items():
        for (b2, c), q in D.items():
            if b2 == b and (a, c) in D:
                r = D[(a, c)]
                miss.append(float(np.hypot(p["dy"] + q["dy"] - r["dy"], p["dx"] + q["dx"] - r["dx"])))
    return miss


def positions(R, P):
    """Per-sweep position along a chain of locked pairs (connected sweeps only), first = 0."""
    pos = {}
    D = sorted((p for p in P if p["locked"]), key=lambda p: (p["a"], p["b"] - p["a"]))
    for p in D:
        if p["a"] not in pos and not pos:
            pos[p["a"]] = (0.0, 0.0)
        if p["a"] in pos and p["b"] not in pos:
            pos[p["b"]] = (pos[p["a"]][0] + p["dy"], pos[p["a"]][1] + p["dx"])
    return pos


def study(day, first, last):
    R = load(day, first, last)
    out = dict(day=day, first=first, last=last, sweeps=[R["labels"][i] for i in R["idx"]], frame_s=R["frame_s"],
               pixels=R["pixels"], scan_nm=R["scan_nm"],
               dirs=["down" if R["down"][i] else "up" for i in R["idx"]], variants={})
    for v, zkey, off in (("A", "Smix", True), ("B", "Smix", False), ("C", "Str", False), ("D", "Str", False)):
        P = [match(R, a, b, zkey) for a, b in pairs_for(R, v)]
        lags = {}
        for p in P:
            lag = R["idx"].index(p["b"]) - R["idx"].index(p["a"])
            lags.setdefault(lag, [0, 0])
            lags[lag][0] += 1
            lags[lag][1] += int(p["locked"])
        miss = chain_misses(P)
        pos = positions(R, P)
        out["variants"][v] = dict(
            z_channel="trace" if zkey == "Str" else "trace+retrace", offset_fitted=off,
            pairs=len(P), locked=sum(p["locked"] for p in P),
            lock_by_lag={str(k): f"{l}/{n}" for k, (n, l) in sorted(lags.items())},
            fit=fit(R, P, off),
            chain_miss_px=dict(n=len(miss), median=float(np.median(miss)) if miss else None,
                               max=float(max(miss)) if miss else None),
            sweeps_positioned=f"{len(pos)}/{len(R['idx'])}",
            pair_list=[dict(a=R["labels"][p["a"]], b=R["labels"][p["b"]], locked=p["locked"],
                            dy=p["dy"], dx=p["dx"]) for p in P])
    return out


def summary(res):
    L = [f"## {res['day']} #{res['first']}-#{res['last']}  ({len(res['sweeps'])} full sweeps, "
         f"{res['pixels']} px, frame {res['frame_s']:.1f} s, scan {res['scan_nm']} nm)", ""]
    L.append("| variant | Z channel | offset | locked / pairs | lock by lag | drift rows px/s | drift cols px/s "
             "| up/down offset px (y, x) | rms px (y, x) | chain miss median / max px | sweeps placed |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for v, d in res["variants"].items():
        f = d["fit"]
        if f is None:
            L.append(f"| {v} | {d['z_channel']} | {d['offset_fitted']} | {d['locked']}/{d['pairs']} | "
                     f"{d['lock_by_lag']} | too few locks | | | | | {d['sweeps_positioned']} |")
            continue
        g = lambda ax, nm: f.get(ax, {}).get(nm)
        fmt = lambda e: "n/a" if e is None else f"{e['value']:+.3f} ± {e['se']:.3f}"
        off = (f"{fmt(g('y', 'ddown'))}, {fmt(g('x', 'ddown'))}" if d["offset_fitted"] else "not fitted")
        cm = d["chain_miss_px"]
        chain = "n/a" if cm["median"] is None else f"{cm['median']:.1f} / {cm['max']:.1f}"
        L.append(f"| {v} | {d['z_channel']} | {d['offset_fitted']} | {d['locked']}/{d['pairs']} | "
                 f"{d['lock_by_lag']} | {fmt(g('y', 'dt'))} | {fmt(g('x', 'dt'))} | {off} | "
                 f"{f['y']['rms_px']:.1f}, {f['x']['rms_px']:.1f} | {chain} | "
                 f"{d['sweeps_positioned']} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    runs = RUNS if len(_sys.argv) < 4 else [(_sys.argv[1], int(_sys.argv[2]), int(_sys.argv[3]))]
    allres, md = [], []
    for day, a, b in runs:
        r = study(day, a, b)
        allres.append(r)
        md.append(summary(r))
        print(md[-1])
    json.dump(allres, open(_os.path.join(OUT, "direction_study.json"), "w"), indent=1, default=float)
    open(_os.path.join(OUT, "direction_study.md"), "w", encoding="utf-8").write("\n".join(md))
