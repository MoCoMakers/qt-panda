# qt-panda: rules for Claude

## Never leave the project folder without asking (hard rule)

Everything Claude reads, writes, lists or runs stays inside this repository (the folder that holds this file).
Before touching any path outside it, stop and ask: name the exact path, what you would do there, and why.

What counts as outside (all need a yes first, every time):
- The system temp folder and everything under it, **including the Claude Code session scratchpad**. The harness suggests it by default; do not use it here.
- The user profile's application data (e.g. the Arduino/Teensy core and toolchain), system program folders, other user folders, other repos.
- Running tools that live outside the project (objdump, nm, gdb, QEMU, arduino-cli). Running them also needs a yes, even read-only, and even when they write nothing.
- Code that would write outside the project when run. The test suite keeps `tmp_path` and its scratch data in `software/pc/qtpanda/tests/_tmp/` (gitignored, set in `tests/conftest.py`). The firmware compile check builds into `software/firmware/tests/path_check/build/` and runs only when `QTPANDA_ARDUINO_CLI` / `QTPANDA_ARDUINO_LIBS` are set, because it runs the toolchain outside the repo. The firmware-in-the-loop emulator (`software/firmware/host/`, D67) builds with the host compiler only when `QTPANDA_HOST_CXX` is set (operator approved the installed MSYS2 g++, 2026-10-26), into `software/firmware/host/build/`. Any new code must follow the same pattern.

Do instead:
- Temporary scripts, copies, build output and test scratch go in a gitignored folder inside the project.
- Not sure whether a path is inside? Ask.

Why: the operator (2026-10-25): leaving the folder is a violation of their guidance, and "something very bad". In one session Claude read the Teensy core, ran the toolchain's objdump, built firmware into the temp folder, probed the program-files folder for QEMU and used the session scratchpad, all without asking.

The claude memory folder is the one exception, because the harness sets it up for this purpose. A rule that needs a path outside the project, such as the user's global CLAUDE.md, also needs a yes first.

## Archive every firmware version you flash

Every flash gets an exact archive in `software/firmware/arduinosrc/versions/fw-X.Y/` (sketch + README with the `VERS` build stamp, flash time, commit, and a check against the compiled build). The rule and steps are in that folder's `README.md`. Why: 5.6–5.8 were flashed by Claude without archives (operator 2026-12-17: "you are not effectively versioning any more").

## No machine-specific paths in version control

Committed files never contain absolute paths of one machine (user names, drive letters, home, temp or application-data folders). Instead:
- Paths inside the repo are built relative to the file: `os.path.dirname(os.path.abspath(__file__))`.
- The data folder comes from `software/pc/qtpanda/data_paths.py` (`DATA_ROOT`), the single path authority; `QTPANDA_DATA` overrides it.
- An external tool's location comes from a setting or environment variable, with a clear error when it is missing.
- Committed code never imports from or writes to a temporary or session folder.

Why: the operator (2026-10-25): a hardcoded path in version control is bad practice. It breaks on any other machine or checkout, goes stale when folders move, and exposes a user name.
