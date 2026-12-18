"""observer — the last step before any scan image is shown or exported (D69, 2026-11-05).

Standard (operator, 2026-11-05): by the time anything is rendered, every correction has been
applied.  The view is consistent: the top-left of the surface always renders top-left, as an
observer would see it, whatever the scan path, rotation, cross-hatch parity, sweep direction or
trace/retrace.  Audit: docs/reviews/2026-11-05-orientation-audit/AUDIT.md.

Frames
  scan frame      the raster fold (reconstruct.fold_row / split_line): rows = slow index,
                  columns = fast index, before the firmware's transform.  Cross-hatch odd frames
                  come out of the fold already transposed back (reconstruct.sweep_image,
                  LiveFold), so for them too rows = the pre-swap slow axis.
  DAC frame       x = DAC X code rising to the right, y = DAC Y code rising DOWNWARD on screen
                  (row 0 = the lowest Y code): the red-box convention (STMBoxWidget).  Arrays are
                  img[row = y, col = x], drawn with row 0 at the top (pyqtgraph invertY +
                  row-major, PIL, TIFF, GSF).
  observer frame  the DAC frame through HARDWARE_MAP, the mapping from DAC axes to what an
                  observer sees looking down at the sample.  NOT VERIFIED (audit D-g): identity
                  until a bench check fills it in, and every label says so.

What this module does: scan frame -> DAC frame (undo the scan rotation, for both cross-hatch
orders) -> observer frame.  Non-raster position grids (reconstruct.path_frame_image, LiveGrid)
are built from commanded positions, so they are already in the DAC frame: they take only the
hardware map.

The orientation is a REQUIRED argument everywhere (audit root cause: a defaulted "not
transposed" let every caller that forgot it stay silently wrong).  Pure numpy, no Qt.
"""
import math
from dataclasses import asdict, dataclass

import numpy as np

Q15 = 32768

# DAC frame -> observer frame.  Filled in from the bench check (audit D-g: step a large X offset,
# then a Y offset, with the tip retracted and watch which way the tip moves from above).  Until
# then: identity, and `verified` False puts "physical orientation unverified" on every label.
HARDWARE_MAP = {"swap_xy": False, "flip_x": False, "flip_y": False, "verified": False}

_QUARTER = {(Q15, 0): 0, (0, Q15): -1, (-Q15, 0): 2, (0, -Q15): 1}   # (cos, sin) -> np.rot90 k


@dataclass(frozen=True)
class Orientation:
    """How one image relates to the DAC frame.

    cos_q15, sin_q15  the rotation that takes the (transposed-back) scan-frame image onto the
                      DAC frame, positive = counter-clockwise with Y up, which is CLOCKWISE on
                      screen (Y down).  Identity (Q15, 0) for an unrotated raster.
    in_dac_frame      the image is already in DAC axes (a position grid): no rotation.
    transposed        a cross-hatch odd frame (already transposed back by the fold).
    source            what produced it, for the label and provenance."""
    cos_q15: int
    sin_q15: int
    in_dac_frame: bool
    transposed: bool
    source: str

    @property
    def quarter_turns(self):
        """np.rot90 k for an exact quarter turn, else None."""
        return 0 if self.in_dac_frame else _QUARTER.get((int(self.cos_q15), int(self.sin_q15)))

    @property
    def rotation_deg(self):
        return 0.0 if self.in_dac_frame else math.degrees(math.atan2(self.sin_q15, self.cos_q15))

    def as_dict(self):
        d = asdict(self)
        d["rotation_deg"] = round(self.rotation_deg, 6)
        d["hardware_map"] = dict(HARDWARE_MAP)
        if self.transposed:
            import reconstruct
            d["xhatch_odd"] = dict(reconstruct.XHATCH_ODD)   # D76 placement used
        return d


def raster(cos_q15, sin_q15, transposed, swap_first):
    """Orientation of one raster sweep image.

    cos_q15, sin_q15: the scan rotation as the firmware ran it (SROT; scan_paths.rot_q15).
    transposed: the sweep is a cross-hatch odd frame (line header flag 0x01).
    swap_first: the firmware transposed BEFORE rotating (FW >= 5.8, cap XORD, scan_path block
    sequence version >= 2).  FW <= 5.7 rotated first, and Swap.R(t) = R(-t).Swap, so its odd
    frames' transposed-back images need the opposite rotation."""
    c, s = int(cos_q15), int(sin_q15)
    if transposed and not swap_first:
        s = -s
    return Orientation(c, s, False, bool(transposed), "raster")


def grid():
    """Orientation of a position grid (non-raster paths): already in the DAC frame."""
    return Orientation(Q15, 0, True, False, "position grid")


def raster_from_block(block, transposed):
    """raster() from a recording's scan_path block (None or no transform = unrotated raster).
    Sequence version >= 2 = the firmware swapped before rotating (FW 5.8)."""
    blk = block or {}
    tr = blk.get("transform") or {}
    seq = blk.get("sequence") or {}
    return raster(tr.get("cos_q15", Q15), tr.get("sin_q15", 0), transposed,
                  int(seq.get("version", 1) or 1) >= 2)


def swap_first_of(sidecar):
    """True when the recording's firmware swapped before rotating (FW >= 5.8 or cap XORD), else
    the scan_path block's sequence version (>= 2), else False (FW <= 5.7, legacy)."""
    fw = str((sidecar or {}).get("firmware") or "")
    caps = fw.split("CAPS:", 1)[1].split(",") if "CAPS:" in fw else []
    if "XORD" in (c.strip() for c in caps):
        return True
    try:
        ver = tuple(int(p) for p in fw.split()[1].split(".")[:2]) if fw.startswith("QTPANDA-FW") else ()
    except (IndexError, ValueError):
        ver = ()
    if ver and ver >= (5, 8):
        return True
    seq = ((sidecar or {}).get("scan_path") or {}).get("sequence") or {}
    return int(seq.get("version", 1) or 1) >= 2


def raster_from_sidecar(sidecar, transposed):
    """raster() for a sweep of a recording, the FIRMWARE as the reference (D65): the rotation it
    reported (fw_settings rot / rot_cos_q15 + rot_sin_q15), else the scan_path block's transform
    (GUI intent), else none (legacy rasters).  The replay index stores no block for rasters
    (reconstruct.resolve_path returns None = fold), so replay reads the transform from here."""
    sc = sidecar or {}
    fw = sc.get("fw_settings") or {}
    rot = fw.get("rot")
    if rot is None and fw.get("rot_cos_q15") is not None:
        rot = (fw["rot_cos_q15"], fw.get("rot_sin_q15", 0))
    if rot is None:
        tr = (sc.get("scan_path") or {}).get("transform") or {}
        rot = (tr.get("cos_q15", Q15), tr.get("sin_q15", 0))
    return raster(int(rot[0]), int(rot[1]), transposed, swap_first_of(sc))


def side_factor(orient):
    """Side of the observer image / side of the scan square (1 for quarter turns and grids; the
    rotated square's bounding box, |cos| + |sin|, otherwise)."""
    _check(orient)
    if orient.quarter_turns is not None:
        return 1.0
    return (abs(int(orient.cos_q15)) + abs(int(orient.sin_q15))) / Q15


def to_observer(img, orient, force_resample=False):
    """scan-frame image -> observer-frame image (float32 where resampled; NaN outside the rotated
    footprint).  Quarter turns of a square image are exact (np.rot90); any other rotation, or a
    non-square image, is resampled (nearest neighbour) onto a square grid of square pixels that
    covers the rotated footprint.  force_resample: use the resampler even for quarter turns
    (tests prove the two agree)."""
    _check(orient)
    a = np.asarray(img)
    if a.ndim != 2:
        raise ValueError("to_observer needs a 2-D image")
    if not orient.in_dac_frame:
        k = orient.quarter_turns
        if k is not None and a.shape[0] == a.shape[1] and not force_resample:
            a = np.rot90(a, k) if k else a
        elif k == 0 and not force_resample:
            pass
        else:
            a = _resample(a, int(orient.cos_q15), int(orient.sin_q15))
    return np.ascontiguousarray(_hardware(a))


def dac_offset(fx, fy):
    """Observer-image position -> DAC displacement, both in fractions of the scan size measured
    from the image centre (x right, y down).  Inverse of the hardware map (identity until D-g)."""
    m = HARDWARE_MAP
    if m["flip_y"]:
        fy = -fy
    if m["flip_x"]:
        fx = -fx
    if m["swap_xy"]:
        fx, fy = fy, fx
    return fx, fy


def describe(orient):
    """One-line label of what was applied (shown under every image)."""
    _check(orient)
    parts = []
    if orient.in_dac_frame:
        parts.append("position grid (DAC frame)")
    else:
        if orient.transposed:
            import reconstruct
            parts.append(reconstruct.odd_describe())
        r = orient.rotation_deg
        if abs(r) > 1e-9:
            parts.append(f"scan rotation undone ({-r:+.1f}°)")
        if not parts:
            parts.append("raster")
    m = HARDWARE_MAP
    parts.append("DAC frame = red box" if not (m["swap_xy"] or m["flip_x"] or m["flip_y"])
                 else "DAC→observer map applied")
    if not m["verified"]:
        parts.append("physical orientation unverified")
    return " · ".join(parts)


# ----------------------------------------------------------------------------- internals
def _check(orient):
    if not isinstance(orient, Orientation):
        raise TypeError("an observer.Orientation is required (no default orientation: audit "
                        "2026-11-05)")


_MAPS = {}


def _resample(a, c, s):
    """Nearest-neighbour rotation of a (H, W) scan-frame image covering one scan square (rows span
    the scan in Y, columns in X) into an n x n DAC-frame image of square pixels."""
    H, W = a.shape
    f = (abs(c) + abs(s)) / Q15
    n = max(1, int(math.ceil(max(H, W) * f - 1e-9)))
    key = (H, W, c, s, n)
    if key not in _MAPS:
        if len(_MAPS) >= 16:
            _MAPS.pop(next(iter(_MAPS)))
        co = (n - 1) / 2.0
        pitch = f / n                                     # output pixel, fractions of the scan size
        rr, kk = np.mgrid[0:n, 0:n].astype(np.float64)
        X, Y = (kk - co) * pitch, (rr - co) * pitch       # DAC frame, scan sizes from the centre
        cf, sf = c / Q15, s / Q15
        u = cf * X + sf * Y                               # R(-t): DAC -> scan frame
        v = -sf * X + cf * Y
        col = np.rint(u * W + (W - 1) / 2.0).astype(np.int64)
        row = np.rint(v * H + (H - 1) / 2.0).astype(np.int64)
        ok = (col >= 0) & (col < W) & (row >= 0) & (row < H)
        _MAPS[key] = (row, col, ok)
    row, col, ok = _MAPS[key]
    out = np.full((n, n), np.nan, np.float32)
    out[ok] = np.asarray(a, np.float32)[row[ok], col[ok]]
    return out


def _hardware(a):
    m = HARDWARE_MAP
    if m["swap_xy"]:
        a = a.T
    if m["flip_x"]:
        a = a[:, ::-1]
    if m["flip_y"]:
        a = a[::-1]
    return a
