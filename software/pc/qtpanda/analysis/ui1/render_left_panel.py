"""Screenshot of the main-tab left control panel (2026-11-12 layout pass: Fusion style,
mV bias box + fine bar, labelled Auto Approach fields, Settle header, DACX/DACY volts).
Offscreen, scratch settings and data folder inside the repo, no serial port.

    python analysis/ui1/render_left_panel.py [width height]
        -> tests/_tmp/ui1/left_panel.png  (bias set to -7 mV to show the fine bar)
"""
import os
import sys

# scratch inside the repo (gitignored), never the system temp folder
HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "..", "..", "tests", "_tmp", "ui1")
os.makedirs(T, exist_ok=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.environ.get("WINDIR"):
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))
os.environ["QTPANDA_SETTINGS"] = os.path.join(T, "s_left.ini")
os.environ["QTPANDA_DATA"] = os.path.join(T, "data")
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
os.chdir(QT)
sys.path.insert(0, QT)

from PySide6 import QtCore, QtWidgets

W, H = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1500, 950)
app = QtWidgets.QApplication([])
import main
main.apply_app_style(app)

w = main.Widget()
w.resize(W, H)
for tm in w.findChildren(QtCore.QTimer):
    tm.stop()
w.show()
w._bias_mv.setValue(-7.0)
for _ in range(5):
    app.processEvents()

# left column = the Configuration tab page plus the motor/log box below it
left = max(w.ui.tbConfiguration.mapTo(w, w.ui.tbConfiguration.rect().topRight()).x(),
           w.ui.wgtBias.mapTo(w, w.ui.wgtBias.rect().topRight()).x()) + 12
out = os.path.join(T, "left_panel.png")
w.grab(QtCore.QRect(0, 0, left, H)).save(out)
print("wrote", os.path.abspath(out), "bias DAC", w.ui.spnBias.value(),
      "DACX label", w.ui.lblDACXVal.text())
os._exit(0)
