"""make_bundle — self-contained team share of the offline replay tools.

LAST step of the day-wrap-up chain — authoritative runbook:
TIMELINE_SKILL.md (this folder).  Order: sweep_index.py → /timeline
skill → daylog.py --write → scan-notes summary → make_bundle.py.
Do not bundle before TIMELINE.json exists (this script warns).

Produces exactly the layout Matt proposed (2026-07-26): the python files
on top, the day folder(s) under a local ``data/``, plus README,
requirements and a double-click launcher.  A teammate needs Python 3.10+
and ``pip install -r requirements.txt`` — nothing else (no hardware, no
serial, read-only).

    python make_bundle.py 2026-Jul-16 [more days...] [--out DIR] [--zip]

Default output: TeamUpdate/DataSyncArchive/replay-bundle-<firstday>/

Reports: every *.html in a bundled day folder (e.g. the execution report) is
also copied to the bundle's top level, and the README gets a START HERE
section listing the reports, the SCAN-NOTES, the player and the meaning of
each timeline row (TIMELINE.json "level_names", optional).
``--refresh-docs`` updates scripts, README and reports without recopying
the (large) data folders.
"""
import argparse
import os
import shutil
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))       # .../qtpanda/replay
_QTPANDA = os.path.dirname(_HERE)                        # .../qtpanda
sys.path.insert(0, _QTPANDA)

import data_paths

# Frame-based viewer chain only (no serial imports anywhere); bundles
# stay FLAT — replay tools and their qtpanda-side deps in one folder.
FILES = [(_HERE, n) for n in
         ("sweep_player.py", "sweep_index.py", "timeline_doc.py",
          "daylog.py")] + \
        [(_QTPANDA, n) for n in
         ("frame_logger.py", "session_journal.py", "data_paths.py",
          "replay_frames.py", "reconstruct.py", "scan_paths.py",
          "timebase.py", "observer.py")]

REQUIREMENTS = """\
numpy
PySide6
pyqtgraph
Pillow      # optional: PNG + GIF export
tifffile    # optional: TIFF export
"""

README = """\
# QT-Panda offline replay bundle — {days}

Sweep-by-sweep replay of continuous-scan data, fully offline (no
hardware, read-only).

## START HERE
{start}

## Run (any OS)
    pip install -r requirements.txt      (once; needs Python 3.10+)
    python main.py                       (auto-opens the bundled day)
    python main.py 2026-Jul-15           (pick a day if several bundled)
Windows: double-click run_player.bat.   Linux/macOS: sh run_player.sh

## What you get
* A/B side-by-side sweeps, play/step/scrub (drag the red A / blue B
  lines), viridis + histogram levels, ~nm scale per sweep.
* Timeline with the day's narrative (TIMELINE.json): colored activity
  regions, key operator notes, crash markers, and the bracket rows
  (state / phases / incidents / data-quality / ...).  "Visible
  Sections" menu hides rows; drag the splitter to enlarge images.
* Export menu: Gwyddion .gsf (real nm axes embedded), float32 TIFF,
  PNG, and GIF animation from sweep A to B.
* `python daylog.py {first}` — day inventory; `--at <time>` = what was
  recording at that instant; `--coverage` = per-stream coverage/holes.

## Layout
    *.py            the tools (data_paths auto-detects ./data)
    data/{first}/   everything recorded that day, flat, self-describing
"""

RUN_BAT = """\
@echo off
cd /d "%~dp0"
python main.py %*
pause
"""

RUN_SH = """\
#!/usr/bin/env sh
# works via `sh run_player.sh` even without the exec bit (zip loses it)
cd "$(dirname "$0")"
python3 main.py "$@"
"""

# The bundle's entry point.  Generated (not copied) because in the repo
# main.py is the instrument GUI — inside a bundle there is no collision.
MAIN_PY = '''\
"""Bundle entry point: ``python main.py [day]`` from this folder (or by
full path — it chdirs itself).  With no argument it opens the bundled
day, or the newest one if several are bundled."""
import faulthandler
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)

# Startup watchdog: if the window is not open within 20 s, every thread's
# stack goes to startup_stack.txt here (a hung double-click, 2026-10-30).
# sweep_player.main() cancels it once the window is shown.
_stack_file = open(os.path.join(HERE, "startup_stack.txt"), "w")
faulthandler.dump_traceback_later(20, repeat=True, file=_stack_file)

import sweep_player


def main():
    args = sys.argv[1:]
    if not args:
        droot = os.path.join(HERE, "data")
        days = (sorted(d for d in os.listdir(droot)
                       if os.path.isdir(os.path.join(droot, d)))
                if os.path.isdir(droot) else [])
        if not days:
            raise SystemExit("no day folders under ./data — "
                             "pass one explicitly")
        args = [days[-1]]
        print(f"[main] opening {args[0]} "
              f"(bundled: {', '.join(days)})")
    sys.argv = [sys.argv[0]] + args
    sweep_player.main()


if __name__ == "__main__":
    main()
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("days", nargs="+", help="day folder names, e.g. 2026-Jul-16")
    ap.add_argument("--out", default=None)
    ap.add_argument("--zip", action="store_true")
    ap.add_argument("--refresh-docs", action="store_true",
                    help="keep the bundled data folders as they are; refresh scripts, README and reports only")
    args = ap.parse_args()

    first = args.days[0]
    # DataSyncArchive sits next to the data root (TeamUpdate/...), so
    # derive it from data_paths — correct from any code location.
    out = args.out or os.path.join(
        os.path.dirname(data_paths.DATA_ROOT), "DataSyncArchive",
        f"replay-bundle-{first}")
    os.makedirs(out, exist_ok=True)

    for src_dir, name in FILES:
        shutil.copy2(os.path.join(src_dir, name), out)
    total = 0
    for day in args.days:
        src = os.path.join(data_paths.DATA_ROOT, day)
        if not os.path.isdir(src):
            raise SystemExit(f"no such day folder: {src}")
        # A bundle without the narrative timeline replays raw sweeps with
        # no story — run the /timeline skill (TIMELINE_SKILL.md, this
        # folder) before bundling.  Warn, don't block: partial shares of
        # an unfinished day are still legitimate.
        if not os.path.isfile(os.path.join(src, "TIMELINE.json")):
            print(f"WARNING: {day} has no TIMELINE.json — the player will "
                  f"show no narrative ranges.\n"
                  f"         Run the /timeline skill first "
                  f"(see TIMELINE_SKILL.md next to this script).",
                  file=sys.stderr)
        dst = os.path.join(out, "data", day)
        if args.refresh_docs and os.path.isdir(dst):
            # docs refresh: the day's notes/reports/timeline are small; re-copy only those
            for n in os.listdir(src):
                if n.lower().endswith((".html", ".md", ".json")) and not n.startswith(("scan_", "raw_", "scst_")):
                    shutil.copy2(os.path.join(src, n), dst)
        else:
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
        total += sum(os.path.getsize(os.path.join(r, f))
                     for r, _, fs in os.walk(dst) for f in fs)
    # Reports and notes: HTML reports go to the bundle's top level (where a reader looks first);
    # the README's START HERE section lists them with what to run.
    start = []
    for day in args.days:
        dst = os.path.join(out, "data", day)
        htmls = sorted(n for n in os.listdir(dst) if n.lower().endswith(".html"))
        for n in htmls:
            shutil.copy2(os.path.join(dst, n), out)
        notes = sorted(n for n in os.listdir(dst) if n.startswith("SCAN-NOTES") and n.endswith(".md"))
        start.append(f"**{day}**")
        for n in htmls:
            start.append(f"1. Open `{n}` (this folder) in a web browser: the report for the day "
                         f"(self-contained, figures embedded; no Python needed).")
        for n in notes:
            start.append(f"1. Read `data/{day}/{n}`: short notes with a 'where to look first' table "
                         f"(times, recordings, sweep numbers).")
        start.append("1. Replay the data: double-click `run_player.bat` (Windows) or run "
                     "`sh run_player.sh` (Linux/macOS), after `pip install -r requirements.txt` once. "
                     "The timeline under the images carries the narrative rows (see below).")
        tl = os.path.join(dst, "TIMELINE.json")
        if os.path.isfile(tl):
            import json
            try:
                tdoc = json.load(open(tl, encoding="utf-8"))
            except ValueError:
                tdoc = {}
            brs = tdoc.get("brackets", [])
            names = tdoc.get("level_names", {})  # optional: what each bracket row means
            if brs:
                start.append("")
                start.append(f"   Timeline rows for {day} (top to bottom; first span of each row shown):")
                for lv in sorted({b['level'] for b in brs}):
                    b0 = min((b for b in brs if b["level"] == lv), key=lambda b: b["t0"])
                    n = sum(1 for b in brs if b["level"] == lv)
                    nm_ = names.get(str(lv))
                    start.append(f"   - row {lv}{(' = ' + nm_) if nm_ else ''} ({n} spans), e.g. \"{b0['label']}\"")
                start.append("")
        if os.path.isfile(os.path.join(dst, "DAYLOG.md")):
            start.append(f"1. `data/{day}/DAYLOG.md`: the full machine inventory of the day "
                         f"(every file, setting and note in time order).")
        start.append("")
    days = ", ".join(args.days)
    with open(os.path.join(out, "requirements.txt"), "w",
              encoding="utf-8") as f:
        f.write(REQUIREMENTS)
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as f:
        f.write(README.format(days=days, first=first, start="\n".join(start)))
    with open(os.path.join(out, "run_player.bat"), "w",
              encoding="ascii") as f:
        f.write(RUN_BAT)
    with open(os.path.join(out, "run_player.sh"), "w", newline="\n",
              encoding="ascii") as f:
        f.write(RUN_SH)
    with open(os.path.join(out, "main.py"), "w", encoding="utf-8") as f:
        f.write(MAIN_PY)

    # strip any bytecode caches (e.g. from a local test run) so the
    # bundle/zip ship clean
    for root, dirs, _files in os.walk(out):
        if "__pycache__" in dirs:
            shutil.rmtree(os.path.join(root, "__pycache__"))
            dirs.remove("__pycache__")
    print(f"bundle: {out}  ({total / 1e6:.1f} MB data, "
          f"{len(FILES)} scripts)")
    if args.zip:
        z = shutil.make_archive(out, "zip", out)
        print(f"zip:    {z}  ({os.path.getsize(z) / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
