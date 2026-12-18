"""Surface profile: tilt, bow and feedback catch-up from short scans at several angles (D69).

Pure computation (no Qt, no serial), shared by the GUI's Surface Profile tab and offline analysis.
Built from the Oct 29 analysis (analysis/oct29/): every quantity comes from single recorded scan
lines, so each result carries its spread.

Per scan line (FW 5.7 'V' record; trace = first half of the line, retrace = second half reversed
into X order, reconstruct.split_line):
  slope     height slope along the fast axis, nm/nm (height = -Z, peaks up), least squares over
            the trace.  Along the fast axis one line takes ~0.1 s, so Z drift does not enter.
  error     catch-up error: mean trace current - mean retrace current, nA.  A lagging height
            control on a slope makes it follow the slope (Oct 29: r = 0.98 over 11 scans).
  fwdrev    correlation of trace and retrace height shapes (each line's offset removed).
  tracked   share of pixels with no lost and no clipped samples.
  shape     the trace with its offset and straight slope removed, for the along-line dome/dish.

Per angle: medians, quartiles, mean and SD of those, n lines, and the bow (average shape: peak-to-
peak, share explained by a parabola, curvature sign).
Across angles: one tilted plane gives slope(theta) = gx cos(theta) + gy sin(theta); the error gets a
cosine plus offset of its own.  Both give an uphill direction; intervals come from resampling the
lines inside each angle (blocks of consecutive lines).  The level direction is uphill + 90 deg.
Settling: block-to-block change of the mean slope and the tracked share, with a timeout.
"""
from dataclasses import dataclass, field
import math

import numpy as np

import reconstruct

BLOCK = 8                     # consecutive lines per resampling block (neighbours are not independent)


@dataclass
class Thresholds:
    settle_slope_change: float = 0.05     # nm/nm between consecutive settling blocks
    settle_min_tracked: float = 0.50      # share of tracked pixels
    settle_timeout_s: float = 180.0
    tilt_warn: float = 0.10               # nm/nm along the steepest direction (~6 deg)
    bow_warn_nm: float = 1.0              # peak-to-peak along the line
    tracked_warn: float = 0.90
    fwdrev_warn: float = 0.50


def fast_angle(rotation_deg, flags, swap_first):
    """Direction of the trace in DAC axes (degrees, counter-clockwise with Y up).
    Unswapped frames: the SROT angle.  Cross-hatch odd frames (flag 0x01): FW >= 5.8 swaps
    before rotating (swap_first, cap XORD), so the trace runs at angle + 90; FW <= 5.7 rotated
    first and then swapped, which mirrors the direction: 90 - angle (audit 2026-11-05; the old
    formula assumed the 5.8 order for every recording)."""
    a = float(rotation_deg)
    if (flags or 0) & reconstruct.FLAG_TRANSPOSED:
        a = a + 90.0 if swap_first else 90.0 - a
    return a % 360.0


def line_stats(rec, px_nm, z_nm_per_unit, pa_per_lsb):
    """Per-line quantities from one record (needs the FW 5.7 per-pixel sums).  None if unusable."""
    z = np.asarray(rec.z, float)
    if rec.sum_adc is None or len(z) < 8:
        return None
    half = len(z) // 2
    nv, nc, nl = (np.asarray(a, float) for a in (rec.n_valid, rec.n_clip, rec.n_lost))
    n = np.maximum(nv + nc + nl, 1)
    cur = np.asarray(rec.sum_adc, float) / n * pa_per_lsb / 1000.0          # nA per pixel
    zt, zr = reconstruct.split_line(z, half)
    ct, cr = reconstruct.split_line(cur, half)
    ht, hr = -zt * z_nm_per_unit, -zr * z_nm_per_unit
    x = (np.arange(half) - (half - 1) / 2) * px_nm
    a, b = np.polyfit(x, ht, 1)
    shape = ht - (a * x + b)
    t0, r0 = ht - ht.mean(), hr - hr.mean()
    den = math.sqrt(float((t0 * t0).sum() * (r0 * r0).sum()))
    bad = (nc > 0) | (nl > 0)
    return {"slope": float(a), "error": float(ct.mean() - cr.mean()),
            "fwdrev": float((t0 * r0).sum() / den) if den > 0 else float("nan"),
            "tracked": float(1.0 - bad.mean()), "shape": shape}


def _dist(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if not len(v):
        return {"n": 0}
    q = np.percentile(v, [5, 25, 50, 75, 95])
    return {"n": int(len(v)), "mean": float(v.mean()), "sd": float(v.std()),
            "q": [float(x) for x in q]}


@dataclass
class AngleBlock:
    """Lines collected at one scan angle."""
    angle: float
    px_nm: float
    stats: list = field(default_factory=list)

    def add(self, s):
        if s is not None:
            self.stats.append(s)

    def __len__(self):
        return len(self.stats)

    def summary(self):
        S = self.stats
        out = {"angle": self.angle, "lines": len(S)}
        if not S:
            return out
        for k in ("slope", "error", "fwdrev", "tracked"):
            out[k] = _dist([s[k] for s in S])
        shape = np.mean(np.stack([s["shape"] for s in S]), axis=0)
        x = np.linspace(-1, 1, len(shape))
        c = np.polyfit(x, shape, 2)
        var = float(np.var(shape))
        out["bow"] = {"pp_nm": float(shape.max() - shape.min()),
                      "parabola_share": float(1 - np.var(shape - np.polyval(c, x)) / var) if var > 0 else 0.0,
                      "kind": "dome" if c[0] < 0 else "dish",
                      "profile_nm": [float(v) for v in shape[:: max(1, len(shape) // 64)]]}
        return out


def _cos_fit(angles_deg, y, offset):
    th = np.radians(angles_deg)
    cols = [np.cos(th), np.sin(th)] + ([np.ones_like(th)] if offset else [])
    M = np.stack(cols, axis=1)
    if np.linalg.matrix_rank(M) < M.shape[1]:
        return None
    return np.linalg.lstsq(M, np.asarray(y, float), rcond=None)[0]


def _circ(a):
    a = np.radians(np.asarray(a, float))
    m = math.degrees(math.atan2(np.sin(a).mean(), np.cos(a).mean())) % 360
    dev = (np.degrees(a) - m + 180) % 360 - 180
    return m, [m + float(np.percentile(dev, 2.5)), m + float(np.percentile(dev, 97.5))]


def fit_angles(blocks, n_boot=400, seed=69):
    """Plane from the slopes, cosine + offset from the errors; both uphill directions with 95%
    intervals from resampling blocks of consecutive lines inside every angle."""
    blocks = [b for b in blocks if len(b) >= BLOCK]
    angles = [b.angle for b in blocks]
    if len(set(round(a % 180, 3) for a in angles)) < 2:
        return {"ok": False, "why": "needs at least two scan directions that are not parallel"}

    def means(sel):
        return ([np.mean([b.stats[i]["slope"] for i in idx]) for b, idx in zip(blocks, sel)],
                [np.mean([b.stats[i]["error"] for i in idx]) for b, idx in zip(blocks, sel)])

    full = [np.arange(len(b)) for b in blocks]
    s_m, e_m = means(full)
    g = _cos_fit(angles, s_m, offset=False)
    e = _cos_fit(angles, e_m, offset=True)
    out = {"ok": True, "angles": angles, "gx": float(g[0]), "gy": float(g[1]),
           "tilt": float(math.hypot(g[0], g[1])), "uphill": math.degrees(math.atan2(g[1], g[0])) % 360,
           "error_fit": None, "r_slope_error": float(np.corrcoef(s_m, e_m)[0, 1]) if len(angles) > 2 else None}
    out["level"] = (out["uphill"] + 90) % 180
    out["tilt_deg"] = math.degrees(math.atan(out["tilt"]))
    if e is not None:
        out["error_fit"] = {"A": float(e[0]), "B": float(e[1]), "c": float(e[2]),
                            "uphill": math.degrees(math.atan2(e[1], e[0])) % 360}
    rng = np.random.default_rng(seed)
    bz, be = [], []
    for _ in range(n_boot):
        sel = []
        for b in blocks:
            nb = len(b) // BLOCK
            pick = rng.integers(0, nb, nb)
            sel.append(np.concatenate([np.arange(k * BLOCK, (k + 1) * BLOCK) for k in pick]))
        s_b, e_b = means(sel)
        gb = _cos_fit(angles, s_b, offset=False)
        bz.append(math.degrees(math.atan2(gb[1], gb[0])))
        eb = _cos_fit(angles, e_b, offset=True) if e is not None else None
        if eb is not None:
            be.append(math.degrees(math.atan2(eb[1], eb[0])))
    out["uphill_ci"] = _circ(bz)[1]
    if be:
        out["error_fit"]["uphill_ci"] = _circ(be)[1]
    return out


class Settler:
    """Fed one summary per block of lines at a fixed angle; settled when the mean slope changes by
    less than the threshold between consecutive blocks and enough pixels are tracked."""

    def __init__(self, th: Thresholds):
        self.th, self.last, self.history = th, None, []

    def feed(self, summary):
        if summary.get("lines", 0) == 0:
            return False
        m, tr = summary["slope"]["mean"], summary["tracked"]["mean"]
        change = None if self.last is None else abs(m - self.last)
        self.history.append({"slope": m, "tracked": tr, "change": change})
        self.last = m
        return change is not None and change < self.th.settle_slope_change and tr >= self.th.settle_min_tracked


def verdict(fit, summaries, th: Thresholds):
    """Plain findings with a level each (ok / note / warn).  Observations, not diagnoses."""
    out = []
    if not fit.get("ok"):
        out.append(("warn", "Could not fit a plane: " + fit.get("why", "")))
        return out
    lvl = "warn" if fit["tilt"] > th.tilt_warn else "ok"
    out.append((lvl, f"Height rises toward {fit['uphill']:.0f}° (95% {fit['uphill_ci'][0] % 360:.0f}–"
                     f"{fit['uphill_ci'][1] % 360:.0f}°) at {fit['tilt']:.2f} nm/nm ({fit['tilt_deg']:.0f}°, "
                     f"nominal calibration)."))
    if fit["tilt"] > th.tilt_warn:
        out.append(("note", f"Scanning with the fast axis at {fit['level']:.0f}° (or {fit['level'] + 180:.0f}°) "
                            f"runs along the level direction; scans across it make the height control climb."))
    ef = fit.get("error_fit")
    if ef:
        d = (ef["uphill"] - fit["uphill"] + 180) % 360 - 180
        lvl = "ok" if abs(d) < 30 else "note"
        out.append((lvl, f"The catch-up error alone points uphill at {ef['uphill']:.0f}° ({d:+.0f}° from the "
                         f"height); agreement means the error is the height control lagging on the slope."))
    worst_bow = max((s for s in summaries if "bow" in s), key=lambda s: s["bow"]["pp_nm"], default=None)
    if worst_bow:
        b = worst_bow["bow"]
        lvl = "warn" if b["pp_nm"] > th.bow_warn_nm else "ok"
        out.append((lvl, f"Along-line {b['kind']} up to {b['pp_nm']:.1f} nm ({100 * b['parabola_share']:.0f}% "
                         f"parabolic) at {worst_bow['angle']:.0f}°. Scanner bow or real curvature: a flat "
                         f"reference tells them apart."))
    tr = [s["tracked"]["mean"] for s in summaries if "tracked" in s]
    if tr:
        lvl = "warn" if min(tr) < th.tracked_warn else "ok"
        out.append((lvl, f"Current tracked in {100 * min(tr):.0f}–{100 * max(tr):.0f}% of pixels"
                         + ("; below that the images show the loop more than the surface." if lvl == "warn" else ".")))
    fr = [s["fwdrev"]["q"][2] for s in summaries if s.get("fwdrev", {}).get("n")]
    if fr:
        lvl = "warn" if min(fr) < th.fwdrev_warn else "ok"
        out.append((lvl, f"Forward and reverse heights agree at r = {min(fr):.2f}–{max(fr):.2f} (median per angle)."))
    return out
