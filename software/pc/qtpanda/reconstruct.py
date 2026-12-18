"""reconstruct — the shared "Run" pipeline for live view, replay and analysis (pipeline v2).

Decisions: D31 (live view and replay share one pipeline), D34 (legacy line-number slip
correction with a change-log trail), D38 (build behind toggles; default = today's behaviour,
backbone cut-overs proved by equivalence tests).  Design: docs/test-plans/data-pipeline-v2-design.md,
build plan: docs/test-plans/pipeline-v2-build-plan.md.

One place for what used to be copied six times:
  * the raster Y fold: a line-counter cycle 0..2H-1 is one Y triangle; lines 0..H-1 go one way,
    H..2H-1 come back over the same rows (row = raw if raw < H else 2H-1-raw);
  * the trace / retrace split of a line (trace = first half, retrace = second half reversed);
  * sweep segmentation of a recording (the replay index);
  * the display transforms (peaks bright, error linearisation, row alignment).

Line index modes (`line_index`):
  "stamped"         the firmware's stamped number, exactly as before (reproduces old images)
  "slip_corrected"  undo the FW <= 5.6 slip: the Y-bottom resync fired on the tick that completed
                    the last line, so the first Y-cycle after RUN stamps 0..bins-2 then 0 (that 0
                    is line bins-1), and every later line is stamped one too high.  Rule: before
                    the slip, identity; the stamp 0 that follows a stamp >= bins/2 within the
                    first cycle is line bins-1; from then on true = (stamped - 1) mod bins.  The
                    slip phase is also recognised by any stamp == bins-1 (impossible before it).
  "tick"            v2 frames: the index comes from the microcontroller tick (exact).
Raw .frames are never modified; corrections are logged to <base>.corrections.json.

Naming (D9): the first half of each Y-cycle (raw < H) is the UP sweep, the second the DOWN sweep,
as in the replay viewer.
"""
import datetime as _dt
import json
import math
from dataclasses import asdict, dataclass
from typing import Optional
import os

import numpy as np

ALGO_VERSION = 1
LINE_INDEX_MODES = ("stamped", "slip_corrected", "tick")
LOG_K = (2 ** 19 - 1) / math.log(2 ** 15 + 1)      # firmware logTable scale (log-table units per ln)

# FW 5.7 'V' line header flags (binary_frame.hpp) and 'G' record status bits (frame_logger)
FLAG_TRANSPOSED = 0x01     # cross-hatch odd frame: fast axis is Y (the line is an image column)
FLAG_LINE_REPEAT = 0x02    # LRPT > 1: z/err = mean of the passes, v2 sums = final pass only
FLAG_ROTATED = 0x04        # SROT rotation active (the image stays in scan-frame axes)
FLAG_SLEW = 0x08           # the offset slewed during this line (tip moved by more than the scan);
                           #   FW 5.8: also an immediate offset jump while scanning (RAMP 0)
FLAG_CLAMPED = 0x10        # FW 5.8: an X or Y DAC output was clamped (position left the DAC range)
FLAG_MOTOR = 0x20          # FW 5.9: the stepper took a step during this line (motor queue)
STATUS_TORN = 0x01         # a later line overwrote this one while it was sent: usable, flagged
STATUS_CRC_BAD = 0x02      # CRC failed: never displayed or used (kept in the file)


# ----------------------------------------------------------------------------- fold primitives
def fold_row(raw, H):
    """Physical row of a line-counter value raw in 0..2H-1."""
    return raw if raw < H else (2 * H - 1 - raw)


def split_line(vals, half):
    """(trace, retrace-in-X-order) of one line's 2*half values."""
    return vals[:half], vals[half:2 * half][::-1]


def direction(raw, H):
    return "up" if raw < H else "down"


# ----------------------------------------------------------------------------- slip correction
def slip_correct(stamps, bins):
    """Map FW <= 5.6 stamped line numbers (one RUN, one geometry) to true line indices.
    Returns (true_lines, info).  info records where the slip phase began."""
    stamps = [int(s) for s in stamps]
    out = []
    shifted = False
    started_at = None
    prev = None
    for k, s in enumerate(stamps):
        if not shifted:
            if s == bins - 1:                         # only possible once the slip is active
                shifted, started_at = True, k
            elif s == 0 and prev is not None and prev >= bins // 2:
                out.append(bins - 1)                  # the end of the first Y-cycle
                shifted, started_at = True, k + 1
                prev = s
                continue
        out.append((s - 1) % bins if shifted else s)
        prev = s
    info = {"slip_phase_from_record": started_at, "n_records": len(stamps),
            "n_remapped": int(sum(o != t for o, t in zip(out, stamps)))}
    return out, info


# ----------------------------------------------------------------------------- cross-hatch odd frames
# D76 (operator, 2026-11-12): the PC renders cross-hatch frames the same, whatever the parity.  How
# an odd (flag 0x01) frame's fold image F (rows = its slow index, columns = its fast index) is
# placed in the physical image:
# The eight placements are the square's symmetries, named relative to the image as acquired (F,
# rows = lines in acquisition order, row 0 at the top), turned clockwise on screen, "m" = then
# mirrored left-right (operator 2026-11-12: all four turns, each with and without the mirror, to
# see which is most repeatable).
#   r0   P = F                   as acquired                    r0m   P = F[:, ::-1]   = D76 "turn"
#   r90  P = rot90 cw            lines become columns           r90m  P = F.T          = "transpose"
#   r180 P = F[::-1, ::-1]       = D76 "turn + mirror"          r180m P = F[::-1, :]
#   r270 P = rot90 ccw           lines become columns           r270m P = F[::-1, ::-1].T
# r90m is the commanded geometry (the firmware swaps X/Y: A10); on the 2026-11-12 bench data it did
# NOT match the X-fast frames.  r0m and r180 matched them at r = 0.85-0.87 (error trace, frames
# 4-8; that structure is nearly one-dimensional, so the two tie).  DEFAULT r0m (D76).
XHATCH_ODD_MODES = ("r0", "r90", "r180", "r270", "r0m", "r90m", "r180m", "r270m")
XHATCH_ODD_ALIASES = {"turn": "r0m", "turn_mirror": "r180", "original": "r0", "transpose": "r90m"}
XHATCH_ODD_LABELS = {
    "r0": "0° (as acquired) = 180° + mirror + Y flip", "r90": "90°", "r180": "180° (= flip L-R + flip U-D)",
    "r270": "270°", "r0m": "0° + mirror (= flip L-R; D76 turn)",
    "r90m": "90° + mirror (transpose, as commanded)", "r180m": "180° + mirror (= flip U-D)",
    "r270m": "270° + mirror"}
XHATCH_ODD = {"mode": "r0m", "verified": False,
              "basis": "2026-11-12 cross-hatch error trace, tests/_tmp/xhatch_1112 (D76)"}

# per mode: (array transform, inverse, odd line lands in a "row" or "col", index flipped (H-1-k),
# values reversed) -- the line placement is exactly the array transform (tests check both)
_ODD = {
    "r0":    (lambda F: F,                        "r0",    "row", False, False),
    "r0m":   (lambda F: F[:, ::-1],               "r0m",   "row", False, True),
    "r180":  (lambda F: F[::-1, ::-1],            "r180",  "row", True,  True),
    "r180m": (lambda F: F[::-1, :],               "r180m", "row", True,  False),
    "r90":   (lambda F: np.rot90(F, -1),          "r270",  "col", True,  False),
    "r90m":  (lambda F: F.T,                      "r90m",  "col", False, False),
    "r270":  (lambda F: np.rot90(F, 1),           "r90",   "col", False, True),
    "r270m": (lambda F: F[::-1, ::-1].T,          "r270m", "col", True,  True),
}
# physical shift (dx cols, dy rows) -> the same shift in the frame's own axes (fast dc, slow dr)
_ODD_SHIFT = {
    "r0": lambda x, y: (x, y), "r0m": lambda x, y: (-x, y), "r180": lambda x, y: (-x, -y),
    "r180m": lambda x, y: (x, -y), "r90m": lambda x, y: (y, x), "r90": lambda x, y: (y, -x),
    "r270": lambda x, y: (-y, x), "r270m": lambda x, y: (-y, -x)}


def _odd_mode(mode=None):
    m = mode or XHATCH_ODD["mode"]
    m = XHATCH_ODD_ALIASES.get(m, m)
    if m not in XHATCH_ODD_MODES:
        raise ValueError(f"cross-hatch odd mode must be one of {XHATCH_ODD_MODES}")
    return m


def set_xhatch_odd_mode(mode):
    XHATCH_ODD["mode"] = _odd_mode(mode)


def odd_to_physical(F, mode=None):
    """Fold image of a cross-hatch odd frame -> its physical image (D76)."""
    return np.ascontiguousarray(_ODD[_odd_mode(mode)][0](np.asarray(F)))


def odd_from_physical(P, mode=None):
    """Inverse of odd_to_physical."""
    return odd_to_physical(P, _ODD[_odd_mode(mode)][1])


def odd_placement(mode=None):
    """(axis "row"|"col", index flipped, values reversed) of one odd line in the physical image."""
    return _ODD[_odd_mode(mode)][2:]


def odd_lines_are_columns(mode=None):
    """True when an odd frame's scan lines are image columns (the 90 / 270 placements)."""
    return odd_placement(mode)[0] == "col"


def odd_shift_to_frame(dx, dy, mode=None):
    """A shift measured in the physical image of an odd frame (columns dx, rows dy) -> the same
    shift in that frame's own fast/slow axes, where the up/down calibration acts."""
    return _ODD_SHIFT[_odd_mode(mode)](dx, dy)


def odd_describe(mode=None):
    return ("odd frame " + XHATCH_ODD_LABELS[_odd_mode(mode)]
            + ("" if XHATCH_ODD["verified"] else ", unverified"))


# ----------------------------------------------------------------------------- display transforms
ROW_ALIGN_METHODS = ("Median of diffs", "Median", "Poly deg 5")


def row_align(arr, method):
    """Gwyddion-style per-row background removal (display/post only; raw data stays verbatim).
    Moved unchanged from live_raster._row_align (equivalence-tested)."""
    a = np.asarray(arr, dtype=np.float64).copy()
    if a.ndim != 2 or a.shape[0] < 2:
        return arr
    if not np.isfinite(a).all():
        return _row_align_nan(a, method)
    if method == "Median":
        a -= np.median(a, axis=1, keepdims=True)
    elif method == "Median of diffs":
        d = np.median(np.diff(a, axis=0), axis=1)
        res = a - np.median(a, axis=1, keepdims=True)
        sigma_pix = 1.4826 * np.median(np.abs(res))
        gate = 5.0 * 1.253 * sigma_pix * np.sqrt(2.0 / a.shape[1])
        d = np.where(np.abs(d) > gate, d, 0.0)
        off = np.concatenate(([0.0], np.cumsum(d)))
        a -= (off - off.mean())[:, None]
    elif method == "Poly deg 5":
        x = np.linspace(-1.0, 1.0, a.shape[1])
        V = np.vander(x, 6)
        coef, *_ = np.linalg.lstsq(V, a.T, rcond=None)
        a -= (V @ coef).T
    return a.astype(np.float32)


def align_lines(arr, method, transposed=False):
    """row_align along the scan lines: image rows, or columns for a cross-hatch odd frame shown in
    physical axes (A10), whose scan lines are columns.  Aligning rows there removed structure
    across the lines instead of the line offsets (Oct 29 audit).  D76: transposed = a cross-hatch
    odd frame; its lines are columns only in the "transpose" placement."""
    if not transposed or not odd_lines_are_columns():
        return row_align(arr, method)
    return np.ascontiguousarray(row_align(np.asarray(arr).T, method).T)


def align_lines_mixed(arr, method, pix_t):
    """row_align of a live buffer that holds pixels of BOTH cross-hatch parities (D75): each
    pixel is levelled along the scan line that wrote it, X-fast pixels along their row, Y-fast
    pixels (pix_t True) along their column, over the part of that line still on screen.
    align_lines levelled the whole buffer along the parity being painted, so the previous
    frame's line offsets showed as stripes at 90 degrees (bench 2026-11-12).  One parity only
    -> exactly align_lines."""
    pix_t = np.asarray(pix_t, bool)
    if not pix_t.any():
        return align_lines(arr, method, False)
    if pix_t.all():
        return align_lines(arr, method, True)
    a = np.asarray(arr, np.float32)
    xs = row_align(np.where(pix_t, np.nan, a), method)
    ys = np.ascontiguousarray(row_align(np.where(pix_t, a, np.nan).T, method).T)
    return np.where(pix_t, ys, xs).astype(np.float32)


def _row_align_nan(a, method):
    """row_align where some pixels are empty (NaN): the up/down calibration leaves the shifted-out
    edge columns of down-sweep rows empty (D64).  Same methods, over each row's finite pixels;
    on finite input row_align never comes here, so its output is unchanged."""
    fin = np.isfinite(a)
    ok = fin.any(axis=1)
    med = np.full(a.shape[0], np.nan)
    med[ok] = [np.median(r[f]) for r, f in zip(a[ok], fin[ok])]
    if method == "Median":
        a -= med[:, None]
    elif method == "Median of diffs":
        both = fin[1:] & fin[:-1]
        dd = np.diff(a, axis=0)
        d = np.array([np.median(r[f]) if f.any() else 0.0 for r, f in zip(dd, both)])
        res = a - med[:, None]
        sigma_pix = 1.4826 * np.median(np.abs(res[np.isfinite(res)])) if np.isfinite(res).any() else 0.0
        gate = 5.0 * 1.253 * sigma_pix * np.sqrt(2.0 / a.shape[1])
        d = np.where(np.abs(d) > gate, d, 0.0)
        off = np.concatenate(([0.0], np.cumsum(d)))
        a -= (off - off.mean())[:, None]
    elif method == "Poly deg 5":
        x = np.linspace(-1.0, 1.0, a.shape[1])
        V = np.vander(x, 6)
        for r in range(a.shape[0]):
            f = fin[r]
            if f.sum() >= 6:
                coef, *_ = np.linalg.lstsq(V[f], a[r, f], rcond=None)
                a[r] -= V @ coef
            elif f.any():
                a[r] -= med[r]
    return a.astype(np.float32)


def setlog_of(setpoint_lsb):
    return int(round(math.log(abs(setpoint_lsb) + 1) * LOG_K))


def linearize_err(arr, setlog):
    """Feedback-error (log units) -> linear current counts (constant-height display)."""
    return (np.exp((setlog - np.asarray(arr, np.float64)) / LOG_K) - 1.0).astype(np.float32)


def z_display(arr, peaks_bright=True):
    """D8: raw Z puts a peak LOW; show -Z so peaks are bright."""
    return -arr if peaks_bright else arr


def e_display(arr, peaks_bright=True, linear=False, setlog=0):
    """D8: raw error puts a peak LOW; show -error.  Linear mode is already peaks-bright."""
    if linear:
        return linearize_err(arr, setlog)
    return -arr if peaks_bright else arr


# ----------------------------------------------------------------------------- live accumulation
def shift_cols(a, dx):
    """Content at column c moves to c - dx along the last axis; vacated columns are NaN.  The
    up/down calibration's X part (D64): a reference-frame shift, so nothing wraps around (the
    old np.roll put one edge's pixels on the other edge)."""
    a = np.asarray(a)
    out = np.full(a.shape, np.nan, np.float32 if a.dtype != np.float64 else np.float64)
    dx = int(dx)
    n = a.shape[-1]
    if dx == 0:
        out[...] = a
    elif 0 < dx < n:
        out[..., :n - dx] = a[..., dx:]
    elif -n < dx < 0:
        out[..., -dx:] = a[..., :n + dx]
    return out


# ----------------------------------------------------------------------------- up/down calibration
UPDOWN_KEY = "updown_cal"


def updown_cal_block(dx, dy, on=True, set_at=None, source="live view"):
    """The up/down calibration as recorded with a recording (D64): the reference frame of the
    down sweeps.  Down-sweep content at (row, col) belongs at (row - dy, col - dx) of the up
    sweep's frame (folded image pixels).  It absorbs the repeatable scanner distortion between
    the two Y directions (hysteresis) and, on FW <= 5.6 stamped lines, the line slip."""
    return {"dx": int(dx), "dy": int(dy), "on": bool(on), "units": "folded image px (cols, rows)",
            "version": 1, "set_at": set_at, "source": source}


def recorded_updown(settings):
    """(dx, dy, on) from a recording's settings, or None when the recording predates D64."""
    b = (settings or {}).get(UPDOWN_KEY)
    if not isinstance(b, dict):
        return None
    return int(b.get("dx", 0)), int(b.get("dy", 0)), bool(b.get("on", True))


class LiveFold:
    """Line-by-line accumulation into the four (H, half) buffers, exactly as LiveRaster did,
    including the up/down calibration of the second-half (down-sweep) lines: rows move by
    -drift_dy, columns by -drift_dx without wrap-around (D64).  Pure (no Qt).

    Cross-hatch (A10): the firmware transposes every other raster frame (line header flag 0x01,
    FLAG_TRANSPOSED): X is then the slow axis, so a line is a COLUMN of the physical image.
    add_line(..., flags=hdr_flags) places such a line in column `row` (the fold and the up/down
    calibration are applied in the frame's own fast/slow axes first, then transposed), which is
    exactly the transpose replay applies to a transposed sweep.  Needs a square fold (H == half,
    always true for the firmware raster: H = half = bins / 2); otherwise the line is not painted.

    D76: the odd-frame placement is odd_to_physical (XHATCH_ODD["mode"]), the same function
    replay uses.  "transpose" paints the line as column `row` (above); "turn" paints it as row
    `row` with the fast axis reversed, "turn_mirror" as row H-1-row reversed."""

    def __init__(self, H, half, drift_dx=0, drift_dy=0):
        self.H, self.half = int(H), int(half)
        self.drift_dx, self.drift_dy = int(drift_dx), int(drift_dy)
        shape = (self.H, self.half)
        self.z_trace = np.zeros(shape, np.float32); self.z_retrace = np.zeros(shape, np.float32)
        self.e_trace = np.zeros(shape, np.float32); self.e_retrace = np.zeros(shape, np.float32)
        self.painted = np.zeros(self.H, bool)
        self.paint_seq = np.zeros(self.H, np.int64)
        self.paint_counter = 0
        self.last_raw_row = -1
        self.transposed = False                  # parity of the last line added (odd frame)
        # per pixel: written by a line that runs along a COLUMN (an odd frame placed by the plain
        # transpose).  A cross-hatch buffer then holds both line directions while a frame paints
        # over the last one; display levels each pixel along its own scan line
        # (align_lines_mixed, D75).  With the D76 turn every line is a row and this stays False.
        self.pix_t = np.zeros(shape, bool)

    def peek(self, line_number):
        """The sweep-boundary events this line WOULD trigger, without changing state (the live
        view snapshots and autolevels before the line is painted)."""
        raw = line_number % (2 * self.H)
        return {"raw": raw, "wrapped": raw < self.last_raw_row,
                "half_done": self.last_raw_row < self.H <= raw}

    def add_line(self, line_number, z_arr, err_arr, flags=0):
        """Returns dict(raw, row, wrapped, half_done, painted, transposed) — the events LiveRaster
        reacts to.  flags: the 'V' line header flags (0 for 'L' lines); bit0 = transposed frame,
        then `row` is where odd_to_physical puts it: the image COLUMN for "transpose", the
        image row for the D76 turn modes."""
        H = self.H
        raw = line_number % (2 * H)
        wrapped = raw < self.last_raw_row
        half_done = self.last_raw_row < H <= raw
        self.last_raw_row = raw
        transposed = bool(int(flags or 0) & FLAG_TRANSPOSED)
        self.transposed = transposed
        ev = {"raw": raw, "row": None, "wrapped": wrapped, "half_done": half_done, "painted": False,
              "transposed": transposed}
        row = fold_row(raw, H)
        half = self.half
        if len(z_arr) < 2 * half or (transposed and H != half and odd_lines_are_columns()):
            return ev
        zt, zr = split_line(z_arr, half)
        et, er = split_line(err_arr, half)
        if raw >= H:
            row -= self.drift_dy
            if not (0 <= row < H):
                return ev
            if self.drift_dx:                    # no wrap: shifted-out columns are empty (D64)
                zt, zr, et, er = (shift_cols(np.asarray(v, np.float32), self.drift_dx)
                                  for v in (zt, zr, et, er))
        self.paint_counter += 1
        axis = "row"
        if transposed:                           # D76: odd_placement = odd_to_physical per line
            axis, flip, rev = odd_placement()
            if flip:
                row = H - 1 - row
            if rev:
                zt, zr, et, er = (np.asarray(v)[::-1] for v in (zt, zr, et, er))
        if axis == "col":                        # the line is column `row` of the image
            self.z_trace[:, row] = zt.astype(np.float32); self.z_retrace[:, row] = zr.astype(np.float32)
            self.e_trace[:, row] = et.astype(np.float32); self.e_retrace[:, row] = er.astype(np.float32)
            self.painted[:] = True               # every row now holds a fresh pixel
            self.paint_seq[:] = self.paint_counter
            self.pix_t[:, row] = True
        else:
            self.z_trace[row, :] = zt.astype(np.float32); self.z_retrace[row, :] = zr.astype(np.float32)
            self.e_trace[row, :] = et.astype(np.float32); self.e_retrace[row, :] = er.astype(np.float32)
            self.pix_t[row, :] = False
            self.painted[row] = True
            self.paint_seq[row] = self.paint_counter
        ev.update(row=row, painted=True)
        return ev

    def reset(self):
        for b in (self.z_trace, self.z_retrace, self.e_trace, self.e_retrace):
            b[:] = 0
        self.painted[:] = False
        self.paint_seq[:] = 0
        self.pix_t[:] = False


# ----------------------------------------------------------------------------- recordings
def derive_height(settings, records, image_height=None, default=256):
    """H used to fold a recording (same precedence as the old sweep_index)."""
    return int(image_height or settings.get("image_height")
               or (int(settings.get("pixels_per_line", 0)) // 2)
               or (len(records[0][2]) // 2 if records else default))


def crc_bad_records(v2):
    """Indices of 'G' records whose CRC failed (status bit1).  They stay in the file but are
    never displayed or used: not in sweeps, images, quality labels, tilt or drop counts."""
    if not v2:
        return frozenset()
    return frozenset(k for k, r in enumerate(v2) if r.get("crc_bad"))


def line_indices(records, H, mode="stamped", firmware=None, v2=None, skip=None, sidecar=None):
    """Line index of every record under `mode`.  Returns (lines, info).  Slip correction is
    applied per geometry epoch (a change in pixels per line restarts the rule), and only to
    recordings from firmware that has the slip (FW <= 5.6, or unknown = all existing data).
    mode "tick" needs `v2`: per-record dicts with tick/seq/boot (frame_logger.read_records).
    "slip_corrected" on a v2 recording (FW >= 5.7: no slip) gives the tick index, the exact one.
    skip: record indices not to use (CRC-bad); their entry is their stamp."""
    stamps = [r[1] for r in records]
    if mode == "stamped":
        return stamps, {"mode": "stamped"}
    has_ticks = v2 is not None and len(v2) == len(records) and all(
        r.get("tick") is not None for r in v2)
    if mode == "tick":
        if not has_ticks:
            raise NotImplementedError("tick line index needs v2 records (frame format v2)")
        return tick_line_indices(records, v2, skip)
    if mode != "slip_corrected":
        raise ValueError(mode)
    if has_ticks:
        lines, info = tick_line_indices(records, v2, skip)
        info["requested"] = "slip_corrected"
        return lines, info
    if not firmware_has_slip(firmware, v2, sidecar):
        return stamps, {"mode": "slip_corrected",
                        "skipped": f"firmware {firmware or '(inferred >= 5.7)'} has no slip"}
    out, epochs = [], []
    start = 0
    for k in range(1, len(records) + 1):
        if k == len(records) or len(records[k][2]) != len(records[start][2]):
            bins = len(records[start][2])           # pixels per line = line-counter wrap
            seg, info = slip_correct(stamps[start:k], bins)
            out.extend(seg)
            info.update(first_record=start, last_record=k - 1, bins=bins)
            epochs.append(info)
            start = k
    return out, {"mode": "slip_corrected", "epochs": epochs}


def tick_line_indices(records, v2, skip=None):
    """(lines, info) of tick_index; the per-record frame numbers are in info["frames"]."""
    lines, frames, info = tick_index(records, v2, skip)
    info["frames"] = frames
    return lines, info


def _mode(vals):
    v, c = np.unique(np.asarray(vals, np.int64), return_counts=True)
    return int(v[np.argmax(c)])


def tick_index(records, v2, skip=None):
    """Exact line index and frame number of every record from the firmware counters (pipeline
    v2).  Returns (lines, frames, info).

    A run is one RUN of one boot at one geometry (a boot change, a pixels-per-line change or the
    sequence restarting splits runs).  Within a run the k-th emitted line has seq = k mod 2^16
    and starts at tick0 + k * ticks_per_line.  The relative index j of every usable record comes
    from the sequence differences (exact through drops and 16-bit wraps); a gap of 2^15 lines or
    more is resolved with the ticks (ticks_per_line = the most common spacing of consecutive
    lines; a gap whose ticks are not an exact multiple of it is left to the sequence, so one bad
    tick changes nothing).  The run's origin is the consensus of its records: line = (A + j) mod
    bins with A the most common (stamp - j) mod bins, and frame = (B + j) // bins with B the
    most common frame * bins + stamp - j (a frame is `bins` emitted lines, raster and paths
    alike).  So one bad line or frame number cannot move any record, a file may start after a
    seq wrap at any bins, and nothing falls back to stamps for a whole run.  CRC-bad records
    (`skip`) are not used; their entry is their stamp and frame None."""
    import timebase
    skip = skip or frozenset()
    n = len(records)
    lines = [int(r[1]) for r in records]
    frames = [None] * n
    runs = []
    good = [k for k in range(n) if k not in skip]
    start = 0
    for p in range(1, len(good) + 1):
        if p < len(good):
            k0, k1 = good[p - 1], good[p]
            back = v2[k1]["seq"] < v2[k0]["seq"]
            wrap = back and v2[k0]["seq"] >= 0xFF00 and v2[k1]["seq"] < 0x100
            new = (v2[k1]["boot"] != v2[k0]["boot"] or (back and not wrap)   # RUN restarts seq
                   or len(records[k1][2]) != len(records[k0][2]))
        else:
            new = True
        if not new:
            continue
        ids = good[start:p]
        start = p
        bins = len(records[ids[0]][2]) or 1
        ticks = timebase.unwrap([v2[i]["tick"] for i in ids], [records[i][0] for i in ids])
        seqs = np.array([v2[i]["seq"] for i in ids], np.int64)
        d_seq = np.diff(seqs) & 0xFFFF
        d_tick = np.diff(ticks)
        info = {"first_record": ids[0], "last_record": ids[-1], "bins": bins}
        tpl = None
        ok = d_seq == 1
        if ok.any():
            tpl = _mode(d_tick[ok])
            info["ticks_per_line"] = tpl
            n_off = int(np.sum(d_tick[ok] != tpl))
            if n_off:
                info["irregular_spacing"] = n_off
        if tpl and tpl > 0:                      # gaps >= 2^15 lines: the ticks count the wraps
            q, r = np.divmod(d_tick, tpl)
            extra = np.where((r == 0) & (q - d_seq >= 1 << 15),
                             np.rint((q - d_seq) / 65536.0), 0).astype(np.int64)
            d_seq = d_seq + (extra << 16)
        j = np.concatenate([[0], np.cumsum(d_seq)]).astype(np.int64)
        if tpl:
            mism = int(np.sum((ticks - ticks[0]) != j * tpl))
            if mism:
                info["tick_mismatch"] = mism     # pauses or bad ticks: the sequence was used
        st = np.array([records[i][1] for i in ids], np.int64)
        A = _mode((st - j) % bins)
        for i, v in zip(ids, (A + j) % bins):
            lines[i] = int(v)
        info["stamp_disagree"] = int(np.sum((A + j) % bins != st % bins))
        if all(v2[i].get("frame") is not None for i in ids):
            fr = np.array([v2[i]["frame"] for i in ids], np.int64)
            B = _mode((fr * bins + st - j) % (65536 * bins))
            for i, v in zip(ids, ((B + j) // bins) & 0xFFFF):
                frames[i] = int(v)
        runs.append(info)
    return lines, frames, {"mode": "tick", "runs": runs, "skipped_records": len(skip)}


def _fw_version(firmware):
    """(major, minor) from a VERS reply such as 'QTPANDA-FW 5.7 CAPS:RUN', else None."""
    import re
    m = re.search(r"FW\s*v?(\d+)\.(\d+)", str(firmware or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _has_slip(firmware):
    """FW <= 5.6 stamps lines with the R19 slip; an unparseable version is assumed old."""
    v = _fw_version(firmware)
    return True if v is None else v <= (5, 6)


def firmware_has_slip(firmware, v2=None, sidecar=None):
    """Does this recording's firmware have the line slip?  Known version: FW <= 5.6.  Unknown
    version (A17): FW 5.7 is inferred from what only it produces, 'G' records (v2 frames) or a
    firmware-reported settings block in the sidecar; otherwise the recording predates VERS
    capture and has the slip (all existing data)."""
    if _fw_version(firmware) is not None:
        return _has_slip(firmware)
    if v2:
        return False
    if (sidecar or {}).get("fw_settings"):
        return False
    return True


def build_sweeps(records, H, lines=None, skip=None, frames=None):
    """Segment records into sweeps (identical logic to the old sweep_index.build_index loop,
    driven by the chosen line indices).  Returns (sweeps, epochs).

    H = None (pipeline v2, CN6): the fold height of each geometry epoch is that epoch's own
    pixels per direction (the firmware's line counter wraps at pixels per line, so a frame of
    2H lines has H = bins / 2), and each sweep records its "H".  A fixed H reproduces the old
    behaviour exactly, including its mis-fold of epochs whose geometry differs from the
    recording's start settings.

    skip: record indices left out entirely (CRC-bad 'G' records: no line, no boundary).
    frames: per-record frame numbers (v2 headers / tick index): a frame change is a boundary
    too, and each sweep records its "frame".  Without both the result is the old one."""
    fixed_H = H
    if lines is None:
        lines = [r[1] for r in records]
    skip = skip or ()
    epochs, sweeps = [], []
    cur = None
    prev_raw = None
    half = None
    epoch_id = 0

    def close(reason):
        nonlocal cur
        if cur is None:
            return
        cur["partial"] = cur["lines"] < (fixed_H if fixed_H is not None else cur["H"])
        cur["end_reason"] = reason
        sweeps.append(cur)
        cur = None

    for idx, ((t, _stamp, z, e), line) in enumerate(zip(records, lines)):
        if idx in skip:
            continue
        h2 = len(z) // 2
        if half is None:
            half = h2
        if h2 != half:
            close("geometry_change")
            epochs.append({"epoch": epoch_id, "pixels_per_direction": half})
            epoch_id += 1
            half = h2
            prev_raw = None
        H = fixed_H if fixed_H is not None else half
        raw = line % (2 * H)
        d = direction(raw, H)
        wrapped = prev_raw is not None and raw < prev_raw
        fr = frames[idx] if frames is not None else None
        if (cur is None or d != cur["dir"] or wrapped
                or (frames is not None and fr != cur.get("frame"))):
            close("boundary")
            cur = {"i": len(sweeps), "epoch": epoch_id, "dir": d,
                   "t_start": t, "t_end": t, "lines": 0,
                   "first_record": idx, "last_record": idx}
            if fixed_H is None:
                cur["H"] = H
            if frames is not None:
                cur["frame"] = fr
        cur["t_end"] = t
        cur["last_record"] = idx
        cur["lines"] += 1
        prev_raw = raw
    close("end_of_file")
    epochs.append({"epoch": epoch_id, "pixels_per_direction": half})
    return sweeps, epochs


def build_frames(records, segments, lines=None, skip=None, frames=None):
    """Segment a non-raster recording into frames (one entry per frame, dir "frame", in the
    same list the raster sweeps use).  A frame ends when the frame number changes (v2 headers /
    tick index), else when the segment number wraps (v1 'L' lines), or at a geometry change.
    Each entry: frame (v2: the firmware's number; v1: counted from 0 at the start of the file,
    which starts at RUN), H = bins / 2, partial (fewer than `segments` lines)."""
    if lines is None:
        lines = [r[1] for r in records]
    skip = skip or ()
    sweeps, epochs = [], []
    cur = None
    prev = None
    bins = None
    epoch_id = 0
    counted = -1

    def close(reason):
        nonlocal cur
        if cur is not None:
            cur["partial"] = cur["lines"] < segments
            cur["end_reason"] = reason
            sweeps.append(cur)
            cur = None

    for idx, ((t, _stamp, z, _e), line) in enumerate(zip(records, lines)):
        if idx in skip:
            continue
        if bins is not None and len(z) != bins:
            close("geometry_change")
            epochs.append({"epoch": epoch_id, "pixels_per_direction": bins // 2})
            epoch_id += 1
            prev = None
        bins = len(z)
        seg = int(line) % max(segments, 1)
        if frames is not None:
            fr = frames[idx]
            new = cur is None or fr != cur["frame"]
        else:
            new = cur is None or (prev is not None and seg < prev)
            if new:
                counted += 1
            fr = counted
        if new:
            close("boundary")
            cur = {"i": len(sweeps), "epoch": epoch_id, "dir": "frame", "frame": fr,
                   "H": bins // 2, "t_start": t, "t_end": t, "lines": 0,
                   "first_record": idx, "last_record": idx}
        cur["t_end"] = t
        cur["last_record"] = idx
        cur["lines"] += 1
        prev = seg
    close("end_of_file")
    epochs.append({"epoch": epoch_id, "pixels_per_direction": (bins or 0) // 2})
    return sweeps, epochs


def sweep_image(records, sweep, H, half, channel="z_trace", lines=None, skip=None, frames=None,
                transpose=None):
    """(H, half) float32 image of one sweep; NaN rows = lines never received.
    channel: z_trace | z_retrace | e_trace | e_retrace.  Identical to the old
    sweep_index.sweep_image when `lines` is None (stamped).

    With corrected `lines`, sweep identity (which records form sweep #i) stays the STAMPED
    segmentation, so sweep numbers used in reports and timelines never change (decision D34
    addendum); rows are placed by the corrected index.  The slip moves one boundary line into
    the neighbouring stamped sweep, so the image also looks one record either side and keeps
    only lines whose corrected index belongs to this sweep's direction (and, with `frames`, to
    its frame).  skip: CRC-bad records, never drawn.

    A transposed sweep (cross-hatch odd frame, sweep["transposed"], A10) is returned in
    physical axes: odd_to_physical of the fold image (D76).  transpose=False keeps the fold axes
    (rows = slow axis, as the tilt measurement needs)."""
    img = np.full((H, half), np.nan, np.float32)
    src_z = channel.startswith("z")
    retrace = channel.endswith("retrace")
    skip = skip or ()
    a, b = sweep["first_record"], sweep["last_record"] + 1
    if lines is not None:
        a, b = max(0, a - 1), min(len(records), b + 1)
    for k in range(a, b):
        if k in skip:
            continue
        t, stamp, z, e = records[k]
        line = stamp if lines is None else lines[k]
        if len(z) < 2 * half:
            continue
        raw = line % (2 * H)
        if lines is not None and direction(raw, H) != sweep["dir"]:
            continue
        if frames is not None and "frame" in sweep and frames[k] != sweep["frame"]:
            continue
        row = fold_row(raw, H)
        vals = (z if src_z else e)
        tr, rt = split_line(vals, half)
        img[row, :] = rt if retrace else tr
    if sweep.get("transposed") and transpose is not False and (H == half or not odd_lines_are_columns()):
        img = odd_to_physical(img)               # D76: the same placement as LiveFold
    return img


def corrections_path(frames_path):
    return frames_path[:-len(".frames")] + ".corrections.json"


def write_corrections(frames_path, info):
    """Change-log trail for a derived correction (D34).  Raw data is never modified; delete this
    file or use line_index='stamped' to revert."""
    rec = {"frames": os.path.basename(frames_path), "algorithm": "reconstruct.slip_correct",
           "algo_version": ALGO_VERSION, "rule": slip_correct.__doc__.strip().splitlines()[0],
           "rule_detail": "first Y-cycle after RUN: identity, then the stamp 0 that follows a stamp >= bins/2 "
                          "is line bins-1; afterwards true = (stamped - 1) mod bins",
           "created": _dt.datetime.now().isoformat(timespec="seconds"),
           "revert": "use line_index='stamped' (reproduces the old images exactly) or delete this file",
           "decision": "D34", "info": info}
    with open(corrections_path(frames_path), "w") as f:
        json.dump(rec, f, indent=1)
    return rec


# ----------------------------------------------------------------------------- sample tilt (expected)
def plane_fit(img):
    """Least-squares plane z = c + gx*col + gy*row over the finite pixels of an image.
    Returns (gx, gy, c) in image units per pixel, or None when too little data."""
    a = np.asarray(img, np.float64)
    rr, cc = np.nonzero(np.isfinite(a))
    if len(rr) < 3 or rr.min() == rr.max() or cc.min() == cc.max():
        return None
    # centred normal equations (3x3): the lstsq plane to rounding, without an N x 3 matrix (Q2)
    z = a[rr, cc]
    x = cc - cc.mean(); y = rr - rr.mean(); zm = z.mean(); dz = z - zm
    sxx, syy, sxy = (x * x).sum(), (y * y).sum(), (x * y).sum()
    det = sxx * syy - sxy * sxy
    if det <= 1e-12 * sxx * syy:
        return None
    sxz, syz = (x * dz).sum(), (y * dz).sum()
    gx = (sxz * syy - syz * sxy) / det
    gy = (syz * sxx - sxz * sxy) / det
    c = zm - gx * cc.mean() - gy * rr.mean()
    return float(gx), float(gy), float(c)


def plane_level(img):
    """Image minus its fitted plane (display only).  Almost every sample sits at a slight
    slope; without levelling, the tilt dominates the contrast."""
    p = plane_fit(img)
    if p is None:
        return img
    gx, gy, c = p
    H, W = np.asarray(img).shape
    return (np.asarray(img, np.float64) - (c + gx * np.arange(W)[None, :]
                                           + gy * np.arange(H)[:, None])).astype(np.float32)


def tilt_and_zdrift(up, down):
    """Separate sample tilt from Z drift with an up/down sweep pair (D48).

    Rows are physical rows, so a surface tilt gives the SAME row slope in both sweeps, while a
    Z drift (Z changing with time) adds +rate*dt_row in the up sweep (time runs with the row)
    and -rate*dt_row in the down sweep.  up/down: dicts with gx, gy (Z units per pixel) and
    dt_row (s per row).  Returns tilt_x, tilt_y (units/px) and zdrift (units/s).  Along X the
    line takes milliseconds, so gx is tilt (plus loop lag shape), not drift."""
    dt = 0.5 * (up["dt_row"] + down["dt_row"])
    return {"tilt_x": 0.5 * (up["gx"] + down["gx"]),
            "tilt_y": 0.5 * (up["gy"] + down["gy"]),
            "zdrift_per_s": (0.5 * (up["gy"] - down["gy"]) / dt) if dt > 0 else None}


# ----------------------------------------------------------------------------- the shared "Run" (B6)
@dataclass
class RunOptions:
    """One option model for live view and replay (D31).  Every field defaults to what the
    live view shows today; the options travel with every image as provenance."""
    line_index: str = "slip_corrected"     # stamped | slip_corrected | tick
    peaks_bright: bool = True              # D8 display convention
    err_linear: bool = False               # error channel as linear current (needs setpoint_lsb)
    setpoint_lsb: int = 0
    row_align: Optional[str] = None        # None or one of ROW_ALIGN_METHODS (display only)
    plane_level: bool = False              # subtract the fitted sample tilt (display only)
    drift_dx: int = 0                      # up/down calibration in effect (columns, rows; D64)
    drift_dy: int = 0
    updown: str = "manual"                 # where drift_dx/dy came from: recorded | manual | off

    def as_dict(self):
        return asdict(self)


def drift_shift(img, dx, dy):
    """The up/down calibration applied to a down-sweep image, as LiveFold.add_line does: row r
    lands on r - dy, columns move by -dx; whatever leaves the image is dropped and vacated
    pixels are NaN (no wrap-around, D64)."""
    if not (dx or dy):
        return img
    img = np.asarray(img, np.float32)
    out = np.full_like(img, np.nan)
    H = img.shape[0]
    for r in range(H):
        t = r - dy
        if 0 <= t < H:
            out[t] = shift_cols(img[r], dx)
    return out


def display(img, channel, opts, sweep_dir=None, transposed=False):
    """Raw sweep image -> displayed array under `opts` (drift for down sweeps, then the channel
    convention, then optional row alignment).  Row alignment is NaN-aware like the live view's
    (A14): rows with any finite pixel take part (the up/down calibration empties the shifted-out
    edge columns of down sweeps, D64); fully finite input gives exactly the old result.
    transposed: the image is a cross-hatch odd frame in physical axes (A10); the up/down
    calibration then acts in that frame's own fast/slow axes, as LiveFold applies it."""
    a = np.asarray(img, np.float32)
    if sweep_dir == "down":
        if transposed:
            a = odd_to_physical(drift_shift(odd_from_physical(a), opts.drift_dx, opts.drift_dy))
        else:
            a = drift_shift(a, opts.drift_dx, opts.drift_dy)
    if channel.startswith("z"):
        a = z_display(a, opts.peaks_bright)
    else:
        a = e_display(a, opts.peaks_bright, opts.err_linear, setlog_of(opts.setpoint_lsb))
    if opts.plane_level:
        a = plane_level(a)
    if opts.row_align:
        cols = transposed and odd_lines_are_columns()  # scan lines are columns there (audit, D76)
        a = a.T if cols else a
        ok = np.isfinite(a).any(axis=1)
        if ok.sum() >= 2:
            a = a.copy()
            a[ok] = row_align(a[ok], opts.row_align)
        a = a.T if cols else a
    return np.ascontiguousarray(a, np.float32)


def render(img, channel, opts, sweep_dir, orient):
    """THE display path (D31 + D69): a raw sweep or frame image -> what every screen and visual
    export (PNG, GIF) shows.  display() in the image's own axes (up/down calibration of down
    sweeps, value convention, plane level, row alignment), then the observer frame
    (observer.to_observer: scan rotation undone, cross-hatch order handled, DAC -> observer map).
    `orient` (observer.Orientation) is required: there is no default orientation."""
    import observer
    a = display(img, channel, opts, sweep_dir, orient.transposed)
    return observer.to_observer(a, orient)


def render_raw(img, opts, sweep_dir, orient):
    """Data exports (TIFF, GSF): the stored values, no display convention, but the same geometry
    as the screen (up/down calibration of down sweeps, then the observer frame), so an exported
    file and the screen agree pixel for pixel in position."""
    import observer
    a = np.asarray(img, np.float32)
    if sweep_dir == "down":
        if orient.transposed:
            a = odd_to_physical(drift_shift(odd_from_physical(a), opts.drift_dx, opts.drift_dy))
        else:
            a = drift_shift(a, opts.drift_dx, opts.drift_dy)
    return observer.to_observer(a, orient)


def provenance(opts, **extra):
    """What an image is: the algorithm, its version and every option (exports and reports)."""
    return {"algorithm": "reconstruct", "algo_version": ALGO_VERSION, "options": opts.as_dict(),
            **extra}


def grid_samples(x, y, v, extent, npx):
    """Bin samples at positions (x, y) (scan-centred, same units as extent) onto an npx x npx
    grid covering [-extent/2, extent/2).  Returns (mean image with NaN where unvisited, count)."""
    x = np.asarray(x, np.float64).ravel(); y = np.asarray(y, np.float64).ravel()
    v = np.asarray(v, np.float64).ravel()
    ix = np.floor((x / extent + 0.5) * npx).astype(np.int64)
    iy = np.floor((y / extent + 0.5) * npx).astype(np.int64)
    ok = (ix >= 0) & (ix < npx) & (iy >= 0) & (iy < npx) & np.isfinite(v)
    flat = iy[ok] * npx + ix[ok]
    cnt = np.bincount(flat, minlength=npx * npx).reshape(npx, npx)
    tot = np.bincount(flat, weights=v[ok], minlength=npx * npx).reshape(npx, npx)
    with np.errstate(invalid="ignore", divide="ignore"):
        img = np.where(cnt > 0, tot / np.maximum(cnt, 1), np.nan)
    return img.astype(np.float32), cnt


# ----------------------------------------------------------------------------- scan path of a recording
def _fw_path(fw):
    """(path id, [p1..p4] or None, (cos, sin) or None, seq or None) from a firmware-reported
    settings block; accepted keys: path_id / path (int or {"id", "params"}), path_params,
    rot_cos_q15 + rot_sin_q15 (or rot: [cos, sin]), seq."""
    p = fw.get("path")
    pid = fw.get("path_id", p.get("id") if isinstance(p, dict) else p)
    params = fw.get("path_params", p.get("params") if isinstance(p, dict) else None)
    rot = fw.get("rot")
    if rot is None and fw.get("rot_cos_q15") is not None:
        rot = (fw["rot_cos_q15"], fw.get("rot_sin_q15", 0))
    return (None if pid is None else int(pid), params,
            None if rot is None else (int(rot[0]), int(rot[1])), fw.get("seq"))


def resolve_path(sidecar, v2=None, skip=None):
    """The scan path a recording ran, with the FIRMWARE as the reference (A11): returns
    (block or None, info); None = raster (fold the lines).

    Path id: the 'G' records' path field when present (what the firmware ran, line by line),
    else the sidecar's fw_settings, else the scan_path block (GUI intent), else raster (legacy).
    Geometry: fw_settings (spp, ppl = bins, lrpt, scan_size, xo, yo, isr_hz) overrides the
    block's spec when present; rotation and sequence likewise.  A path id that differs from the
    block's takes its parameters from fw_settings (scan_paths.params_from_fw)."""
    import copy
    import scan_paths
    sidecar = sidecar or {}
    blk = copy.deepcopy(sidecar.get("scan_path")) or None
    fw = sidecar.get("fw_settings") or {}
    info = {"from": "scan_path" if blk else "legacy raster"}
    fpid, fparams, frot, fseq = _fw_path(fw) if fw else (None, None, None, None)
    pid = None
    if v2:
        ids = [int(r.get("path_id", 0)) for k, r in enumerate(v2) if k not in (skip or ())]
        if ids:
            pid = _mode(ids)
            info["from"] = "line headers"
    if pid is None and fpid is not None:
        pid, info["from"] = fpid, "fw_settings"
    if pid is not None:
        names = {v: k for k, v in scan_paths.FW_PATH_IDS.items()}
        name = names.get(pid)
        if name is None:
            info["error"] = f"unknown firmware path id {pid}"
        elif name == "raster":
            if blk and blk.get("id") != "raster":
                info["overridden"] = f"block says {blk.get('id')}, firmware ran raster"
            return None, info
        elif not blk or blk.get("id") != name:
            if fparams is None:
                info["error"] = f"firmware ran {name} but its parameters are not recorded"
                if not blk:
                    return None, info
            else:
                spec = (scan_paths.Spec.from_dict(blk["spec"]) if blk else
                        scan_paths.Spec(spp=fw.get("spp", 1), bins=fw.get("ppl", 2)))
                if blk:
                    info["overridden"] = f"block says {blk.get('id')}, firmware ran {name}"
                blk = scan_paths.make_block(name, scan_paths.params_from_fw(name, fparams), spec)
    if not blk or blk.get("id") == "raster":
        return None, info
    if fw:
        sp = dict(blk["spec"])
        upd = {"spp": fw.get("spp"), "bins": fw.get("ppl"), "line_repeat": fw.get("lrpt"),
               "scan_size": fw.get("scan_size"), "xo": fw.get("xo"), "yo": fw.get("yo"),
               "tick_us": (1e6 / float(fw["isr_hz"])) if fw.get("isr_hz") else None}
        changed = {k: [sp.get(k), v] for k, v in upd.items() if v is not None and sp.get(k) != v}
        sp.update({k: v for k, v in upd.items() if v is not None})
        sp["segments"] = int(sp["bins"]) * int(sp.get("line_repeat") or 1)
        blk["spec"] = sp
        if frot is not None:
            blk.setdefault("transform", {}).update(cos_q15=frot[0], sin_q15=frot[1])
        if fseq is not None:
            old_v = int((blk.get("sequence") or {}).get("version") or 1)
            blk["sequence"] = {"id": "crosshatch" if int(fseq) == 1 else "none", "version": old_v}
        if changed:
            info["spec_from_fw"] = changed
    # Sequence version = the transform order the firmware ran: FW 5.8 (cap XORD) transposes
    # before rotating (2), older firmware after (1).  The recorded VERS decides when it says;
    # otherwise the block's own version stands (a missing one is 1: FW 5.7).
    fsv = scan_paths.firmware_sequence_version(sidecar.get("firmware"))
    seq = blk.get("sequence")
    if fsv is not None and isinstance(seq, dict) and int(seq.get("version") or 1) != fsv:
        info["sequence_version_from_fw"] = [int(seq.get("version") or 1), fsv]
        blk["sequence"] = dict(seq, version=fsv)
    return blk, info


_SUMS_CACHE = {}


def path_sums(block, swapped=False):
    """scan_paths.bin_sums of a block, cached (a few are kept).  The frame-0 sums serve every
    frame and both cross-hatch parities of a sequence version 1 (FW 5.7) or unrotated recording
    (path_map transposes them).  swapped=True on a rotated version-2 cross-hatch block (FW 5.8
    transposes before the rotation's >>15 floor: scan_paths.odd_sums_own) returns the odd
    frames' own sums, bin_sums(frame=1), cached under their own key; otherwise swapped is
    ignored and the frame-0 sums are returned."""
    import scan_paths
    odd = bool(swapped) and scan_paths.odd_sums_own(block)
    keyd = {k: block.get(k) for k in ("id", "version", "params", "transform", "spec")}
    if odd:
        keyd["odd_frame"] = "swap_first"
    key = json.dumps(keyd, sort_keys=True)
    if key not in _SUMS_CACHE:
        if len(_SUMS_CACHE) >= 4:
            _SUMS_CACHE.pop(next(iter(_SUMS_CACHE)))
        _SUMS_CACHE[key] = scan_paths.bin_sums(block, frame=1 if odd else 0)
    return _SUMS_CACHE[key]


def path_map(block, swapped=False):
    """Per-bin mean commanded position of a frame, (segments, bins) arrays x, y (float64,
    position units), in the frame's orientation: swapped = transposed (cross-hatch odd frame;
    from the line header flag, or the frame parity of a v1 recording).  The transpose order is
    the block's sequence version (FW 5.7: after the rotation, the frame-0 sums transposed;
    FW 5.8: before it, the odd frame's own sums when rotated)."""
    import scan_paths
    spec = scan_paths.Spec.from_dict(block["spec"])
    if bool(swapped) and scan_paths.odd_sums_own(block):
        sx, sy = path_sums(block, True)
    else:
        sx, sy = scan_paths.swap_sums(*path_sums(block), spec, bool(swapped))
    return {"x": sx / float(spec.spp), "y": sy / float(spec.spp), "spec": spec}


def path_extent(block):
    """Gridding extent of a path (scan-centred units): the same for both orientations."""
    m = path_map(block)
    spec = m["spec"]
    return 2.0 * max(np.abs(m["x"] - spec.xo).max(), np.abs(m["y"] - spec.yo).max()) + 1.0


def path_frame_image(records, entries, block, channel="z_trace", lines=None, skip=None, npx=None):
    """(gridded raw image, coverage count, extent) of one non-raster frame: the records of the
    index entries (one frame), each bin at the mean commanded position of its ticks in that
    frame's orientation (entry["transposed"]).  Live (LiveGrid) and replay use this same map."""
    import scan_paths
    spec = scan_paths.Spec.from_dict(block["spec"])
    skip = skip or ()
    xs, ys, vs = [], [], []
    for s in entries:
        m = path_map(block, s.get("transposed", False))
        for k in range(s["first_record"], s["last_record"] + 1):
            if k in skip or len(records[k][2]) < spec.bins:
                continue
            seg = int(records[k][1] if lines is None else lines[k]) % spec.segments
            xs.append(m["x"][seg] - spec.xo); ys.append(m["y"][seg] - spec.yo)
            vs.append(np.asarray(records[k][2] if channel.startswith("z") else records[k][3],
                                 np.float64)[:spec.bins])
    ext = path_extent(block)
    npx = npx or max(spec.bins // 2, 1)
    if not vs:
        return np.full((npx, npx), np.nan, np.float32), np.zeros((npx, npx), np.int64), ext
    img, cnt = grid_samples(np.concatenate(xs), np.concatenate(ys), np.concatenate(vs), ext, npx)
    return img, cnt, ext


class Run:
    """One recording reconstructed under one RunOptions: the object the replay player, exports
    and analysis use (the live view feeds LiveFold line by line with the same options).

    Raster recordings (the firmware ran the raster: resolve_path): sweeps from the replay index
    (frozen numbering, D39/D47) and sweep images with the chosen line index; cross-hatch odd
    frames come back in physical axes.  Non-raster recordings: frames gridded from the
    scan_paths reconstruction map (each bin at the mean commanded position of its ticks) with a
    coverage count.  CRC-bad 'G' records are never used."""

    def __init__(self, frames_path, options=None, idx=None):
        import frame_logger
        try:
            from replay import sweep_index
        except ImportError:                   # replay bundles are flat (make_bundle.py)
            import sweep_index
        self.path = frames_path
        self.opts = options or RunOptions()
        recs = list(frame_logger.read_records(frames_path))
        self.records = [(r["t"], r["line"], r["z"], r["err"]) for r in recs]
        self.v2 = recs if recs and all(r["fmt"] == 2 for r in recs) else None
        self.skip = crc_bad_records(self.v2)
        self.sidecar = frame_logger.read_sidecar(frames_path) or {}
        self.idx = idx or sweep_index.build_index(frames_path, records=self.records, v2=self.v2)
        if "raster" in self.idx:
            self.block, self.raster = self.idx.get("scan_path"), self.idx["raster"]
        else:                                         # index from before v7
            self.block = self.sidecar.get("scan_path")
            self.raster = not self.block or self.block.get("id") == "raster"
        mode = self.opts.line_index
        if mode == "tick" and self.v2 is None:
            mode = "slip_corrected"                   # v1 recording: no ticks
        self.frames = tick_index(self.records, self.v2, self.skip)[1] if self.v2 else None
        if mode == "stamped":
            self.lines, self.line_mode = None, "stamped"
        else:
            self.lines, info = line_indices(
                self.records, self.idx["image_height"], mode, firmware=self.sidecar.get("firmware"),
                v2=self.v2, skip=self.skip, sidecar=self.sidecar)
            self.line_mode = info["mode"]

    @property
    def sweeps(self):
        return self.idx["sweeps"]

    def _half(self, s):
        return next(e["pixels_per_direction"] for e in self.idx["epochs"]
                    if e["epoch"] == s["epoch"]) or 1

    def sweep_raw(self, i, channel="z_trace"):
        s = self.sweeps[i]
        return sweep_image(self.records, s, s.get("H", self.idx["image_height"]), self._half(s),
                           channel, self.lines, self.skip, self.frames)

    def orientation(self, i):
        """observer.Orientation of sweep i (raster: the rotation and cross-hatch order the
        firmware reported, observer.raster_from_sidecar; the sweep's parity from its flags)."""
        import observer
        return observer.raster_from_sidecar(self.sidecar, bool(self.sweeps[i].get("transposed")))

    def sweep(self, i, channel="z_trace"):
        """(displayed image in the observer frame, provenance) of sweep i."""
        s = self.sweeps[i]
        orient = self.orientation(i)
        img = render(self.sweep_raw(i, channel), channel, self.opts, s["dir"], orient)
        return img, provenance(self.opts, source=self.idx.get("source"), sweep=i,
                               channel=channel, line_index=self.line_mode,
                               index_version=self.idx.get("index_version"),
                               firmware=self.sidecar.get("firmware"),
                               transposed=bool(s.get("transposed")),
                               observer=orient.as_dict())

    def frame(self, f, channel="z_trace", npx=None):
        """Non-raster: (gridded displayed image, coverage count, provenance) of frame f (the
        firmware's frame number on v2 recordings, else counted from the start of the file)."""
        if self.raster:
            raise ValueError("raster recording: use sweep()")
        entries = [s for s in self.sweeps if s.get("frame") == f]
        npx = npx or max(self.block["spec"]["bins"] // 2, 1)
        # segment numbers: the tick index when there is one, else the stamps (non-raster paths
        # exist only on FW >= 5.7, which stamps the true segment: no slip to correct)
        lines = self.lines if self.line_mode == "tick" else None
        img, cnt, ext = path_frame_image(self.records, entries, self.block, channel, lines,
                                         self.skip, npx)
        import observer
        orient = observer.grid()                      # positions: already the DAC frame
        img = render(img, channel, self.opts, None, orient)
        cnt = observer.to_observer(cnt, orient)
        return img, cnt, provenance(self.opts, source=self.idx.get("source"), frame=f,
                                    channel=channel, path=self.block.get("id"), npx=npx,
                                    extent_units=ext,
                                    transposed=any(s.get("transposed") for s in entries),
                                    observer=orient.as_dict())


class LiveGrid:
    """Live view of a non-raster scan path (C2): each received line (segment) is binned onto an
    npx x npx grid at the mean commanded position of each bin's ticks (path_map, the same map
    Run.frame uses in replay).  Per frame the cell value is the mean of its samples, exactly as
    Run.frame; cells not yet visited this frame keep the previous frame's value, like the raster
    view keeping last frame's rows.

    Frames: with `frame` from the 'V' header the grid follows it (a bad line number cannot flip
    the cross-hatch parity); without it ('L' lines) a frame ends when the segment number wraps.
    Orientation: `flags` bit0 from the 'V' header when given (the firmware's own word), else
    the frame parity of a cross-hatch block.

    A6: the map is built in bounded memory (scan_paths.bin_sums); a large frame (more than
    SYNC_TICKS ticks) is built on a worker thread so the GUI never waits: lines that arrive
    before it is ready are queued and placed when it is (`ready`, `wait()`)."""

    SYNC_TICKS = 1 << 21

    def __init__(self, block, npx=None, background=None):
        import threading
        import scan_paths
        self.block = block
        self.spec = spec = scan_paths.Spec.from_dict(block["spec"])
        self.npx = max(int(npx or spec.bins // 2), 1)
        self.crosshatch = (block.get("sequence") or {}).get("id") == "crosshatch"
        self.extent = None
        self.error = None
        self._cells = None
        self._pending = []
        self._ready = threading.Event()
        self.reset()
        if background is None:
            background = spec.ticks_per_frame > self.SYNC_TICKS
        if background:
            threading.Thread(target=self._build, name="LiveGrid-map", daemon=True).start()
        else:
            self._build()

    def _build(self):
        try:
            spec, npx = self.spec, self.npx
            ext = path_extent(self.block)
            cells = []
            for swapped in (False, True):
                m = path_map(self.block, swapped)
                ix = np.floor(((m["x"] - spec.xo) / ext + 0.5) * npx).astype(np.int64)
                iy = np.floor(((m["y"] - spec.yo) / ext + 0.5) * npx).astype(np.int64)
                ok = (ix >= 0) & (ix < npx) & (iy >= 0) & (iy < npx)
                cells.append(np.where(ok, iy * npx + ix, -1))
            self.extent, self._cells = ext, cells
        except Exception as e:                        # reported, never raised on the GUI thread
            self.error = f"{type(e).__name__}: {e}"
        finally:
            self._ready.set()

    @property
    def ready(self):
        return self._ready.is_set() and self._cells is not None

    def wait(self, timeout=None):
        self._ready.wait(timeout)
        return self.ready

    def reset(self):
        n = self.npx * self.npx
        self.frame, self._last_seg = 0, -1
        self._sz, self._se, self._cnt = np.zeros(n), np.zeros(n), np.zeros(n, np.int64)
        self._pz = np.full(n, np.nan); self._pe = np.full(n, np.nan)
        self._pending = []

    def _close_frame(self):
        seen = self._cnt > 0
        self._pz[seen] = self._sz[seen] / self._cnt[seen]
        self._pe[seen] = self._se[seen] / self._cnt[seen]
        self._sz[:] = 0; self._se[:] = 0; self._cnt[:] = 0

    def _drain(self):
        pend, self._pending = self._pending, []
        for args in pend:
            self._add(*args)

    def add_line(self, line_number, z_arr, err_arr, frame=None, flags=None):
        """One received line.  frame / flags: the 'V' header's frame number and flags (None for
        v1 'L' lines).  CRC-bad lines must not be passed.  Returns False for a short line."""
        if len(z_arr) < self.spec.bins:
            return False
        if not self.ready:
            if self._ready.is_set():
                return False                          # the map failed (self.error)
            self._pending.append((line_number, np.array(z_arr), np.array(err_arr), frame, flags))
            return True
        if self._pending:
            self._drain()
        return self._add(line_number, z_arr, err_arr, frame, flags)

    def _add(self, line_number, z_arr, err_arr, frame, flags):
        seg = int(line_number) % self.spec.segments
        if frame is None:
            if seg < self._last_seg:
                self._close_frame(); self.frame += 1
        elif frame != self.frame:
            self._close_frame(); self.frame = frame
        self._last_seg = seg
        b = self.spec.bins
        if flags is not None:
            swapped = bool(int(flags) & FLAG_TRANSPOSED)
        else:
            swapped = self.crosshatch and (self.frame % 2 == 1)
        cells = self._cells[1 if swapped else 0][seg]
        ok = cells >= 0
        np.add.at(self._sz, cells[ok], np.asarray(z_arr[:b], np.float64)[ok])
        np.add.at(self._se, cells[ok], np.asarray(err_arr[:b], np.float64)[ok])
        np.add.at(self._cnt, cells[ok], 1)
        return True

    def images(self):
        """(z, err, count) as (npx, npx): this frame's mean where visited, else last frame's
        (all NaN until the map is ready)."""
        if self.ready and self._pending:
            self._drain()
        seen = self._cnt > 0
        z, e = self._pz.copy(), self._pe.copy()
        z[seen] = self._sz[seen] / self._cnt[seen]
        e[seen] = self._se[seen] / self._cnt[seen]
        shp = (self.npx, self.npx)
        return z.reshape(shp).astype(np.float32), e.reshape(shp).astype(np.float32), self._cnt.reshape(shp)


# ----------------------------------------------------------------------------- quality labels
# Automatic labels for every line / sweep (discovery study, analysis/sysid; D40: deterministic,
# shown in replay and live).  Z state from the recorded z_pos (firmware limit +-524287):
#   tracking  Z moves within the line (feedback acting)
#   rail      every pixel at +524287: integrator clamped at full extension (no signal; the
#             status may still say constant current; 276 such Sep 24 sweeps)
#   frozen    Z identical on every pixel, not at a rail: feedback off (constant height)
#   retracted every pixel at -524287
# Current shares from the error channel: "no current" when the error sits past half-way to the
# value of a current at the phantom offset (55 counts under abs()), "clipped" past half-way
# to the ADC rail.  v2 frames ('G' records) give the exact per-tick counts instead.
MAX_Z = 524287
NO_CURRENT_COUNTS = 55
Z_STATES = ("tracking", "rail", "frozen", "retracted")


def z_state(z):
    z = np.asarray(z)
    if (z == MAX_Z).all():
        return "rail"
    if (z == -MAX_Z).all():
        return "retracted"
    if (z == z[0]).all():
        return "frozen"
    return "tracking"


def err_levels(setpoint_lsb):
    """(no-current level, clipped level) of the error channel for a setpoint in ADC counts."""
    sl = setlog_of(setpoint_lsb)
    return sl - setlog_of(NO_CURRENT_COUNTS), sl - setlog_of(32767)


def current_shares(err, setpoint_lsb):
    """(no-current share, clipped share) of the pixels of one line (or any error array)."""
    lost, clip = err_levels(setpoint_lsb)
    e = np.asarray(err, np.float64)
    return float((e > 0.5 * lost).mean()), float((e < 0.5 * clip).mean())


def setpoint_lsb_of_cmd(cmd):
    """The setpoint in firmware ADC counts a SETP / CCON command sets, else None.  One parser for
    the live monitor (commands as sent) and the replay index (commands as journaled), P5."""
    parts = str(cmd).split()
    if len(parts) >= 2 and parts[0] in ("SETP", "CCON"):
        try:
            v = abs(int(float(parts[1])))
        except ValueError:
            return None
        return v or None
    return None


def setpoint_lsb_of(settings, pa_per_count=3.125):
    """Setpoint in ADC counts from a sidecar: recorded directly since 2026-10-24, else from
    setpoint_pa at the 1X preamp scale the discovery study used (3.125 pA per count)."""
    if settings.get("setpoint_lsb"):
        return int(settings["setpoint_lsb"])
    return int(round(float(settings.get("setpoint_pa") or 1000.0) / pa_per_count))


def _line_quality(records, a, b, setpoint_lsb, shares=True, ids=None):
    """Per line of records[a:b] (or of the record indices `ids`), vectorised (audit Q2; equal to
    z_state / current_shares line by line): state index into Z_STATES, and the no-current /
    clipped share of each line."""
    ids = list(range(a, b)) if ids is None else list(ids)
    m = len(ids)
    st = np.zeros(m, np.int64)
    lost_s = np.zeros(m); clip_s = np.zeros(m)
    lost, clip = err_levels(setpoint_lsb) if shares else (0.0, 0.0)
    groups = {}
    for i, k in enumerate(ids):
        groups.setdefault(len(records[k][2]), []).append(i)
    for n, idx in groups.items():
        if n == 0:
            continue
        Z = np.stack([np.asarray(records[ids[i]][2]) for i in idx])
        rail = (Z == MAX_Z).all(1)
        retr = (Z == -MAX_Z).all(1) & ~rail
        froz = (Z == Z[:, :1]).all(1) & ~rail & ~retr
        st[idx] = np.select([rail, retr, froz], [1, 3, 2], 0)
        if shares:
            E = np.stack([np.asarray(records[ids[i]][3], np.float64) for i in idx])
            lost_s[idx] = (E > 0.5 * lost).mean(1)
            clip_s[idx] = (E < 0.5 * clip).mean(1)
    return st, lost_s, clip_s


def sweep_quality(records, sweep, setpoint_lsb, v2=None, skip=None):
    """Z state (majority over the sweep's lines, with its share) and current shares.  v2 ('G'
    records): the shares are the firmware's tick classes n_valid / n_clip / n_lost (with LRPT
    they cover the final pass).  skip: CRC-bad records, not used."""
    a, b = sweep["first_record"], sweep["last_record"] + 1
    skip = skip or ()
    ids = [k for k in range(a, b) if k not in skip]
    st, lost_s, clip_s = _line_quality(records, a, b, setpoint_lsb, shares=v2 is None, ids=ids)
    counts = np.bincount(st, minlength=len(Z_STATES))
    state = Z_STATES[int(np.argmax(counts))]                  # ties: Z_STATES order, like max()
    states_count = int(counts.max()) if len(st) else 0
    if v2 is not None:
        n = sum(int(np.sum(v2[k]["n_valid"]) + np.sum(v2[k]["n_clip"]) + np.sum(v2[k]["n_lost"]))
                for k in ids)
        lost = sum(int(np.sum(v2[k]["n_lost"])) for k in ids) / max(n, 1)
        clip = sum(int(np.sum(v2[k]["n_clip"])) for k in ids) / max(n, 1)
        source = "v2 tick counts"
    else:
        lost = float(np.mean(lost_s)) if len(ids) else 0.0
        clip = float(np.mean(clip_s)) if len(ids) else 0.0
        source = "error channel"
    return {"z_state": state, "z_state_share": states_count / max(len(st), 1),
            "no_current": lost, "clipped": clip, "no_signal": (lost + clip) > 0.95,
            "shares_from": source}


class OutOfRangeMonitor:
    """Live: rolling no-current + clipped share over the last `n` lines, and Z at the rail.
    `update()` returns a warning text when the current is mostly out of range, else None."""

    def __init__(self, n=64, warn=0.5, clear=0.4):
        from collections import deque
        self.n, self.warn_at, self.clear_at = n, warn, clear
        self._sh = deque(maxlen=n)
        self._rail = deque(maxlen=n)
        self.active = False

    def reset(self):
        self._sh.clear(); self._rail.clear(); self.active = False

    def shares(self):
        """Rolling (in range, no current, clipped, Z-at-rail share of lines, lines) over the
        last n lines; per PIXEL from the error channel (each pixel averages spp ticks)."""
        if not self._sh:
            return None
        lost = float(np.mean([s[0] for s in self._sh])); clip = float(np.mean([s[1] for s in self._sh]))
        return max(0.0, 1.0 - lost - clip), lost, clip, float(np.mean(self._rail)), len(self._sh)

    def update(self, z, err, setpoint_lsb, counts=None):
        """counts = (n_valid, n_clip, n_lost) per bin from a FW 5.7 'V' line: the shares then
        come from the firmware's tick classes, exactly as sweep_quality reads v2 records (P5)."""
        if counts is not None:
            nv, nc, nl = (int(np.sum(c)) for c in counts)
            n = max(nv + nc + nl, 1)
            lost, clip = nl / n, nc / n
        else:
            lost, clip = current_shares(err, setpoint_lsb)
        self._sh.append((lost, clip))
        self._rail.append(z_state(z) == "rail")
        if len(self._sh) < min(self.n, 16):
            return None
        lost = float(np.mean([s[0] for s in self._sh])); clip = float(np.mean([s[1] for s in self._sh]))
        rail = float(np.mean(self._rail))
        bad = lost + clip
        if self.active and bad < self.clear_at and rail < 0.5:
            self.active = False
        elif not self.active and (bad > self.warn_at or rail > 0.5):
            self.active = True
        if not self.active:
            return None
        if rail > 0.5:
            return (f"Z at the rail on {rail * 100:.0f}% of recent lines: no signal "
                    f"(the tip cannot reach the surface, or is in contact)")
        return (f"Current out of range: no current {lost * 100:.0f}%, clipped {clip * 100:.0f}% "
                f"of recent pixels")
