# Firmware archive

One folder per firmware version that ran on the Teensy: `fw-X.Y/main/` is the exact sketch, and
`fw-X.Y/README.md` says when it was flashed, its `VERS` build stamp, where the source came from and
how it was checked. The live, current firmware is always `../main/`.

| Version | Archived | Notes |
|---|---|---|
| fw-5.2 – fw-5.5 | reconstructions (2026-07-31) | see each README |
| 5.6, 5.7, 5.8 | **not archived** (accepted gap) | 5.6 = commit `90aae7c`, 5.7 = `d51e3d7`; 5.8 only in the local build folder of 2026-11-12 |
| fw-5.9 | exact, verified against the flashed build | flashed 2026-12-17 |

## Rule: archive every version you flash (whoever flashes, human or AI)

1. Before or right after flashing, copy `../main/` to `fw-X.Y/main/` (exact bytes; from the commit
   if it is committed: `git show <commit>:<path>`).
2. Write `fw-X.Y/README.md`: the `VERS` reply (with `BUILD:` stamp), flash date and time, the
   commit, what changed, and how the copy was checked against the compiled build
   (`software/firmware/build/<dir>/sketch/`, ignoring arduino-cli's `#line` headers).
3. Commit the archive together with, or right after, the firmware change.

Why: versions 5.6–5.8 were flashed without this step, and on 2026-12-17 nobody could point to the
exact 5.8 source except a leftover build folder.
