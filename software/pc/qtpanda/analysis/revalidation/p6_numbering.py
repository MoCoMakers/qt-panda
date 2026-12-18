"""Audit P6: every old day sweep number still points at the same data under index v6.

Old numbering = the pre-v6 indexes still on disk (2026-10-25): per day, sweeps of all
recordings sorted by start time, numbered from 0, as the player numbered them.  The first player
open of a day overwrites those files, so this script also SNAPSHOTS the old numbering to
old_numbering.json (kept with the repo) before checking.
Check (index v6 built in memory, player labels D39/D47): old #n must be labelled #n (same first
record, same file), the first piece #na of a split (same first record), or the start #n+k of a
merge (same first record); a number absorbed by a merge must lie inside that merged sweep.
Read-only.  Output p6.json"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(QT, "replay")); sys.path.insert(0, QT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sweep_index as SI  # noqa: E402

DATA = (data_paths.DATA_ROOT + "/")
SNAP = os.path.join(HERE, "old_numbering.json")


def old_numbering(day_dir):
    rows = []
    for fp in sorted(glob.glob(day_dir + "/*.frames")):
        p = fp[:-len(".frames")] + ".sweeps.json"
        if not os.path.exists(p):
            return None
        idx = json.load(open(p))
        if (idx.get("version") or 0) >= 6:
            return None                                   # already rebuilt: no old numbering left
        rows += [(s["t_start"], os.path.basename(fp), s["first_record"], s["last_record"])
                 for s in idx["sweeps"]]
    rows.sort()
    return [{"n": n, "file": f, "first": a, "last": b, "t": t} for n, (t, f, a, b) in enumerate(rows)]


def main():
    snap = json.load(open(SNAP)) if os.path.exists(SNAP) else {}
    days = sorted(d for d in os.listdir(DATA) if os.path.isdir(DATA + d) and glob.glob(DATA + d + "/*.frames"))
    for d in days:
        if d not in snap:
            o = old_numbering(DATA + d)
            if o is not None:
                snap[d] = o
    json.dump(snap, open(SNAP, "w"), indent=0)
    out = {}
    for d, old in snap.items():
        out[d] = check_day(d, old)
        print(d, out[d]["old_numbers"], "old ->", out[d]["kinds"], "violations", out[d]["violations"], flush=True)
    json.dump(out, open(os.path.join(HERE, "p6.json"), "w"), indent=1, default=str)


def check_day(d, old):
    """Old numbers of one day vs index v6 built in memory (nothing written)."""
    SI.load_or_build = lambda fp, h=None: SI.build_index(fp, h)
    import sweep_player as sp
    D = sp.DayData(DATA + d)
    lab = {}
    for k, (fp, _, s) in enumerate(D.sweeps):
        m = re.match(r"#(\d+)([a-z]?)(?:\+(\d+))?$", D.numbers[k])
        if m:
            lab.setdefault(int(m.group(1)), []).append(
                (m.group(2), int(m.group(3) or 0), os.path.basename(fp), s["first_record"], s["last_record"]))
    bad, kinds, absorbed = [], {"same": 0, "split": 0, "merge": 0, "absorbed": 0}, {}
    for n, (suffix_list) in lab.items():
        for suf, extra, f, a, b in suffix_list:
            for j in range(n + 1, n + extra + 1):
                absorbed[j] = (f, a, b)
    for o in old:
        n = o["n"]
        if n in lab:
            firsts = sorted(lab[n], key=lambda x: x[0])
            suf, extra, f, a, b = firsts[0]
            ok = f == o["file"] and a == o["first"]
            kinds["split" if suf else "merge" if extra else "same"] += ok
            if not ok:
                bad.append({"n": n, "old": o, "new": lab[n]})
        elif n in absorbed:
            f, a, b = absorbed[n]
            ok = f == o["file"] and a <= o["first"] <= b
            kinds["absorbed"] += ok
            if not ok:
                bad.append({"n": n, "old": o, "absorbed_into": absorbed[n]})
        else:
            bad.append({"n": n, "old": o, "missing": True})
    return {"old_numbers": len(old), "v6_sweeps": len(D.sweeps), "kinds": kinds,
            "violations": len(bad), "examples": bad[:5]}


if __name__ == "__main__":
    main()
