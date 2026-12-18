"""Minimum window height at which no left-panel control is squashed below its natural
(sizeHint) height.  Offscreen, Fusion style, scratch settings/data inside the repo.

    python analysis/ui1/measure_left_height.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "..", "..", "tests", "_tmp", "ui1")
os.makedirs(T, exist_ok=True)
# Real platform by default (2026-11-12): the offscreen platform's font metrics are smaller
# than Windows' and under-measured the height.  The window is never shown on screen.
if os.environ.get("MEASURE_OFFSCREEN"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.environ.get("WINDIR"):
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))
os.environ["QTPANDA_SETTINGS"] = os.path.join(T, "s_height.ini")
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
w.setMinimumSize(0, 0)              # measure the layout, not the window's set minimum
w.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
w.show()
print("platform:", app.platformName(), " font:", app.font().family(), app.font().pointSizeF(),
      " dpr:", w.devicePixelRatioF())

KINDS = (QtWidgets.QAbstractSpinBox, QtWidgets.QPushButton, QtWidgets.QComboBox,
         QtWidgets.QLineEdit, QtWidgets.QLabel, QtWidgets.QScrollBar)
roots = [w.ui.tbConfiguration, w.ui.wgtBias]


def squashed():
    bad = []
    for r in roots:
        for c in r.findChildren(QtWidgets.QWidget):
            inner = isinstance(c.parentWidget(), (QtWidgets.QAbstractSpinBox,
                                                  QtWidgets.QComboBox))
            if isinstance(c, KINDS) and not inner and c.isVisibleTo(w):
                need = c.minimumSizeHint().height() if isinstance(c, QtWidgets.QLabel) \
                    else c.sizeHint().height()
                if c.height() < need:
                    bad.append((c.objectName() or type(c).__name__, c.height(), need))
    return bad


def at(h):
    w.resize(1400, h)
    for _ in range(4):
        app.processEvents()
    return squashed()


lo, hi = 300, 2000
assert not at(hi), at(hi)
while hi - lo > 1:
    mid = (lo + hi) // 2
    if at(mid):
        lo = mid
    else:
        hi = mid
print("min window client height with nothing squashed:", hi, "px (logical)")
print("window minimumSizeHint:", w.minimumSizeHint().height(),
      " minimumHeight:", w.minimumHeight())
cfg = w.ui.tbConfiguration
print("config tab sizeHint h:", cfg.sizeHint().height(),
      " motor/log box sizeHint h:", w.ui.wgtBias.sizeHint().height(),
      " log height at min:", (at(hi) or True) and w.ui.txtLog.height())
print("first squashed one px below:", at(hi - 1)[:6])
w.resize(1400, hi)
for _ in range(4):
    app.processEvents()
x = max(cfg.mapTo(w, cfg.rect().topRight()).x(),
        w.ui.wgtBias.mapTo(w, w.ui.wgtBias.rect().topRight()).x()) + 12
w.grab(QtCore.QRect(0, 0, x, hi)).save(os.path.join(T, "left_min_height.png"))
sys.stdout.flush()
os._exit(0)
