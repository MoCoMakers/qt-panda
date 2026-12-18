"""Minimum window width at which the Continuous Scan tab's top-row boxes (Scan, Scan
geometry, Feedback, Control, Current, Z-piezo) do not overlap.  Offscreen, Fusion style,
scratch settings/data inside the repo.

    python analysis/ui1/measure_cs_width.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "..", "..", "tests", "_tmp", "ui1")
os.makedirs(T, exist_ok=True)
# Real platform by default (see measure_left_height.py); never shown on screen.
if os.environ.get("MEASURE_OFFSCREEN"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.environ.get("WINDIR"):
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))
os.environ["QTPANDA_SETTINGS"] = os.path.join(T, "s_width.ini")
os.environ["QTPANDA_DATA"] = os.path.join(T, "data")
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
os.chdir(QT)
sys.path.insert(0, QT)

from PySide6 import QtCore, QtWidgets

app = QtWidgets.QApplication([])
import main
main.apply_app_style(app)

w = main.Widget()
for tm in w.findChildren(QtCore.QTimer):
    tm.stop()
tabs = w.ui.tabWidget
for k in range(tabs.count()):
    if tabs.tabText(k) == "Continuous Scan":
        tabs.setCurrentIndex(k)
w.setMinimumSize(0, 0)              # measure the layout, not the window's set minimum
w.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
w.show()
print("platform:", app.platformName(), " dpr:", w.devicePixelRatioF())

panel = w._cs_path_panel
row = panel.parentWidget().layout()
# the top-row QHBoxLayout is the one holding the path panel
lay = next(l for l in panel.parentWidget().findChildren(QtWidgets.QHBoxLayout)
           if l.indexOf(panel) >= 0)
boxes = [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget()]


def overlaps(width):
    w.resize(width, 1000)
    for _ in range(4):
        app.processEvents()
    bad = []
    for a, b in zip(boxes, boxes[1:]):
        if a.geometry().right() >= b.geometry().left():
            bad.append((a.title() if hasattr(a, "title") else type(a).__name__,
                        a.geometry().right() - b.geometry().left() + 1))
    return bad


lo, hi = 900, 3000
assert not overlaps(hi)
while hi - lo > 1:
    mid = (lo + hi) // 2
    if overlaps(mid):
        lo = mid
    else:
        hi = mid
print("boxes:", [(b.title() if hasattr(b, "title") else type(b).__name__,
                  b.minimumSizeHint().width(), b.minimumWidth(), b.maximumWidth())
                 for b in boxes])
print("min window width with no overlap:", hi, "px (logical)")
print("tab content width at that size:", panel.parentWidget().width())
for wd in (1366, 1280, 1536):
    print(f"at {wd}: overlap px", overlaps(wd))
sys.stdout.flush()
os._exit(0)
