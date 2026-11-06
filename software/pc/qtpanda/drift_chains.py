"""drift_chains — lateral drift from same-direction sweep chains (D64).

Two different things move features between sweeps:
  * scanner distortion between scan directions (hysteresis): repeatable, tied to the direction,
    held by the up/down calibration (reconstruct.UPDOWN_KEY, recorded with every recording);
  * drift of the sample/stage relative to the scan: grows with time.

The drift solve therefore compares only sweeps scanned the same way (an up chain and a down
chain: up with up, down with down), so the direction distortion is identical in both images and
cancels.  Up <-> down matches are kept as a diagnostic: what remains after drift is the measured
up/down offset, checked against the recorded calibration.  Study: analysis/drift_direction.

Strict timing (default raster): a template's displacement belongs to the moment each of its rows
was scanned, not to the sweep's mid-time.  Up sweeps scan row r at t_start + (r + 0.5) * dt_row,
down sweeps at t_start + (H - r - 0.5) * dt_row (the fold puts the down sweep's last line on
row 0).  Each pair's time difference is the mean over its agreeing fiducials of
t_b(row in b) - t_a(row in a).  For same-direction pairs of equal duration this is exact and
equal for every row; for up <-> down pairs it varies by row, which is why mid-time fits of mixed
pairs were inconsistent.

Model (pixels of the folded image; displacement = position in b - position in a):
    d(a -> b) = v * dt  +  J * (restarts between a and b)  [+ C * (down_b - down_a), mixed only]
C is the up/down calibration in raw coordinates: a feature at (y, x) of an up sweep appears at
(y + dy, x + dx) of the raw down sweep (reconstruct.drift_shift places it back).

Scope: the default raster (and its rotated form, where the image axes are the scan axes).
Cross-hatch is the next step (transposed frames need their own direction class and a transpose
before matching); the other scan paths are refused until they get the same treatment.
The matcher itself (templates, normalised cross-correlation, consensus, two-channel agreement)
is moved unchanged from analysis/fiducial_drift.py, which now imports it from here.
"""
from dataclasses import dataclass, asdict

import numpy as np
from scipy import ndimage as ndi
from scipy.signal import fftconvolve

TPL, STRIDE, TOL, AGREE = 96, 32, 5, 8
MIN_AGREE = 5


# ----------------------------------------------------------------------------- matcher (moved)
def fill_rows(a):
    a = a.astype(float).copy(); bad = np.isnan(a).any(1); good = np.flatnonzero(~bad)
    for r in np.flatnonzero(bad): a[r] = a[good[np.argmin(np.abs(good - r))]]
    return a


def rowlev(a):
    x = np.arange(a.shape[1]); A = np.vstack([x, np.ones_like(x)]).T
    c, *_ = np.linalg.lstsq(A, a.T, rcond=None); return a - (A @ c).T


def prep(a):
    a = np.clip(a, *np.percentile(a, [2, 98])); return ndi.gaussian_filter(a, 1.0)


def ncc_map(img, tpl):
    t = tpl - tpl.mean(); tn = np.sqrt((t * t).sum()) + 1e-12
    num = fftconvolve(img, t[::-1, ::-1], mode="valid"); ones = np.ones_like(tpl)
    s1 = fftconvolve(img, ones, mode="valid"); s2 = fftconvolve(img * img, ones, mode="valid")
    return num / (np.sqrt(np.clip(s2 - s1 * s1 / tpl.size, 1e-12, None)) * tn)


def match_pair(A, B):
    """fiducials cut from A (older), found in B (newer). Returns list of dicts."""
    H, W = A.shape; out = []; Bf = B[::-1, ::-1]
    for y in range(0, H - TPL + 1, STRIDE):
        for x in range(0, W - TPL + 1, STRIDE):
            tpl = A[y:y + TPL, x:x + TPL]
            if tpl.std() < 0.35 * A.std(): continue           # featureless: not a fiducial
            m = ncc_map(B, tpl); py, px = np.unravel_index(np.argmax(m), m.shape)
            out.append(dict(y=y, x=x, ny=int(py), nx=int(px), dy=int(py - y), dx=int(px - x),
                            peak=float(m[py, px]), null=float(ncc_map(Bf, tpl).max())))
    return out


def consensus(recs):
    if not recs: return None
    best = []
    for r in recs:
        sup = [q for q in recs if abs(q["dy"] - r["dy"]) <= TOL and abs(q["dx"] - r["dx"]) <= TOL]
        if len(sup) > len(best): best = sup
    dy = float(np.median([q["dy"] for q in best])); dx = float(np.median([q["dx"] for q in best]))
    agree = [q for q in recs if abs(q["dy"] - dy) <= TOL and abs(q["dx"] - dx) <= TOL]
    return dict(dy=dy, dx=dx, n=len(recs), n_agree=len(agree), agree=agree,
                beat_null=float(np.mean([q["peak"] > q["null"] for q in agree])))


# ----------------------------------------------------------------------------- options + classes
PAIRINGS = ("same_direction", "mixed")
Z_LINES = ("forward", "both")


@dataclass
class DriftOptions:
    """Switches of the drift solve (all recorded with every result).  Defaults = D64."""
    pairing: str = "same_direction"   # same_direction (D64) | mixed (pre-D64 fiducial_drift)
    z_lines: str = "forward"          # forward (trace) | both (trace + retrace averaged, pre-D64)
    use_updown_cal: bool = True       # mixed pairing: subtract the recorded calibration
    lags: tuple = (2, 4)              # same-direction partners, in sweeps
    diagnose_updown: bool = True      # match consecutive up<->down pairs as a check (not fitted)

    def __post_init__(self):
        if self.pairing not in PAIRINGS:
            raise ValueError(f"pairing must be one of {PAIRINGS}")
        if self.z_lines not in Z_LINES:
            raise ValueError(f"z_lines must be one of {Z_LINES}")
        self.lags = tuple(int(v) for v in self.lags)

    def as_dict(self):
        return asdict(self)


def direction_class(sweep, block=None):
    """The scan-direction class two sweeps must share to be compared for drift.  Raster: the Y
    direction (the fast axis is fixed by using forward lines only).  Cross-hatch and the other
    paths are not solved yet (D64: default raster first, cross-hatch next)."""
    pid = (block or {}).get("id", "raster")
    seq = ((block or {}).get("sequence") or {}).get("id", "none")
    if pid != "raster":
        raise NotImplementedError(f"drift chains: scan path {pid!r} not supported yet (D64)")
    if seq == "crosshatch":
        raise NotImplementedError("drift chains: cross-hatch is the next step (D64): transposed "
                                  "frames need their own class and a transpose before matching")
    return ("raster", sweep["dir"])


def row_time(sw, row):
    """Time the folded image row `row` (float) of sweep sw was scanned (strict raster timing)."""
    H = sw["H"]
    dt_row = (sw["t_end"] - sw["t_start"]) / H
    r = row + 0.5
    return sw["t_start"] + (r if sw["dir"] == "up" else H - r) * dt_row


# ----------------------------------------------------------------------------- solve
def _pairs(sweeps, opts, classes):
    n = len(sweeps)
    fit, diag = [], []
    if opts.pairing == "mixed":
        fit = [(k, k + 1) for k in range(n - 1)]
        fit += [(k, k + 2) for k in range(n - 2) if classes[k] == classes[k + 2]]
    else:
        for lag in opts.lags:
            fit += [(k, k + lag) for k in range(n - lag) if classes[k] == classes[k + lag]]
        if opts.diagnose_updown:
            diag = [(k, k + 1) for k in range(n - 1) if classes[k] != classes[k + 1]]
    return fit, diag


def _match(sweeps, E, Z, a, b):
    ce = consensus(match_pair(E[a], E[b]))
    cz = consensus(match_pair(Z[a], Z[b]))
    locked = bool(ce and cz and abs(ce["dy"] - cz["dy"]) <= AGREE and abs(ce["dx"] - cz["dx"]) <= AGREE
                  and ce["n_agree"] >= MIN_AGREE and cz["n_agree"] >= MIN_AGREE)
    p = dict(a=a, b=b, locked=locked, err=None if not ce else dict(dy=ce["dy"], dx=ce["dx"],
             agree=f"{ce['n_agree']}/{ce['n']}"), Z=None if not cz else dict(
             dy=cz["dy"], dx=cz["dx"], agree=f"{cz['n_agree']}/{cz['n']}"), dy=None, dx=None,
             dt=None, _fid=[])
    if locked:
        fids = ce["agree"] + cz["agree"]
        half = TPL / 2.0
        p["dt"] = float(np.mean([row_time(sweeps[b], f["ny"] + half) - row_time(sweeps[a], f["y"] + half)
                                 for f in fids]))
        p["dy"], p["dx"] = (ce["dy"] + cz["dy"]) / 2, (ce["dx"] + cz["dx"]) / 2
        p["_fid"] = ce["agree"]
    return p


def _restarts(sweeps):
    """Restart counter per sweep: a new recording (every RUN starts one), or a time gap that the
    sweeps left out between them (seq = position within the recording, e.g. excluded partial
    sweeps) do not explain.  A skipped sweep number alone is not a restart."""
    out, k = [0], 0
    for a, b in zip(sweeps, sweeps[1:]):
        dur = b["t_end"] - b["t_start"]
        missing = (max(0, int(b["seq"]) - int(a["seq"]) - 1)
                   if "seq" in a and "seq" in b and b.get("recording") == a.get("recording") else 0)
        if b.get("recording") != a.get("recording") or b["t_start"] - a["t_end"] > (missing + 0.6) * dur:
            k += 1
        out.append(k)
    return out


def _fit(rows, Y):
    """Robust least squares (drops pairs > max(6 px, 3 x median residual)), with standard errors."""
    A = np.asarray(rows, float); Y = np.asarray(Y, float)
    used = np.any(A != 0, axis=0)
    A = A[:, used]
    keep = np.ones(len(Y), bool)
    for _ in range(5):
        C, *_ = np.linalg.lstsq(A[keep], Y[keep], rcond=None)
        r = np.linalg.norm(A @ C - Y, axis=1)
        new = r <= max(6.0, 3.0 * np.median(r[keep]))
        if (new == keep).all():
            break
        keep = new
    res = Y[keep] - A[keep] @ C
    dof = max(1, int(keep.sum()) - A.shape[1])
    cov = np.linalg.pinv(A[keep].T @ A[keep])
    se = np.sqrt(np.outer(np.diag(cov), (res ** 2).sum(axis=0) / dof))
    full = np.zeros((len(used), 2)); full_se = np.full((len(used), 2), np.nan)
    full[used], full_se[used] = C, se
    return full, full_se, keep, np.sqrt(np.mean(res ** 2, axis=0)), np.linalg.norm(A @ C - Y, axis=1)


def solve(sweeps, images, opts=None, updown_cal=None, block=None):
    """Lateral drift of a run of sweeps.

    sweeps: list (time order) of dicts with label, dir ('up'/'down'), t_start, t_end (s), H
            (folded rows) and optionally recording and seq (position in the recording);
            restarts are counted between recordings and at unexplained time gaps.
    images: dict with lists e_trace, z_trace and (for z_lines='both') z_retrace, raw folded
            sweep images (the up/down calibration NOT applied), same order as sweeps.
    updown_cal: (dx, dy) recorded with the recording, or None (pre-D64).
    Returns a JSON-able dict: options, drift v (px/s) with standard errors, restart jumps, the
    pairs, closure misses, per-sweep positions in the up sweep's frame and the up/down check."""
    opts = opts or DriftOptions()
    classes = [direction_class(s, block) for s in sweeps]
    E = [prep(rowlev(fill_rows(np.asarray(a, float)))) for a in images["e_trace"]]
    if opts.z_lines == "forward":
        Z = [prep(rowlev(fill_rows(np.asarray(a, float)))) for a in images["z_trace"]]
    else:
        Z = [prep((rowlev(fill_rows(np.asarray(a, float))) + rowlev(fill_rows(np.asarray(b, float)))) / 2)
             for a, b in zip(images["z_trace"], images["z_retrace"])]
    down = [1.0 if s["dir"] == "down" else 0.0 for s in sweeps]
    restarts = _restarts(sweeps)
    fit_pairs, diag_pairs = _pairs(sweeps, opts, classes)
    P = [_match(sweeps, E, Z, a, b) for a, b in fit_pairs]
    Dg = [_match(sweeps, E, Z, a, b) for a, b in diag_pairs]
    cal = None if updown_cal is None else (float(updown_cal[1]), float(updown_cal[0]))   # (rows, cols)

    L = [p for p in P if p["locked"]]
    out = dict(options=opts.as_dict(), scope="raster", n_sweeps=len(sweeps),
               labels=[s.get("label") for s in sweeps], dirs=[s["dir"] for s in sweeps],
               updown_cal=None if updown_cal is None else list(updown_cal),
               pairs=[], diagnostic_pairs=[], fit=None, positions=None, updown_check=None)
    fit_offset = opts.pairing == "mixed" and not (opts.use_updown_cal and cal is not None)
    if len(L) >= 3:
        rows, Y = [], []
        for p in L:
            dd = down[p["b"]] - down[p["a"]]
            y = np.array([p["dy"], p["dx"]], float)
            if opts.pairing == "mixed" and not fit_offset and dd:
                y = y - dd * np.array(cal)
            rows.append([p["dt"], dd if fit_offset else 0.0, restarts[p["b"]] - restarts[p["a"]]])
            Y.append(y)
        C, SE, keep, rms, resid = _fit(rows, Y)
        for j, p in enumerate(L):
            p["used_in_fit"] = bool(keep[j]); p["fit_residual_px"] = float(resid[j])
        f = lambda q, ax: dict(value=float(C[q, ax]), se=float(SE[q, ax]))
        out["fit"] = dict(
            v_rows_px_s=f(0, 0), v_cols_px_s=f(0, 1),
            fitted_updown_rows_cols=[f(1, 0), f(1, 1)] if fit_offset else None,
            restart_jump_rows_cols=[f(2, 0), f(2, 1)] if any(r[2] for r in rows) else None,
            rms_px=[float(rms[0]), float(rms[1])], pairs_used=int(keep.sum()),
            pairs_locked=len(L), pairs_tried=len(P))
        v = C[0]; J = C[2]
        t0 = sweeps[0]["t_start"]
        off = (np.array([C[1, 0], C[1, 1]]) if fit_offset else
               (np.array(cal) if cal is not None else None))
        pos = []
        for k, s in enumerate(sweeps):
            p0 = v * (s["t_start"] - t0) + J * restarts[k]
            pos.append(dict(label=s.get("label"), t_start=s["t_start"],
                            rows=float(p0[0]), cols=float(p0[1]), dir=s["dir"]))
        out["positions"] = dict(
            meaning="drift displacement at each sweep's start since the first sweep's start "
                    "(px of the folded image, up sweep's frame); the drift inside a sweep is "
                    "v * (row time - t_start)",
            sweeps=pos, down_placed_by=("fitted offset" if fit_offset else
                                        "recorded up/down calibration" if cal is not None else
                                        "not placed (no calibration recorded)"))
        if off is not None:
            out["positions"]["down_offset_rows_cols"] = [float(off[0]), float(off[1])]
        # up/down check: the diagnostic pairs minus drift = the measured offset
        meas = []
        for p in Dg:
            if p["locked"]:
                dd = down[p["b"]] - down[p["a"]]
                m = (np.array([p["dy"], p["dx"]]) - v * p["dt"]
                     - J * (restarts[p["b"]] - restarts[p["a"]])) * dd
                meas.append(m)
        if meas:
            m = np.median(np.array(meas), axis=0)
            chk = dict(n=len(meas), measured_rows_cols=[float(m[0]), float(m[1])],
                       spread_px=float(np.median(np.linalg.norm(np.array(meas) - m, axis=1))))
            if cal is not None:
                d = m - np.array(cal)
                chk.update(recorded_rows_cols=list(cal), difference_rows_cols=[float(d[0]), float(d[1])],
                           agrees=bool(np.hypot(*d) <= 1.5))
            out["updown_check"] = chk
    # closure: a->b + b->c vs a->c over locked same-class triangles
    D = {(p["a"], p["b"]): p for p in L}
    miss = [float(np.hypot(p["dy"] + q["dy"] - D[(p["a"], q["b"])]["dy"],
                           p["dx"] + q["dx"] - D[(p["a"], q["b"])]["dx"]))
            for p in L for q in L if q["a"] == p["b"] and (p["a"], q["b"]) in D]
    out["closure_miss_px"] = dict(n=len(miss), median=float(np.median(miss)) if miss else None,
                                  max=float(max(miss)) if miss else None)
    keep_keys = ("a", "b", "locked", "err", "Z", "dy", "dx", "dt", "used_in_fit", "fit_residual_px")
    out["pairs"] = [{k: p.get(k) for k in keep_keys} for p in P]
    out["diagnostic_pairs"] = [{k: p.get(k) for k in keep_keys} for p in Dg]
    out["_pairs_full"] = P                                 # with fiducials (callers may drop it)
    return out
