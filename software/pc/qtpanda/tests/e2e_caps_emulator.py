"""Audit P4: capabilities follow the firmware actually behind the port.  Stale FW 5.7 caps
from an earlier connection, then the port opens on the FW 5.6 emulator: experimental paths
must be off at once (before VERS) and stay off after the 5.6 VERS reply.
Run by tests/test_e2e_caps.py in its own process (isolated data / settings).  Prints one line."""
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
w._note_fw_version("QTPANDA-FW 5.7 CAPS:RUN,STRM,SPTH")         # the earlier connection
out = {"stale_spth": "SPTH" in w._cs_path_panel._caps}
w.ui.lePort.setEditText("EMU56")
w.on_cmdOpen_clicked()
out["opened"] = w.stm.is_opened
out["spth_right_after_open"] = "SPTH" in w._cs_path_panel._caps
t_end = time.time() + 10
while time.time() < t_end and not (w._fw_version or "").startswith("QTPANDA-FW 5.6"):
    app.processEvents(); time.sleep(0.01)
out["fw"] = w._fw_version
out["spth_after_vers"] = "SPTH" in w._cs_path_panel._caps
w._cs_path_panel.set_path("spiral_fermat", {"turns": 8, "direction": "out-in"})
spec, _, _ = w._cs_ui_spec()
out["run_refused"] = bool(w._cs_path_panel.problem(spec))
print("E2E " + json.dumps(out), flush=True)
os._exit(0)
