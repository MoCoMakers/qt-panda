"""Layout diagnostics on the real platform (window never shown): at a given window size, the
Continuous Scan top-row box geometry (overlaps) and every left-panel control that is clipped by
an ancestor (visible height < natural height), plus the layout minimum of each main tab page.

    python analysis/ui1/diag_layout.py [width height]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "..", "..", "tests", "_tmp", "ui1")
os.makedirs(T, exist_ok=True)
if os.environ.get("MEASURE_OFFSCREEN"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QTPANDA_SETTINGS"] = os.path.join(T, "s_diag.ini")
os.environ["QTPANDA_DATA"] = os.path.join(T, "data")
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
os.chdir(QT)
sys.path.insert(0, QT)

from PySide6 import QtCore, QtWidgets

app = QtWidgets.QApplication([])
import main
main.apply_app_style(app)
W, H = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1707, 880)

w = main.Widget()
for tm in w.findChildren(QtCore.QTimer):
    tm.stop()
w.setMinimumSize(1, 1)       # explicit tiny minimum: let the window go below the layout's
w.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
w.show()
tabs = w.ui.tabWidget


def settle():
    for _ in range(5):
        app.processEvents()


w.resize(W, H)
settle()
print(f"window {w.width()}x{w.height()}  layout minimumSizeHint "
      f"{w.layout().minimumSize().width()}x{w.layout().minimumSize().height()}")
for k in range(tabs.count()):
    pg = tabs.widget(k)
    ms = pg.layout().minimumSize() if pg.layout() else pg.minimumSizeHint()
    print(f"  tab {tabs.tabText(k)!r:24} page min {ms.width()}x{ms.height()}")

# left panel: controls clipped by an ancestor
KINDS = (QtWidgets.QAbstractSpinBox, QtWidgets.QPushButton, QtWidgets.QComboBox,
         QtWidgets.QLineEdit, QtWidgets.QLabel, QtWidgets.QScrollBar)
print("left-panel controls clipped (visible h < natural h):")
for r in (w.ui.tbConfiguration, w.ui.wgtBias):
    for c in r.findChildren(QtWidgets.QWidget):
        if not isinstance(c, KINDS) or not c.isVisibleTo(w):
            continue
        if isinstance(c.parentWidget(), (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)):
            continue
        need = c.sizeHint().height()
        vis = c.visibleRegion().boundingRect().height()
        if vis < need:
            chain = []
            p = c.parentWidget()
            while p is not None and p is not r:
                chain.append(f"{p.objectName() or type(p).__name__}:{p.height()}"
                             f"(min {p.minimumSizeHint().height()})")
                p = p.parentWidget()
            print(f"  {c.objectName() or type(c).__name__}: h {c.height()} visible {vis} "
                  f"need {need}  <- {' / '.join(chain)}")

# Continuous Scan top row
for k in range(tabs.count()):
    if tabs.tabText(k) == "Continuous Scan":
        tabs.setCurrentIndex(k)
settle()
panel = w._cs_path_panel
lay = next(l for l in panel.parentWidget().findChildren(QtWidgets.QHBoxLayout)
           if l.indexOf(panel) >= 0)
print("Continuous Scan top row (x, width, minHint):")
prev = None
for i in range(lay.count()):
    b = lay.itemAt(i).widget()
    if b is None:
        continue
    g = b.geometry()
    ov = f"  OVERLAPS previous by {prev - g.left() + 1}" if prev is not None and prev >= g.left() else ""
    print(f"  {getattr(b, 'title', lambda: type(b).__name__)()!r:18} x {g.left():5} w {g.width():4} "
          f"minHint {b.minimumSizeHint().width():4} min {b.minimumWidth():4}{ov}")
    prev = g.right()
print("top row layout min width:", lay.minimumSize().width(),
      " available:", panel.parentWidget().width())
sys.stdout.flush()
os._exit(0)
