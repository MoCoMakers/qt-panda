"""timebase — firmware ticks as the gold-standard clock (pipeline v2, D16/D17).

The microcontroller's tick counter (FW 5.7, one count per control interrupt) is the timing
reference; PC receive times are only used to place each boot's tick line on the wall clock.

* Epochs: a new epoch starts at every boot ID change (a reset restarts the counter at 0).
* Unwrap: within an epoch the u32 tick is unwrapped (11.9 h at 100 kHz).  With PC times the
  number of wraps between two records is the one that best matches their PC-time gap, so a gap
  without records longer than half the wrap period is still exact (audit P2); without PC
  times a drop of more than 2^31 counts as one wrap.
* Fit: pc = a + b * tick per epoch.  PC times arrive late and in batches (USB, OS), never
  early, so the fit follows the LOWER envelope: least squares, then refit on the points at or
  below a low residual percentile, a few times.  b starts from the nominal tick period.
* PC clock steps: records are stamped with the wall clock (time.time()), which time sync can
  step.  A persistent jump of the lower envelope splits the epoch into segments fitted
  separately, so tick times stay on the same (stepped) clock as the session journal; segments
  shorter than 10 min take the rate of the long ones.  `elapsed()` gives tick-exact durations,
  continuous across a step.
* v1 records (no tick) keep their PC time, labelled as such.

Pure numpy; Qt-free.
"""
import numpy as np

WRAP = 1 << 32


def unwrap(ticks, pc=None, tick_s=None):
    """Unwrap u32 ticks within one epoch.  With PC times, each gap takes the wrap count closest
    to its PC-time gap (tick_s estimated from the short gaps when not given)."""
    t = np.asarray(ticks, dtype=np.int64)
    if len(t) < 2:
        return t.copy()
    if pc is None:
        jumps = np.diff(t)
        wraps = np.concatenate([[0], np.cumsum(jumps < -(WRAP >> 1))])
        return t + wraps * WRAP
    d = np.diff(t) % WRAP                                  # forward distance, 0 .. 2^32-1
    dpc = np.diff(np.asarray(pc, np.float64))
    if not tick_s:
        short = (d > 0) & (d < WRAP >> 4) & (dpc > 0)
        if not short.any():
            return unwrap(ticks)
        tick_s = float(np.median(dpc[short] / d[short]))
    k = np.rint((dpc / tick_s - d) / WRAP).astype(np.int64)   # -1 keeps a small backward step
    return t[0] + np.concatenate([[0], np.cumsum(d + k * WRAP)])


def clock_steps(ticks_unwrapped, pc_times, tick_s, window_s=60.0, span=5, thresh_s=0.05):
    """Indices where the PC clock stepped: the lower envelope of pc - b * tick (per window_s
    window) changes by more than thresh_s between the medians of `span` windows on each side.
    A stall lifts single windows only, so it does not count."""
    x = np.asarray(ticks_unwrapped, np.float64)
    y = np.asarray(pc_times, np.float64)
    if len(x) < 2 or not tick_s:
        return []
    o = y - x * tick_s
    w = np.floor((x - x[0]) * tick_s / window_s).astype(np.int64)
    ids, first = np.unique(w, return_index=True)
    env = np.minimum.reduceat(o, first)
    if len(env) < 2 * span:
        return []
    jump = np.full(len(env), 0.0)
    for j in range(span, len(env) - span + 1):
        jump[j] = np.median(env[j:j + span]) - np.median(env[j - span:j])
    cuts = []
    j = span
    while j <= len(env) - span:
        if abs(jump[j]) > thresh_s:
            blk = range(j, min(j + span, len(env) - span + 1))
            best = max(blk, key=lambda i: abs(env[i] - env[i - 1]))
            cuts.append(_refine_cut(o, int(first[best - 1]),
                                    int(first[best + 1]) if best + 1 < len(first) else len(o),
                                    float(np.median(env[best - span:best])), jump[j]))
            j = best + span
        else:
            j += 1
    return cuts


def epochs(boots):
    """Epoch index per record: increments whenever the boot ID changes."""
    b = np.asarray(boots)
    if len(b) == 0:
        return np.zeros(0, np.int64)
    return np.concatenate([[0], np.cumsum(b[1:] != b[:-1])])


def fit_epoch(ticks_unwrapped, pc_times, tick_s=None, keep_pct=20.0, iters=4):
    """(a, b, info) with pc ~= a + b * tick, fitted to the lower envelope of the PC times."""
    x = np.asarray(ticks_unwrapped, np.float64)
    y = np.asarray(pc_times, np.float64)
    if len(x) == 0:
        return None, None, {"n": 0}
    if len(x) == 1 or np.ptp(x) == 0:
        b = float(tick_s) if tick_s else 0.0
        return float(y.min() - b * x[0]), b, {"n": len(x), "method": "single"}
    x0 = x[0]
    xs = x - x0
    keep = np.ones(len(x), bool)
    for _ in range(iters):
        b, a = np.polyfit(xs[keep], y[keep], 1)
        r = y - (a + b * xs)
        cut = np.percentile(r, keep_pct)
        keep = r <= cut
        if keep.sum() < 2:
            keep = r <= np.percentile(r, 50)
    b, a = np.polyfit(xs[keep], y[keep], 1)
    r = y - (a + b * xs)
    a -= max(0.0, -r.min())                 # no record may arrive before its tick
    r = y - (a + b * xs)
    info = {"n": int(len(x)), "method": "lower_envelope", "latency_median_s": float(np.median(r)),
            "latency_max_s": float(r.max()), "tick_period_s": float(b)}
    if tick_s:
        info["rate_error_ppm"] = float((b / tick_s - 1.0) * 1e6)
    return float(a - b * x0), float(b), info


def _refine_cut(o, lo, hi, before, step):
    """The record in o[lo:hi] where the clock step happened: fewest records on the wrong side of
    the half-step level (late records only ever lie above their level)."""
    above = (o[lo:hi] - before) * np.sign(step) > abs(step) / 2
    wrong_before = np.concatenate([[0], np.cumsum(above)])            # above, but before the cut
    wrong_after = np.concatenate([np.cumsum((~above)[::-1])[::-1], [0]])   # below, after the cut
    return lo + int(np.argmin(wrong_before + wrong_after))


class TimeBase:
    """Tick -> PC-time mapping for one recording's records (dicts from frame_logger.read_records,
    or anything with 't' and optional 'tick'/'boot')."""

    def __init__(self, records, tick_s=None):
        self.n = len(records)
        has = [r.get("tick") is not None for r in records]
        self.pc = np.array([r["t"] for r in records], np.float64)
        self.has_tick = np.array(has, bool)
        self.epoch = np.full(self.n, -1, np.int64)
        self.tick_abs = np.zeros(self.n, np.int64)
        self.fits = {}
        idx = np.flatnonzero(self.has_tick)
        if len(idx):
            boots = np.array([records[i]["boot"] for i in idx])
            ep = epochs(boots)
            ticks = np.array([records[i]["tick"] for i in idx], np.int64)
            for e in np.unique(ep):
                sel = idx[ep == e]
                tu = unwrap(ticks[ep == e], self.pc[sel], tick_s)
                self.epoch[sel] = e
                self.tick_abs[sel] = tu
                a, b, info = fit_epoch(tu, self.pc[sel], tick_s)
                info["boot"] = int(boots[ep == e][0])
                info["segments"] = self._segments(tu, self.pc[sel], b, tick_s)
                if len(info["segments"]) > 1:              # rate from the clean segments
                    a, b = info["segments"][0]["a"], info["segments"][0]["b"]
                    info["clock_steps"] = len(info["segments"]) - 1
                self.fits[int(e)] = (a, b, info)

    def times(self):
        """Best time per record: fitted tick time where ticks exist, else the PC time.
        Returns (t, source) with source 'tick' or 'pc'."""
        t = self.pc.copy()
        src = np.where(self.has_tick, "tick", "pc")
        for e, (_, _, info) in self.fits.items():
            sel = np.flatnonzero(self.epoch == e)
            for sg in info["segments"]:
                s_ = sel[sg["first"]:sg["last"] + 1]
                t[s_] = sg["a"] + sg["b"] * self.tick_abs[s_]
        return t, src

    def elapsed(self):
        """Seconds since each record's epoch start from ticks alone (continuous across PC clock
        steps); NaN for records without a tick."""
        out = np.full(self.n, np.nan)
        for e, (_, b, _) in self.fits.items():
            sel = self.epoch == e
            out[sel] = (self.tick_abs[sel] - self.tick_abs[sel][0]) * b
        return out

    @staticmethod
    def _segments(tu, pc, b, tick_s, min_span_s=600.0):
        cuts = clock_steps(tu, pc, b or tick_s)
        edges = [0] + cuts + [len(tu)]
        segs = []
        for i0, i1 in zip(edges[:-1], edges[1:]):
            x, y = tu[i0:i1], pc[i0:i1]
            long = (x[-1] - x[0]) * (tick_s or b) >= min_span_s
            sa, sb, _ = fit_epoch(x, y, tick_s) if long and cuts else (None, None, None)
            segs.append({"first": i0, "last": i1 - 1, "a": sa, "b": sb, "long": long})
        if not cuts:
            segs[0]["a"], segs[0]["b"] = fit_epoch(tu, pc, tick_s)[:2]
            return segs
        rates = [s["b"] for s in segs if s["long"]]
        b_all = float(np.median(rates)) if rates else (tick_s or b)
        for sg in segs:
            if sg["b"] is None:                        # short segment: shared rate, own offset
                x, y = tu[sg["first"]:sg["last"] + 1], pc[sg["first"]:sg["last"] + 1]
                sg["a"], sg["b"] = float(np.min(y - b_all * x)), b_all
        segs.sort(key=lambda s: -(s["last"] - s["first"]))
        segs[1:] = sorted(segs[1:], key=lambda s: s["first"])
        return segs

    def summary(self):
        return {"records": self.n, "with_tick": int(self.has_tick.sum()),
                "epochs": {e: info for e, (_, _, info) in self.fits.items()}}
