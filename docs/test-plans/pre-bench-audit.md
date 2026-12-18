# Pre-bench audit: what to check, simulate and investigate before the FW 5.7 bench day (living)

Audit of the pipeline v2 work (D38-D50) and the recent discussion. Each item: the risk, how to check it, and where it can be checked (**now** offline / **sim** / **bench**). Status: done, open, decision. Bench items are also in `bench-validation-fw57.md`.

## 1 · Findings from the quick checks run today (2026-10-25)

| # | Finding | Status |
|---|---|---|
| Q1 | **Old recordings do not store the 1X/5X preamp multiplier**, so a setpoint converted from `setpoint_pa` can be 5x off (Sep 17 ran 5X: 1,600 counts, not the 320 assumed). Fixed: the replay index (v6) takes each sweep's setpoint from the journaled `SETP`/`CCON` in force (exact firmware counts). Sep 17 tracking sweeps: 32% no current / 22% clipped (was computed at the wrong level); Sep 24 and Oct 22 unchanged. New recordings also store `setpoint_lsb` | done |
| Q2 | **Index build is slow on big days**: Sep 24 takes 71 s (quality labels + tilt per sweep). Every index-version bump makes the first player open of a day block that long | done (vectorised): Sep 24 71 s -> 37 s. `sweep_quality` per sweep in numpy (identical on all 4,307 sweeps, 3.9x), `read_records` parses 8 MB chunks (identical on all 32 recordings / 994,442 records, 1.9x), `plane_fit` by centred normal equations (= lstsq within 4e-10; collinear pixels now give None). Still open: the first player open of a day after an index-version bump blocks while it builds (background build with progress not done) |
| Q3 | **No frame carries a checksum.** A fuzzed mixed stream (300 random byte flips) parsed all 600 records without error: corrupted payload bytes become silent wrong pixels. The desync guard only catches impossible bin counts | done (D51): CRC-16 in the 'V' trailer, verified firmware == PC by the compiler; logger counts failures |
| Q4 | 'V' decode throughput: ~6,900 lines/s at 512 bins on this PC (firmware maximum ~195 lines/s) | done: ample headroom |
| Q5 | One test failed once under full-suite load and never in isolation: three emulator tests slept a fixed time and expected a minimum line count. Now they wait for the lines (10 s cap); full suite stable twice (174 + 5 known) | done |

## 2 · Firmware FW 5.7 (written, compile-clean, never executed)

| # | Risk | Check | Where |
|---|---|---|---|
| F1 | C++ path maths differs from `scan_paths.py` (translation slip, integer width, operator precedence) | `PDMP` vs `scan_paths.ticks()` (V5.1-V5.2). Earlier: a host build of `scan_path_fw.hpp` with the installed MSYS2 g++ (needs your OK: it builds a test binary) | done (D52): compile-time check with the Arduino toolchain; PDMP on the bench stays the final check |
| F2 | **ISR integration logic not modelled anywhere**: pathTick/frame counting, the transform applied to the raster's x_pos (which already includes xo), `frameOfTick` for cross-hatch, the deferred R19 resync with LRPT and non-raster frames, the ramp handing over to the first scan tick | write a literal Python port of the FW 5.7 `controlTick` steps 1 + 6 (like `FirmwareRasterRef`, extended) and compare positions, stamps, frame indices and 'V' header fields with `scan_paths` + the emulator | **now** |
| F3 | ISR time budget at 100 kHz (6,000 cycles): non-raster paths add int64 divisions (software on Cortex-M7), sqrt, sine lookups per tick; 'V' sums add per-tick work | count the 64-bit divide calls per path from the compiled ELF with the installed `arm-none-eabi-objdump` (no new tools), estimate cycles; bench: `DIAG isr_max_cyc` per path (V1.5) | estimate done (2026-10-25, from the compiled ELF + source): signed 64-bit divide = libgcc `__aeabi_ldivmod` -> loop-free `__udivmoddi4` (~120 instructions worst branch, <= 8 hardware udiv) ~150-200 cycles; isqrt ~300. Added per tick, worst: loops ~0.8 us, rose ~1.0, spirals ~1.5, spokes ~2.3 (6-7 divides) on top of FW 5.6's measured 4-5 us at 100 kHz -> spokes <= ~7.3 of 10 us (73%), all others <= 6.5. Fits; bench V1.5 (`DIAG isr_max_cyc` per path) decides. Mitigation ready if spokes overruns: cache the per-spoke values (m, T, th change once per spoke) -> ~2 divides/tick | bench |
| F4 | `preparePath` copies a 6 KB struct with interrupts off (once per geometry change) | measure the copy (bench DIAG overruns after IPLN/LRAT changes); option: swap a pointer instead | bench / small code change |
| F5 | Ramp edge cases: RUN during the HALT park ramp; HALT during the start ramp; XOFS/YOFS change during a ramp; very small scan size (speed 1 unit/tick: long ramps); DACX status vs real DAC after reset | simulated in fw_ref (2026-10-25): HALT during the start ramp parks smoothly (max step = ramp speed); RUN during the park ramp restarts from the DAC readback (<= 15 units, < 1 DAC code). **Found: XOFS/YOFS during the start ramp or while scanning jumps by the full offset change in one tick** (+10,000 units = 625 DAC codes; the live view's right-click recenter sends this, up to a quarter scan): the step into the 158.7 Hz stage that A6 removed at RUN. **Found: small scans ramp slowly** (speed floor 1 unit/tick: 5.3 s from a far corner at 100 kHz), longer than the GUI's 3 s no-frames watchdog. Offset slew built (D61, operator approved 2026-10-25): firmware slews offset changes at ramp speed, fw_ref/emulator mirror it, tests/test_offset_slew.py, compile-time vectors; bench V5.6. Still open: GUI watchdog waits for the predicted ramp time | slew built (compile + bench pending); watchdog: decision |
| F6 | PROT 2 parser vs `Serial.parseInt/parseFloat` (negative numbers, floats like `KIGA 4.6`, short names) | port the parser rules to Python and compare on a command corpus taken from all journals | done (D60): corpus clean; latent PROT 1 float hazards closed on the PC (`fw_float`); PROT 2 bare '-' stall fixed in firmware (compile-clean) |
| F7 | Busy refusals silently drop GUI writes the operator expects (Set All DAC sends DACZ while engaged) | GUI greys them (D50); journal the refusal count (DIAG) on the bench | bench |
| F8 | `Entropy.random()` at boot: blocking time and value spread | bench V1.3 (boot ID changes per power cycle) | bench |
| F9 | 'V' frames at the fastest line rates: USB bandwidth, torn lines | bench V4.7 | bench |

## 3 · PC side

| # | Risk | Check | Where |
|---|---|---|---|
| P1 | Emulator vs firmware divergences hide bugs (no ramp model, wall-clock pacing, synthetic 'V' sums, positions from scan_paths not from the firmware logic) | after F2: drive the emulator's scan from the literal port so the emulator inherits the firmware's logic | done (D54): emulator FW 5.7 scan = fw_ref; found missing header flags 0x01/0x04 and ramp time; tests/test_emulator_fwref.py |
| P2 | Timebase on real USB batching: latency spread, rare stalls, a tick wrap (11.9 h at 100 kHz) inside a recording | simulate a 12 h recording with stalls and a wrap (unit-level) | done (D55): found and fixed long-gap unwrap and PC clock steps; tests/test_timebase_p2.py |
| P3 | CR5 restart: HALT -> RUN timing with the stream handoff (300 ms); a second Apply during the restart | GUI test with the emulator (fake is_running is not enough) | done (D56): found a HALT inside the restart / ENGA window was overridden by the pending RUN (fixed); tests/test_e2e_restart.py |
| P4 | Capabilities lost on reconnect: VERS is asked only at stream start; a firmware swap without restarting the GUI | e2e: open EMU 5.7, close, open EMU 5.6 -> panel falls back to raster | done (D57): cannot happen today (no in-app close/reconnect: a firmware swap restarts the GUI); identity now reset on every open anyway; tests/test_e2e_caps.py |
| P5 | Live out-of-range warning uses the GUI setpoint; replay labels use the journaled one: confirm they agree on the same recording | replay an emulator session through both | done (D58): live used the box setpoint and ignored v2 tick counts (fixed); tests/test_quality_live_replay.py |
| P6 | Legacy numbering + slip correction + per-epoch fold together on the 6 multi-geometry files | already verified for #20/#22/#1586/#1808; add an all-days invariant test (every old number maps to the same first record) | done: all 4,342 old numbers on 4 days map (3,821 same, 161 split, 164 merge starts, 196 absorbed), 0 violations; old numbering snapshotted (`analysis/revalidation/old_numbering.json`) before any index rebuild overwrites it; tests/test_numbering_invariant.py |
| P7 | Analysis scripts with hand-rolled 'F' parsers fail on 'G' records (F-3) | route them through `frame_logger.read_records` | done: `analysis/oct22/ki_ladder.py` and `ladder_analysis.py` read via `frame_logger.read_frames` (identical on all 12,929 Oct 22 lines; 'G' now readable) |
| P8 | Copilot `/command` still allows raw SETD/SPPX/STRM: a raw SETD bypasses the Ki rescale | route SETD through the calibration path or rescale on journaled SETD | done (D59): also found the Calibration tab never sent SETD/KIGA on a rate change while connected, and unreachable rates (> 100 kHz, non-integer us) |

## 4 · Simulation that gives the bench day more to work with

| # | What | Why | Where |
|---|---|---|---|
| S1 | **Re-run the path comparison with the study's corrected regime**: relief doubled (junction mostly out of range), sample tilt, Au(111) steps (2.35 Å) on terraces, measured stage drift, Z drift; per path and per setpoint / KIGA / line rate | the earlier ranking predates the study (sim truths were too gentle) and the tilt term; gives a ranked list of paths and settings to try first, with predicted coverage and valid-current share | sim |
| S2 | Predicted junction window per setpoint vs the planned setpoint ladder (V6.8) | tells the bench which setpoints should change the lost/clipped split, and by how much | sim |
| S3 | Expected signatures for each bench test (V6.x): what a pass looks like in numbers | turns the bench list into pass/fail criteria | sim |
| S4 | Tilt vs Z drift separation under realistic noise and drift (does D48's up/down method hold when the current is 45% out of range?) | confidence in the tilt numbers before relying on them | sim |
| S5 | Au(111) calibration from the loaded sample (D49): at our pixel sizes and noise, is the 0.288 nm lattice or the ~6.3 nm herringbone detectable by `lattice_fft`, and how many frames are needed? | sets V6.6 expectations and scan size | sim |

## 5 · Recommended order before the bench day

1. **F2** literal port of the FW 5.7 ISR (catches logic errors the compile cannot), then **P1** (emulator inherits it).
2. **Q3 decision** (CRC in 'V'), and **F3** ISR budget estimate from the ELF.
3. **S1** path and settings ranking on the corrected regime, with **S3** pass criteria.
4. **P2-P8** small PC checks; **Q2** index build speed.
5. **F1** host build of the path maths if you approve using the installed g++ (otherwise PDMP on the bench covers it).

## 6 · Re-validation of earlier work (operator, 2026-10-25)

Findings of 2026-10-23..25 change inputs that earlier analyses used. Corrections now available in code: slip-corrected rows (D34), per-epoch fold (CN6/D47), the journaled setpoint per sweep (Q1), Z-state and in-range labels (D50), tilt vs Z-drift pairs (D48), the junction-window regime and fitted relief (study, A14). Each re-run compares old vs new numbers in a delta table; published artifacts stay frozen (v1, v2) and get a dated addendum where a conclusion moves.

| # | Earlier result | What may change it | Re-run | Priority |
|---|---|---|---|---|
| RV1 | Oct 22 report v2: up/down offset 8.4 px read partly as slow-axis hysteresis; drift registered line by line; the "hollow" | R19 slip (2 rows between up/down pairs); tilt is ~5x the Z drift across a sweep on Oct 22 (D48); 64-75% no current on Oct 22 (crashed tip) | offsets and drift on slip-corrected rows, tracking sweeps, in-range pixels; tilt removed before drift | high |
| RV2 | HY1 hysteresis ~3% (mid-line separation 0-6%) | R19 on the slow axis; the study shows saturation alone makes a 7 px trace/retrace shift in the error channel | HY1 restricted to in-range pixels and constant-height frames with current in range (few exist: say so) | high |
| RV3 | PR1: preamp >= 6-16 kHz; "shift persists at constant height" | its constant-height groups were no-signal or 100% clipped | keep the CC edge-width result; re-test the constant-height claim on in-range sweeps only, or mark it unsupported | high |
| RV4 | OI-16 Z drift split (+39 codes/s same-sample, -7 tilt part) | D48 tilt/Z-drift pairs; gain and time confounded | recompute per KIGA step with up/down pairs on tracking sweeps | medium |
| RV5 | Oct 22 KIGA sweep conclusions | per-step in-range share and tilt were not controlled | add per-step quality (in range, no current, clipped) and tilt to the KIGA table | medium |
| RV6 | Simulator back-test, ladder and path comparison | truths built from the saturating error channel (too gentle); no tilt | re-run with the fitted relief and tilt (= audit S1) | high (feeds the bench plan) |
| RV7 | RC1 (combined height no better than the error channel on v1) | Sep 17 setpoint assumed 1X (ran 5X); in-range masking per pixel | re-run with journaled setpoints and per-pixel in-range masks | low |
| RV8 | Sep 24 streak diagnosis (horizontal streaks = loop lag) | the saturated (relay-like) regime as the driver of the integrated error | check streak statistics vs in-range share per sweep | low |
| RV9 | Discovery study per-day figures for Sep 17 | setpoint 5x off (Q1) | re-run catalogue numbers for Sep 17 | low |
| RV10 | Day timelines / daylogs (sweep counts per region) | index v6 (CN6 refold of 6 recordings, quality labels) | regenerate drafts for affected days; diff region counts | low |

**Verdicts (2026-10-25, `software/pc/qtpanda/analysis/revalidation/REVALIDATION.md`):** RV1 drift and offset stand (slip-corrected auto offset 8.0 px = hand 8.4), hysteresis reading unsupported (84.5% out of range, nothing locks in range) · RV2 constant-height 3% stands, CC dome refined (saturated regime) · RV3 constant-height shift unsupported · RV4 moves (tilt-separated Z drift ~12 codes/s, not 39; per-gain unresolvable) · RV5 refined (≤ 23% in range at every gain; 4.0 never tracked) · RV6 refined (≥ 0.99 only at ≤ 10 Hz with ~2 nA) · RV7 stands on Sep 24, refined on Oct 22 (on shared in-range pixels combined ≈ error; Z alone repeats best) · RV8 refined: streaks sit in the in-range (transition) pixels but grow with in-range share, so saturation is not the driver; lag-tail length does not set streak strength day-wide; KIGA untestable (constant on Sep 24) · RV9 stands · RV10 moves (8 recordings refold; 18 narrative labels quote old counts: operator to re-run `/timeline`).


## 7 · Code audit of the uncommitted diff (2026-10-26)

Three parallel read-only reviews (firmware / PC control + serial / display + replay); the top items were re-checked against the code. Suite at the time: 269 pass, 1 skipped.

**Status 2026-10-26: all A1-A17 fixed (operator: fix all, D66), plus D65 (firmware settings report as the recording's reference).** Suite 315 pass, 1 skipped (compile, opt-in). Firmware compile-clean (2026-10-26, `--warnings all`, path_check PASS) and not flashed; bench checks V2.9-V2.11. Where each fix lives: firmware `stm_firmware.hpp` (A1 `reset`, A2 `start_continuous_scan`, A3/A4 `preparePath`, A17 clamps/denom/refusal tag), `binary_frame.hpp` (A7 `crcWriteStable`), `main.ino` (A16, A17 SCSZ clamp + pending-line flush, D65 `CFGR`/`reportConfig`), `scan_path_fw.hpp` (SP_MAX_TURNS); PC `main.py` (A3 key + box drag, A5 LFMT 2, A6 live view first, A8 order, A15, routing by record), `serial_reader.py` / `frame_logger.py` (A7), `fw_config.py` + sidecar (D65), `live_raster.py` (A9, A12, A13), `reconstruct.py` / `scan_paths.py` / `replay/*` (A6 bin sums, A10, A11, A14, tick index, CRC-bad exclusion, A17 slip inference; index v7), `fw_ref.py` + emulator (mirrors). Tests: test_bench_audit_fixes.py (8), test_live_raster_fixes.py (16), test_pipeline_paths_v7.py (22), updated test_emulator_fwref / test_fw57_emulator / test_e2e_spiral. Test files no longer use the system temp folder (conftest pins `tempfile.tempdir` inside the repo).

| # | Finding | Where | Severity | Verified |
|---|---|---|---|---|
| A1 | RSET during the RUN ramp: `reset()` does not clear `rampActive`/`rampThenScan`; the ISR keeps ramping from the old position (one-tick jump from centre) and starts a scan on arrival while the GUI shows stopped | `stm_firmware.hpp` `reset()`, `controlTick` ramp block | high (safety) | yes |
| A2 | RUN while scanning: no guard; counters reset with scanning on -> one-tick jump to the scan start, ramp and scan run together; `fw_ref.run()` has the same bug | `start_continuous_scan`, `fw_ref.py run()` | high (safety) | yes |
| A3 | Apply (or red-box drag) while a non-raster path runs resends SCSZ/LRAT/SPPX -> `preparePath` sets `pathTick = 0`: one-tick jump to the path start, and every later line is misplaced (segment != path position). `_cs_geometry_key` omits size, line rate, spp | `preparePath`, `main.py _apply_scan_values / _cs_geometry_key / _push_cs_geometry` | high (safety) | yes |
| A4 | Invalid path geometry set during the start ramp is refused but the scan still starts (only stopped if `scanningEnabled`) | `preparePath` | medium | agent |
| A5 | No PC code sends `LFMT 2`; firmware boots LFMT 1, so 'V' frames, CRC, tick counts, 'G' records never run from the GUI; copilot refuses LFMT | `main.py`, `copilot_bridge.py` | high (scope) | yes |
| A6 | Non-raster RUN builds the full-frame tick map on the GUI thread (`LiveGrid` -> `scan_paths.reconstruct`): ~51 M ticks at 512 px / 1 Hz / 100 kHz -> multi-second freeze or MemoryError, after HALT and the recording-stream pause (RUN never sent, recording gap) | `reconstruct.LiveGrid`, `main.py` RUN path | high | yes |
| A7 | CRC-failed / torn 'V' lines are displayed and used (live, monitor, replay); bad seq inflates drop count and boot IDs; CRC is computed before the blocking `Serial.write`, so a torn line shows as CRC-bad | `serial_reader.py`, `live_raster.py`, `reconstruct.py`, `binary_frame.hpp` | medium | yes |
| A8 | Switching spiral -> raster with LRPT n: LRPT sent before `SPTH 0`, firmware refuses it silently (PROT 1); runs LRPT 1 while sidecar says n | `main.py _cs_start_run` order | medium | yes |
| A9 | Live Plane level not throttled when Row align is off: ~12.6 ms/line at 256 px -> GUI saturates above ~80 lines/s | `live_raster.py update_line` | medium | agent (measured) |
| A10 | Raster cross-hatch: firmware transposes odd frames, live/replay fold them untransposed; flag 0x01 unread | `main.py` livegrid routing, `sweep_index` | medium | agent |
| A11 | Replay folds every recording as raster (no non-raster path in the app); FW 5.7 replay quality uses the error estimate, not `n_valid/n_clip/n_lost` (live vs replay disagree) | `sweep_index.py`, `sweep_player.py` | medium | agent |
| A12 | Right-click recenter ignores rotation (SROT) | `live_raster.view_to_offset` | low-medium | agent |
| A13 | Non-raster live view never auto-levels | `live_raster.set_external_images` | low | agent |
| A14 | Replay row align skips down rows with NaN edges (up/down cal dx != 0); live is NaN-aware | `reconstruct.display` | low | agent |
| A15 | Clip guard does not cancel a pending CR5 restart RUN (tip already retracted) | `main.py _clip_guard_tick` | low | agent |
| A16 | `PROT 1` from PROT 2 still replies `OK PROT` (dead branch) | `main.ino` | low | agent |
| A17 | Smaller: unknown FW version gets the 5.6 slip correction; ini up/down cal dy -4 tuned on 5.6; sp_check does not bound R*phi for huge turn counts; DACX/DACY out-of-range stored raw (ramp starts from it); refusal tag says SPTH for LRAT/IPLN; PC spp rounding differs from firmware float32; emulator never produces torn/CRC-bad/gaps/clip counts | various | low | agent |
