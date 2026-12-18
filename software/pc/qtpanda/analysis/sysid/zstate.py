"""Z state of every recorded line (sysid, 2026-10-24).  Read-only on the data.

Classes per line (z = recorded mean z_pos per pixel, FW limit +-524287):
  rail+      every pixel at +524287 (integrator clamped at full extension: the loop is saturated,
             the scan is effectively constant height at the extended end)
  rail-      every pixel at -524287 (fully retracted)
  frozen     Z identical on every pixel but not at a rail (feedback off: z_pos is not updated, so
             constant height at that Z)
  active     Z moves within the line (feedback acting)
Also per recording: time spans of each class, and the sweep number ranges (day player order:
sweeps of all files sorted by start time, built in memory with reconstruct.build_sweeps).
Output: zstate.json.
"""
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, QT)
import frame_logger  # noqa: E402
import reconstruct as R  # noqa: E402

DATA = os.path.abspath(os.path.join(QT, "..", "..", "..", "TeamUpdate", "data"))
MAXZ = 524287


def classify(z):
    if (z == MAXZ).all():
        return "rail+"
    if (z == -MAXZ).all():
        return "rail-"
    if (z == z[0]).all():
        return "frozen"
    return "active"


def main():
    out = {}
    for day in sorted(os.listdir(DATA)):
        files = sorted(glob.glob(os.path.join(DATA, day, "*.frames")))
        if not files:
            continue
        allsw = []
        per_file = []
        for fp in files:
            st = frame_logger.read_sidecar(fp).get("settings", {})
            cls, t, lines, npx, zval = [], [], [], [], []
            for tt, ln, z, e in frame_logger.read_frames(fp):
                c = classify(z)
                cls.append(c); t.append(tt); lines.append(ln); npx.append(len(z))
                zval.append(int(z[0]) if c != "active" else None)
            if not t:
                continue
            H = R.derive_height(st, [(0, 0, np.zeros(npx[0]), None)])
            recs = [(t[i], lines[i], np.empty(npx[i]), None) for i in range(len(t))]
            sw, _ = R.build_sweeps(recs, H)
            for s in sw:
                c = [cls[i] for i in range(s["first_record"], s["last_record"] + 1)]
                major = max(set(c), key=c.count)
                allsw.append((s["t_start"], os.path.basename(fp)[:18], major, c.count(major) / len(c),
                              s["partial"]))
            counts = {k: cls.count(k) for k in ("active", "rail+", "rail-", "frozen")}
            frozen_vals = sorted({v for v, c in zip(zval, cls) if c == "frozen"})
            per_file.append({"file": os.path.basename(fp)[:18], "lines": len(cls), "counts": counts,
                             "frozen_values": frozen_vals[:6], "kiga": st.get("ki"),
                             "line_rate_req": st.get("line_rate_hz"), "scan_nm": st.get("scan_size_nm")})
        allsw.sort()
        # day-player numbering = index in start-time order
        ranges = []
        for i, (ts, f, major, share, partial) in enumerate(allsw):
            if ranges and ranges[-1]["state"] == major and ranges[-1]["file"] == f:
                ranges[-1]["last"] = i
            else:
                ranges.append({"file": f, "state": major, "first": i, "last": i})
        out[day] = {"files": per_file, "sweep_ranges": ranges}
        print(day)
        for pf in per_file:
            print("  ", pf["file"], pf["lines"], pf["counts"], "frozen at", pf["frozen_values"])
        for r in ranges:
            print("     sweeps #%d-#%d  %-7s %s" % (r["first"], r["last"], r["state"], r["file"]))
    json.dump(out, open(os.path.join(HERE, "zstate.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
