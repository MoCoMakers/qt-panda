"""Audit P3: the CR5 restart (Apply with a new geometry while running = HALT, apply, RUN) in the
real GUI on the FW 5.7 emulator: the restart itself, a second Apply inside the restart window,
and a HALT inside the window (button, copilot or clip guard) that must win over the pending RUN.

Run by tests/test_e2e_restart.py in its own process with QTPANDA_DATA / QTPANDA_SETTINGS in a
temporary folder.  Prints one JSON result line."""
import json
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
assert os.environ.get("QTPANDA_DATA") and os.environ.get("QTPANDA_SETTINGS"), "isolate first"
QT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, QT)
os.chdir(QT)

from PySide6 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication([])
import main  # noqa: E402

w = main.Widget()


def pump(s):
    t_end = time.time() + s
    while time.time() < t_end:
        app.processEvents()
        time.sleep(0.005)


def wait_for(cond, s=10.0):
    t_end = time.time() + s
    while time.time() < t_end and not cond():
        app.processEvents()
        time.sleep(0.005)
    return cond()


def running():
    return w._scan_ctrl.is_running()


def start(pixels):
    w._cs_pixels.setValue(pixels)
    w._cs_linerate.setValue(50.0)
    w._on_cs_run(mode="ch")
    return wait_for(running) and wait_for(lambda: w._frame_logger.n_frames > 2)


out = {}
w.ui.lePort.setEditText(os.environ.get("E2E_DEVICE", "EMU"))
w.on_cmdOpen_clicked()
out["opened"] = w.stm.is_opened
w._cs_clip_guard.setChecked(False)          # the emulator's fixed Z would trip it

# A: the restart itself: new recording with the new geometry, scan running again
out["A_started"] = start(64)
first = w._frame_logger.base_path
w._cs_pixels.setValue(128)
w._on_cs_apply_settings()
out["A_running_after"] = wait_for(lambda: running() and w._frame_logger.base_path != first, 5.0)
pump(0.5)
out["A_new_recording"] = w._frame_logger.base_path != first
w._on_cs_halt(); wait_for(lambda: not running()); pump(0.8)

# B: HALT (button) inside the restart window must win
start(64)
w._cs_pixels.setValue(128)
w._on_cs_apply_settings()
pump(0.05)
w._on_cs_halt()
pump(1.5)
out["B_running_after_halt"] = running()

# C: a second Apply inside the window: one restart, the last geometry
start(64)
w._cs_pixels.setValue(128)
w._on_cs_apply_settings()
pump(0.1)
w._cs_pixels.setValue(256)
w._on_cs_apply_settings()
pump(1.5)
out["C_running"] = running()
recs = []
if w._frame_logger.is_active():
    pump(1.0)
    import frame_logger
    recs = [len(z) for _, _, z, _ in frame_logger.read_frames(w._frame_logger.base_path + ".frames")]
out["C_line_lengths"] = sorted(set(recs))
w._on_cs_halt(); wait_for(lambda: not running()); pump(0.8)

# D: a halt from elsewhere (copilot /scan/halt or the clip guard call scan_ctrl.halt) also wins
start(64)
w._cs_pixels.setValue(128)
w._on_cs_apply_settings()
pump(0.05)
w._scan_ctrl.halt()
pump(1.5)
out["D_running_after_halt"] = running()

# E: HALT while "Engaging feedback..." (mode cc) must win over the pending RUN
w._on_cs_halt(); wait_for(lambda: not running()); pump(0.8)
w._cs_setpoint.setValue(w._cs_setpoint.value() or 0.5)
w._on_cs_run(mode="cc")
pump(0.05)
w._on_cs_halt()
pump(1.5)
out["E_running_after_halt"] = running()

print("E2E " + json.dumps(out), flush=True)
try:
    w._on_cs_halt(); pump(0.3)
    w.stm.close()
except Exception:
    pass
os._exit(0)
