"""End-to-end check of the recording rule (operator, 2026-12-11): from the moment a continuous
scan is running until HALT, recording has no gaps, including during a motor move.

The real GUI on the real firmware (device EMUFW), driven over the copilot bridge: open, raw tap
on, RUN, a motor move mid-scan, HALT.  Then read what was recorded: raw blocks, scan lines and
the 200 Hz status stream, each over the scan and over the move.

Run by tests/test_e2e_gapless.py in its own process with QTPANDA_DATA / QTPANDA_SETTINGS
pointing at a temporary folder.  Prints one JSON result line.
"""
import csv
import glob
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
STEPS = -40
DECIM = 8


def call(method, path, body=None):
    req = urllib.request.Request(URL + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def agent():
    try:
        result["open"] = call("POST", "/open", {"port": os.environ.get("E2E_DEVICE", "EMUFW")})
        for _ in range(100):
            sp = call("GET", "/scan/path")
            if "SPTH" in sp["capabilities"]:
                break
            time.sleep(0.1)
        result["caps"] = sp["capabilities"]
        time.sleep(1.0)                                   # let the always-on recording arm
        call("POST", "/raw/stop")
        result["raw_start"] = call("POST", "/raw/start", {"decim": DECIM})
        result["settings"] = call("POST", "/scan/settings",
                                  {"pixels_per_line": 64, "line_rate_hz": 20.0, "scan_size_nm": 20.0})
        result["run"] = call("POST", "/scan/run", {"mode": "ch"})
        time.sleep(1.5)
        result["t_run"] = time.time() - 1.0               # well inside the scan
        result["t_move"] = time.time()
        result["motor"] = call("POST", "/motor", {"steps": STEPS})
        time.sleep(1.5)
        result["t_halt"] = time.time()
        result["raw_at_halt"] = call("GET", "/raw/status")
        result["halt"] = call("POST", "/scan/halt")
        time.sleep(0.5)
        result["raw_stop"] = call("POST", "/raw/stop")
    except Exception as e:                                     # reported, never hidden
        result["error"] = repr(e)
    finally:
        result["done"] = True


threading.Thread(target=agent, daemon=True).start()
t_end = time.time() + 90
while not result.get("done") and time.time() < t_end:
    app.processEvents()
    time.sleep(0.01)

out = {"error": result.get("error"), "caps": result.get("caps"),
       "run_ok": result.get("run", {}).get("ok"), "motor": result.get("motor")}
try:
    import frame_logger
    import raw_logger
    t_run, t_move, t_halt = result["t_run"], result["t_move"], result["t_halt"]
    # ---- raw tap: samples recorded while scanning, and across the move
    rpath = (result.get("raw_stop") or {}).get("path")
    blocks = list(raw_logger.read_blocks(rpath)) if rpath and os.path.exists(rpath) else []
    in_scan = [b for b in blocks if t_run <= b[0] <= t_halt]
    in_move = [b for b in blocks if t_move <= b[0] <= t_move + 0.5]
    seqs = [b[1] for b in in_scan]
    out.update(raw_path=rpath, raw_blocks_in_scan=len(in_scan),
               raw_samples_in_scan=sum(len(b[4]) for b in in_scan),
               raw_expected_in_scan=int((t_halt - t_run) * 100000 / DECIM),
               raw_blocks_in_move=len(in_move),
               raw_max_block_gap_ms=max((b[2] - a[2] for a, b in zip(in_scan, in_scan[1:])), default=None),
               raw_seq_gaps_in_scan=sum(((b - a) & 0xFFFF) - 1 for a, b in zip(seqs, seqs[1:])),
               raw_fw_dropped_in_scan=(in_scan[-1][3] - in_scan[0][3]) if in_scan else None)
    # ---- scan lines: none lost, the move's lines flagged
    fpath = (result.get("halt", {}).get("frames") or {}).get("path")
    recs = list(frame_logger.read_records(fpath)) if fpath and os.path.exists(fpath) else []
    v2 = [r for r in recs if "seq" in r and "flags" in r]
    ls = [int(r["seq"]) for r in v2]
    out.update(frames_path=fpath, n_lines=len(v2),
               lines_lost=sum(((b - a) & 0xFFFF) - 1 for a, b in zip(ls, ls[1:])),
               motor_flag_lines=sum(1 for r in v2 if int(r["flags"]) & 0x20),
               firmware=(frame_logger.read_sidecar(fpath) or {}).get("firmware") if fpath else None)
    # ---- 200 Hz status: rows while scanning, and step counts seen mid-move
    mids, scan_rows, max_gap = set(), 0, 0.0
    for f in glob.glob(os.path.join(os.environ["QTPANDA_DATA"], "**", "image_stability_*.csv"), recursive=True):
        last = None
        for row in csv.DictReader(open(f)):
            if int(row["is_scanning"]):
                scan_rows += 1
                e = float(row["elapsed_s"])
                if last is not None:
                    max_gap = max(max_gap, e - last)
                last = e
                st = int(row["steps"])
                if 0 > st > STEPS:
                    mids.add(st)
    out.update(status_rows_scanning=scan_rows, status_mid_move_step_values=len(mids),
               status_max_gap_s=round(max_gap, 3))
except Exception as e:
    out["error"] = (out.get("error") or "") + " analysis: " + repr(e)
print("E2E " + json.dumps(out), flush=True)
try:
    w.stm.close()
except Exception:
    pass
os._exit(0)
