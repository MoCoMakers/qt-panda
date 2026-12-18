# QTPanda — Homebuilt STM Control Software

Control software and firmware for a scanning tunneling microscope (STM), in
the tradition of home-built STMs like
[Dan Berard's](http://dberard.com/home-built-stm/) and MechPanda's
[Red Panda STM](https://github.com/MechRedPanda/red-panda-stm)
([build video](https://www.youtube.com/watch?v=7N3OqTEq08g)). A **Teensy 4.1**
runs the real-time control loop; a **PySide6** desktop app drives it, images
the surface, and records everything for faithful replay.

## Getting Started

Install the Python dependencies (Python 3.10+):

```bash
pip install -r software/pc/requirements.txt
pip install -r software/pc/requirements-dev.txt   # optional: tests + offline analysis
```

Run the app:

```bash
cd software/pc/qtpanda
python main.py                              # GUI only
python main.py --port COM5                  # connect to the instrument
python main.py --port COM5 --copilot 8765   # + let an LLM drive it (see below)
```

**First run, no setup step.** The GUI's settings live in
`software/pc/qtpanda/qtpanda.ini` (local bench state, not in git). On a fresh
clone the first `python main.py` creates it automatically from
`qtpanda.ini.example`: the documented safe defaults, **preamp 1X** (all data so
far was taken at 1X), and no bench-specific values. On Linux/macOS the Windows
port name (COM5) is left out; pass `--port /dev/ttyACM0` (or your device), or
pick it in the GUI. Deleting `qtpanda.ini` resets to these defaults.
`QTPANDA_SETTINGS=<file.ini>` points the GUI at another settings file.

## Using the Software

Once connected (press **Open**, or launch with `--port`), a full-session
recording starts automatically — everything is saved verbatim and can be
replayed offline.

- **Scan** (Scanning tab) — a slow, settled single image; good for a first look.
- **Continuous Scan** tab — set the size in nanometres and press **RUN** for
  live imaging; use **Auto Levels** to see contrast.
- **Starting defaults worth considering**: a small bias (e.g. −0.2 V); the
  **preamp gain** (1X / 5X) set to match your hardware; and on the Z slider,
  remember **down = toward the sample** — approach gently.

## Control it with an LLM

Launch with `--copilot 8765` and an LLM like **Claude** can control every
aspect of the instrument and read every value — it drives the real on-screen
controls, so its actions appear in the GUI and are logged. Just ask in plain
language:

- *"Run a 30 nm continuous scan."*
- *"What does the journal say happened in the last 2 minutes?"*
- *"Set the bias to −0.2 V and retract 5 steps."*

*(The underlying HTTP API for scripting is documented separately in `software/pc/CHANGELOG.md` and the code.)*

## Your data — where it goes, and replaying it

Everything the instrument records lands **automatically** in one place:
`TeamUpdate/data/<2026-Jul-26>/` — one flat, self-describing folder per
day, created on first use (session journal, 200 Hz status, 25 kHz raw
ISR tap, scan frames, images, screenshots — all timestamped and
session-tagged). `software/pc/qtpanda/data_paths.py` is the single path
authority; nothing saves anywhere else.

Review any day, fully offline (`software/pc/qtpanda/replay/` — or the
GUI's **Review Day** button):

```bash
cd software/pc/qtpanda/replay
python sweep_player.py 2026-Jul-15      # A/B sweep player: scrub, compare, export, GIF
python daylog.py 2026-Jul-15            # day inventory; --at <time>; --coverage
python make_bundle.py 2026-Jul-15 --zip # self-contained team bundle (recipient: python main.py)
```

**The day's narrative (default: the Claude skill).** Ask a Claude
session to `/timeline 2026-Jul-15` — it consolidates the day and reads
the journals, then writes `TIMELINE.json` (labeled activity bands,
milestones, a bracketed change-event report — operator notes carried
verbatim) which the player renders. This is the intended, primary path.
A linter (`timeline_doc.py <day> --check`) gates every generated file
before the viewer sees it. The same AI answers forensic questions
("what was recording at 03:28:01?") via `daylog.py --at`.

*Fallback, no LLM available:* `python timeline_doc.py <day> --draft
--promote` writes a lint-clean timeline with machine labels — complete
but plain; rerunning the Claude skill later upgrades it in place.

Details: `docs/replay-usability-guide.md` and
`docs/replay-feature-scope.md`.

## Firmware

The firmware is an Arduino sketch: open
`software/firmware/arduinosrc/main/main.ino` in the Arduino IDE and flash it
to the Teensy 4.1 (board: `teensy:avr:teensy41`). The current version is
**FW 5.9** (reports `QTPANDA-FW 5.9 … MOTQ` to `VERS`; motor moves no longer
stop scan lines or the raw tap). It needs the Arduino `Stepper` library
(bundled with the Arduino IDE) on the library path.

**After every flash, check the control-loop rate.** The firmware boots at
25 kHz (40 µs per tick); the GUI is meant to set 100 kHz when it opens the
port. On 2026-12-17 that did not take effect after a reflash: the loop ran at
25 kHz until it was set by hand, and the images were half as good. Since then
the GUI checks it itself: about 1.5 s after opening the port it reads the rate
back (`DIAG`), resends `SETD` once if it is wrong, and otherwise shows
"WARNING: control loop runs at 25 kHz" on the status line and in the journal
(journal notes "port open: SETD …" and "control rate verified …"). Tested on
the emulator; the cause on hardware is not yet established.

## Testing without hardware

`python main.py --port EMU` runs the whole app against a software firmware
emulator (`software/pc/qtpanda/emulator/`) — handy for development with no
bench attached.

Test suite (needs `requirements-dev.txt`; runs offscreen, writes only to the
gitignored `tests/_tmp/`, never to your settings or data):

```bash
cd software/pc/qtpanda
QT_QPA_PLATFORM=offscreen python -m pytest -q tests     # Windows PowerShell: $env:QT_QPA_PLATFORM="offscreen"
```

## More

- **Hard-won learnings & non-obvious fixes:** `software/pc/CHANGELOG.md`.
- **Physics modeling harness** (drift, scan bandwidth, mechanics):
  `docs/ai/research-harness/` — see its own README.
