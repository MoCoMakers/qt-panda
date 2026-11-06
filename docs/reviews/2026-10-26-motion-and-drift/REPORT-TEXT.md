<!-- Plain-text copy of index.html (published: https://claude.ai/artifact/Ktwm7HwmDgz1rxejm8b8zn). Regenerate after every republish. -->

# Scan paths branch: everything since the last merge
Knowledge transfer for the team · covers 2026-09-11 (last merge to main, PR #4, db74c7d) to 2026-10-26 · branch feature/scan-paths · written from the repository's own records: docs/DECISIONS.md, docs/test-plans/RESUME.md, the design and results documents, and the code
State in one paragraph. Nine commits since the merge (all dated 2026-10-23, bundling September and October work) plus a large uncommitted working tree: about 250 files, about 159,000 added lines (most of it analysis and documents). New firmware FW 5.7 is written and compiles cleanly with the Teensy toolchain, all warnings on, but has never been flashed or run on the rig. The PC suite passes: 269 tests, plus 1 compile check that runs only when the toolchain location is set. The operator commits and flashes; the commit groups are in RESUME.md. Bench validation (51 checks) is the next milestone.
What was learned
- Most scan time the junction is out of range: 49–59% of pixels without current, 20–28% clipped (32 recordings).
- The 158.7 Hz mechanical resonance dominates halted holds.
- The preamp is fast (≳ 6–16 kHz), not 400 Hz.
- Up/down distortion and drift are separate effects.
What was built
- FW 5.7: tick clock, richer line frames, scan paths, safety refusals, smooth X/Y.
- One reconstruction pipeline for live view and replay.
- Rebuilt Scanning tab, quality labels, copilot endpoints.
- Simulator, firmware port, emulator on the port, audits.
What is next
- Flash FW 5.7, then the bench list (V0–V6).
- Small-scan watchdog; recenter restarts the frame.
- Calibration on Au(111); hysteresis and creep on the rig.
- Cross-hatch drift solve; live drift monitor.

## 1 · Terms
The instrument scans a tip over a sample with an X/Y piezo; Z follows the surface under constant-current feedback. Firmware positions are 20-bit units; one 16-bit DAC code is 16 units. At 30 nm over 256 px, one pixel is about 0.117 nm (with the 5 nm/V placeholder calibration).
- **Tick**
  One firmware control interrupt; 10 µs at the normal 100 kHz rate (SETD 10). Every position and sample belongs to a tick.
- **Forward / back**
  The fast axis goes forward then back on every line (trace, retrace).
- **Up / down sweep**
  The slow axis climbs through one frame and descends through the next. The display folds both onto the same rows. ▲ = up, ▼ = down (D9).
- **Sweep number**
  A day's sweeps are numbered (#20, #1808). The numbering is frozen, so references in reports stay valid (D39, D47).
- **Error channel**
  Setpoint minus measured log-current per pixel. On gold it carries most of the morphology; Z barely moves.
- **In range / lost / clipped**
  A tick's current is usable, too small to measure (no current), or saturated (ADC clip ≈ 102 nA).
- **Line-number slip (R19)**
  FW 5.6 stamps every line after the first Y cycle one too high: a hidden two-row up/down offset. FW 5.7 fixes it; replay corrects old data.
- **Scan offset**
  XOFS/YOFS: the X/Y piezo position of the scan centre. The piezo moves the tip; the stage never moves.
- **Hysteresis**
  The piezo lands differently depending on direction. Repeatable.
- **Drift**
  The sample moving relative to the tip over time. X/Y drift and Z drift are separate (D18).
- **Up/down calibration**
  X/Y pixel offset that places down-sweep images onto up-sweep images (formerly "Drift corr").
- **Sidecar**
  The JSON file next to each .frames recording: settings, firmware, scan path, counts.
- **Copilot bridge**
  HTTP interface (port 8765) through which an assistant observes and, under gates, operates the GUI.
- **Emulator**
  A software Teensy that speaks the firmware protocol, used before any hardware run.

## 2 · Timeline
Sep 11PR #4 (stability testing) merged to main. Starting point of this handover.
Sep 17–18Directional lag measured: about 5 px = 400 µs = 1.29 nm one way. Setpoint bug: CCON sent without the preamp gain correction (320 instead of 1600). Three hypothesis notes written (docs/ai/hypotheses/).
Sep 24Last good-tip scanning day on disk (A1). Constant-current streaks: KIGA 1.1444 gives about 18 Hz loop crossover against 32.55 Hz lines. Most sweeps actually ran at 195.3 Hz because samples-per-pixel was truncated. 1,634 dropped lines in the main run. Noise cut from 48 to 20 pA by grounding a floating DSUB wire. Frame #1808 later became the simulation truth.
Oct 1Code review of FW 5.6. Its findings (RTRC direction, line-number slip, setpoint clamp, X/Y jump at RUN, torn lines, parser resync, naming, recenter, mid-scan geometry, 40 µs metadata, KIGA per tick) became the CR/R19 roadmap items.
Oct 8Streak follow-up plan written (docs/meetings/2026-10-streak-followup-plan.md).
Oct 15Bench measurement of the piezo driver voltages. "Scan Resolution Limits" report on Sep 24 data (1,125 sweeps, 22 action items), now a historical reference (D14).
Oct 16Hardware notes and software-usage notes started.
Oct 22KIGA sweep at 30 nm / 256 px / about 10.5 Hz / 500 pA through the copilot: 1.14, 2.3 and 4.6 clean, 9 unstable. The 158.7 Hz resonance identified. The tip crashed while parked at fixed Z before the run (19:10:30 per the open-issues file; about 19:13 per the streak plan), so later quality numbers come from a crashed tip. Drift 66–67 pm/s. Morphology and KIGA reports published (report v1 frozen, v2 separate).
Oct 23Built: RTRC fix (F2), RUN mode dialog and clip guard (F1), peaks-bright display (I-10). Written: open issues and tests, roadmap (85 items), decision log, physics models, simulation, pipeline v2 and scan-path designs. Simulators built (loop, tracking, scan, verification ladder). Pipeline v2 step 1 (shared reconstruct.py), scan_paths.py. PR1, HY1, RC1 analyses. Nine commits made.
Oct 24FW 5.7 written (A1–A11), compile-clean. PC v2 data path (V-frame reader, G records, timebase). Replay Run mode (B6), index fixes (CN6), sample tilt (D48). Discovery and system-identification study. GUI mockup approved; sample confirmed as Au(111) (D49).
Oct 25GUI rebuild C1–C5 (Scan panel, live non-raster grid, CR4/CR5/CR6, quality labels, copilot paths) with an end-to-end spiral test. Pre-bench audit: P1–P8, Q1–Q5, F2/F3/F5/F6; CRC in frames (D51); compile-time firmware checks (D52); firmware port found D53. Re-validation RV1–RV10. Offset slew (D61), HALT stops in place (D62). Project rules: stay inside the repo, no machine paths.
Oct 26Drift tracking recorded as a future option (D63). Drift-direction study; up/down calibration as reference frame and same-direction drift solve (D64). This handover.

## 3 · The instrument
Sources: docs/HARDWARE_NOTES.md, docs/DAC_BOOT_ORDER.md, docs/SYSTEM_LAUNCH_GUIDE.md. Items marked unverified in those notes stay unverified here.
Physical stack
- 3D-printed case on a plaster and sand base.
- Aluminium plate on four brass-tube posts over neodymium magnets: eddy-current damping, not maglev (despite the CAD folder name). Stick-slip on the posts is suspected; three tests listed.
- Faraday cage on the plate; controller board and Teensy 4.1 in a cubby below; DSUB cables up.
- Head: the "longboard" (piezo disc with stem and tip, sample plate, stepper screw-and-lever coarse approach). The wedge assembly is a future concept.
- Sample: Au(111) (D49). Lattice 0.288 nm, herringbone about 6.3 nm, monatomic step 2.35 Å.
Electronics
- Preamp V3: OPA828 transimpedance, 100 MΩ; RC filter about 53 kHz; second stage ×5 (unverified). Whether V3 was installed on Sep 24 is open.
- Piezo pads: VZ ± VX, VZ ± VY, with VZ = −2 × Z DAC and VX = +0.6 × X DAC (Oct 15); pad extremes ±13 V.
- Four AD5761 DACs (7.5 µs settling), LTC2326-16 ADC (250 ksps; BUSY not checked by firmware).
- Ground: header pins silkscreened AGND sit on the digital ground net, so USB ground joins analog ground.
- DAC range conflict between documents (±5 V vs ±3 V) still to reconcile.
Boot order failure. If the analog ±15 V comes up after the Teensy has configured the DACs, they reset silently: "Set Bias" looks fine in the GUI but the lines are dead. All four control-board LEDs lit = DACs unconfigured. Fix: Reset (RSET), then set bias again with the tip out of range. Prevention: analog power first, wait about 5 s, then USB.

## 4 · Field findings
Sep 24 (good tip)
- Streaks follow the loop lag: inside the lag bands, row-to-row differences are about 40× along-row.
- Constant height #932: trace/retrace offset 0 ± 1 px; constant current #1572–1578: a flat 12–13 px (≈ 1.5 nm), gone with the loop off.
- Only 44–50% of pixels carry usable current (RC1).
- 276 sweeps were flagged constant current but carried no signal (sysid).
Oct 22 (KIGA sweep, crashed tip)
- KIGA 9: current lost 60%, saturated 7%, Z swung about 11,000 codes; the Z guard halted it after 69 s.
- 158.7 Hz: sharpest line in every halted hold, up to 50× the band median; Z power ×4.5 at KIGA 2.3, ×19 at 4.6. Not mains, status stream, raw-tap rate or line rate.
- Running default set to KIGA 3.07 (⅔ of 4.6) until a good tip confirms 4.6 (D7).
- 19:51: the ADC read exactly 0 for 47 s; the 0 → 32767 substitution slewed Z from 65,468 to 0 in 0.2 s.
- Only 9–23% of pixels in range at every KIGA step (RV5): keep 4.6 for stability, not image quality.
Oct 23 learnings. Peaks now shown bright. The circled dot was a summit that became a hollow at least about 0.4 nm deep. Line-by-line drift removal raises up/down agreement 0.42 → 0.49. The setpoint selects a height layer of about 0.38 nm; it is not a contrast knob. Banding is broadband line-to-line jitter (39% of slow-axis Z power at 2–4-row periods), not an overlay tone. PC frame times are batched (median 91 ms vs mean 97.5 ms), so the firmware tick is the real clock (D16).

## 5 · Open issues and hypotheses
Source: docs/test-plans/2026-10-23-open-issues-and-tests.md (living), docs/ai/hypotheses/, docs/test-plans/phantom-offset-handoff.md.
| ID | Issue | Status |
| OI-1 | Most scan samples have no current (53–65% while scanning vs 0% halted) | investigating |
| OI-2 | abs() and the 0 → 32767 substitution; simulation: a signed offset cuts no-current 64% → 34%; low-setpoint trap below about 170 pA | investigating (fix F4) |
| OI-3 | Phantom offset: no-current reads −50 to −64 counts while scanning (−15 to −25 idle), a phantom ~170 pA; hypotheses X/Y pickup, Z motion, ground shift | open (bench T2) |
| OI-4 | Dark must mean valleys | fixed (I-10) |
| OI-5 | Bias, gap resistance, gain (49.6 mV / 500 pA ≈ 100 MΩ) | planned |
| OI-6 | Change KIGA live instead of stopping the scan | planned |
| OI-7 | Trace/retrace offset not recorded or compensated | to scope |
| OI-8 | Stage correction vs constant current; alpha-beta tracker simulated at 5.8 px (0.7 nm) | future (D63) |
| OI-9 | 158.7 Hz resonance; leading hypothesis a lever or plate mode | open (bench T7) |
| OI-10 | Calibration: 5 nm/V lateral and 3 nm/V Z are placeholders | open (T8 on Au(111)) |
| OI-11 | Raw-capture losses 4–9% early in a session; security software suspected | open |
| OI-12 | Unclean exits, naming, line numbering, empty day folder on import | mostly fixed |
| OI-13 | Tip crashed on Oct 22 | recover or replace |
| OI-14 | Streaks, cross-hatch | open (scan paths) |
| OI-15 | Getting 3D on purpose (5 options) | open |
| OI-16 | Z drift: about 12 codes/s at KIGA 3.067 after separating tilt (RV4; first split said 39) | open |
| OI-17 | Scan paths | built, bench pending |
| OI-18 | Trace/retrace dome | resolved: integral of the saturated error (sysid) |
Preamp smear (Sep 18). Streaks are bandwidth smear; along-row r = +0.91 vs across +0.39. Preamp attribution retracted the same day; PR1 later showed the preamp is fast.
Stretch compensation. Shift correction is worth +0.006 end to end; frame registration (+0.085) and trace/retrace folding (+0.046) are what help.
Piezo vs preamp time artefacts. Open, "start here": the lag is a fixed time (fraction doubles with line rate). Next: square-wave current injection, then piezo voltage probing.

## 6 · Simulation and physics models
Rule D25: simulate before any firmware. Rule D28: a reconstruction must recreate a known truth at ≥ 99% where the physics is known, shown with a ladder that adds one effect per layer. Sources: docs/SIMULATION.md, docs/PHYSICS_MODELS.md, software/pc/qtpanda/analysis/sim/.
Simulators
- loop_sim.py: tick-by-tick FW 5.6 constant-current loop. Calibrated to Oct 22 without fitting the second gain (KIGA 2.3: 61% / 9.1% no-current / clipped vs measured 61% / 8.4%). Found the low-setpoint trap: below about 170 pA the loop retracts without limit (rule D6: stay ≥ ~200 pA until F4).
- tracking_sim.py: drift-lock controllers on Oct 22 drift. None 115 px steady; per-sweep step 24 px; alpha-beta with velocity feed-forward 5.8 px (about 0.7 nm).
- scan_sim.py: full chain (truth, bit-exact positions, piezo with hysteresis and resonance, drift, tunnelling, preamp, ADC, firmware loop, binning, reconstruction, score).
- ladder.py: one effect per layer; truths.py: Sep 24 #1808 error channel (operator's pick, D27) and a synthetic gold field.
Reconstruction rules that reach ≥ 0.99
- Height from Z plus current (h = tip − gap(I)); Z alone tops out at 0.89 on #1808.
- Undo the preamp filter over fully valid windows only.
- Drop lost or clipped ticks instead of replacing them.
- Hybrid gridding (interpolate within ¾ px, else bin and fill).
- Actual (calibrated) positions, drift-shifted, Z ramp removed.
Final 2026-10-23: raster 0.995 (#1808), 0.991 (synthetic); every path ≥ 0.99 with full physics and calibrated positions. Hysteresis sensitivity: commanded positions 0.87 / 0.79 / 0.71 at 1 / 5 / 12%; actual positions ≈ 0.995.

### The regime matters more than the path (RV6, relief ×2 plus Oct 22 tilt)
| Line rate / KIGA | 200 pA | 500 pA | 1000 pA | 2000 pA |
| 2 Hz / 4.6 | 0.995 | 0.996 | 0.998 | 1.00 |
| 10 Hz / 4.6 | 0.51 | 0.88 | 0.98 | 0.99 |
| 30 Hz / 4.6 | 0.33 | 0.52 | 0.73 | 0.84 |
| 2 Hz / 1.144 | 0.61 | 0.93 | 0.97 | 1.00 |
| 10 Hz / 1.144 | 0.41 | 0.65 | 0.77 | 0.87 |
| 30 Hz / 1.144 | 0.31 | 0.44 | 0.64 | 0.65 |
Raster, combined-height correlation with truth. Bench guidance from it: image at ≤ 10 Hz with a setpoint around 1–2 nA, reference frames at 2 Hz, lattice calibration at ≤ 14 nm (the Au(111) lattice is not resolvable at 30 nm / 256 px).

### Physics registry (key values)
| Model | Value | Status |
| Tunnelling decay κ | 1.025 Å⁻¹ (literature for ambient gold suggests 0.4–0.5, which would double every height) | assumed; I(z) needed |
| Preamp bandwidth | ≳ 6–16 kHz (400 Hz ruled out, PR1) | estimated |
| ADC | 3.125 pA/count, noise 4 counts rms, clip 32767 ≈ 102 nA | measured |
| Loop identity | ΔZ = spp · KIGA / 65536 · mean error, R² = 0.998 on every constant-current recording; Kp = 0 | measured (sysid) |
| Loop crossover | about 15.7 Hz per unit KIGA (18 Hz at 1.14, 72 Hz at 4.6) | estimated |
| Lateral sensitivity | 5 nm/V placeholder | assumed (T8) |
| Resonance | 158.7 Hz, ζ = 0.05 | frequency measured in Z; lateral use assumed |
| Hysteresis | 5% of span (HY1: about 3%, 0–6%, mid-line) | plausible, uncertain ×2 |
| X/Y drift | 0.56 px/s ≈ 66 pm/s (Oct 22); 0.23 px/s (Sep 24) | measured |
| Junction window | about 3.1 Å (FW 5.6), 3.6 Å with F4; far side only 0.07–1.35 Å | estimated, κ assumed |
| Sample tilt | Oct 22 about 26,700 Z units across a sweep (mostly along Y), 5× the Z drift | measured (D48) |

## 7 · Analysis results
| Study | Question | Result | Where |
| PR1 | Is the trace/retrace shift a filter or a delay? | Edges stay 0.26–0.61 nm sharp where a 400 Hz filter would add 9–17 nm: preamp ≳ 6–16 kHz (about 2,400 edges). The shift is a ~1–3 nm direction-dependent position offset. "Persists at constant height" was later found unsupported (RV3). | analysis/pr1/ |
| HY1 | Fast-axis hysteresis from existing frames | Constant height: about 3% ± 2.5% mid-line separation (the earlier "0 ± 1 px" was a whole-line average). Constant-current dome mostly speed-dependent; a flat −7% Z offset unresolved. | analysis/hysteresis/ |
| RC1 | Does Z plus current beat the error channel on old data? | No: combined ≈ error (Sep 24 0.78 vs 0.79); only 44–50% usable current (Oct 22: 27%). Hence D35/D36: combined height waits for frame v2 and in-range scans. | analysis/rc1/ |
| SM1 | Sep 24 simulated at its own settings | Z flat, as real. The error channel only matches with a fast preamp (400 Hz 0.28 → 5 kHz 0.79). Usable current 82–100% simulated vs 44–50% real (A12, partly explained by relief ×2). | docs/SIMULATION.md §5.2 |
| System ID | What the 32 recordings (4,342 sweeps) can identify | Loop identity exact. The dome is the integral of the error (r = 0.99999). Out of range most of the time (49–59% lost, 20–28% clipped). About 40–45% of ticks carry no height information at any tested setting. Of 277 Z-at-rail sweeps 97% carry no signal. Old data identify about 4 parameter combinations. Priorities: current in range, then loop model, positions, drift, Z scale, preamp. | analysis/sysid/ |
| RV1–RV10 | Do earlier results survive the new corrections? | Stand: Oct 22 drift (−0.547 px/s), HY1 constant height, Sep 17 figures, RC1 on Sep 24. Moved: Z drift 39 → 12 codes/s; on-disk indexes pre-v6 change counts in 8 recordings and 18 timeline labels. Unsupported: slow-axis hysteresis reading, PR1 at constant height, saturation-driven streaks. | analysis/revalidation/ |
| Drift direction | Should drift compare only same-direction frames? | Yes: up↔down pairs match 6/9, 0/13, 2/15 and add error; same-direction pairs match 4–5/8, 10–11/12, 12/14 and give the same drift with tighter fits (Oct 22 standard error 0.041 → 0.011 px/s). Built as D64. | analysis/drift_direction/ |
| F6 corpus | Does the firmware read every command as meant? | 18,397 journaled sends (9,864 distinct) parse correctly; latent float hazards found and fixed on the PC (D60). | analysis/fwparse/ |
Oct 22 report scripts are archived in analysis/oct22/ (drift proof, line-by-line registration, KIGA ladder via the copilot, case studies, report builders). Published reports: Oct 22 v2 claude.ai/artifact/LqRJEE9pjqCwkczBi2iM6p; v1 frozen reference claude.ai/artifact/9aZPBvpbLL48iMj1j89Rxy. These links open for people the report has been shared with.

## 8 · Scan paths
Scan paths are an experimental option; the default raster is unchanged and bit-identical to FW 5.6 (D19). Every named path lives in code, versioned; released versions are never edited (D20). Every recording carries what is needed to rebuild each sample's position (D22). Design: docs/test-plans/scan-path-design.md.
Paths
- Raster (default), rotated raster (any angle, SROT).
- Cross-hatch: a sequence, not a path: odd frames transposed, keeping the shared corner seamless (D24).
- Archimedean spiral, Fermat spiral (out-in only; one-way spirals jump at every frame join and are refused, D53).
- Centre-return loops, spokes, rose.
- Custom file: simulation only; copied into the recording and hashed (D21); raster-as-custom-file reproduces the raster bit for bit (D26).
What the comparison showed
- With calibrated positions every path reaches ≥ 0.99 at ≤ 10 Hz and a ~2 nA setpoint; path choice then matters for smoothness, streaks and drift sensing, not accuracy.
- Curved paths: streak anisotropy about 1 vs 5.9 for raster, about 100× less drive near 158.7 Hz, 6–60× lower peak acceleration. A 15° rotated raster removes most streaks.
- Cross-hatch is the best two-frame option.
- Loops, spokes and rose leave 13–27% unvisited and fail the pixels-per-atom audit (raster 5.2 px/atom, borderline).
Implementation: scan_paths.py (PC, integer and bit-exact), scan_path_fw.hpp (firmware, line-for-line port, constexpr), the Scan panel in the GUI (section 11). Open decision D29: scan paths before or after calibration.

## 9 · Firmware FW 5.7
Location software/firmware/arduinosrc/main/. Design rule: every default reproduces FW 5.6 output, except the line-number fix, the RUN ramp and the offset slew; RAMP 0 restores the old jumps. Older versions 5.2–5.5 are archived under arduinosrc/versions/.
| ID | Change |
| A1 | Tick counter on every interrupt; random boot ID per power-up. The PC treats each boot as its own time epoch. |
| A2 | Line frame v2 ('V', opt-in with LFMT 2): tick, boot, sequence, frame, path, flags, plus per-bin signed-current sums and valid / clipped / lost tick counts. |
| A3 | R19 fix: line numbering resyncs at the line boundary. |
| A4 | A line overwritten while it is being sent is counted and flagged (torn). |
| A5 | Refuse DACX/DACY while scanning or ramping, DACZ while feedback owns Z. |
| A6 | RUN ramps X/Y to the scan start at scan speed. HALT stops X/Y in place (D62). |
| A7 | KPGA before KIGA no longer zeroes the integral gain. |
| A8 | RATE query; SPPR rounding option for samples per pixel. |
| A9 | PROT 2: newline-terminated commands with OK/ERR replies (default PROT 1 stays silent). |
| A10 | Scan paths: SPTH 0–5, SROT, SSEQ, PDMP position dump; overflow limits checked. |
| A11 | DIAG reports ISR cost in CPU cycles, tick, boot, refusals. |
| F2 / D1 | RTRC retracts to DAC 0 (fully away) instead of absolute 50000, which moved the tip toward the sample whenever Z was below 50000. |
| D51 | CRC-16 in every 'V' frame, computed outside the ISR (about 75 µs per 512-bin line). |
| D53 | Ramp arrival tick writes the exact target; scanning starts on the next tick. |
| D60 | PROT 2 parser no longer stalls on a bare '-'. |
| D61 | Offset changes while scanning glide at scan speed; flag 0x08 on affected lines. |
New commands
| LFMT 1/2 | Line frame format |
| VTHR lo hi / VOFS n | Valid-current band (64 / 32000) and ADC offset |
| RATE / SPPR 0/1 | Realised rate query; rounding |
| RAMP 0/1 | Smooth X/Y on (default) or FW 5.6 jumps |
| SPTH id p0..p3 / SROT c s / SSEQ 0/1 | Scan path, rotation, cross-hatch |
| PDMP n frame | Dump commanded positions (halted) |
| PROT 1/2 | Wire protocol |
Identity and diagnostics
```
QTPANDA-FW 5.7 CAPS:RUN,STRM,RAWD,SPPX,LRPT,DIAG,GABT,
TICK,LFMT2,SPTH,PROT2,PDMP,RAMP,RATE,BUSY,R19FIX,OSLW
```
DIAG adds torn_lines, isr_max_cyc, tick, boot, refused, last_refused, lfmt, path, ramp, xo, yo, xo_cmd, yo_cmd, prot to the FW 5.6 fields. The GUI enables experimental paths automatically when the caps include SPTH, and resets caps on every port open (D57).
Build (2026-10-26, --warnings all): no warnings in sketch files; code 78,948 bytes; RAM1 76,672 bytes free. ISR budget estimate: worst case (spokes) about 7.3 of 10 µs; bench V5.5 decides.

## 10 · Data format and pipeline
'V' line frame (big-endian)
| 0 | 0x56 ('V') |
| 1–16 | line u16, bins u16, tick u32, boot u16, seq u16, frame u16, path u8, flags u8 (0x01 transposed, 0x02 final line-repeat pass, 0x04 rotated, 0x08 offset slewed) |
| 17… | z i32[N], err i32[N], sum_adc i32[N], sum_log i32[N], n_valid u16[N], n_clip u16[N], n_lost u16[N] |
| end | status u8 (bit0 torn), CRC-16, 0x0A |
17 + 22·N + 4 bytes: about 11.3 kB per 512-bin line. The old 'L' frame is unchanged and remains the default until the bench gate.
Recordings
- .frames: 'F' records (v1, byte-identical to before) or 'G' records (every 'V' field plus PC time and a status byte).
- Sidecar format_version 2: firmware VERS, boot IDs, scan-path block, torn / CRC-bad / slewed line counts, exact drop count from the sequence.
- Settings block now real (CR7): ISR rate, samples per pixel as the firmware computes it (old recordings record it 4× low), realised line rate, setpoint in counts, Ki per second, calibration snapshot, up/down calibration, smooth X/Y.

### One reconstruction for live view and replay (D31)
reconstruct.py is the single place for the Y fold, trace/retrace split, sweep segmentation and display transforms. Replay runs the recorded stream through the same code the live view uses, and equivalence tests prove it pixel for pixel. One option model (RunOptions) travels with every image as provenance.
| Replay index | What changed |
| v2 | Shared fold; old recordings get slip-corrected rows by default with a change-log <base>.corrections.json and an exact revert (--stamped); sweep numbering frozen (D34, D39, D41). |
| v3 | Mixed-geometry recordings folded per epoch, old day numbers kept (#870a / #871+2 only where an old fold was wrong); timing check per sweep (D47). |
| v4 | Per-sweep sample tilt, separated from Z drift with up/down pairs (D48). |
| v5 | Quality labels: Z state (tracking / rail / frozen / retracted), no-current and clipped shares. |
| v6 | Each sweep's setpoint from the journaled SETP/CCON (Sep 17 ran the 5X preamp at 1,600 counts). |
Indexes rebuild automatically when their version is old; all 4,342 old sweep numbers map without a violation (P6). On-disk indexes are still pre-v6 until a day is opened in the player.
Time. timebase.py turns firmware ticks into time: per-boot epochs, 32-bit unwrap (11.9 h at 100 kHz, PC-assisted across long gaps), a lower-envelope fit of PC time against ticks, and separate fits across PC clock steps. Tested on a simulated 12.5 h recording: within 10 ms of the journal clock, rate within 1 ppm (D55).

## 11 · GUI, replay and copilot
Continuous Scan tab
- New Scan box first: path, rotation, sequence, per-path parameters. Experimental paths unlock when the firmware reports SPTH; a combination that cannot run blocks RUN with the reason.
- Derived numbers: realised line rate, frame time, tip speed, pixels per atom, coverage, drive near 158.7 Hz.
- RUN with feedback off asks: "engage, then run" or "constant height on purpose" (D2). Clip guard on by default (D3). "Smooth X/Y moves" switch.
- KIGA box unchanged, with a read-only "= Ki × ISR rate per second" line; an ISR-rate change rescales Ki (CR4). The calibration ISR rate is the only source of SETD (D59).
- Apply with new pixels, line repeat or path while running: HALT, apply, RUN as a new recording (CR5). A HALT always wins over a pending RUN (D56).
- Manual X/Y greyed while scanning, Z greyed under feedback. Sidebar narrowed to about 15%.
Live view and replay
- Live: peaks bright (D8), plane level, up/down calibration, a data-quality meter (in range / no current / clipped over the last 64 lines) and an out-of-range warning on the status line and in the journal. Non-raster paths are gridded by position. Right-click recenter fixed (CR6).
- Replay: rows (slip-corrected / stamped), direction filter, peaks bright, row align, plane level, up/down calibration (recorded / manual / off); stable sweep numbers; labels show Z state and current shares.
Copilot (HTTP :8765)
- GET/POST /scan/path: read or set the path (refused while running, or for experimental paths without SPTH).
- POST /scan/run takes mode: cc|ch (required with feedback off) and an optional path.
- A raw SETD now goes through the GUI so Ki is rescaled.

## 12 · Motion and drift (D61–D64)
Offset slew (D61). FW 5.6 applied an offset change on the next tick: a recenter could move 10,000 units (625 DAC codes) in one 10 µs tick into the 158.7 Hz resonance. FW 5.7 keeps a commanded and an applied offset; while scanning, the applied one moves toward the command at the scan's own speed. During the start ramp the target moves with it; idle, it applies at once; RAMP 0 restores the jump.
HALT stops in place (D62). A HALT can follow a crash, and the clip guard sends HALT then retract, so a sideways move first would drag the tip across the surface. FW 5.2–5.6 never moved X/Y on HALT; FW 5.7 now matches.
_XOFS +10,000 while scanning, in the test geometry (20 samples/pixel, 32 px, scan 40,000 units): 80 ticks. At 512 px and 10 Hz a quarter-scan recenter takes about 12 ms. A recenter mid-frame still tears that frame; a GUI frame restart is proposed._
Drift tracking, future (D63)
- Off by default, not built.
- Corrections only between frames: one that changes inside a frame bends the image unrecoverably.
- The scan rate never changes.
- Step mode first (re-centre at each frame end), Rate mode later (constant correction speed through a frame, XDRF/YDRF).
- Every frame records its correction.
Up/down calibration and drift solve (D64)
- The live view's visual up/down calibration is now geometry: saved in every sidecar, used by replay by default, no wrap-around at the edges.
- Drift is solved from up and down chains separately (drift_chains.py), forward lines only, with each feature's own row times. Up↔down pairs only check the calibration.
- Default raster now; cross-hatch next; other paths refused for now.

## 13 · Switches and defaults
Every new behaviour has an on/off setting; recordings and results store which were in force.
| Where | Setting | Default | Stored |
| Scanning tab | Clip guard (fixed Z) | on | journal on trigger |
| Scanning tab | Smooth X/Y moves (RAMP 1/0 at every RUN on firmware with RAMP) | on | sidecar smooth_xy |
| Scanning tab | Scan path, rotation, sequence | raster, 0°, none | sidecar scan_path |
| Live view | Peaks bright, plane level, row align | on, off, as saved | ini |
| Live view | Up/down calibration on/off with X/Y | on | ini; sidecar updown_cal |
| Replay | Rows: slip-corrected / stamped | slip-corrected (old data) | provenance |
| Replay | Up/down cal: recorded / manual / off | recorded | provenance |
| Drift solve | Pairing same-direction / mixed; Z lines forward / both; use calibration; up↔down check | same-direction, forward, on, on | result options |
| Firmware | LFMT, PROT, RAMP, SPPR | 1, 1, 1, 0 (FW 5.6 behaviour except RAMP) | DIAG, RATE |

## 14 · Verification and audits
Layers of checking
- Equivalence gates: the new shared code reproduces the old live and replay output pixel for pixel before any change of behaviour.
- Literal firmware port fw_ref.py: the FW 5.7 ISR in Python, tick by tick. It found D53.
- Emulator on the port (D54): the emulator's scan runs fw_ref, so its frames, ramps and flags are the firmware's.
- Compile-time checks (D52): the Teensy compiler evaluates the firmware's path maths, CRC and slew rule against the Python references with static_assert (47 path configurations, 6,840 ticks, 108 slew cases). A planted wrong value fails the build.
- End-to-end GUI tests: the real GUI, the HTTP bridge and the FW 5.7 emulator (spiral run, restart races, stale capabilities).
- Bench list: everything only the rig can show.
Pre-bench audit (docs/test-plans/pre-bench-audit.md)
- P1 emulator on the port · P2 timebase over 12.5 h · P3 HALT beats a pending RUN · P4 capabilities reset on open · P5 live and replay labels agree · P6 sweep numbers stable · P7 scripts read through the logger · P8 one SETD source: done
- Q1 setpoint per sweep · Q2 index build 71 s → 37 s · Q3 CRC · Q4 decode speed · Q5 flaky tests: done
- F1 path maths, F2 port, F6 parser: done; F3 ISR budget estimated; F5 slew built, watchdog open; F4, F7–F9: bench
- S1–S5 simulations: open (S1 partly covered by RV6)
| Test file | Verifies |
| test_reconstruct_equivalence.py, test_reconstruct_live_equivalence.py, test_live_raster_reference.py | Shared pipeline = old live and replay output |
| test_sweep_index.py, test_numbering_invariant.py | Index versions, frozen numbering, change-log, revert |
| test_scan_paths.py, test_scan_panel.py, test_live_grid.py, test_run_b6.py | Bit-exact paths, panel gating, live grid = replay, live paint = replay |
| test_frame_v2.py, test_timebase_p2.py | 'V' decoding, logging, timebase over long recordings |
| test_fw57_emulator.py, test_fw_ref.py, test_emulator_fwref.py, test_fw_args.py, test_fw_path_compile.py | Firmware behaviour, port, emulator, parsers, compile check (opt-in) |
| test_offset_slew.py, test_drift_chains.py | Slew rules; drift solve on synthetic truth |
| test_clip_guard.py, test_retract.py, test_quality.py, test_quality_live_replay.py, test_gui_scan_rebuild.py | Safety rules, quality labels, GUI behaviour |
| test_e2e_spiral.py, test_e2e_restart.py, test_e2e_caps.py | Real GUI + bridge + emulator end to end |
Tests keep all scratch data in software/pc/qtpanda/tests/_tmp/ and never write to the real data or settings (tests/conftest.py).

## 15 · Decisions D1–D64
Full text with owner and basis in docs/DECISIONS.md. Status here is current; some entries in the log itself still read "pending" or "not built" and need updating (section 20).
| ID | Decision | Status now |
| D1 | RTRC retracts to fully away | built, not flashed |
| D2, D3 | RUN with feedback off states its mode; clip guard on by default | built |
| D4 | No approach, flashing or actuation without the operator; emulator first | standing |
| D5 | Refuse DAC writes that would fight the scan or feedback | built (A5) |
| D6, D7 | Setpoint ≥ ~200 pA until F4; running KIGA 3.07 | active |
| D8, D9, D10 | Dark = valleys; ▲/▼ naming; tracking monitor before correction | active |
| D11–D15 | One artifact per review with local copy; Oct 22 v1 frozen; operator commits; Oct 15 report historical; decisions written down | active |
| D16, D17 | Firmware tick is the clock; tick + boot ID in every record | built (A1) |
| D18 | X/Y drift and Z drift are separate phenomena | active |
| D19–D24, D26 | Scan paths: optional, versioned, custom file, no orphan frames, firmware modes, cross-hatch as a sequence, raster-as-custom gate | built |
| D25, D27, D28 | Simulate first; #1808 error channel as truth; ≥ 99% standard of proof | met |
| D29 | Scan paths before or after calibration | pending |
| D30, D35, D36 | Combined height in simulation; not on v1 data; real data after frame v2 and in-range scans | active |
| D31, D32, D33 | One pipeline for live and replay; mode-first settings panel; frame v2 | built |
| D34, D39, D41, D47 | Slip-corrected old data with change-log and revert; frozen and preserved sweep numbers | built |
| D37, D38 | Readiness split, superseded by "build everything now, behind toggles" | D38 active |
| D40 | Deterministic code from GUI actions, not runbooks | active |
| D42–D45 | No unsolicited firmware lines; FW 5.7 time base and frame details; defaults vs 5.6; path maths verified with the Teensy toolchain plus PDMP | built; bench pending |
| D46 | Flash deferred; build forward; rig checks collected in one list | active |
| D48, D49 | Sample tilt measured, never read as Z drift; sample is Au(111) | active |
| D50 | GUI rebuild C1–C5 as built | built |
| D51–D60 | CRC; compile-time checks; port findings; emulator on the port; timebase; HALT beats RUN; caps per connection; live/replay agree; one SETD source; parser corpus | built |
| D61, D62 | Offset glide; HALT stops in place | built, not flashed |
| D63 | Drift tracking: experimental, off, between frames only | future |
| D64 | Up/down calibration as reference frame; same-direction drift solve | built (raster) |

## 16 · Assumptions register
| ID | Assumption | Status |
| A1 | Sep 24 is the last good-tip scanning day on disk | open |
| A2 | #1808 error-channel heights are a lower bound | stated |
| A3 | Hysteresis 5% of span | plausible (HY1 about 3%) |
| A4 | Preamp 400 Hz | wrong: ≳ 6–16 kHz (PR1) |
| A5 | v1 mean error ≈ mean log-current | too crude (RC1) |
| A6, A7 | Drift linear within a run; PC line timing adequate for drift | partly checked; accepted until tick stamps |
| A8 | 1 px = 0.117 nm at 30 nm / 256 (5 nm/V placeholder) | stated (T8) |
| A9, A12 | Simulator Z-only need not match; simulated current mostly in range | A12 wrong for real data: next simulator fix |
| A10, A11 | Fair path comparison needs matched tip speed; old sidecars record spp 4× low | rule; known bug fixed for new recordings |
| A13 | Old recordings unaffected by the KPGA bug | checked: not affected |
| A14, A15, A17 | Relief fitted ×2 (degenerate with κ); pixel-mean thresholds approximate validity; rail or frozen sweeps are not imaging | stated |
| A16 | Sample is gold leaf | superseded by D49 (Au(111)) |

## 17 · Bench list and next steps
Single list: docs/test-plans/bench-validation-fw57.md. Nothing on it has run yet. Safety rules apply throughout: no approach without the operator; checks after flashing are observe-only or retract-direction.
| Section | Checks | Highlights |
| 0 · Before flashing | 3 | FW 5.6 reference scan and DIAG line; compile from the commit being flashed |
| 1 · Flash and identity | 5 | VERS caps, DIAG fields, boot state, ISR cost |
| 2 · Default reproduces FW 5.6 | 8 | Same images as 5.6; RUN ramp; HALT stops in place; RAMP 0 |
| 3 · Safety refusals and protocol | 4 | DAC refusals, PROT 2 |
| 4 · Frame v2 and PC pipeline | 8 | 'V' content, timing, USB throughput, CRC |
| 5 · Scan paths | 6 | PDMP bit-exact against scan_paths, path limits, first non-raster scan, ISR budget per path, offset glide |
| 6 · Physics and model validation | 17 | Preamp roll-off (CN5), KIGA × line-rate grid, constant-height frames, large-area survey, up/down calibration on FW 5.7 (V6.16), offset step for forward vs averaged Z (V6.17) |
| 7 · Follow-ups | 6 | X/Y readback after HALT; Docker emulator; archive FW 5.7 once it passes |
Before the bench
- Small-scan watchdog: a small scan's start ramp can take 5.3 s; the GUI gives up after 3 s. PC-only fix: wait for the predicted ramp.
- Recenter during a scan restarts the frame (HALT, move, RUN).
- Commit the working tree (operator), compile from that commit.
- Recover or replace the tip (OI-13).
After the bench
- Calibration on Au(111): lattice, steps, then the hysteresis and creep tests (HY2–HY4, T8).
- Frame v2 as the default after its gate; combined height on real data when current is in range.
- Offset fix F4 (signed current instead of abs()).
- Cross-hatch drift solve; live drift monitor (G-ST1); drift tracking Step mode (D63).
- Re-run day timelines for Sep 17, Sep 24, Oct 22 (RV10), at the operator's choice.
Roadmap with scores: docs/test-plans/roadmap.html (85 items across bench, analysis, firmware, GUI, hardware, documentation; milestones M1 safety to M8 mechanics).

## 18 · How to run things
Test suite (from software/pc/qtpanda)
```
QT_QPA_PLATFORM=offscreen python -m pytest -q tests
```
Expect 269 passed, 1 skipped. The skipped one is the firmware compile check; it runs when the two toolchain variables below are set.
Firmware compile check
```
export QTPANDA_ARDUINO_CLI=<path to arduino-cli>
export QTPANDA_ARDUINO_LIBS=<Arduino libraries folder>
python software/firmware/tests/path_check/gen_path_check.py
```
Builds into the gitignored build/ folder. To keep the toolchain's cache and temporary files inside the repo too, set ARDUINO_BUILD_CACHE_PATH and TMP/TEMP to folders under it (the script does this for its own build).
GUI with the copilot bridge (from software/pc/qtpanda)
```
python main.py --port COM5 --copilot 8765
```
Validate changes on the emulator first: the emulator device speaks FW 5.7; EMU56 gives FW 5.6 behaviour.
Drift measurement
```
python analysis/fiducial_drift.py 2026-Oct-22 20 31
python analysis/fiducial_drift.py 2026-Oct-22 20 31 --pairing mixed --z-lines both
```
Day numbers are the player's display numbers. Indexes are built in memory; nothing is written next to recordings.

## 19 · Where things are
| Area | Location |
| Start here | docs/test-plans/RESUME.md (state and log), docs/DECISIONS.md, docs/test-plans/roadmap.html |
| Plans and issues | docs/test-plans/: open issues and tests, pre-bench audit, bench validation list, pipeline v2 design and build plan, scan-path design, phantom-offset handoff |
| Models and simulation | docs/PHYSICS_MODELS.md, docs/SIMULATION.md, software/pc/qtpanda/analysis/sim/ |
| Instrument | docs/HARDWARE_NOTES.md, docs/DAC_BOOT_ORDER.md, docs/SYSTEM_LAUNCH_GUIDE.md |
| Investigations | docs/meetings/, docs/ai/hypotheses/, docs/stm-techniques-backlog.md, software/pc/qtpanda/analysis/ (pr1, hysteresis, rc1, sysid, revalidation, drift_direction, oct22, fwparse, ui1) |
| Firmware | software/firmware/arduinosrc/main/ (FW 5.7), arduinosrc/versions/ (5.2–5.5), software/firmware/tests/path_check/ |
| PC core | software/pc/qtpanda/: reconstruct.py, scan_paths.py, timebase.py, drift_chains.py, fw_ref.py, fw_args.py, frame_crc.py, serial_reader.py, frame_logger.py, clip_guard.py, settings_store.py |
| PC GUI | main.py, scan_panel.py, layout_compact.py, live_raster.py, scan_controller.py, copilot_bridge.py, replay/sweep_player.py, replay/sweep_index.py |
| Emulator and tests | software/pc/qtpanda/emulator/firmware_emulator.py, software/pc/qtpanda/tests/ |
| User guides | software/pc/USER_GUIDE.md, docs/replay-usability-guide.md, docs/software-usage/ |
| Reviews | docs/reviews/2026-10-24-build-and-sysid/, docs/reviews/2026-10-26-motion-and-drift/ (this page) |

## 20 · Documentation to fix
Found while writing this handover. None of these change a result; they change what a reader might believe.
- DECISIONS.md: D5, D17, D31, D32, D33 still say pending or not built (they are built), and its open decision queue lists items already decided (D34, D33).
- PHYSICS_MODELS.md §4 and SIMULATION.md §3 call 5% hysteresis "probably too large"; HY1 does not support that.
- scan-path-design.md §7–8 still cite a ~400 Hz preamp and treat OI-18 as open; PR1 and the system-ID study settled both.
- Roadmap statuses lag the code (for example PL1 "approved" though built; CR1–CR8, F9, PL2 "open"/"proposed" though built in FW 5.7 and the PC). I-1 is "done" in the roadmap but "next" in the open-issues file.
- data-pipeline-v2-design.md §1.1 omits flag 0x08 and the newer DIAG fields; the build plan says u8 counts where the code uses u16.
- The Oct 22 crash time differs between documents (19:10:30 vs about 19:13).
- The streak follow-up plan's KIGA decision line is still blank (3.07 was applied, D7).

## 21 · Working rules
- Safety first. No approach, flashing or hardware actuation without the operator; validate on the emulator first (D4). Control is shared: never quit the GUI without checking.
- Stay inside the repository. Nothing outside it is read, written or run without asking, including temp folders and the toolchain.
- No machine-specific paths in committed files. Use paths relative to the file, data_paths.DATA_ROOT, or environment variables.
- Leave recordings alone. Raw .frames are never modified; corrections carry a change-log and a revert.
- Write decisions down as they are made (D15), with owner and basis.
- Deterministic code, not runbooks (D40): what the pipeline needs runs from GUI actions, with visible status.
- Every new behaviour gets a switch and a record; the default route stays today's scanning until a bench gate.
- Name what moves: the tip, the piezo, the stage or the picture.
- The operator commits and flashes (D13).
