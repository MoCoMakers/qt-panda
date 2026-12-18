# Bench validation list: FW 5.7 and pipeline v2 (living)

Everything built in pipeline v2 that can only be confirmed on the rig. Flashing is deferred (operator, 2026-10-24), so this list collects each follow-up as work lands. Run it in order on the bench day; record results in place (date, result, recording name). Safety rules apply throughout: no approach or toward-sample move unless the operator asks; post-flash checks are observe-only or retract-direction; the GUI's serial port is closed only with the operator's agreement.

Status keys: **open** (not yet run), **pass**, **fail** (with note), **n/a**.

## 0 · Before flashing

**Offline pre-check (D67):** with `QTPANDA_HOST_CXX` set, `pytest tests/test_fw_host.py tests/test_e2e_spiral.py tests/test_e2e_restart.py` runs the real FW 5.7 C++ on the PC (V2.10, V2.11, V5.1, V5.2 and the CFG report pass there as of 2026-10-26). The bench still decides everything timing-, USB- or analog-related.

| # | Check | How | Expected | Status |
|---|---|---|---|---|
| V0.1 | Record a FW 5.6 reference scan | Normal settings (10 Hz, 500 pA, KIGA 4.6, 512 px), one full frame, constant current | A `.frames` + sidecar to compare against after the flash | open |
| V0.2 | Note the FW 5.6 `DIAG` line | `DIAG` from the copilot or the console | isr_max_us, overruns, dropped_lines for comparison | open |
| V0.3 | Compile FW 5.7 from the commit being flashed | bundled arduino-cli (see the `teensy-flash-toolchain` memory) | clean, no warnings in sketch files. Working tree verified 2026-10-25 with `--warnings all` (code 79,076 B, RAM1 76,672 B free, controlTick 3,460 B); build in `software/firmware/build/` (gitignored), cache + temp kept there via `ARDUINO_BUILD_CACHE_PATH`/`TMP`. Re-run from the commit actually flashed | open |

## 1 · Flash and identity

| # | Check | How | Expected | Status |
|---|---|---|---|---|
| V1.1 | Flash FW 5.7 | arduino-cli upload, GUI port closed | upload OK; board re-enumerates | open |
| V1.2 | VERS | GUI opens port (stream starts, VERS asked automatically) | `QTPANDA-FW 5.7 CAPS:...,TICK,LFMT2,SPTH,PROT2,PDMP,RAMP,RATE,BUSY,R19FIX,OSLW`; the next recording's sidecar `firmware` field holds it | open |
| V1.3 | DIAG new fields | `DIAG` | torn_lines, isr_max_cyc, tick (rising), boot (non-zero, changes after a power cycle, not after RSET), refused=0, lfmt=1, path=0, ramp=1, xo=yo=xo_cmd=yo_cmd=0, prot=1 | open |
| V1.4 | Boot state | GSTS / status stream | bias 0 V, X/Y centred, Z retracted (unchanged from 5.6) | open |
| V1.5 | ISR cost | DIAG isr_max_cyc at SETD 10 while scanning (after V2.1) | below 6000 cycles (10 µs at 600 MHz) with margin; overruns 0. Compare to V0.2 | open |

## 2 · Default route reproduces FW 5.6 (plan principle 1)

| # | Check | How | Expected | Status |
|---|---|---|---|---|
| V2.1 | Default scan matches the 5.6 reference | Same settings as V0.1, same area | Same morphology; replay index builds; no slip correction applied (sidecar firmware 5.7) | open |
| V2.2 | R19 line numbering | Replay the V2.1 recording, `rows` = stamped | First frame stamps 0…511 then 0 (no early 0); up/down pairs aligned without the 2-row offset; re-measure the up/down offset (HY2) | open |
| V2.3 | RUN ramp (A6, CR1) | RUN from a non-centred X/Y; watch the X/Y DAC readback / status | X/Y travel to the scan corner at scan speed (no one-tick jump), then scanning starts; image identical to RAMP 0 apart from the start delay | open |
| V2.4 | HALT stops in place (D62) | HALT mid-frame, then GSTS / status stream | dac_x/dac_y stay at the last scan position (no move to the centre); Z unchanged under CC; the next RUN ramps from there without a jump | open |
| V2.5 | RAMP 0 revert | `RAMP 0`, RUN/HALT, XOFS while scanning | FW 5.6 behaviour: jump at RUN, offset change applies in one tick; HALT stops in place either way | open |
| V2.6 | KPGA keeps the integral (A7) | Halted, PI engaged at a safe setpoint only if the operator wants; otherwise check by DIAG/gain echo: `KPGA 0` then confirm loop still integrates (Z follows) | Ki_isr stays 300000 after KPGA alone | open |
| V2.7 | Realised rate (A8) | `RATE` at 10 Hz / 512 px / SETD 10 | `spp=19`, `hz=10.28` (truncation); sidecar `derived_samples_per_pixel=19` and `realised_line_rate_hz` match | open |
| V2.8 | SPPR 1 | `SPPR 1`, `RATE` | spp rounds to nearest (19 → 20 where 19.53) | open |
| V2.9 | Firmware settings report (D65) | VERS lists `CFGR`. RUN from the GUI (it sends `CFGR 1`); change the setpoint once while scanning; HALT | the sidecar has `fw_settings` (cmd RUN, tick, every field) and `settings_check` = [] (or a list that names a real difference, e.g. a clamp); `fw_changes` has the SETP report with a later tick; the journal shows "firmware applied SETP ... at tick"; no CFG line ever appears while idle (GSTS poll unaffected) | open |
| V2.10 | RUN while scanning / RSET during the ramp (audit A1, A2) | raster, retract-safe area, CC off: RUN, wait 2 s, send a raw `RUN `; then RUN and immediately `RSET` | second RUN: X/Y ramp from where they were (no step in the error channel); RSET: X/Y go to centre and stay (GSTS `is_scanning=0`, no lines arrive) | open |
| V2.11 | Running spiral + Apply (audit A3) | spiral, CC engaged: change only the setpoint, Apply; then change the scan size, Apply | setpoint: the path continues (no jump, CFG SETP ok=1); size: the GUI restarts (HALT, new recording, RUN ramps), never a one-tick jump | open |

## 3 · Safety refusals (A5, F9) and protocol

| # | Check | How | Expected | Status |
|---|---|---|---|---|
| V3.1 | DACX/DACY while scanning | Move the X/Y spin boxes during a scan | No X/Y jump; DIAG refused count rises, last_refused=DACX/DACY; GSTS polling never desyncs | open |
| V3.2 | DACZ while CC engaged | Move the Z bar while engaged | Refused, counted; Z stays under PI. **GUI follow-up:** grey out the controls (C4) | open |
| V3.3 | PROT 2 round trip | `PROT 2` then line commands from the copilot or a terminal; `PROT 1` back | `OK <cmd>` / `ERR ...` replies; 4-char mode restored | open |
| V3.4 | RTRC (F2, already in 5.7 source) | Engaged at a safe height, press RTRC | Z goes to the retracted end (DAC 0), never toward the sample | open |

## 4 · Frame v2 (A2, A4, LFMT 2) and the PC pipeline (B1-B3)

| # | Check | How | Expected | Status |
|---|---|---|---|---|
| V4.1 | LFMT 2 stream | `LFMT 2` while halted, RUN | GUI paints normally (v2 feeds the v1 path); recording has 'G' records; `read_frames` identical in structure to a v1 log | open |
| V4.2 | v1 vs v2 equivalence on hardware | Two back-to-back frames, LFMT 1 then LFMT 2, same area | z/err statistics match within the frame-to-frame noise; no extra drops | open |
| V4.3 | Tick time base | Timebase fit on the V4.1 recording | one epoch per boot; tick period = control_dt_us within ~50 ppm; PC latency floor and spread reported | open |
| V4.4 | Tick line index | `reconstruct.line_indices(mode="tick")` on V4.1 | equals the stamped lines (R19 fixed) | open |
| V4.5 | Validity counts | Retracted-tip scan (no current), then a tunnelling scan | retracted: n_lost ≈ spp, sum_adc ≈ spp × offset (measures the phantom offset, T2); tunnelling: n_valid dominant; clipped pixels show n_clip | open |
| V4.6 | VOFS | Set VOFS to the measured offset (V4.5) | lost/valid split moves accordingly; sum_adc centred | open |
| V4.7 | USB throughput and torn lines | LFMT 2 at the fastest planned line rate (e.g. 20-48 Hz, 512 px) for minutes | dropped_lines and torn_lines stay 0 (or are flagged, never silent); sequence gaps match DIAG | open |
| V4.8 | Boot change mid-session | Power-cycle the Teensy between two recordings (operator) | new boot ID; timebase starts a new epoch; nothing mis-joins | open |

## 5 · Scan paths (A10)

| # | Check | How | Expected | Status |
|---|---|---|---|---|
| V5.1 | PDMP raster | Halted: `PDMP 2000 0` | bit-identical to `scan_paths.ticks(default_block(spec))` (script to be provided: compares the printed lines) | open |
| V5.2 | PDMP every path | `SPTH` 1-5 with the defaults from `scan_paths.fw_commands`, plus `SROT` and `SSEQ 1` frame 1 | bit-identical to `scan_paths.ticks()`; any mismatch = C++ translation error, fix before any non-raster RUN | open |
| V5.3 | Path limits | `SPTH 1 10000000 0 2 1` | refused (counted); RUN with a bad geometry refused | open |
| V5.4 | First non-raster scan | After V5.1-V5.2 pass: choose a path in the Scan panel (it unlocks when VERS reports SPTH), retract-safe area, CC engaged, RUN | the journal shows SPTH/SROT/SSEQ before RUN; the live view grids a disc (spiral) / pattern by position; the sidecar records the path; replay `Run.frame` reconstructs; coverage as the panel predicted. Rehearsed end to end on the emulator (tests/test_e2e_spiral.py) | open |
| V5.5 | ISR budget per path (audit F3) | for each path at 100 kHz, 512 px: RUN 30 s, then `DIAG` | `isr_overruns=0`; `isr_max_cyc` below ~4,400 (spokes, the worst, estimated 4,400; others <= 3,900; raster ~3,000). If spokes overruns: per-spoke cache (audit F3) | open |
| V5.6 | Offset slew (D61, audit F5) | VERS lists `OSLW`. Raster, CC engaged, safe area, RUN at 512 px. Then right-click recenter by about a quarter scan; send `DIAG` straight after and again once it settles | the first DIAG shows `xo` between the old value and `xo_cmd`, the second shows `xo = xo_cmd`; the 'V' lines recorded during the move carry flag 0x08 (sidecar `n_offset_slew_lines` > 0, one contiguous run); the error channel shows no burst at the recenter beyond what a line turnaround shows; the image after the move is the new area, with no torn frame. Optional A/B (operator's call, it reproduces the old step on purpose): repeat with `RAMP 0` and compare the error channel at the jump | open |

## 6 · Physics and model validation (feeds the discovery study, roadmap #2)

Tests the simulator needs real numbers for. The study's ranked list (analysis/sysid/SYSID_RESULTS.md) will be merged here when it lands.

| # | Check | Measures | Status |
|---|---|---|---|
| V6.1 | Z sine sweep (R14) | Z transfer function: 158.7 Hz resonance, damping (res_zeta), amplifier bandwidth | open |
| V6.2 | Known lattice / herringbone (R13) | lateral calibration, px/nm | open |
| V6.3 | HY2 after R19 | slow-axis up/down offset with the slip gone | open |
| V6.4 | HY4 cross-hatch pair | X vs Y hysteresis and scale | open |
| V6.5 | HY3 creep | log-law after an offset step | open |
| V6.6 | Calibrate on the loaded Au(111) sample (D49): atomic lattice 0.288 nm or herringbone ~6.3 nm where resolved, monatomic steps 2.35 Å | lateral scale, step height (Z scale), a reference truth for reconstruction and for separating tilt from Y nonlinearity | open |
| V6.7 | v2 frames on any constant-current scan | true ADC offset and per-tick valid / clipped / lost shares (the junction-window model) | open |
| V6.8 | Setpoint ladder 200-2000 pA on one area | in-range current window vs setpoint | open |
| V6.9 | I(z) spectroscopy | kappa: breaks the relief x kappa degeneracy | open |
| V6.10 | Constant-height frames with the current deliberately in range | clean hysteresis (PR1's constant-height groups were mostly out of range) | open |
| V6.11 | KIGA x line-rate grid on one area (T3) | loop identity across gain and speed | open |
| V6.12 | Halted noise spectrum | preamp roll-off (CN5) | open |
| V6.13 | Large-area survey (>= 200 nm) | Au(111) terrace and step layout vs scan window (choose windows on one terrace) | open |

| V6.14 | Trace/retrace shift on in-range edges only (RV3: PR1's constant-height claim unsupported, best in-range group excluded) | lag vs position offset, clean | open |
| V6.15 | Imaging settings from RV6: line rate ≤ 10 Hz with setpoint ~1-2 nA; 2 Hz reference frames; V6.6 lattice at ≤ 14 nm / 256 px (not resolvable at 30 nm). Gain choice decided by V6.8 + V6.11, not by Oct 22 images (RV5: ≤ 23% in range at every gain) | settings for the first good images | open |
| V6.16 | Up/down calibration on FW 5.7 (D64) | the line slip is gone, so the old -4 rows no longer applies. Raster, CC, normal settings, several cycles: Compare Sweeps recommendation, then set it; `fiducial_drift.py` on the recording, whose up/down check should agree with the recorded value | calibration value per scan size / line rate (start a table); check agrees | open |
| V6.17 | Known offset step decides forward-only vs averaged Z (D64) | while scanning, one XOFS step of a known size (e.g. 2 nm), then hold; run `fiducial_drift.py` with `--z-lines forward` and `--z-lines both` | the variant whose restart-free jump matches the commanded step (calibrated nm/px) becomes the default; also measures creep after the step (HY3) | open |

Source for V6.14-V6.15: `software/pc/qtpanda/analysis/revalidation/REVALIDATION.md`. Source for V6.6-V6.13: `software/pc/qtpanda/analysis/sysid/SYSID_RESULTS.md` (ranked list). V6.1 (Z sine sweep, tap test) also covers the 158.7 Hz source.

## 7 · Follow-ups recorded while building (added as they arise)

| # | Follow-up | Source | Status |
|---|---|---|---|
| F-1 | GUI must reflect refused commands (grey out X/Y and Z controls while busy) and the X/Y position after HALT in the readback | A5/A6 (D44), D62 | greying DONE (D50); X/Y after HALT = where the scan stopped (no park, D62): check on the bench (status dac_x/dac_y after HALT) |
| F-5 | Live out-of-range warning and quality labels on real FW 5.7 data (v2 counts replace the error-channel proxy) | D50 | open |
| F-6 | Ki rescale when SETD / control rate changes: confirm the loop behaves the same (KIGA ladder at two ISR rates) | CR4, D50 | open |
| F-2 | Docker research-harness emulator (`stm_emulator.py`) does not speak FW 5.7 | step 2 | open (optional) |
| F-3 | analysis scripts with hand-rolled `.frames` parsers (`analysis/oct22/ki_ladder.py`, `ladder_analysis.py`) read 'F' only | plan risks | done (audit P7): both read through `frame_logger.read_frames` |
| F-4 | Archive FW 5.7 under `software/firmware/arduinosrc/versions/fw-5.7/` once it passes V2-V5 | convention | open |

## 8 · FW 5.8 and the observer frame (added 2026-11-05)

Source: `docs/reviews/2026-11-05-orientation-audit/AUDIT.md`, decisions D69-D74. **Gate:** the scan panel offers rotation + cross-hatch only on firmware reporting `XORD`; V8.3-V8.5 pass before any rotated or cross-hatch scan is used for data. Flash with the GUI port closed (operator).

| # | Check | How | Expected | Status |
|---|---|---|---|---|
| V8.1 | Identity | Flash FW 5.8; GUI opens the port (VERS) | `QTPANDA-FW 5.8`, a BUILD stamp, caps include `XORD`; the next recording's sidecar `firmware` field holds it | open |
| V8.2 | Power-on bias (D68) | Power-cycle, then GSTS | bias DAC 32331 (+40 mV) | open |
| V8.3 | Cross-hatch order | Halted: `PDMP` frame 1 with `SROT` 30 deg and `SSEQ 1` | bit-identical to `scan_paths.ticks(block, n, frame=1)` with sequence version 2 (the host test checks the same offline) | open |
| V8.4 | Live view = observer frame | Raster 0 deg, then 90 deg, then cross-hatch 0 deg on the same area, CC engaged | the same features in the same place and the same orientation in all three; the label under the panels names what was undone; Compare Sweeps says which parity it measured | open |
| V8.5 | Replay = live | Replay the three V8.4 recordings in the sweep player; export each as PNG, TIFF, GSF | the same orientation as live; GSF opens in Gwyddion at the right position (XOffset = corner) and size | open |
| V8.6 | Clamp flag (D74) | Raster with an offset that pushes the window past the DAC edge (the GUI refuses rotated footprints that leave the range; use a raw XOFS from the console) | the lines that clamped carry flag 0x10; the replay label counts them | open |
| V8.7 | Offset jump flag (D74) | `RAMP 0`, then change XOFS while scanning | the line with the jump carries 0x08 | open |
| V8.8 | Restart on geometry change (D72) | While scanning: change the line rate, then drag the red box to a new size | each causes one HALT, apply, RUN and a new recording; offsets dragged alone keep scanning | open |
| V8.9 | Physical orientation (Q-g) | Tip retracted; large X offset step, then Y; watch from above | record which way +X and +Y DAC move the tip; set `observer.HARDWARE_MAP` and mark it verified | open |
