"""Screenshots of the BUILT Continuous Scan tab (pipeline v2 C1-C5; no mock insertion):
the real Scan panel with FW 5.7 capabilities, raster default and a spiral, and the live view
gridding a spiral (synthetic surface sampled along the real path map).  Offscreen, scratch
settings and data folder, no serial port.

    python analysis/ui1/render_built.py   -> analysis/ui1/built_raster.png, built_spiral.png
"""
import os
import sys

# scratch inside the repo (gitignored), never the system temp folder
T = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tests", "_tmp", "ui1")
os.makedirs(T, exist_ok=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.environ.get("WINDIR"):
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))
os.environ["QTPANDA_SETTINGS"] = os.path.join(T, "s.ini")
os.environ["QTPANDA_DATA"] = os.path.join(T, "data")
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
os.chdir(QT)
sys.path.insert(0, QT)

import numpy as np
from PySide6 import QtCore, QtWidgets

app = QtWidgets.QApplication([])
import main
import reconstruct
import scan_paths as S

w = main.Widget()
w.resize(1880, 1120)
tabs = w.ui.tabWidget
for k in range(tabs.count()):
    if tabs.tabText(k) == "Continuous Scan":
        tabs.setCurrentIndex(k)
for tm in w.findChildren(QtCore.QTimer):
    tm.stop()
w._note_fw_version("QTPANDA-FW 5.7 CAPS:RUN,STRM,RAWD,SPPX,LRPT,DIAG,GABT,TICK,LFMT2,SPTH,PROT2,PDMP")
w._cs_pixels.setValue(256)
w._cs_raster.resize_buffers(128, 256)
w.show()


def grab(name):
    w._cs_path_panel.refresh()
    for _ in range(5):
        app.processEvents()
    out = os.path.join(HERE, name)
    w.grab().save(out)
    print("wrote", out)


grab("built_raster.png")

w._cs_path_panel.set_path("spiral_fermat", {"turns": 64, "direction": "out-in"})
spec, nm, isr = w._cs_ui_spec()
blk = w._cs_path_panel.block(spec)
grid = reconstruct.LiveGrid(blk, npx=spec.bins // 2)
m = S.reconstruct(blk, 0)
surf = lambda x, y: 3000 * np.sin(x / 9000.0) * np.cos(y / 12000.0) + 0.02 * x
for seg in range(spec.segments):
    z = surf(m["x"][seg] - spec.xo, m["y"][seg] - spec.yo)
    grid.add_line(seg, z, -z / 3)
zi, ei, _ = grid.images()
w._cs_raster.set_external_images(zi, ei)
w._cs_raster.auto_range()
w._cs_raster._do_autolevel()
grab("built_spiral.png")
os._exit(0)
