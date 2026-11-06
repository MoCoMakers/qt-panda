"""Oct 29 audit follow-ups: where the long lines and the lost lines sit, and the first RUN's CFG."""
import datetime as D
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import data_paths      # noqa: E402
import frame_logger    # noqa: E402

FOLDER = os.path.join(data_paths.DATA_ROOT, "2026-Oct-29")
f = lambda t: D.datetime.fromtimestamp(t).strftime("%H:%M:%S.%f")[:-3]


def journal(sid):
    with open(os.path.join(FOLDER, f"session_{sid}.jsonl"), errors="replace") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except ValueError:
                pass


def near(sid, t, win=1.5):
    return [(f(r["t"]), r["type"], r.get("src"), json.dumps(r.get("data"))[:110])
            for r in journal(sid) if abs(r["t"] - t) <= win and r.get("type") in ("command", "note", "record")
            and "GSTS" not in json.dumps(r.get("data"))]


# 1. long lines (tick delta 9930 instead of 9728) in the 19:02 scan
fp = os.path.join(FOLDER, "scan_1793314950799_s1793314905163.frames")
recs = list(frame_logger.read_records(fp))
tick = np.array([r["tick"] for r in recs])
for k in np.nonzero(np.diff(tick) != 9728)[0]:
    r = recs[k + 1]
    print("LONG LINE", k + 1, "dt", int(tick[k + 1] - tick[k]), f(r["t"]), "line", r["line"], "frame", r["frame"])
    for e in near(1793314905163, r["t"]):
        print("     ", e)

# 2. lost lines in the 19:11 scan
fp = os.path.join(FOLDER, "scan_1793315501340_s1793314905163.frames")
recs = list(frame_logger.read_records(fp))
seq = np.array([r["seq"] for r in recs])
gaps = np.nonzero((np.diff(seq) % 65536) != 1)[0]
print("GAPS", len(gaps))
for k in gaps:
    a, b = recs[k], recs[k + 1]
    print("  after", f(a["t"]), "seq", a["seq"], "->", b["seq"], "missing", (b["seq"] - a["seq"] - 1) % 65536,
          "host gap %.3f s" % (b["t"] - a["t"]), "tick gap", b["tick"] - a["tick"])
    for e in near(1793314905163, a["t"], 2.0)[:8]:
        print("     ", e)

# 3. first RUN after the flash: was a CFG report received?
for sid, t_run in ((1793313752869, None), (1793314905163, None)):
    rows = [r for r in journal(sid) if r.get("type") in ("command", "note", "record")]
    runs = [r for r in rows if r.get("type") == "command" and r["data"].get("cmd", "").startswith("RUN")]
    for r in runs[:3]:
        cfg = [x for x in rows if 0 <= x["t"] - r["t"] <= 3 and ("CFG" in json.dumps(x.get("data"))
                                                                   or "settings" in json.dumps(x.get("data")))]
        print("RUN", sid, f(r["t"]), "->", [(f(x["t"]), x["type"], json.dumps(x["data"])[:90]) for x in cfg][:6])
