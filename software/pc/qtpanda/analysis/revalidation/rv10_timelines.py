"""RV10 (re-validation): do the day timelines' scan regions change under index v6?

timeline_doc.build_draft labels each scan region from the on-disk <rec>.sweeps.json: full-sweep
count and epoch count.  Here, per recording of each day that has a TIMELINE.json: the on-disk
index (version, full sweeps, epochs) vs index v6 built in memory, and which narrative TIMELINE.json
labels quote a sweep count or sweep number inside a changed recording.  Read-only (nothing on disk
is rebuilt).  Output rv10.json"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import glob, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(QT, "replay")); sys.path.insert(0, QT)
import sweep_index as SI
DATA = (data_paths.DATA_ROOT + "/")


def summary(idx):
    sw = idx.get("sweeps", [])
    return {"version": idx.get("version") or idx.get("index_version"),
            "full": sum(1 for s in sw if not s.get("partial")), "all": len(sw),
            "epochs": len(idx.get("epochs") or [])}


out = {}
for tl in sorted(glob.glob(DATA + "*/TIMELINE.json")):
    day = os.path.basename(os.path.dirname(tl))
    recs = []
    for fp in sorted(glob.glob(os.path.dirname(tl) + "/*.frames")):
        disk_p = fp[:-len(".frames")] + ".sweeps.json"
        disk = summary(json.load(open(disk_p))) if os.path.exists(disk_p) else None
        new = SI.build_index(fp)
        v6 = summary(new)
        v6["t"] = (new.get("t_start"), new.get("t_end"))
        changed = disk is None or (disk["full"], disk["epochs"]) != (v6["full"], v6["epochs"])
        recs.append({"rec": os.path.basename(fp), "disk": disk, "v6": v6, "draft_label_changes": changed})
    doc = json.load(open(tl))
    quoting = []
    spans = [r["v6"]["t"] for r in recs if r["draft_label_changes"] and r["v6"]["t"][0]]
    for item in doc.get("regions", []) + doc.get("events", []) + doc.get("brackets", []):
        lab = str(item.get("label", "")) + " " + str(item.get("detail", ""))
        if not re.search(r"#\d+|\d+\s*sweeps?", lab):
            continue
        t0 = item.get("t0", item.get("t")); t1 = item.get("t1", t0)
        if t0 is not None and any(a <= t1 and t0 <= b for a, b in spans):
            quoting.append(lab.strip()[:160])
    out[day] = {"recordings": recs,
                "changed": sum(r["draft_label_changes"] for r in recs),
                "narrative_labels_in_changed_recordings": quoting}
    print(day, out[day]["changed"], "of", len(recs), "change;", len(quoting), "narrative labels to check")
json.dump(out, open(os.path.join(HERE, "rv10.json"), "w"), indent=1, default=str)
