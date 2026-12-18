"""A/B timing of the 100 ms real-time redraw (red current trace + steps + CS amp) with the
2026-11-12 layout changes on/off.  Offscreen, scratch settings/data, no serial port; the status
history is filled with 100 s of synthetic 200 Hz samples like a running session.

    python analysis/ui1/bench_redraw.py <variant>
      variant: new          everything as built (Fusion + scroll-wrapped pages)
               noscroll     tab pages not wrapped in scroll areas
               nofusion     Qt's default style for the platform instead of Fusion
               old          neither (closest to before 2026-11-12)
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "..", "..", "tests", "_tmp", "ui1")
os.makedirs(T, exist_ok=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.environ.get("WINDIR"):
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))
os.environ["QTPANDA_SETTINGS"] = os.path.join(T, "s_bench.ini")
os.environ["QTPANDA_DATA"] = os.path.join(T, "data")
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
os.chdir(QT)
sys.path.insert(0, QT)

import numpy as np
from PySide6 import QtCore, QtWidgets

variant = sys.argv[1] if len(sys.argv) > 1 else "new"
app = QtWidgets.QApplication([])
import main
import stm_control
if variant in ("new", "noscroll"):
    main.apply_app_style(app)
if variant in ("noscroll", "old"):
    main.Widget._finish_layout = lambda self: None

w = main.Widget()
for tm in w.findChildren(QtCore.QTimer):
    tm.stop()
w.resize(1707, 880)
w.show()
for _ in range(5):
    app.processEvents()

# 100 s of 200 Hz status samples (hist_length as the GUI sets it while streaming)
w.stm.hist_length = 20000
rng = np.random.default_rng(0)
base = 3_000_000
for i in range(20000):
    s = stm_control.STM_Status()
    s.time_millis = base + i * 5
    s.adc = int(rng.normal(-5, 4))
    s.bias, s.dac_z, s.dac_x, s.dac_y, s.steps = 33314, 32768, 32768, 32768, 938
    w.stm.history.append(s)
w.stm.status = w.stm.history[-1]
w.stm.get_status = lambda: w.stm.status

tabs = w.ui.tabWidget
res = {}
for name in ("Main", "Continuous Scan"):
    for k in range(tabs.count()):
        if tabs.tabText(k) == name:
            tabs.setCurrentIndex(k)
    for _ in range(5):
        app.processEvents()
    dt = []
    for i in range(40):
        # advance the stream by one 100 ms tick (20 samples) like the live session
        for j in range(20):
            s = stm_control.STM_Status()
            s.time_millis = w.stm.history[-1].time_millis + 5
            s.adc = int(rng.normal(-5, 4))
            s.bias, s.dac_z, s.dac_x, s.dac_y, s.steps = 33314, 32768, 32768, 32768, 938
            w.stm.history.append(s)
            w.stm.history.popleft()
        w.stm.status = w.stm.history[-1]
        t0 = time.perf_counter()
        w.update_real_time()
        w.update_images()
        app.processEvents()          # includes the repaint
        dt.append((time.perf_counter() - t0) * 1000)
    dt = np.array(dt[5:])
    res[name] = dt
    print(f"{variant:9} [{name:15}] tick ms: median {np.median(dt):6.1f}  p90 "
          f"{np.percentile(dt, 90):6.1f}  max {dt.max():6.1f}   style={app.style().name()}")
sys.stdout.flush()
os._exit(0)
