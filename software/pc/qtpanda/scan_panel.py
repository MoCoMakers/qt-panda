"""scan_panel — the mode-first "Scan" box of the Continuous Scan tab (pipeline v2, C1).

Scan path first (Raster is the default and today's scan; the others are experimental), then
that path's settings, then read-only numbers derived from the path itself.  The panel only
describes a scan: `block(spec)` returns the scan_paths block that the GUI records in the
sidecar and turns into firmware commands (scan_paths.fw_commands).  Experimental paths are
selectable only when the firmware reports the SPTH capability (FW 5.7; the emulator too),
and any combination the firmware's integer path maths cannot run (scan_paths.fw_check) is
shown and blocks RUN.  So are rotation with cross-hatch on firmware without XORD (FW 5.7 turns
the odd frames the wrong way) and a rotated raster whose corners leave the X/Y DAC range (the
firmware clamps them).  With XORD (FW 5.8) blocks carry sequence version 2.
Design: docs/test-plans/scan-path-design.md, D32, D38.
"""
import math

import numpy as np
from PySide6 import QtCore, QtWidgets

import reconstruct
import scan_paths as S

TURN = S.TURN
RES_HZ = 158.7                     # stage resonance (halted holds, Oct 22)
AU_NM = 0.288                      # Au(111) nearest-neighbour spacing (the loaded sample, D49)

# (key, label, experimental); "custom" has no firmware mode yet (simulation only)
PATHS = [("raster", "Raster (default)", False),
         ("spiral_arch", "Spiral, Archimedean", True),
         ("spiral_fermat", "Spiral, Fermat", True),
         ("loops_centre", "Centre-return loops", True),
         ("spokes", "Spokes", True),
         ("rose", "Rose / figure-8", True),
         ("custom", "Custom file (simulation only)", True)]

# per-path settings: (param, label, kind, default, extra); defaults = the generators' defaults
PARAMS = {
    "raster": [],
    "spiral_arch": [("turns", "Turns", "int", 64, (1, 4096)),
                    ("speed", "Speed", "choice", "clv", ("cav", "clv")),
                    ("direction", "Direction", "choice", "out-in", ("out", "in", "out-in")),
                    ("sense", "Sense", "sense", 1, None)],
    "spiral_fermat": [("turns", "Turns", "int", 64, (1, 4096)),
                      ("direction", "Direction", "choice", "out-in", ("out", "in", "out-in")),
                      ("sense", "Sense", "sense", 1, None)],
    "loops_centre": [("loops", "Loops", "int", 32, (1, 256)),
                     ("rotate_per_loop", "Rotate / loop", "deg_phase", TURN // 7, None),
                     ("sense", "Sense", "sense", 1, None)],
    "spokes": [("spokes", "Spokes", "int", 256, (1, 4096)),
               ("stride", "Stride", "int", 97, (1, 4096)),
               ("sense", "Sense", "sense", 1, None)],
    "rose": [("loops", "Loops", "int", 256, (1, 4096)),
             ("precession_turns_q16", "Precession", "turns_q16", 1 << 15, None)],
    "custom": [],
}

# X/Y DAC range in firmware position units (DAC LSB x 16): MIN_DAC_OUT << 4 .. MAX_DAC_OUT << 4.
# Above MAX << 4 the sigma-delta dither can already clamp, so that is the usable top.
POS_MIN, POS_MAX = -32768 << 4, 32767 << 4

FW_CHECK_REASON = {1: "frame too long for the firmware's integer path maths (ticks per frame)",
                   2: "too many turns (or precession) for this frame length",
                   3: "loops must be 1-256", 4: "no firmware mode for this path",
                   5: "spokes and stride must be at least 1",
                   6: "line re-scan (LRPT) must be off for non-raster paths",
                   7: "a one-way spiral (out or in) jumps back to its start at every frame end; "
                      "use out-in for continuous scanning"}


# ----------------------------------------------------------------------------- derived numbers
def derived(block, scan_nm, isr_hz, npx=None):
    """Read-only numbers for a scan block, from the path itself (one sample per bin: the first
    tick of each bin, so 2048-px frames stay fast).  Returns [(name, text), ...]."""
    spec = S.Spec.from_dict(block["spec"])
    n = np.arange(1, spec.ticks_per_frame + 1, spec.spp, dtype=np.int64)
    x, y = S.ticks(block, n, 0)
    nm = scan_nm / spec.scan_size
    dt = spec.spp / isr_hz
    v = np.hypot(np.diff(x), np.diff(y)) * nm / dt
    npx = npx or max(spec.bins // 2, 1)
    _, cnt = reconstruct.grid_samples(x - spec.xo, y - spec.yo, np.ones(len(x)), spec.scan_size, npx)
    xs = (x - x.mean()) * nm
    f = np.fft.rfftfreq(len(xs), dt)
    a = np.abs(np.fft.rfft(xs))
    band = (f > 0.9 * RES_HZ) & (f < 1.1 * RES_HZ)
    if band.any() and a[1:].max() > 0:
        fk = f[band][np.argmax(a[band])]
        rel = 20 * math.log10(max(a[band].max(), 1e-300) / a[1:].max())
        drive = f"{fk:.1f} Hz ({(fk / RES_HZ - 1) * 100:+.1f}%) at {rel:.0f} dB vs the main component"
    else:
        drive = "beyond the sampled band"
    px_nm = scan_nm / npx
    return [("Realised line rate", f"{isr_hz / (spec.spp * spec.bins):.2f} Hz  (spp {spec.spp})"),
            ("Frame time", f"{spec.ticks_per_frame / isr_hz:.1f} s"),
            ("Tip speed", f"median {np.median(v):.0f} nm/s, max {v.max():.0f}" if len(v) else "-"),
            ("Pixel / atom", f"{px_nm * 1000:.0f} pm px  ·  {AU_NM / px_nm:.1f} px per Au atom"),
            ("Coverage", f"{(cnt > 0).mean() * 100:.0f}% of the square visited"),
            ("Drive near 158.7 Hz", drive)]


def raster_footprint(block):
    """(x_min, x_max, y_min, y_max) in position units of a raster block's scan window: the
    corners of the scan square (counter limits, as the firmware projects them) through the
    block's own integer transform, both cross-hatch parities, at the block's offset."""
    spec = S.Spec.from_dict(block["spec"])
    lo = int(S.counter_to_pos(-S.LIMIT, spec.scan_size, 0))
    hi = int(S.counter_to_pos(S.LIMIT, spec.scan_size, 0))
    x = np.array([lo, hi, lo, hi], np.int64) + spec.xo
    y = np.array([lo, lo, hi, hi], np.int64) + spec.yo
    tr = block.get("transform") or {}
    cs = (int(tr.get("cos_q15", S.Q15)), int(tr.get("sin_q15", 0)))
    xs, ys = [], []
    for swap in (False, True):
        tx, ty = S.transform(x, y, spec, cs, swap, S.swap_first(block))
        xs += [int(v) for v in tx]; ys += [int(v) for v in ty]
    return min(xs), max(xs), min(ys), max(ys)


# ----------------------------------------------------------------------------- the widget
class ScanPathPanel(QtWidgets.QGroupBox):
    """Mode-first scan description.  Emits `changed` whenever the described scan changes."""

    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__("Scan", parent)
        self._caps = set()
        self._spec_fn = None                      # callable -> (Spec, scan_nm, isr_hz)
        # Scales like the other Continuous Scan boxes (operator 2026-11-12): a maximum, not a
        # fixed width.  The fixed 300 px could not shrink, so on a narrower window it was drawn
        # over Scan geometry.
        self.setMaximumWidth(300)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(6, 4, 6, 4)
        v.setSpacing(3)
        v.addWidget(QtWidgets.QLabel("Scan path"))
        self.cmb = QtWidgets.QComboBox()
        for key, label, exp in PATHS:
            self.cmb.addItem(label + ("  (experimental)" if exp and key != "custom" else ""), key)
        # long item names must not set the panel's minimum width (full text in the popup)
        self.cmb.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb.setMinimumContentsLength(14)
        v.addWidget(self.cmb)
        self.lbl_gate = QtWidgets.QLabel("")
        self.lbl_gate.setWordWrap(True)
        v.addWidget(self.lbl_gate)

        common = QtWidgets.QFormLayout(); common.setSpacing(2)
        self.sb_rot = QtWidgets.QDoubleSpinBox()
        self.sb_rot.setRange(-180.0, 180.0); self.sb_rot.setDecimals(1); self.sb_rot.setSuffix(" °")
        self.sb_rot.setToolTip("Rotate the path about the scan centre (Q15 cos/sin, recorded).")
        self.cmb_seq = QtWidgets.QComboBox(); self.cmb_seq.addItems(["none", "cross-hatch"])
        self.cmb_seq.setToolTip("cross-hatch: every other frame transposed (fast axis swapped).")
        common.addRow("Rotation:", self.sb_rot)
        common.addRow("Sequence:", self.cmb_seq)
        v.addLayout(common)

        self.stack = QtWidgets.QStackedWidget()
        self._fields = {}
        for key, _label, _exp in PATHS:
            page = QtWidgets.QWidget()
            form = QtWidgets.QFormLayout(page); form.setContentsMargins(0, 0, 0, 0); form.setSpacing(2)
            fields = {}
            for p, lab, kind, default, extra in PARAMS[key]:
                w = self._make_field(kind, default, extra)
                form.addRow(lab + ":", w)
                fields[p] = (kind, w)
            self._fields[key] = fields
            self.stack.addWidget(page)
        v.addWidget(self.stack)

        self.lbl_check = QtWidgets.QLabel("")
        self.lbl_check.setWordWrap(True)
        self.lbl_check.setStyleSheet("color:#b03a2e;font-weight:600")
        v.addWidget(self.lbl_check)
        v.addWidget(QtWidgets.QLabel("Derived (read-only)"))
        self.lbl_derived = QtWidgets.QLabel("—")
        self.lbl_derived.setTextFormat(QtCore.Qt.RichText)
        self.lbl_derived.setWordWrap(True)
        v.addWidget(self.lbl_derived)
        v.addStretch(1)

        self._timer = QtCore.QTimer(self); self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.refresh)
        self.cmb.currentIndexChanged.connect(self._on_path)
        for w in (self.sb_rot, self.cmb_seq):
            sig = w.valueChanged if hasattr(w, "valueChanged") else w.currentIndexChanged
            sig.connect(self._edited)
        self.set_capabilities(set())
        self._on_path()

    # -- fields ------------------------------------------------------------------------------
    def _make_field(self, kind, default, extra):
        if kind == "int":
            w = QtWidgets.QSpinBox(); w.setRange(*extra); w.setValue(int(default))
            w.valueChanged.connect(self._edited)
        elif kind == "choice":
            w = QtWidgets.QComboBox(); w.addItems(list(extra)); w.setCurrentText(default)
            w.currentIndexChanged.connect(self._edited)
        elif kind == "sense":
            w = QtWidgets.QComboBox(); w.addItems(["counter-clockwise", "clockwise"])
            w.setCurrentIndex(0 if default >= 0 else 1)
            w.currentIndexChanged.connect(self._edited)
        elif kind == "deg_phase":
            # the firmware phase is an exact u32 (2^32 = one turn); the box shows degrees and
            # keeps the exact integer until the displayed value is edited
            w = QtWidgets.QDoubleSpinBox(); w.setRange(0.0, 360.0); w.setDecimals(2); w.setSuffix(" °")
            self._set_phase(w, int(default))
            w.valueChanged.connect(self._edited)
        elif kind == "turns_q16":
            w = QtWidgets.QDoubleSpinBox(); w.setRange(0.0, 8.0); w.setDecimals(4); w.setSuffix(" turns")
            w.setValue(default / 65536.0)
            w.valueChanged.connect(self._edited)
        else:
            raise ValueError(kind)
        return w

    @staticmethod
    def _set_phase(w, phase):
        w.setProperty("exact_phase", int(phase) % TURN)
        w.setValue(int(phase) * 360.0 / TURN)

    @staticmethod
    def _value(kind, w):
        if kind == "int":
            return int(w.value())
        if kind == "choice":
            return w.currentText()
        if kind == "sense":
            return 1 if w.currentIndex() == 0 else -1
        if kind == "deg_phase":
            exact = w.property("exact_phase")
            if exact is not None and abs(int(exact) * 360.0 / TURN - w.value()) < 0.5e-2:
                return int(exact)                            # unchanged since set: exact phase
            return int(round(w.value() / 360.0 * TURN)) % TURN
        return int(round(w.value() * 65536.0))           # turns_q16

    def path(self):
        return self.cmb.currentData()

    def params(self):
        return {p: self._value(kind, w) for p, (kind, w) in self._fields[self.path()].items()}

    def set_path(self, key, params=None, rotation_deg=0.0, sequence="none"):
        """Programmatic selection (copilot bridge, tests).  Unknown params are ignored."""
        k = self.cmb.findData(key)
        if k < 0:
            raise ValueError(f"unknown scan path {key!r}")
        self.cmb.setCurrentIndex(k)
        for p, val in (params or {}).items():
            if p not in self._fields[key]:
                continue
            kind, w = self._fields[key][p]
            if kind == "int":
                w.setValue(int(val))
            elif kind == "choice":
                w.setCurrentText(str(val))
            elif kind == "sense":
                w.setCurrentIndex(0 if int(val) >= 0 else 1)
            elif kind == "deg_phase":
                self._set_phase(w, int(val))
            else:
                w.setValue(int(val) / 65536.0)
        self.sb_rot.setValue(float(rotation_deg))
        self.cmb_seq.setCurrentIndex(1 if sequence == "crosshatch" else 0)
        self.refresh()

    # -- the described scan --------------------------------------------------------------------
    def is_raster(self):
        """The raster path (any rotation / sequence): the firmware's step-counter scan, which
        takes size and rate changes in place; every other path is closed-form per tick."""
        return self.path() == "raster"

    def is_default(self):
        return self.path() == "raster" and self.sb_rot.value() == 0.0 and self.cmb_seq.currentIndex() == 0

    def block(self, spec):
        """The described scan as a scan_paths block.  The sequence version is the transform order
        of the connected firmware: 2 (transpose, then rotate) when it reports XORD (FW 5.8),
        else 1 (FW 5.7)."""
        seq = "crosshatch" if self.cmb_seq.currentIndex() == 1 else "none"
        key = self.path()
        if key == "custom":
            raise ValueError("custom paths have no firmware mode (simulation only)")
        return S.make_block(key, self.params(), spec, rotation_deg=self.sb_rot.value(), sequence=seq,
                            sequence_version=2 if "XORD" in self._caps else 1)

    def problem(self, spec):
        """None if the firmware can run the described scan with `spec`, else a reason."""
        if self.path() == "custom":
            return "custom paths are simulation-only (no firmware mode yet)"
        if not self.is_default() and "SPTH" not in self._caps:
            return "needs firmware with scan paths (FW 5.7, SPTH): not reported by the connected firmware"
        rotated = S.rot_q15(self.sb_rot.value()) != (S.Q15, 0)
        if rotated and self.cmb_seq.currentIndex() == 1 and "XORD" not in self._caps:
            # FW 5.7 rotates before the transpose: odd frames' fast axis at 90 - angle, not
            # 90 + angle (the same axis as the even frames at 45 degrees), and every frame jumps
            return "rotation with cross-hatch needs FW 5.8 (XORD)"
        blk = self.block(spec)
        if rotated and self.path() == "raster":
            x0, x1, y0, y1 = raster_footprint(blk)
            if x0 < POS_MIN or x1 > POS_MAX or y0 < POS_MIN or y1 > POS_MAX:
                # the firmware clamps X/Y at the DAC limits silently (FW 5.8 flags the lines)
                return ("the rotated scan square leaves the X/Y DAC range (corners at "
                        f"x {x0 / 16:+.0f}..{x1 / 16:+.0f}, y {y0 / 16:+.0f}..{y1 / 16:+.0f} DAC "
                        "codes from centre, limits -32768..+32767): reduce the size, the offset "
                        "or the angle")
        code = S.fw_check(blk)
        return FW_CHECK_REASON.get(code, f"fw_check {code}") if code else None

    # -- capabilities --------------------------------------------------------------------------
    def set_capabilities(self, caps):
        """caps: the VERS capability set.  Experimental paths, rotation and cross-hatch need SPTH."""
        self._caps = set(caps or ())
        ok = "SPTH" in self._caps
        model = self.cmb.model()
        for i, (key, _label, exp) in enumerate(PATHS):
            item = model.item(i)
            item.setEnabled(key != "custom" and (ok or not exp))
            item.setToolTip("" if (ok or not exp) else "needs FW 5.7 (SPTH)")
        self.sb_rot.setEnabled(ok)
        self.cmb_seq.setEnabled(ok)
        self.lbl_gate.setText("" if ok else "Experimental paths need FW 5.7 (SPTH); "
                              "they switch on when the firmware reports it.")
        self.lbl_gate.setStyleSheet("color:#a86a12")
        if not ok and not self.is_default():
            self.set_path("raster")
        self._edited()

    def set_spec_source(self, fn):
        """fn() -> (scan_paths.Spec, scan_nm, isr_hz) for the derived numbers and the check."""
        self._spec_fn = fn
        self._edited()

    # -- updates -------------------------------------------------------------------------------
    def _on_path(self, *_):
        self.stack.setCurrentIndex(self.cmb.currentIndex())
        exp = dict((k, e) for k, _, e in PATHS)[self.path()]
        # Plain group box like its neighbours (operator 2026-11-12; was a green/amber 2 px
        # border).  A non-default or experimental path is still flagged, in the title.
        self.setTitle("Scan" if not (exp or not self.is_default())
                      else ("Scan (experimental path)" if exp else "Scan (non-default path)"))
        self._edited()

    def _edited(self, *_):
        self._timer.start()
        self.changed.emit()

    def schedule_refresh(self, *_):
        """Recompute the derived numbers and the check soon (geometry edited elsewhere)."""
        self._timer.start()

    def refresh(self):
        if self._spec_fn is None:
            return
        try:
            spec, scan_nm, isr = self._spec_fn()
            why = self.problem(spec)
            self.lbl_check.setText("" if why is None else "Cannot run: " + why)
            if self.path() == "custom" or S.fw_check(self.block(spec)):
                self.lbl_derived.setText("—")             # invalid paths overflow the maths
                return
            rows = derived(self.block(spec), scan_nm, isr)
            self.lbl_derived.setText("<br>".join(f"<span style='color:#555'>{k}:</span> <b>{v}</b>"
                                                 for k, v in rows))
        except Exception as e:                    # never let the panel break the tab
            self.lbl_derived.setText(f"(derived numbers unavailable: {e})")
