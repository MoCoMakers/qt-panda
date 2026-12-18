# FW 5.9 — exact archive of the firmware flashed on 2026-12-17

- **Identity on the Teensy:** `QTPANDA-FW 5.9 BUILD:2026-12-17_18:55:52`, capabilities
  `RUN,STRM,RAWD,SPPX,LRPT,DIAG,GABT,TICK,LFMT2,SPTH,PROT2,PDMP,RAMP,RATE,BUSY,R19FIX,OSLW,CFGR,XORD,MOTQ`.
- **Flashed:** 2026-12-17 ~18:57 (Teensy 4.1, `teensy:avr:teensy41`), used for the whole
  2026-12-17 Au(111) bench session (TeamUpdate data day 2026-Dec-17).
- **Source:** `main/` here is the `software/firmware/arduinosrc/main/` tree of commit `1cc90bc`
  ("Firmware 5.9 (bench build 2026-12-17) …"), extracted byte for byte from git (25 files).
- **Verified against what was compiled:** every sketch file arduino-cli compiled that day
  (`software/firmware/build/fw59/sketch/`, local build output) is identical to the file here,
  once the tool's own additions are removed: a `#line 1 "<path>"` header on every file and one
  trailing newline on the merged `main.ino`. Files not compiled: `fun.py`, `log_table.v`,
  `motor_test.ino.TEMP` (kept because they are part of the committed tree).

## What changed since 5.8

- **Motor queue (MOTQ):** `MTMV` is queued and stepped from `loop()` (one step per 7,324 µs), so
  status, scan lines and the raw tap keep flowing during a move. Lines with motor steps carry
  header flag `0x20`. `MTOF` mid-move takes effect when the move ends; `RSET` clears the queue;
  `STOP` does not cancel a queued move. `APRH` still blocks and waits for the queue to empty.
- **Bench check 2026-12-17:** a 100-step move during a running scan lost 0 lines and left no raw
  gaps. Open: the status step counter lagged the move (~7 s for a 0.73 s move).

## Notes for the next flash

- The firmware boots at 40 µs per tick (25 kHz). The GUI sets 100 kHz at port open and, since
  2026-12-17, reads it back with `DIAG` and warns if it did not take (see the root README).
- 5.6, 5.7 and 5.8 were flashed without an archive here (accepted gap, operator 2026-12-17).
  5.6 and 5.7 are recoverable from git (`90aae7c`, `d51e3d7`); 5.8 only from the local build
  folder of 2026-11-12.
