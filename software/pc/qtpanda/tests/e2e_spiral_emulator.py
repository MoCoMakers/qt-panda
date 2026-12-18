"""End-to-end (pipeline v2 step 8): the real GUI on the FW 5.7 emulator, driven over the copilot
HTTP bridge exactly as an agent would — open EMU, wait for the firmware's SPTH capability, set a
Fermat spiral, RUN at constant height, HALT — then check what was sent and recorded.

Run by tests/test_e2e_spiral.py in its own process with QTPANDA_DATA / QTPANDA_SETTINGS pointing
at a temporary folder (never the operator's data or settings).  Prints one JSON result line.
"""
import json
import os
import socket
import sys
import threading
import time
import urllib.request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
assert os.environ.get("QTPANDA_DATA") and os.environ.get("QTPANDA_SETTINGS"), "isolate first"
QT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, QT)
os.chdir(QT)

from PySide6 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication([])
import copilot_bridge  # noqa: E402
import main  # noqa: E402

w = main.Widget()
# One fixed local port for every e2e script (QTPANDA_E2E_PORT overrides): a random port made
# the firewall ask on every run, and the bridge call timed out while it waited.  Not 8765,
# the live GUI's copilot port.
port = int(os.environ.get("QTPANDA_E2E_PORT", "8791"))
copilot_bridge.start(w, port=port)
URL = f"http://127.0.0.1:{port}"
result = {}


def call(method, path, body=None):
    req = urllib.request.Request(URL + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def agent():
    try:
        result["open"] = call("POST", "/open", {"port": os.environ.get("E2E_DEVICE", "EMU")})
        for _ in range(100):                                   # VERS arrives with the stream
            sp = call("GET", "/scan/path")
            if "SPTH" in sp["capabilities"]:
                break
            time.sleep(0.1)
        result["caps"] = sp["capabilities"]
        result["settings"] = call("POST", "/scan/settings",
                                  {"pixels_per_line": 64, "line_rate_hz": 200.0, "scan_size_nm": 20.0})
        result["path"] = call("POST", "/scan/path", {"path": "spiral_fermat",
                                                      "params": {"turns": 8, "direction": "out-in"}})
        result["run"] = call("POST", "/scan/run", {"mode": "ch"})
        time.sleep(3.0)
        result["halt"] = call("POST", "/scan/halt")
        time.sleep(0.5)
        result["frames"] = call("GET", "/frames/status")
    except Exception as e:                                     # reported, never hidden
        result["error"] = repr(e)
    finally:
        result["done"] = True


threading.Thread(target=agent, daemon=True).start()
t_end = time.time() + 60
while not result.get("done") and time.time() < t_end:
    app.processEvents()
    time.sleep(0.01)

out = {"error": result.get("error"), "caps": result.get("caps"),
       "path_ok": result.get("path", {}).get("ok"), "fw_commands": result.get("path", {}).get("fw_commands"),
       "run_ok": result.get("run", {}).get("ok"), "run_status": result.get("run", {}).get("status")}
fpath = (result.get("halt", {}).get("frames") or {}).get("path")
if fpath and os.path.exists(fpath):
    import frame_logger
    import reconstruct
    side = frame_logger.read_sidecar(fpath)
    recs = list(frame_logger.read_frames(fpath))
    out.update(frames_path=fpath, n_records=len(recs), sidecar_path=(side.get("scan_path") or {}).get("id"),
               sidecar_params=(side.get("scan_path") or {}).get("params"),
               firmware=side.get("firmware"), fw_settings=side.get("fw_settings"),
               settings_check=side.get("settings_check"), boot_ids=side.get("boot_ids"),
               n_fw_changes=len(side.get("fw_changes") or []))
    run = reconstruct.Run(fpath, reconstruct.RunOptions(line_index="stamped"))
    img, cnt, prov = run.frame(0, "z_trace")
    out.update(replay_frame_shape=list(img.shape), replay_coverage=float((cnt > 0).mean()),
               replay_path=prov.get("path"))
jdir = os.environ["QTPANDA_DATA"]
sent = []
for root, _d, files in os.walk(jdir):
    for f in files:
        if f.startswith("session_") and f.endswith(".jsonl"):
            for line in open(os.path.join(root, f), errors="replace"):
                rec = json.loads(line)
                if rec.get("type") == "command":
                    sent.append(rec["data"]["cmd"])
out["journal_cmds"] = [c for c in sent if c.split()[0] in ("SPTH", "SROT", "SSEQ", "RUN", "HALT")]
out["lfmt_cfgr_sent"] = [c for c in sent if c.split()[0] in ("LFMT", "CFGR")]
print("E2E " + json.dumps(out), flush=True)
try:
    w.stm.close()
except Exception:
    pass
os._exit(0)
