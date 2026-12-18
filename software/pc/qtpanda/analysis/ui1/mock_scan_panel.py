"""C0 / UI1 mockup (pipeline v2): the mode-first "Scan" panel on the real Continuous Scan tab.

Offscreen, no serial port, settings in a scratch ini (never the operator's qtpanda.ini), no
source file modified, no index files written: the panel is inserted at runtime in front of
"Scan geometry".  Two states are rendered: Raster (default, today's scan) and an experimental
path.  Every derived number is computed from scan_paths for the shown settings.

    python analysis/ui1/mock_scan_panel.py         -> analysis/ui1/mock_scan_panel_*.png
    python analysis/ui1/mock_scan_panel.py v2      -> mock_v2_*.png: sidebar ~15% (layout_compact),
                                                       larger live current trace (recorded 200 Hz data)
"""
import os
import sys

# scratch inside the repo (gitignored), never the system temp folder
T = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tests", "_tmp", "ui1")
os.makedirs(T, exist_ok=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.environ.get("WINDIR"):
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))
os.environ["QTPANDA_SETTINGS"] = os.path.join(T, "mock_settings.ini")
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
os.chdir(QT)
sys.path.insert(0, os.path.join(QT, "replay"))
sys.path.insert(0, QT)

import numpy as np
from PySide6 import QtWidgets, QtCore

V2 = len(sys.argv) > 1 and sys.argv[1] == "v2"
app = QtWidgets.QApplication([])
import main as gui
import frame_logger
import reconstruct as R
import scan_paths as S
import sweep_index as SI
import sweep_player as sp

SI.load_or_build = lambda fp, h=None: SI.build_index(fp, h)     # read-only: no index writes

# ---------------------------------------------------------------- the settings shown
SCAN_NM, PPL, RATE_HZ, ISR = 30.0, 512, 10.0, 100000.0
AU_NM = 0.288                     # Au(111) nearest-neighbour spacing (the sample, per the docs)
RES_HZ = 158.7                    # stage resonance (halted holds, Oct 22)
SPP = min(max(int(ISR / (RATE_HZ * PPL)), 1), 4000)            # like updateStepSizes()
SCAN_UNITS = 100000               # position units for the shown scan size (geometry only)


def derived(block, npx=PPL // 2):
    """Numbers for the read-only box, from the path itself."""
    spec = S.Spec.from_dict(block["spec"])
    n, x, y = S.frame_ticks(block, 0)
    nm = SCAN_NM / spec.scan_size
    v = np.hypot(np.diff(x), np.diff(y)) * nm * ISR                  # nm/s per tick
    frame_s = spec.ticks_per_frame / ISR
    m = S.reconstruct(block, 0)
    img, cnt = R.grid_samples(m["x"] - spec.xo, m["y"] - spec.yo, np.ones(m["x"].shape),
                              spec.scan_size, npx)
    cover = (cnt > 0).mean()
    # strongest drive component near the resonance: spectrum of the commanded X
    xs = (x - x.mean()) * nm
    step = max(1, len(xs) // 2 ** 18)
    f = np.fft.rfftfreq(len(xs[::step]), step / ISR)
    a = np.abs(np.fft.rfft(xs[::step]))
    # the strongest commanded-X component within +-10% of the stage resonance
    band = (f > 0.9 * RES_HZ) & (f < 1.1 * RES_HZ)
    fk = f[band][np.argmax(a[band])] if band.any() else float("nan")
    rel = 20 * np.log10(a[band].max() / a[1:].max()) if band.any() else float("nan")
    px_nm = SCAN_NM / npx
    return [("Realised line rate", f"{ISR / (spec.spp * spec.bins):.2f} Hz  (spp {spec.spp})"),
            ("Frame time", f"{frame_s:.1f} s"),
            ("Tip speed", f"median {np.median(v):.0f} nm/s, max {v.max():.0f}"),
            ("Pixel / atom", f"{px_nm * 1000:.0f} pm px  ·  {AU_NM / px_nm:.1f} px per Au atom"),
            ("Coverage", f"{cover * 100:.0f}% of the square visited"),
            ("Drive near 158.7 Hz", f"{fk:.1f} Hz ({(fk / RES_HZ - 1) * 100:+.1f}%) at {rel:.0f} dB "
                                    f"vs the main component")]


spec = S.Spec(spp=SPP, bins=PPL, scan_size=SCAN_UNITS)
STATES = [
    ("raster", S.default_block(spec), "Raster (default)", False),
    ("spiral", S.make_block("spiral_fermat", {"turns": 128, "direction": "out-in", "sense": 1}, spec),
     "Spiral, Fermat  (experimental)", True),
]

# ---------------------------------------------------------------- the real GUI + recorded lines
w = gui.Widget()
w.resize(1880, 1120)
tabs = w.ui.tabWidget
for k in range(tabs.count()):
    if tabs.tabText(k) == "Continuous Scan":
        tabs.setCurrentIndex(k)
w._cs_pixels.setValue(PPL); w._cs_scansize.setValue(SCAN_NM)
raster = w._cs_raster
raster.resize_buffers(PPL // 2, PPL)
try:
    D = sp.DayData("2026-Oct-22")
    i28 = D.numbers.index("#28")
    fp, t_end = D.sweeps[i28][0], D.sweeps[i28][2]["t_end"]
    for t, ln, z, e in frame_logger.read_frames(fp):
        if t > t_end:
            break
        raster.update_line(int(ln), z, e)
    raster.auto_range()
except Exception as ex:                                  # mockup still renders without data
    print("no recorded lines:", ex)

if V2:
    import layout_compact
    print("sidebar rows re-flowed:", layout_compact.compact_sidebar(w.ui))
    amp = next(b for b in w.findChildren(QtWidgets.QGroupBox) if b.title() == "Current (live)")
    amp.setMaximumHeight(330)
    amp.setMinimumWidth(520)
    w._cs_amp.setMinimumHeight(240)
    # the real 200 Hz status stream, the last 12 s before sweep #28 ended
    try:
        import csv
        sess0 = 1792709026.870                     # this session's stream start (file name)
        rows = []
        with open(os.path.join(QT, "..", "..", "..", "TeamUpdate", "data", "2026-Oct-22",
                               "image_stability_1792709026870_s1792709026869.csv")) as f:
            for r in csv.DictReader(f):
                t = sess0 + float(r["elapsed_s"])
                if t_end - 12.0 <= t <= t_end:
                    rows.append((t - t_end, int(r["adc"])))
                elif t > t_end:
                    break
        import stm_control
        xs = np.array([r[0] for r in rows])
        ys = np.array([stm_control.STM_Status.adc_to_amp(r[1]) for r in rows])   # as the GUI plots
        for tm in w.findChildren(QtCore.QTimer):           # the GUI's status tick would redraw
            tm.stop()                                       #   the trace from its empty history
        TRACE = (xs, ys)
        print("current samples plotted:", len(xs))
    except Exception as ex:
        print("no status data:", ex)

geo = next(b for b in w.findChildren(QtWidgets.QGroupBox) if b.title() == "Scan geometry")
row = geo.parentWidget().layout()
for i in range(row.count()):
    it = row.itemAt(i)
    if it.layout() is not None and it.layout().indexOf(geo) >= 0:
        row = it.layout()
        break

GREEN, AMBER = "#2a9d4b", "#b7791f"


def panel(key, block, title, experimental):
    box = QtWidgets.QGroupBox("Scan")
    col = AMBER if experimental else GREEN
    box.setStyleSheet(f"QGroupBox{{font-weight:bold;border:2px solid {col};border-radius:5px;"
                      f"margin-top:7px;padding-top:4px}}QGroupBox::title{{subcontrol-origin:margin;"
                      f"left:6px;padding:0 3px;color:{col}}}")
    box.setFixedWidth(300)
    v = QtWidgets.QVBoxLayout(box); v.setContentsMargins(6, 4, 6, 4); v.setSpacing(3)
    cmb = QtWidgets.QComboBox()
    cmb.addItems(["Raster (default)", "Raster, rotated  (experimental)", "Cross-hatch  (experimental)",
                  "Spiral, Archimedean  (experimental)", "Spiral, Fermat  (experimental)",
                  "Centre-return loops  (experimental)", "Spokes  (experimental)",
                  "Rose / figure-8  (experimental)", "Custom file…  (simulation only)"])
    cmb.setCurrentText(title)
    cmb.setStyleSheet("font-weight:bold")
    v.addWidget(QtWidgets.QLabel("Scan path"))
    v.addWidget(cmb)
    if experimental:
        warn = QtWidgets.QLabel("Needs FW 5.7 (SPTH) · not yet bench-verified (PDMP)")
        warn.setStyleSheet(f"color:{AMBER};font-weight:600")
        v.addWidget(warn)
    form = QtWidgets.QFormLayout(); form.setSpacing(2)
    if key == "raster":
        rot = QtWidgets.QDoubleSpinBox(); rot.setSuffix(" °"); rot.setValue(0.0); rot.setEnabled(False)
        seq = QtWidgets.QComboBox(); seq.addItems(["none", "cross-hatch"]); seq.setEnabled(False)
        form.addRow("Rotation:", rot); form.addRow("Sequence:", seq)
    else:
        p = block["params"]
        t = QtWidgets.QSpinBox(); t.setRange(1, 512); t.setValue(p["turns"])
        d = QtWidgets.QComboBox(); d.addItems(["out", "in", "out-in"]); d.setCurrentText(p["direction"])
        sn = QtWidgets.QComboBox(); sn.addItems(["counter-clockwise", "clockwise"])
        form.addRow("Turns:", t); form.addRow("Direction:", d); form.addRow("Sense:", sn)
    v.addLayout(form)
    v.addWidget(QtWidgets.QLabel("Derived (read-only)"))
    for name, val in derived(block):
        lab = QtWidgets.QLabel(f"<span style='color:#555'>{name}:</span> <b>{val}</b>")
        lab.setTextFormat(QtCore.Qt.RichText); lab.setWordWrap(True)
        v.addWidget(lab)
    return box


def options_strip():
    """C3: display options shared by live view and replay (reconstruct.RunOptions)."""
    box = QtWidgets.QGroupBox("Display (live and replay share these)")
    h = QtWidgets.QHBoxLayout(box); h.setContentsMargins(6, 2, 6, 2)
    for txt, on, exp in (("Peaks bright", True, False), ("Rows: slip-corrected", True, False),
                         ("Drift-registered", False, True), ("Height (Z + current)", False, True),
                         ("Validity colours", False, True), ("Preamp inverse", False, True),
                         ("Lateral correction", False, True), ("Z-drift removal", False, True)):
        c = QtWidgets.QCheckBox(txt + ("  (exp.)" if exp else "")); c.setChecked(on)
        if exp:
            c.setToolTip("experimental: needs v2 frames / bench confirmation")
        h.addWidget(c)
    h.addStretch(1)
    return box


strip = options_strip()
w._cs_raster.parentWidget().layout().insertWidget(0, strip)
for key, block, title, exp in STATES:
    box = panel(key, block, title, exp)
    row.insertWidget(0, box)
    QtWidgets.QApplication.processEvents()
    if V2 and "TRACE" in globals():               # feed last: queued GUI updates redraw it otherwise
        w._cs_amp.update_plot(*TRACE)
        w._cs_amp.plot_item.setXRange(float(TRACE[0].min()), 0.0, padding=0.01)   # y: the GUI robust scale
        QtWidgets.QApplication.processEvents()
        print("trace points at grab:", len(w._cs_amp.curve.getData()[0]))
    out = os.path.join(HERE, (f"mock_v2_{key}.png" if V2 else f"mock_scan_panel_{key}.png"))
    w.grab().save(out)
    print("wrote", out)
    row.removeWidget(box); box.hide(); box.setParent(None); box.deleteLater()
    QtWidgets.QApplication.processEvents()
