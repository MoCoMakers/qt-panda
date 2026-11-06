"""RV1 (re-validation): the Oct 22 up/down offset (report v2: 8.4 px hand-built, 5.7 px automatic)
and the drift fit, recomputed with the corrections now available.

Same machinery as analysis/fiducial_drift.py (96 px fiducials, error + Z consensus, robust fit
displacement = v*dt + offset*down + jump*restarts) on Oct 22 #20-#31 (day-player numbers), in
four variants:
  stamped        rows by stamped line number (the report's method; slip uncorrected)
  slip           rows slip-corrected (D34)
  slip+inrange   ... and pixels with no current / clipped current masked (filled with the row
                 median before matching), using each sweep's journaled setpoint
  tracking-only  ... and only sweeps whose Z tracked (quality label)
Row levelling (per-row line fit) already removes the sample tilt across rows, so tilt cannot bias
these shifts (noted; D48 tilt matters for Z-drift readings, RV4).
Read-only: indexes are built in memory, nothing under TeamUpdate/data is written.
Output: rv1.json
"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(QT, "replay")); sys.path.insert(0, QT); sys.path.insert(0, os.path.join(QT, "analysis"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sweep_index as SI  # noqa: E402
SI.load_or_build = lambda fp, h=None: SI.build_index(fp, h)          # read-only
import sweep_player as sp  # noqa: E402
import reconstruct as R  # noqa: E402
import fiducial_drift as FD  # noqa: E402

DAY = (data_paths.DATA_ROOT + "/2026-Oct-22")
NUMS = range(20, 32)


def masked(img, err, sp_lsb):
    """Out-of-range pixels -> NaN (then filled with the row median)."""
    lost, clip = R.err_levels(sp_lsb)
    bad = (err > 0.5 * lost) | (err < 0.5 * clip)
    a = img.astype(float).copy(); a[bad] = np.nan
    med = np.nanmedian(a, axis=1, keepdims=True)
    med = np.where(np.isfinite(med), med, np.nanmedian(a))
    return np.where(np.isfinite(a), a, med), float(bad.mean())


def variant(D, name, line_index, inrange, tracking_only):
    D.line_index = line_index
    idx = [D.numbers.index(f"#{n}") for n in NUMS if f"#{n}" in D.numbers]
    idx = [i for i in idx if D.sweeps[i][2]["lines"] >= 0.95 * D.sweeps[i][2].get("H", 256)]
    if tracking_only:
        idx = [i for i in idx if D.sweeps[i][2].get("z_state") == "tracking"]
    E, S, frac = {}, {}, {}
    for i in idx:
        s = D.sweeps[i][2]
        e_t = FD.fill_rows(D.image(i, "e_trace")[0]); e_r = FD.fill_rows(D.image(i, "e_retrace")[0])
        z_t = FD.fill_rows(D.image(i, "z_trace")[0]); z_r = FD.fill_rows(D.image(i, "z_retrace")[0])
        if inrange:
            sp_lsb = s.get("setpoint_lsb") or 160
            z_t, f1 = masked(z_t, e_t, sp_lsb); z_r, _ = masked(z_r, e_r, sp_lsb)
            e_t, _ = masked(e_t, e_t, sp_lsb)
            frac[i] = f1
        E[i] = FD.prep(FD.rowlev(e_t))
        S[i] = FD.prep((FD.rowlev(z_t) + FD.rowlev(z_r)) / 2)
    t = {i: (D.sweeps[i][2]["t_start"] + D.sweeps[i][2]["t_end"]) / 2 for i in idx}
    down = {i: 1.0 if D.sweeps[i][2]["dir"] == "down" else 0.0 for i in idx}
    restarts, k = {}, 0
    for a, b in zip(idx, idx[1:]):
        restarts[a] = k
        if D.sweeps[a][0] != D.sweeps[b][0] or t[b] - t[a] > 1.6 * (D.sweeps[b][2]["t_end"] - D.sweeps[b][2]["t_start"]):
            k += 1
    if idx:
        restarts[idx[-1]] = k
    plist = list(zip(idx, idx[1:])) + [(a, c) for a, c in zip(idx, idx[2:]) if down[a] == down[c]]
    L = []
    for a, b in plist:
        ce, cs = FD.consensus(FD.match_pair(E[a], E[b])), FD.consensus(FD.match_pair(S[a], S[b]))
        if ce and cs and abs(ce["dy"] - cs["dy"]) <= FD.AGREE and abs(ce["dx"] - cs["dx"]) <= FD.AGREE \
                and ce["n_agree"] >= 5 and cs["n_agree"] >= 5:
            L.append(dict(a=a, b=b, dt=t[b] - t[a], ddown=down[b] - down[a], dr=restarts[b] - restarts[a],
                          dy=(ce["dy"] + cs["dy"]) / 2, dx=(ce["dx"] + cs["dx"]) / 2))
    out = {"variant": name, "sweeps": [D.numbers[i] for i in idx], "pairs_locked": len(L),
           "pairs_tried": len(plist), "masked_share": (float(np.mean(list(frac.values()))) if frac else None)}
    if len(L) >= 4:
        A = np.array([[p["dt"], p["ddown"], p["dr"]] for p in L]); Y = np.array([[p["dy"], p["dx"]] for p in L])
        keep = np.ones(len(L), bool)
        for _ in range(5):
            C, *_ = np.linalg.lstsq(A[keep], Y[keep], rcond=None)
            r = np.linalg.norm(A @ C - Y, axis=1)
            new = r <= max(6.0, 3.0 * np.median(r[keep]))
            if (new == keep).all():
                break
            keep = new
        has_off = bool(np.any(A[keep, 1] != 0))
        out.update(drift_y_px_s=float(C[0, 0]), drift_x_px_s=float(C[0, 1]),
                   updown_offset_y_px=float(C[1, 0]) if has_off else None,
                   updown_offset_x_px=float(C[1, 1]) if has_off else None,
                   rms_y_px=float(np.sqrt(np.mean((A[keep] @ C[:, 0] - Y[keep, 0]) ** 2))),
                   pairs_used=int(keep.sum()))
    print(out, flush=True)
    return out


def main():
    D = sp.DayData(DAY)
    res = [variant(D, "stamped", "stamped", False, False),
           variant(D, "slip", "slip_corrected", False, False),
           variant(D, "slip+inrange", "slip_corrected", True, False),
           variant(D, "slip+inrange+tracking-only", "slip_corrected", True, True)]
    q = {D.numbers[i]: {k: D.sweeps[i][2].get(k) for k in ("z_state", "no_current", "clipped", "setpoint_lsb")}
         for i in range(len(D.sweeps)) if D.numbers[i] in [f"#{n}" for n in NUMS]}
    json.dump({"variants": res, "quality": q, "report_v2": {"offset_hand_px": 8.4, "offset_auto_px": 5.7,
                                                             "drift_px_s": -0.56}},
              open(os.path.join(HERE, "rv1.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
