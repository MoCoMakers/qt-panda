from PySide6 import QtWidgets, QtCore
import numpy as np
import pyqtgraph as pg
import pyqtgraph.exporters
from math import log10


class PlotFrame(QtWidgets.QWidget):

    levelsChanged = QtCore.Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)

        # --------------------------
        # Layout
        # --------------------------
        self.layout = QtWidgets.QHBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)

        # --------------------------
        # Graphics View
        # --------------------------
        self.graphics = pg.GraphicsLayoutWidget()
        self.graphics.setBackground("w")

        self.graphics.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding
        )

        self.layout.addWidget(self.graphics, 1)


        # --------------------------
        # Plot elements
        # --------------------------
        self.plot_item = None
        self.curve = None
        self.image_item = None
        self.bars = None
        self.arrow = None
        self.marker = None
        self.marker_text = None
        self._extra_curves = {}
        self.region = None
        self.region_plot = None
        self.region_curve = None

    # --------------------------
    # Line Plot
    # --------------------------

    def add_plot(self, label=None, xlabel=None, ylabel=None, pen=None):

        self.plot_item = self.graphics.addPlot()

        if xlabel:
            self.plot_item.setLabel('bottom', xlabel)

        if ylabel:
            self.plot_item.setLabel('left', ylabel)

        #self.plot_item.getAxis('bottom').setHeight(80)

        if label:
            self.plot_item.addLegend()

        if pen is None:
            pen = pg.mkPen(width=2)

        self.curve = self.plot_item.plot(
            [0, 1],
            [0, 0],
            name=label,
            pen=pen
        )

        self.plot_item.setMouseEnabled(x=False, y=False)
        self.plot_item.enableAutoRange()

    # --------------------------
    # Histogram Plot
    # --------------------------

    def add_histogram(self, label=None, xlabel=None, ylabel=None, brush=None):

        self.plot_item = self.graphics.addPlot()

        if xlabel:
            self.plot_item.setLabel('bottom', xlabel)

        if ylabel:
            self.plot_item.setLabel('left', ylabel)

        if label:
            self.plot_item.setTitle(label)

        if brush is None:
            brush = (80, 140, 255, 200)

        # Bars: filled in live via update_histogram()
        self.bars = pg.BarGraphItem(
            x=[0], height=[0], width=1.0, brush=brush
        )
        self.plot_item.addItem(self.bars)

        # Arrow marking the bin the most recent sample landed in.
        # angle=-90 -> tip points straight down onto the bar top.
        self.arrow = pg.ArrowItem(
            angle=-90, tipAngle=45, headLen=18,
            pen=pg.mkPen('r'), brush='r'
        )
        self.arrow.setVisible(False)
        self.plot_item.addItem(self.arrow)

        self.plot_item.setMouseEnabled(x=False, y=False)
        self.plot_item.enableAutoRange()

    def update_histogram(self, centers, counts, current_index=None):

        if self.bars is None:
            return

        if len(centers) == 0:
            # Explicit clear: zero the bars and hide the arrow.  Returning
            # early here silently kept stale bars on screen after the
            # Stability tab's Clear (bench 2026-07-15).
            self.bars.setOpts(x=[0], height=[0], width=1.0)
            if self.arrow is not None:
                self.arrow.setVisible(False)
            return

        width = (centers[1] - centers[0]) if len(centers) > 1 else 1.0

        self.bars.setOpts(x=centers, height=counts, width=width * 0.9)

        # Position the "currently growing bar" arrow
        if (self.arrow is not None and
                current_index is not None and
                0 <= current_index < len(counts)):

            peak = max(counts) if len(counts) else 0
            headroom = max(peak * 0.06, 1)

            self.arrow.setPos(
                centers[current_index],
                counts[current_index] + headroom
            )
            self.arrow.setVisible(True)
        elif self.arrow is not None:
            self.arrow.setVisible(False)

    # --------------------------
    # Log-log / multi-curve helpers (Fourier Analysis tab)
    # --------------------------

    def set_log_mode(self, x=False, y=False):
        # Remember the log state: manually-added items (mark_point's scatter /
        # text) are not auto-transformed the way the primary PlotDataItem is,
        # so they must be log10'd explicitly to land on the curve.
        self._log_x, self._log_y = x, y
        if self.plot_item is not None:
            self.plot_item.setLogMode(x=x, y=y)

    def disable_si_prefix(self):
        """Turn off pyqtgraph's auto-SI prefix on both axes.  With no units
        set, the auto-scaler rescales tick values and appends '(x1e+09)' to
        the axis label, which is wrong on log axes (Allan tau axis showed
        nanoseconds-style scaling for a range that is actually seconds)."""
        if self.plot_item is None:
            return
        for name in ("bottom", "left"):
            self.plot_item.getAxis(name).enableAutoSIPrefix(False)

    def mark_point(self, x, y, text=None, color='r'):
        """Draw (or move) a single marker + optional text label.

        On log-mode axes the added ScatterPlotItem / TextItem are NOT
        auto-transformed like the primary PlotDataItem, so their coords must be
        converted to log10 explicitly — otherwise the marker lands at
        (10**x, 10**y), far off the curve (the Allan 'best dwell' bug)."""
        if self.plot_item is None:
            return
        mx = log10(x) if getattr(self, "_log_x", False) and x > 0 else x
        my = log10(y) if getattr(self, "_log_y", False) and y > 0 else y
        if self.marker is None:
            self.marker = pg.ScatterPlotItem(
                size=10, brush=pg.mkBrush(color), pen=pg.mkPen('k', width=1)
            )
            self.plot_item.addItem(self.marker)
        self.marker.setData([mx], [my])
        if text:
            if self.marker_text is None:
                self.marker_text = pg.TextItem(color=color, anchor=(0, 1))
                self.plot_item.addItem(self.marker_text)
            self.marker_text.setText(text)
            self.marker_text.setPos(mx, my)

    def clear_marker(self):
        if self.marker is not None:
            self.marker.setData([], [])
        if self.marker_text is not None:
            self.marker_text.setText("")

    def add_x_region_selector(self):
        """Add a slim overview strip under the main plot with a draggable
        left/right region (like the histogram level handles on the image
        tabs).  Dragging either edge, or sliding the whole band, sets the
        main plot's visible X range; the strip always shows the full curve.

        Call after add_plot() / set_log_mode().  update_plot() feeds the
        strip and resets the region to the full data span on new data."""
        if self.plot_item is None:
            return

        self.graphics.nextRow()
        self.region_plot = self.graphics.addPlot()
        self.region_plot.setMaximumHeight(60)
        self.region_plot.hideAxis('left')
        self.region_plot.setMouseEnabled(x=False, y=False)
        self.region_plot.getAxis('bottom').enableAutoSIPrefix(False)
        self.region_curve = self.region_plot.plot(
            [], [], pen=pg.mkPen((150, 150, 150), width=1))
        if getattr(self, "_log_x", False) or getattr(self, "_log_y", False):
            self.region_plot.setLogMode(x=self._log_x, y=self._log_y)

        # Region coords live in view space, i.e. log10 units on a log-x
        # plot — the same space setXRange() expects, so no conversion.
        self.region = pg.LinearRegionItem(movable=True)
        self.region.setZValue(10)
        self.region_plot.addItem(self.region, ignoreBounds=True)
        self.region.sigRegionChanged.connect(self._region_changed)

        # Rescale Y to just the selected band, so narrowing the region
        # actually magnifies the features inside it.
        self.plot_item.setAutoVisible(y=True)

    def _region_changed(self):
        if self.region is None or self.plot_item is None:
            return
        lo, hi = self.region.getRegion()
        if hi > lo:
            self.plot_item.setXRange(lo, hi, padding=0)

    def _reset_region(self, x_data):
        """Feed the overview strip and open the region to the full span of
        the new data (view coords, so log10 on a log-x axis)."""
        xs = [x for x in x_data
              if x > 0 or not getattr(self, "_log_x", False)]
        if len(xs) < 2:
            self.region_curve.setData([], [])
            return
        lo, hi = min(xs), max(xs)
        if getattr(self, "_log_x", False):
            lo, hi = log10(lo), log10(hi)
        self.region.setBounds([lo, hi])
        self.region.setRegion([lo, hi])

    def add_extra_curve(self, name, pen=None, label=None):
        """Add an additional named line to the current plot_item, alongside
        the primary curve managed by update_plot() (e.g. reference/guide
        lines). Addressable later via update_extra_curve(name, ...)."""
        if self.plot_item is None:
            return None
        if pen is None:
            pen = pg.mkPen(width=1, style=QtCore.Qt.PenStyle.DashLine)
        curve = self.plot_item.plot([], [], name=label, pen=pen)
        self._extra_curves[name] = curve
        return curve

    def update_extra_curve(self, name, x_data, y_data):
        curve = self._extra_curves.get(name)
        if curve is not None:
            curve.setData(x_data, y_data)

    # --------------------------
    # Image Plot
    # --------------------------

    def add_image(self, image, label = None):

        self.plot_item = self.graphics.addPlot()
        # Square pixels: without this the view stretches the image to the
        # widget's shape, so a 128x128 square scan rendered ~4:1 wide in
        # the superscan popup while the live raster (which locks aspect)
        # stayed square (operator 2026-07-31).  STM frames are square in
        # BOTH pixels and nm, so 1:1 is always correct here.
        self.plot_item.setAspectLocked(True)

        self.image_item = pg.ImageItem(image)

        # Default levels for 16-bit STM data
        self.image_item.setLevels([0, 65535])

        self.plot_item.addItem(self.image_item)

        # --------------------------
        # Histogram / LUT
        # --------------------------
        self.hist_lut = pg.HistogramLUTWidget()
        self.hist_lut.setMinimumWidth(120)

        self.layout.addWidget(self.hist_lut)

        # STM style origin
        self.plot_item.invertY(True)

        self.plot_item.enableAutoRange()

        # Connect histogram
        self.hist_lut.setImageItem(self.image_item)

        # Default colormap
        self.hist_lut.gradient.loadPreset("viridis")

        # Forward histogram level changes
        self.hist_lut.item.sigLevelsChanged.connect(self._hist_levels_changed)

    # --------------------------
    # Histogram Level Callback
    # --------------------------

    def _hist_levels_changed(self):
        if self.image_item is None:
            return

        levels = self.image_item.getLevels()

        if levels is None:
            return

        low, high = levels
        self.levelsChanged.emit(low, high)

    # --------------------------
    # Robust vertical range (opt-in)
    # --------------------------

    def set_robust_y(self, lo_pct=1.0, hi_pct=99.0, ylabel="amp"):
        """Clip the y-axis to [lo_pct, hi_pct] percentiles of each update
        instead of pyqtgraph's min→max auto-range.  Rail/saturation
        excursions otherwise own the scale and flatten the real signal
        into a solid block (the Continuous Scan 'Current (live)' plot,
        bench 2026-07-31).  The axis label gains a '(clipped)' suffix
        whenever samples fall outside the shown range."""
        self._robust_y = (float(lo_pct), float(hi_pct))
        self._robust_ylabel = ylabel
        if self.plot_item is not None:
            self.plot_item.enableAutoRange(x=True, y=False)

    def _apply_robust_y(self, y_data):
        rb = getattr(self, "_robust_y", None)
        if rb is None or self.plot_item is None:
            return
        y = np.asarray(y_data, float)
        y = y[np.isfinite(y)]
        if y.size < 2:
            return
        # IQR outlier fence, not bare percentiles: the bench current
        # stream rails 5-26% of samples, so a 1-99% window still lands ON
        # the rail.  The quartile core is immune up to ~25% outliers.
        q25, q75 = np.percentile(y, (25.0, 75.0))
        iqr = q75 - q25
        if iqr > 0:
            lo = max(float(y.min()), q25 - 3.0 * iqr)
            hi = min(float(y.max()), q75 + 3.0 * iqr)
        else:                              # degenerate: fall back to args
            lo, hi = np.percentile(y, rb)
        if hi <= lo:                       # flat trace: give it breathing room
            lo, hi = lo - 1.0, hi + 1.0
        pad = 0.08 * (hi - lo)
        self.plot_item.setYRange(lo - pad, hi + pad, padding=0)
        # Suffix only for MEANINGFUL clipping (>1% of samples), not the
        # statistical tail every gaussian trace has.
        frac_out = float(((y < lo) | (y > hi)).mean())
        lbl = self._robust_ylabel + (" (clipped)" if frac_out > 0.01 else "")
        if lbl != getattr(self, "_robust_lbl_last", None):
            self._robust_lbl_last = lbl
            self.plot_item.setLabel('left', lbl)

    # --------------------------
    # Update Line Plot
    # --------------------------

    def update_plot(self, x_data, y_data):

        if self.curve is not None:
            self.curve.setData(x_data, y_data)
            self._apply_robust_y(y_data)

        if self.region is not None:
            self.region_curve.setData(x_data, y_data)
            self._reset_region(x_data)

    # --------------------------
    # Update Image
    # --------------------------

    def update_image(self, image_data, extent=None):

        if self.image_item is None:
            return

        self.image_item.setImage(image_data, autoLevels=False)

        if extent:
            # Convention (audit 2026-11-05): image_data is indexed [x, y] (pyqtgraph's default
            # column-major order: the first axis runs horizontally) and extent is
            # [x_start, x_end, y_start, y_end] in DAC codes.  With invertY the image then
            # matches the red box: DAC X left->right, DAC Y top->bottom.  The old unpacking
            # named the pairs the other way round and callers passed transposed images.
            x_start, x_end, y_start, y_end = extent

            rect = QtCore.QRectF(
                x_start,
                y_start,
                x_end - x_start,
                y_end - y_start
            )

            self.image_item.setRect(rect)

    # --------------------------
    # Set Levels (slider control)
    # --------------------------

    def set_levels(self, low, high):

        if self.image_item is None:
            return

        self.image_item.setLevels([low, high])

    # --------------------------
    # Get Levels
    # --------------------------

    def get_levels(self):

        if self.image_item is None:
            return None

        return self.image_item.getLevels()

    # --------------------------
    # Auto Levels
    # --------------------------

    def auto_levels(self):

        if self.image_item is None:
            return

        self.image_item.setAutoLevels()

    # --------------------------
    # Colormap Control
    # --------------------------

    def set_colormap(self, name):

        try:
            self.hist_lut.gradient.loadPreset(name)
        except Exception:
            print(f"Unknown colormap: {name}")

    # --------------------------
    # Save Image
    # --------------------------

    def save_figure(self, image_path):

        exporter = pyqtgraph.exporters.ImageExporter(
            self.graphics.scene()
        )

        exporter.export(image_path)
