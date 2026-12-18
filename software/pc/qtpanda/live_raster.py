import math
import os
import time
import numpy as np
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton
)
from PySide6.QtCore import Slot, Signal
import pyqtgraph as pg
import tifffile

import data_paths
import observer
import session_journal
import settings_store
import reconstruct


ROW_ALIGN_METHODS = reconstruct.ROW_ALIGN_METHODS


def _row_align(arr, method):
    """Gwyddion-style per-row background removal (display/post only — raw
    buffers and .frames stay verbatim).  Shared implementation:
    reconstruct.row_align (pipeline v2, equivalence-tested)."""
    return reconstruct.row_align(arr, method)


def _sweep_residual(D, U, maxshift=32):
    """Return (dx, dy, r): the shift such that U[row+dy, col+dx] best
    matches D[row, col] — i.e. the up/down calibration increment that would
    align the down-sweep image U onto the up-sweep image D — plus the
    correlation r at that shift.  Separable search, wrap edges tolerated.
    Empty pixels (NaN: edge columns left by the calibration, D64) count as the mean."""
    D = np.where(np.isfinite(D), D, np.nanmean(D) if np.isfinite(D).any() else 0.0)
    U = np.where(np.isfinite(U), U, np.nanmean(U) if np.isfinite(U).any() else 0.0)
    Dm = D - D.mean()
    def score(A):
        Am = A - A.mean()
        den = Dm.std() * Am.std()
        return float((Dm * Am).mean() / den) if den else -2.0
    # keep shifts under half the axis length: a full-wrap roll is an
    # identity and would tie with (and mask) the true shift
    my = min(maxshift, (D.shape[0] - 1) // 2)
    mx = min(maxshift, (D.shape[1] - 1) // 2)
    best_dy, b = 0, -2.0
    for dy in range(-my, my + 1):
        s = score(np.roll(U, -dy, axis=0))
        if s > b:
            b, best_dy = s, dy
    Ur = np.roll(U, -best_dy, axis=0)
    best_dx, b2 = 0, -2.0
    for dx in range(-mx, mx + 1):
        s = score(np.roll(Ur, -dx, axis=1))
        if s > b2:
            b2, best_dx = s, dx
    return best_dx, best_dy, b2


class SweepSnapshotWindow(QWidget):
    """Floating window with the Err image frozen at the two sweep boundaries:
    left panel is the frame as the up sweep (first half of the Y-cycle)
    completed, right panel as the down sweep ended at the line-counter wrap
    (names per DECISIONS D9, as in the replay viewer).  Fed by LiveRaster.update_line; each
    panel keeps the levels/LUT that were on screen at its capture instant."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Compare Sweeps")
        self.resize(900, 500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        glw = pg.GraphicsLayoutWidget()
        lay.addWidget(glw)
        self._lbls, self._imgs, self._vbs = {}, {}, {}
        for col, (key, title) in enumerate((("up", "End of up sweep"),
                                            ("down", "End of down sweep"))):
            self._lbls[key] = glw.addLabel(f"{title} — waiting…",
                                           row=0, col=col)
            vb = glw.addViewBox(row=1, col=col)
            vb.setAspectLocked(True)
            vb.invertY(True)
            img = pg.ImageItem()
            img.setOpts(axisOrder='row-major')
            vb.addItem(img)
            self._vbs[key], self._imgs[key] = vb, img
        self._lbl_rec = glw.addLabel(
            "Recommended up/down calibration: waiting for a full cycle…",
            row=2, col=0, colspan=2)
        self.last_rec = None

    def set_recommendation(self, dx, dy, r, frame_kind):
        """Update the recommended spin-box values (absolute, i.e. current
        setting + measured residual between the two panels).  The values are in the frame's
        fast/slow axes, as the calibration is applied (X = fast, Y = slow); frame_kind says
        which physical axis was fast ("X-fast" or "Y-fast", cross-hatch odd frames)."""
        self.last_rec = (dx, dy, r, frame_kind)
        self._lbl_rec.setText(
            f"Recommended up/down calibration:  X = {dx}   Y = {dy}   "
            f"(match r={r:.2f}; measured on a {frame_kind} frame)")

    def take(self, key, arr, levels, lut):
        img = self._imgs[key]
        img.setImage(arr, autoLevels=False)
        img.setRect(pg.QtCore.QRectF(0, 0, arr.shape[1], arr.shape[0]))
        img.setLevels(levels)
        img.setLookupTable(lut)
        title = "End of up sweep" if key == "up" else "End of down sweep"
        stamp = datetime.now().strftime("%H:%M:%S")
        self._lbls[key].setText(f"{title} — {stamp}")
        self._vbs[key].autoRange(padding=0.02)


class LiveRaster(QWidget):
    """
    2x2 live image grid for the continuous-scan stream:

        +-----------+-----------+   [Z hist]
        | Z trace   | Z retrace |
        +-----------+-----------+   [err hist]
        | err trace | err retrc |
        +-----------+-----------+
        |   Z-trace 1D (latest line)   |
        +------------------------------+

    Pixel convention: firmware sends pixelsPerLine = imagePixels*2 samples
    per line; [0..N/2-1] is the forward trace, [N/2..N-1] is the reverse
    retrace (already reversed in firmware order, so we un-reverse it).

    Right-clicking either Z image recenters the scan there
    (emits scanOffsetRequested with absolute nm offsets).
    """

    scanOffsetRequested = Signal(float, float)  # (xo_nm, yo_nm)
    updownChanged = Signal(dict)                # up/down calibration block (D64)

    # Firmware logTable scale: logTable[a] = round(ln(a+1) * LOG_K); the err
    # channel is (setpointLog - logTable[|adc|]) averaged per pixel, so it is
    # exactly invertible back to linear current (ADC counts).
    LOG_K = (2 ** 19 - 1) / math.log(2 ** 15 + 1)

    def __init__(self, cal, image_height: int = 256,
                 pixels_per_line: int = 512, parent=None):
        super().__init__(parent)
        self._cal   = cal
        self._H     = image_height
        self._half  = pixels_per_line // 2

        # Scan geometry mirror (kept in sync by widget via set_scan_geometry)
        self._scan_size_nm = 160.0
        self._xo_nm        = 0.0
        self._yo_nm        = 0.0
        # Scan path transform of the running scan (SROT, Q15 like the firmware) and the
        # firmware's cross-hatch order (FW 5.8 XORD swaps first).  The fold buffers stay in the
        # scan frame; every displayed or saved image goes through observer.to_observer (D69).
        # Until the first RUN: an unrotated raster (what the firmware does after boot).
        self._rot_q = (observer.Q15, 0)
        self._swap_first = False
        self._obs_side = 1.0                      # observer image side / scan size (rects)
        # Non-raster view (set_external_images): the image is gridded on the
        # transformed (stage-frame) positions and spans _ext_span x scan size.
        self._ext_mode = False
        self._ext_span = 1.0
        self._ext_frame = None
        self._last_ext_autolevel = 0.0

        # Display repaint scheduling (A9): see _request_repaint.
        self._last_repaint = 0.0
        self._next_repaint = 0.0
        from PySide6.QtCore import QTimer
        self._repaint_timer = QTimer(self)
        self._repaint_timer.setSingleShot(True)
        self._repaint_timer.timeout.connect(self._repaint_now)

        self._settings = settings_store.settings()

        # Fold and buffers live in the shared pipeline (reconstruct.LiveFold);
        # the attributes below alias its arrays so existing readers keep working.
        self._bind_fold()

        # Y-parity tracking (alternating-direction frames; see update_line).
        # The last raw line position lives in the shared fold (_last_raw_row).
        self._pass_parity = False

        # Err-channel DISPLAY transform (raw buffers above stay verbatim):
        # in constant-height mode the log-error channel renders morphology
        # with INVERTED, log-compressed contrast (proven r=-0.99 vs ground
        # truth in the 2026-07-15 pipeline A/B sim); linearizing it back to
        # current restores a pixel-perfect match (r=+1.0000).
        self._lin_mode = False
        self._setlog = 0

        # Display convention (I-10): peaks bright, valleys dark, in every
        # panel.  Raw Z is higher = extended toward the sample (a peak is
        # LOW Z) and raw error = setpoint - log(current) (a peak is LOW
        # error), so both are shown negated.  The linearized-current view
        # (constant height) already has peaks bright.  Display only: raw
        # buffers, TIFF/frames saves are verbatim.
        self._peaks_bright = (
            self._settings.value("peaks_bright", "true") == "true")

        self._snap_win = None

        # Up/down calibration (D64): down-sweep lines (second half of the Y-cycle) are
        # placed by (-dx, -dy) into the up sweep's frame of reference (no wrap-around).  It
        # absorbs the repeatable scanner distortion between Y directions and is recorded with
        # every recording (sidecar updown_cal), so replay and the drift tools use the same
        # frame.  Raw .frames are never touched.  Values and the on/off switch persist (ini
        # keys drift_corr_x/y kept from the older name, plus updown_cal_on).
        self._drift_dx = int(self._settings.value("drift_corr_x", 0))
        self._drift_dy = int(self._settings.value("drift_corr_y", -4))
        self._updown_on = str(self._settings.value("updown_cal_on", "true")).lower() == "true"
        self._updown_set_at = self._settings.value("updown_cal_set_at", None)

        self._build_ui()

    def set_current_display(self, linear: bool, setpoint_lsb: int):
        """linear=True (constant height): show err as linearized current.
        linear=False (CC engaged): show the raw feedback-error channel."""
        setlog = int(round(math.log(abs(setpoint_lsb) + 1) * self.LOG_K))
        if (linear, setlog) == (self._lin_mode, self._setlog):
            return
        self._lin_mode, self._setlog = linear, setlog
        self._lbl_desc.setText(self._desc_text())
        self._push_all_images(auto=True)

    def _desc_text(self):
        err = ("Err: CURRENT, linearized (ADC counts)" if self._lin_mode
               else "Err: feedback error (log units)")
        conv = ("peaks bright" if self._peaks_bright
                else "RAW values (peaks dark)")
        return (f"Z: topography   {err}   [{conv}]   "
                "(forward trace; retrace kept in saved frames)   ·   "
                + observer.describe(self._orientation()))

    def _orientation(self):
        """observer.Orientation of what the panels hold now (D69): a position grid in the
        non-raster view, else the running scan's rotation and cross-hatch order with the parity
        of the frame being painted (the fold's last line)."""
        if self._ext_mode:
            return observer.grid()
        fold = getattr(self, "_fold", None)
        return observer.raster(self._rot_q[0], self._rot_q[1],
                               bool(fold is not None and fold.transposed), self._swap_first)

    def _z_display(self, arr):
        return reconstruct.z_display(arr, self._peaks_bright)

    def _e_display(self, arr):
        if not self._lin_mode:
            return -arr if self._peaks_bright else arr
        return (np.exp((self._setlog - arr.astype(np.float64)) / self.LOG_K)
                - 1.0).astype(np.float32)

    # -------------------------------------------------------------------------

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(3)

        # ---- Top control bar -------------------------------------------------
        # The description gets its own word-wrapped line (2026-11-12): in the control bar its
        # ~900 px of unwrapped text set the whole Continuous Scan tab's minimum width, so the
        # boxes above overlapped on any window under ~2400 px.
        self._lbl_desc = QLabel(self._desc_text())
        self._lbl_desc.setWordWrap(True)
        root.addWidget(self._lbl_desc)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addStretch()

        self._btn_autolevel = QPushButton("Auto levels")
        self._btn_autolevel.setMaximumWidth(90)
        self._btn_autolevel.clicked.connect(self._do_autolevel)
        bar.addWidget(self._btn_autolevel)

        # Level-tracking mode (operator 2026-07-15): how the color range is
        # maintained as frames stream.
        #   per_cycle (default) — auto-level once each completed Y cycle
        #   continuous          — auto-level on every line (live tracking)
        #   off                 — never auto (manual histogram only)
        from PySide6.QtWidgets import QRadioButton, QButtonGroup
        self._lvl_group = QButtonGroup(self)
        self._rb_lvl_cycle = QRadioButton("Auto/cycle")
        self._rb_lvl_cont = QRadioButton("Continuous")
        self._rb_lvl_off = QRadioButton("No tracking")
        self._rb_lvl_cycle.setChecked(True)
        for _rb in (self._rb_lvl_cycle, self._rb_lvl_cont, self._rb_lvl_off):
            self._lvl_group.addButton(_rb)
            bar.addWidget(_rb)
        self._rb_lvl_cycle.setToolTip("Auto-level once per completed scan cycle (default)")
        self._rb_lvl_cont.setToolTip("Auto-level on every line — live level tracking")
        self._rb_lvl_off.setToolTip("Never auto-level — use the histogram sliders manually")
        # Manual mode freezes the histogram's own view range so wheel-zoom
        # near a level spike survives the ~50 Hz per-line image updates.
        self._rb_lvl_off.toggled.connect(self._on_lvl_mode_changed)

        from PySide6.QtWidgets import QSpinBox, QCheckBox, QComboBox
        self._chk_rowalign = QCheckBox("Row align")
        self._chk_rowalign.setToolTip(
            "Apply Gwyddion-style row alignment to the displayed Z/Err "
            "images and to superscan input frames (raw data untouched)")
        self._chk_rowalign.setChecked(
            self._settings.value("row_align_on", "false") == "true")
        bar.addWidget(self._chk_rowalign)
        self._chk_peaks = QCheckBox("Peaks bright")
        self._chk_peaks.setToolTip(
            "Display convention: bright = peaks (surface closer to the "
            "tip), dark = valleys, in Z and Err.  Untick to see raw values "
            "(raw Z and raw feedback error both show peaks DARK).  Display "
            "only; saved data is always raw.")
        self._chk_peaks.setChecked(self._peaks_bright)
        self._chk_peaks.toggled.connect(self._peaks_changed)
        bar.addWidget(self._chk_peaks)
        # Sample tilt (D48): almost every sample sits at a slight slope that
        # dominates the contrast; levelling is display only (shared with replay).
        self._chk_plane = QCheckBox("Plane level")
        self._chk_plane.setToolTip(
            "Subtract the fitted sample tilt from the displayed Z/Err (display "
            "only; data and recordings stay raw).  Same option as replay.")
        self._chk_plane.setChecked(self._settings.value("plane_level_on", "false") == "true")
        self._chk_plane.toggled.connect(self._plane_changed)
        bar.addWidget(self._chk_plane)
        self._cmb_rowalign = QComboBox()
        self._cmb_rowalign.addItems(ROW_ALIGN_METHODS)
        self._cmb_rowalign.setCurrentText(
            str(self._settings.value("row_align_method",
                                     ROW_ALIGN_METHODS[0])))
        self._cmb_rowalign.setMaximumWidth(130)
        bar.addWidget(self._cmb_rowalign)
        self._chk_rowalign.toggled.connect(self._row_align_changed)
        self._cmb_rowalign.currentTextChanged.connect(
            self._row_align_changed)

        # Up/down calibration (D64; formerly "Drift corr"): places the down sweeps in the up
        # sweep's frame.  Never moves the tip; real drift tracking is G-ST2 (D63).
        self._chk_updown = QCheckBox("Up/down calibration")
        self._chk_updown.setChecked(self._updown_on)
        self._chk_updown.setToolTip(
            "On: down-sweep lines are placed into the up sweep's frame by the X/Y values "
            "(the repeatable scanner distortion between the two Y directions).  Recorded "
            "with every recording; replay and the drift tools use the same value.  Off: "
            "down sweeps are shown unplaced.  The tip never moves.")
        self._chk_updown.toggled.connect(self._set_drift)
        bar.addWidget(self._chk_updown)
        bar.addWidget(QLabel("X:"))
        self._sb_drift_x = QSpinBox()
        self._sb_drift_x.setRange(-128, 128)
        self._sb_drift_x.setValue(self._drift_dx)
        self._sb_drift_x.setToolTip(
            "Up/down calibration, fast axis: down-sweep content moves this many columns "
            "to sit on the up sweep; vacated edge columns stay empty.  Compare Sweeps "
            "shows the recommended value")
        bar.addWidget(self._sb_drift_x)
        bar.addWidget(QLabel("Y:"))
        self._sb_drift_y = QSpinBox()
        self._sb_drift_y.setRange(-128, 128)
        self._sb_drift_y.setValue(self._drift_dy)
        self._sb_drift_y.setToolTip(
            "Up/down calibration, slow axis: down-sweep content moves this many rows "
            "to sit on the up sweep")
        bar.addWidget(self._sb_drift_y)
        for sb in (self._sb_drift_x, self._sb_drift_y):
            sb.valueChanged.connect(self._set_drift)

        # D76: how cross-hatch odd frames are placed (one setting for live, replay and exports:
        # reconstruct.XHATCH_ODD).  The 90-degree turn matched the X-fast frames on the
        # 2026-11-12 bench data; whether a further mirror is needed is open (rotation study).
        bar.addWidget(QLabel("Cross-hatch odd:"))
        self._cmb_xodd = QComboBox()
        for mode in reconstruct.XHATCH_ODD_MODES:
            self._cmb_xodd.addItem(reconstruct.XHATCH_ODD_LABELS[mode], mode)
        saved = str(self._settings.value("xhatch_odd_mode", reconstruct.XHATCH_ODD["mode"]))
        try:
            reconstruct.set_xhatch_odd_mode(saved)           # old names (turn, ...) map over
        except ValueError:
            pass
        self._cmb_xodd.setCurrentIndex(self._cmb_xodd.findData(reconstruct.XHATCH_ODD["mode"]))
        self._cmb_xodd.setToolTip(
            "How cross-hatch odd (Y-fast) frames are placed so both parities render the same "
            "morphology (D76): the image as acquired turned 0/90/180/270° clockwise, each with "
            "or without a left-right mirror.  0° + mirror (default) matched the X-fast frames on "
            "the 2026-11-12 bench data; 180° tied.  90° + mirror is the commanded transpose (did "
            "not match).  Live: applies from the next line.  Replay and exports use the same "
            "setting.")
        self._cmb_xodd.currentIndexChanged.connect(self._xodd_changed)
        bar.addWidget(self._cmb_xodd)

        self._btn_snaps = QPushButton("Compare Sweeps")
        self._btn_snaps.setMaximumWidth(110)
        self._btn_snaps.setToolTip(
            "Open a window that freezes the Err image at the end of each "
            "up sweep and each down sweep, with a recommended drift-corr "
            "X/Y computed every cycle")
        self._btn_snaps.clicked.connect(self._show_snap_window)
        bar.addWidget(self._btn_snaps)

        self._btn_save = QPushButton("Save frame")
        self._btn_save.setMaximumWidth(80)
        self._btn_save.clicked.connect(self._do_save)
        bar.addWidget(self._btn_save)

        root.addLayout(bar)

        # ---- 2x2 grid + histograms + 1D plot --------------------------------
        glw = pg.GraphicsLayoutWidget()
        root.addWidget(glw, stretch=1)

        cm = pg.colormap.get('CET-L1')

        def _img_view(row, col):
            vb = glw.addViewBox(row=row, col=col)
            vb.setAspectLocked(True)
            vb.invertY(True)
            img = pg.ImageItem()
            # Row-major: array rows (scan lines) render horizontally, the
            # fast axis along screen-X.  pyqtgraph's col-major default drew
            # the raster TRANSPOSED (lines as vertical stripes), so pixel/
            # line changes looked like height changes (bench 2026-07-15).
            img.setOpts(axisOrder='row-major')
            img.setColorMap(cm)
            vb.addItem(img)
            return vb, img

        # Z and Err panels SIDE BY SIDE (horizontal) to use the wide screen
        # instead of stacking vertically with big empty margins (operator
        # 2026-07-15): Z img | Z hist | Err img | Err hist, all in row 0.
        self._vb_zt, self._img_zt = _img_view(0, 0)
        self._hist_z = pg.HistogramLUTItem()
        glw.addItem(self._hist_z, row=0, col=1)
        self._hist_z.setImageItem(self._img_zt)
        self._hist_z.gradient.loadPreset("viridis")

        self._vb_et, self._img_et = _img_view(0, 2)
        self._hist_e = pg.HistogramLUTItem()
        glw.addItem(self._hist_e, row=0, col=3)
        self._hist_e.setImageItem(self._img_et)
        self._hist_e.gradient.loadPreset("viridis")

        # Retrace twins are OFF-SCREEN now — they were near-duplicates of
        # the trace images (bench request 2026-07-15).  The buffers still
        # update every line and 'Save frame' still writes them to disk, so
        # no data is lost; they're just not displayed.
        self._img_zr = pg.ImageItem()
        self._img_zr.setOpts(axisOrder='row-major')
        self._img_er = pg.ImageItem()
        self._img_er.setOpts(axisOrder='row-major')

        # Mirror one histogram's levels+LUT to its retrace twin.
        self._hist_z.sigLevelsChanged.connect(self._mirror_z)
        self._hist_z.sigLookupTableChanged.connect(self._mirror_z)
        self._hist_e.sigLevelsChanged.connect(self._mirror_e)
        self._hist_e.sigLookupTableChanged.connect(self._mirror_e)

        # Grabbing a level triangle switches to "No tracking" — otherwise
        # Auto/cycle re-levels seconds later and yanks the handles back
        # ("the triangles won't drag", bench 2026-07-31).  pyqtgraph 0.14
        # has no sigRegionChangeStarted, so distinguish user drags from
        # the auto-leveler's programmatic setLevels via the region/line
        # `moving` flags, which are True only during a mouse drag.
        self._hist_z.region.sigRegionChanged.connect(
            lambda r: self._user_grabbed_levels(r))
        self._hist_e.region.sigRegionChanged.connect(
            lambda r: self._user_grabbed_levels(r))

        # Z-trace 1D plot (latest line)
        self._plt_line = glw.addPlot(row=1, col=0, colspan=4)
        self._plt_line.setLabel('bottom', 'X', units='nm')
        self._plt_line.setLabel('left', 'Z', units='LSB')
        self._plt_line.setMaximumHeight(140)
        self._curve = self._plt_line.plot(pen=pg.mkPen('y', width=1))

        self._apply_physical_rects()
        self._push_all_images(auto=True)

        # Right-click anywhere in the Z viewboxes recenters the scan.
        glw.scene().sigMouseClicked.connect(self._on_scene_clicked)

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def set_scan_geometry(self, scan_size_nm: float,
                          xo_nm: float, yo_nm: float):
        self._scan_size_nm = scan_size_nm
        self._xo_nm = xo_nm
        self._yo_nm = yo_nm

    def set_scan_transform(self, cos_q15, sin_q15, swap_first):
        """The running scan's transform, set at every RUN (D69): the rotation the firmware is
        sent (SROT, Q15) and whether it transposes cross-hatch odd frames before rotating
        (FW >= 5.8, cap XORD).  Every argument is required: the panels and the right-click
        recenter are only right if this matches what the firmware runs."""
        self._rot_q = (int(cos_q15), int(sin_q15))
        self._swap_first = bool(swap_first)
        self._lbl_desc.setText(self._desc_text())

    def auto_range(self):
        """Fit both image viewboxes to their content ('View All')."""
        for vb in (self._vb_zt, self._vb_et):
            vb.autoRange(padding=0.02)

    def _apply_physical_rects(self):
        """Map each image buffer onto physically-true coordinates so the
        locked aspect renders a nm equally in X and Y (no stretching).
        Units are line-heights: the frame is pixels_per_line lines tall and
        exactly as wide (the firmware scans a square, dy = dx/pixelsPerLine),
        so the half-line-resolution image spans (2*half) wide x H tall."""
        # With Y-folding, one frame = H rows covering the same physical span
        # as the half-line's `_half` columns -> square pixels (H == px/2).
        # D69: the panels show the observer-frame image, whose side is _obs_side scan sizes
        # (1 for quarter turns, the rotated square's bounding box otherwise), centred on the
        # scan centre: the view keeps one coordinate system whatever the rotation.
        f = self._obs_side
        w, h = float(self._half), float(self._H)
        rect = pg.QtCore.QRectF(w * (1 - f) / 2, h * (1 - f) / 2, w * f, h * f)
        for img in (self._img_zt, self._img_zr, self._img_et, self._img_er):
            img.setRect(rect)

    def resize_buffers(self, image_height: int, pixels_per_line: int):
        self._H    = image_height
        self._half = pixels_per_line // 2
        self._bind_fold()
        self._pass_parity = False
        self._apply_physical_rects()
        self._push_all_images(auto=False)
        self.auto_range()   # buffers/rects changed — refit the view

    def _bind_fold(self):
        """(Re)create the shared fold for the current geometry and alias its
        buffers (pipeline v2, reconstruct.LiveFold)."""
        self._fold = reconstruct.LiveFold(self._H, self._half, *self._updown_eff())
        f = self._fold
        self._z_trace, self._z_retrace = f.z_trace, f.z_retrace
        self._e_trace, self._e_retrace = f.e_trace, f.e_retrace
        self._painted, self._paint_seq = f.painted, f.paint_seq
        self._paint_counter = f.paint_counter

    @property
    def _last_raw_row(self):
        return self._fold.last_raw_row

    def clear(self):
        self._fold.reset()
        self._ext_mode, self._ext_frame = False, None
        self._repaint_timer.stop()
        self._push_all_images(auto=False)

    def set_external_images(self, z_img, e_img, frame=None, span=None):
        """Show images built elsewhere (non-raster scan paths, reconstruct.LiveGrid) in the same
        panels, levels and display options.  Shape must be (H, half); unvisited cells (NaN) are
        drawn at the image median so they neither stretch the levels nor read as features.
        frame: the grid's frame number (LiveGrid.frame); Auto/cycle levels when it changes, as
        the raster levels at each completed Y cycle (A13).  Without it Auto/cycle levels on the
        first image after clear() only.  Continuous levels at most every 0.5 s in both cases.
        span: image width / scan size (LiveGrid.extent / spec.scan_size; default 1), for the
        right-click recenter.  The grid is in the stage frame (positions already rotated), so
        the recenter applies no rotation here."""
        def fill(a):
            a = np.asarray(a, np.float32)
            fin = np.isfinite(a)
            return np.where(fin, a, np.median(a[fin]) if fin.any() else 0.0).astype(np.float32)
        z, e = fill(z_img), fill(e_img)
        if z.shape != self._z_trace.shape:
            return False
        first = not self._ext_mode
        self._ext_mode = True
        self._ext_span = float(span) if span else 1.0
        self._z_trace[:] = z; self._z_retrace[:] = z
        self._e_trace[:] = e; self._e_retrace[:] = e
        self._painted[:] = np.isfinite(np.asarray(z_img, np.float32)).any(axis=1)
        self._push_all_images(auto=False)
        # Level tracking, same modes as the raster (A13): the raster's only caller of
        # _do_autolevel is update_line, which the grid view never runs.
        if self._rb_lvl_cycle.isChecked():
            new_cycle = first if frame is None else (frame != self._ext_frame)
            if new_cycle:
                self._do_autolevel()
        elif self._rb_lvl_cont.isChecked():
            now = time.monotonic()
            if now - self._last_ext_autolevel > 0.5:
                self._last_ext_autolevel = now
                self._do_autolevel()          # whole image: "recent rows" means nothing here
        self._ext_frame = frame
        return True

    @Slot(int, object, object)
    def update_line(self, line_number: int,
                     z_arr: np.ndarray, err_arr: np.ndarray, crc_ok: bool = True,
                     flags=None):
        # A7: a line whose 'V' CRC failed is never painted (its line number and samples are
        # untrusted) and does not advance the fold.  Torn lines (CRC good) paint normally.
        # lineReady carries no CRC flag, so callers that have the LineRecord pass rec.crc_ok
        # (None = no CRC, FW <= 5.6 'L' frames, paints).
        if crc_ok is False:
            return
        self._ext_mode = False
        # Y FOLD (shared: reconstruct.LiveFold): one line-counter cycle
        # (0..2H-1) is one Y triangle; lines 0..H-1 are the UP sweep, H..2H-1
        # the DOWN sweep folded back over the same rows (D9 naming).
        ev = self._fold.peek(line_number)
        # Snapshot the Err frame at the sweep boundaries BEFORE this line is
        # painted (the buffer still holds the just-completed sweep) and before
        # any autolevel, so each panel shows exactly what was on screen.
        if self._snap_win is not None and self._snap_win.isVisible():
            if ev["half_done"]:
                self._take_snapshot("up")
            if ev["wrapped"]:
                self._take_snapshot("down")
        if ev["wrapped"] and self._rb_lvl_cycle.isChecked():
            # cycle wrapped: one full up+down Y triangle completed
            self._do_autolevel()
        self._fold.drift_dx, self._fold.drift_dy = self._updown_eff()
        # A10: 'V' header flags (bit0 = cross-hatch transposed frame); None for 'L' lines
        res = self._fold.add_line(line_number, z_arr, err_arr, flags=flags or 0)
        self._paint_counter = self._fold.paint_counter
        if not res["painted"]:
            return  # short/garbled frame, or drift-shifted row off the frame
        half = self._half

        # Continuous level tracking: re-level when selected — but at most
        # ~2 Hz.  _do_autolevel row-aligns both channels (H polyfits each)
        # since the displayed-data fix; per-line at scan line rates that
        # saturated the GUI thread (freeze: Continuous + Row align + CC,
        # 2026-07-31).
        if self._rb_lvl_cont.isChecked():
            now = time.monotonic()
            if now - getattr(self, "_last_autolevel", 0.0) > 0.5:
                self._last_autolevel = now
                self._do_autolevel(recent=True)

        # 1D Z-trace of the most recent line, x-axis in nm: drawn with the
        # image repaints (setData per line was ~8 % of the GUI at 195 lines/s).
        self._last_line_z = np.asarray(z_arr[:half], np.float32)

        # Full-image repaints are rate-limited (A9); the buffers above always
        # update, so no data is skipped and the next repaint catches up.
        self._request_repaint()

    # -------------------------------------------------------------------------
    # Internal
    # -------------------------------------------------------------------------

    def _set_drift(self, *_):
        self._drift_dx = self._sb_drift_x.value()
        self._drift_dy = self._sb_drift_y.value()
        self._updown_on = self._chk_updown.isChecked()
        self._updown_set_at = datetime.now().isoformat(timespec="seconds")
        self._settings.setValue("drift_corr_x", self._drift_dx)
        self._settings.setValue("drift_corr_y", self._drift_dy)
        self._settings.setValue("updown_cal_on", "true" if self._updown_on else "false")
        self._settings.setValue("updown_cal_set_at", self._updown_set_at)
        self.updownChanged.emit(self.updown_cal())

    def _updown_eff(self):
        """(dx, dy) actually applied: the calibration, or (0, 0) when switched off."""
        if not getattr(self, "_updown_on", True):
            return 0, 0
        return getattr(self, "_drift_dx", 0), getattr(self, "_drift_dy", 0)

    def updown_cal(self):
        """The up/down calibration block recorded with a recording (D64)."""
        return reconstruct.updown_cal_block(self._drift_dx, self._drift_dy,
                                            on=getattr(self, "_updown_on", True),
                                            set_at=getattr(self, "_updown_set_at", None))

    def _show_snap_window(self):
        if self._snap_win is None:
            self._snap_win = SweepSnapshotWindow()
        self._snap_win.show()
        self._snap_win.raise_()

    def _take_snapshot(self, key):
        # The residual is measured in the scan frame (where the calibration acts); the window
        # shows what the main panels show, the observer frame (D69).
        arr = np.array(self._e_disp(self._e_trace), copy=True)
        self._snap_win.take(
            key, observer.to_observer(arr, self._orientation()),
            self._hist_e.getLevels(),
            self._hist_e.gradient.getLookupTable(512))
        # Once per cycle (at the down capture, the line-counter wrap) compute
        # the residual shift between the two corrected panels; the
        # recommendation is absolute: current spin values + residual, so
        # "dialed in" reads back your own settings.
        transposed = bool(self._fold.transposed)
        if key == "up":
            self._snap_up, self._snap_up_t = arr, transposed
        elif (getattr(self, "_snap_up", None) is not None
                and self._snap_up.shape == arr.shape
                and getattr(self, "_snap_up_t", None) == transposed):
            dx, dy, r = _sweep_residual(self._snap_up, arr)
            if transposed:
                # Audit 2026-11-05: a cross-hatch odd frame sits in the buffer in physical axes
                # (reconstruct.odd_to_physical, D76), but LiveFold applies the calibration in the
                # frame's own fast/slow axes, so the measured shift maps back first.
                dx, dy = reconstruct.odd_shift_to_frame(dx, dy)
            ex, ey = self._updown_eff()
            self._snap_win.set_recommendation(ex + dx, ey + dy, r,
                                              "Y-fast" if transposed else "X-fast")

    def _row_align_changed(self, *_):
        self._settings.setValue(
            "row_align_on",
            "true" if self._chk_rowalign.isChecked() else "false")
        self._settings.setValue(
            "row_align_method", self._cmb_rowalign.currentText())
        self._push_all_images(auto=True)

    def _xodd_changed(self, *_):
        mode = self._cmb_xodd.currentData()
        reconstruct.set_xhatch_odd_mode(mode)
        self._settings.setValue("xhatch_odd_mode", mode)
        self._obs_desc = None                    # relabel on the next repaint
        print(f"[RASTER] cross-hatch odd frames: {mode} (D76)")

    def _peaks_changed(self, on):
        self._peaks_bright = bool(on)
        self._settings.setValue("peaks_bright", "true" if on else "false")
        self._lbl_desc.setText(self._desc_text())
        self._push_all_images(auto=True)
        self._do_autolevel()

    def row_align_params(self):
        """(enabled, method) — read by the superscan build in main.py."""
        return (self._chk_rowalign.isChecked(),
                self._cmb_rowalign.currentText())

    def _plane_changed(self, on):
        self._settings.setValue("plane_level_on", "true" if on else "false")
        self._push_all_images(auto=False)

    def _plane(self, arr):
        """Plane-level the displayed array over the rows painted so far (unpainted rows are
        allocation zeros and would skew the fit)."""
        if not self._chk_plane.isChecked():
            return arr
        a = np.array(arr, np.float32)
        painted = getattr(self, "_painted", None)
        if painted is not None and painted.any() and not painted.all():
            a[~painted] = np.nan
            out = reconstruct.plane_level(a)
            return np.where(painted[:, None], out, 0.0).astype(np.float32)
        return reconstruct.plane_level(a)

    def _align(self, a):
        """Row align along the scan line that wrote each pixel (D75): mid cross-hatch the buffer
        holds both parities, and levelling it all along the painting parity left the previous
        frame's line offsets as 90-degree stripes (bench 2026-11-12).  Position grids
        (non-raster paths) are levelled along rows."""
        method = self._cmb_rowalign.currentText()
        if self._ext_mode:
            return reconstruct.align_lines(a, method, False)
        return reconstruct.align_lines_mixed(a, method, self._fold.pix_t)

    def _z_disp(self, arr):
        arr = self._plane(self._z_display(arr))
        if self._chk_rowalign.isChecked():
            return self._align(arr)
        return arr

    def _e_disp(self, arr):
        a = self._plane(self._e_display(arr))
        if self._chk_rowalign.isChecked():
            a = self._align(a)
        return a

    # Repaint budget (A9).  Plane level (two plane fits per repaint), Row align
    # (H degree-5 polyfits per channel) and the linearized-current view (exp
    # over the frame) cost milliseconds per repaint at 256 px; per line at the
    # firmware's ~195 lines/s Plane level alone saturated the GUI thread.  So
    # repaints cap at 10 Hz with any of them on, 30 Hz without (the screen
    # gains nothing from more), and never take more than ~20 % of the GUI
    # thread whatever the image size: the next one waits 4x the last one's cost.
    REPAINT_MIN_S = 1 / 30
    REPAINT_MIN_S_COSTLY = 0.1
    REPAINT_DUTY = 0.2

    def _costly_display(self):
        return (self._chk_plane.isChecked() or self._chk_rowalign.isChecked()
                or self._lin_mode)

    def _request_repaint(self):
        """Repaint now if the budget allows, else make sure a deferred repaint is pending (so
        the last lines of a scan always reach the screen)."""
        now = time.monotonic()
        if now >= self._next_repaint:
            self._repaint_timer.stop()
            self._repaint_now()
        elif not self._repaint_timer.isActive():
            self._repaint_timer.start(max(1, int(math.ceil((self._next_repaint - now) * 1000))))

    def _repaint_now(self):
        t0 = time.monotonic()
        self._push_all_images(auto=False)
        z = getattr(self, "_last_line_z", None)
        if z is not None:
            self._curve.setData(np.linspace(0.0, self._scan_size_nm, len(z)), self._z_display(z))
            self._last_line_z = None
            # the latest line runs along the frame's fast axis: commanded Y on cross-hatch odd
            # frames (shown along X since the D76 turn)
            axis = (f"odd frame fast axis ({reconstruct.XHATCH_ODD_LABELS[reconstruct.XHATCH_ODD['mode']]})"
                    if self._fold.transposed else "X (fast axis)")
            if getattr(self, "_line_axis", None) != axis:
                self._line_axis = axis
                self._plt_line.setLabel('bottom', axis, units='nm')
        t1 = time.monotonic()
        gap = self.REPAINT_MIN_S_COSTLY if self._costly_display() else self.REPAINT_MIN_S
        self._last_repaint = t0
        self._next_repaint = t0 + max(gap, (t1 - t0) / self.REPAINT_DUTY)

    def _push_all_images(self, auto: bool):
        # Corrections in the scan frame (display convention, plane, row align along the scan
        # lines), then the observer frame as the last step before the screen (D69).
        o = self._orientation()
        side = observer.side_factor(o)
        if side != self._obs_side:
            self._obs_side = side
            self._apply_physical_rects()
        if getattr(self, "_obs_desc", None) != (o.cos_q15, o.sin_q15, o.transposed, o.in_dac_frame):
            self._obs_desc = (o.cos_q15, o.sin_q15, o.transposed, o.in_dac_frame)
            self._lbl_desc.setText(self._desc_text())
        def obs(a):
            return observer.to_observer(a, o)
        self._img_zt.setImage(obs(self._z_disp(self._z_trace)), autoLevels=auto)
        self._img_zr.setImage(obs(self._z_display(self._z_retrace)), autoLevels=auto)
        self._img_et.setImage(obs(self._e_disp(self._e_trace)), autoLevels=auto)
        self._img_er.setImage(obs(self._e_display(self._e_retrace)), autoLevels=auto)

    def _user_grabbed_levels(self, region):
        """A histogram level triangle is being dragged by the mouse: go
        manual so the auto-leveler stops fighting the user's hands.
        `moving` is True only during mouse drags — programmatic
        setLevels (the auto-leveler) never sets it."""
        dragging = getattr(region, "moving", False) or any(
            getattr(ln, "moving", False)
            for ln in getattr(region, "lines", ()))
        if dragging and not self._rb_lvl_off.isChecked():
            self._rb_lvl_off.setChecked(True)
            print("[RASTER] histogram handle grabbed - level tracking off")

    def _on_lvl_mode_changed(self, manual: bool):
        """No-tracking mode: freeze histogram view ranges so zoom sticks;
        auto modes: give the ranges back to pyqtgraph."""
        for hist in (self._hist_z, self._hist_e):
            try:
                if manual:
                    hist.vb.disableAutoRange()
                else:
                    hist.vb.enableAutoRange()
            except Exception:
                pass  # pyqtgraph internals moved; never break the raster

    def _mirror_z(self):
        lo, hi = self._hist_z.getLevels()
        self._img_zr.setLevels((lo, hi))
        self._img_zr.setLookupTable(self._hist_z.gradient.getLookupTable(512))

    def _mirror_e(self):
        lo, hi = self._hist_e.getLevels()
        self._img_er.setLevels((lo, hi))
        self._img_er.setLookupTable(self._hist_e.gradient.getLookupTable(512))

    def _on_scene_clicked(self, ev):
        if ev.button() != 2:  # right button only
            return
        sp = ev.scenePos()
        for vb, is_z in ((self._vb_zt, True),):
            if not vb.sceneBoundingRect().contains(sp):
                continue
            pt = vb.mapSceneToView(sp)
            self.scanOffsetRequested.emit(*self.view_to_offset(pt.x(), pt.y()))
            return

    def view_to_offset(self, px, py):
        """Image view coordinates -> new scan offsets (nm), centred on the clicked point.
        View coords: the scan square is (0, 0, half, H) (_apply_physical_rects), centred on the
        scan centre.  CR6 (2026-10-25): X divided by 2*half (the pre-fold width), so a
        right-click recentred X up to a quarter scan short.
        D69: the panels show the observer frame (the scan rotation and cross-hatch transpose
        already undone), and the firmware adds XOFS/YOFS in the DAC frame, so a click maps to a
        DAC displacement with no rotation; only the DAC -> observer hardware map is inverted
        (identity until the bench check).  The non-raster grid spans _ext_span scan sizes."""
        fx, fy = observer.dac_offset(px / self._half - 0.5, py / self._H - 0.5)
        size = self._scan_size_nm * (self._ext_span if self._ext_mode else 1.0)
        return (self._xo_nm + fx * size, self._yo_nm + fy * size)

    # -------------------------------------------------------------------------
    # Buttons
    # -------------------------------------------------------------------------

    def _do_autolevel(self, recent=False):
        # Level on exactly what the images DISPLAY (row-align included).
        # Leveling the raw buffer while the view showed row-aligned data
        # put the window tens of thousands of counts off the visible
        # histogram whenever CC held Z at a big DC value (bench bug,
        # 2026-07-31).  Also skip rows not yet painted this scan — their
        # allocation zeros drag the percentiles toward 0.
        zd = self._z_disp(self._z_trace)
        ed = self._e_disp(self._e_trace)
        painted = getattr(self, "_painted", None)
        # Continuous mode levels on the most RECENT quarter of painted
        # rows: with CC tracking drift, old rows sit hundreds of counts
        # away, and a full-frame percentile spans the drift ramp — the
        # live rows then all clip to one end (solid-yellow Z map, bench
        # 2026-07-31).
        if recent and painted is not None and painted.any():
            seq = self._paint_seq
            thr = np.percentile(seq[painted], 75)
            mask = painted & (seq >= thr)
            if mask.sum() >= 4:
                painted = mask
        if painted is not None and painted.any() and not painted.all():
            zd, ed = zd[painted], ed[painted]
        if not (np.isfinite(zd).any() and np.isfinite(ed).any()):
            return
        lo_z, hi_z = np.nanpercentile(zd, [2, 98])     # NaN: calibration edge columns (D64)
        lo_e, hi_e = np.nanpercentile(ed, [2, 98])
        self._hist_z.setLevels(float(lo_z), float(hi_z))
        self._hist_e.setLevels(float(lo_e), float(hi_e))

    def _do_save(self):
        # Convention, always: frames go to today's centralized data folder.
        # (Operator decision 2026-07-26 — no folder picking; the sticky
        # QSettings target is how the stray 'Saved' folder happened.)
        folder = data_paths.day_dir()

        ts   = datetime.now().strftime("%Y%m%d_%H%M%S") + session_journal.tag()
        base = self._settings.value("save/basename", "scan", type=str)

        # TIFFs: stored values in the observer frame, the geometry the panels show (D69); the
        # orientation that was applied goes next to them.  The .bin below stays the raw fold
        # buffer (scan frame), as its name says.
        o = self._orientation()
        meta = {"orientation": observer.describe(o), "observer": o.as_dict(),
                "scan_size_nm": self._scan_size_nm * (self._ext_span if self._ext_mode else 1.0),
                "image_span_nm": (self._scan_size_nm * (self._ext_span if self._ext_mode else 1.0)
                                  * observer.side_factor(o)),
                "x_offset_nm": self._xo_nm, "y_offset_nm": self._yo_nm,
                "updown_cal": self.updown_cal()}
        for name, buf in (("z_trace", self._z_trace), ("z_retrace", self._z_retrace),
                          ("err_trace", self._e_trace), ("err_retrace", self._e_retrace)):
            tifffile.imwrite(f"{folder}/{base}_{name}_{ts}.tiff",
                             observer.to_observer(buf, o), metadata=meta)
        import json
        with open(f"{folder}/{base}_orientation_{ts}.json", "w") as fh:
            json.dump(meta, fh, indent=1, default=str)

        # Raw binary: per row, uint16 line + int32 z[W] + int32 err[W] (trace).
        with open(f"{folder}/{base}_raw_{ts}.bin", 'wb') as fh:
            for row in range(self._H):
                fh.write(row.to_bytes(2, 'little'))
                self._z_trace[row].astype('<f4').tofile(fh)
                self._e_trace[row].astype('<f4').tofile(fh)

        print(f"[LiveRaster] saved to {folder}/{base}_*_{ts}.*")
