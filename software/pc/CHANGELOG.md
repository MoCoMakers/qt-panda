# CHANGELOG — hard-won learnings

Not a release log — a record of the **big aha's and non-obvious fixes** so
the next person (or LLM) doesn't re-derive them the hard way. Newest first.

## 2026-12-17 — the control loop ran at 25 kHz for an hour; a fresh ini started at 5X

### Verify the loop rate after opening the port, don't assume it
After flashing FW 5.9 the firmware kept its 40 µs (25 kHz) boot default although the GUI sends
`SETD 10` at port open; the SETD is sent before the journal starts, so nothing showed it, and the
only hint was a one-line "firmware differs: dt_us 10->40" note at RUN. Same spot, same settings,
fixed by hand: in range 0.45 -> 0.89, lost 0.39 -> 0.04. FW 5.8 had not rebooted since November,
so the port-open SETD may never have been tested on hardware. The GUI now journals the SETD, reads
the rate back with `DIAG`, resends once, and warns on the status line if it still fails
(`tests/test_isr_rate_verify.py`, emulator only; the hardware cause is still open).

### A missing qtpanda.ini silently imported July's registry (preamp 5X)
`settings_store` drained the old Windows-registry store into any ini that did not exist. On this
bench the registry still held `preamp/gain = 5`, so a fresh clone or a deleted ini started at 5X
(5x the setpoint counts for the same pA), while a clean machine started at 1X. Found because
`test_conversions` failed only after a test had built the main window. Now a missing ini is
created from the shipped `qtpanda.ini.example` (1X, no bench state); the registry is read only by
an explicit `python settings_store.py --migrate` (`tests/test_settings_fresh_clone.py`).

### Tests that crash are not "known failures"
Eight tests had failed since 2026-11-05 and were carried forward as "known". Seven still asserted
the A12 behaviour (right-click recenter follows the scan rotation) that D69 deliberately replaced
(observer frame: offsets map with no rotation) - so the D69 contract had no test at all. One lacked
the FW 5.8 `XORD` capability. Updated to the current contracts.

## 2026-11-21 — "Board" becomes "Rig", and the software names no hardware (D77)

### Bench names don't belong in shipped code
The first setup list was seeded with our own rig and piezo names, and one of them was wrong
("Aluminum piezo": the aluminium part is the rig that holds the piezo). Other groups have very
different rigs, so the software now ships empty lists and each bench fills its own local
`hardware_setup.json` from the GUI. The category is "Rig" (key `rig`). A local file with the old
`board` key is migrated on load, and readers fall back to `board` for recordings from 2026-11-20.

## 2026-11-20 — recordings say which head and piezo made them (D77)

### The data could not tell Longboard from Mecca Pogo
The head was swapped on 2026-11-19 and no file recorded it; the scan sidecar did not even carry the
preamp gain its `setpoint_pa` assumes. Board and piezo are now dropdowns under the preamp selector,
backed by a local `hardware_setup.json`, and every sidecar / raw header / journal session carries
`setup` (board, piezo, notes, preamp gain). Changes are journaled like the preamp gain, so the
timeline draft brackets a day by setup automatically.

### A railed frame plane-levels into a clean-looking ramp
The 2026-11-19 'one clean image' in the live view was a frame with Z at its rail: Plane level fit
the flat railed region plus the edge band and painted the fitted plane as a smooth diagonal
gradient. The GUI's own 'clipped 100%' warning was the tell. Check the rail/clip status before
reading a smooth ramp as surface.

## 2026-11-05 — one observer frame for every view (orientation audit)

### A default argument hid a transposed replay for two weeks
Cross-hatch odd frames are Y-fast: the firmware transposes them and flags each line (0x01).
The flag was added to `LiveFold.add_line` as `flags=0`, and `frame_logger.read_frames` kept its
old 4-tuple by design (a test even forced v1 and v2 reads to match), so every caller that did
not pass flags compiled, ran and painted those frames untransposed: `replay_frames.py`,
Superscan, Compare Sweeps' axes. Three audits missed it because each fixed only where it looked,
and one "ruled out" the transpose with a test that could not have seen it. **Rule now:**
orientation is a required argument (`observer.Orientation`, no default), display code never
reads `read_frames`, and the golden test (`tests/test_observer.py`) samples an asymmetric
surface at the real commanded positions and must fail for each planted orientation bug.

### Rendered = every correction applied (D69)
`observer.py` is the last step before anything is shown or exported: scan frame → DAC frame
(rotation undone, both cross-hatch orders) → observer frame (DAC → what you see from above;
identity and labelled "unverified" until the bench check). Rotated rasters are rotated back
(D70; they used to be shown in scan axes with no label, upside down at 180°).

### Swap·R(θ) = R(−θ)·Swap
FW 5.7 rotated, then transposed cross-hatch odd frames, so with any rotation the two parities
showed the surface 2θ apart (at 45° both scanned the same direction). FW 5.8 transposes first
(cap XORD, scan_path sequence version 2); 5.7 recordings are still reconstructed with their
order.

### Smaller ones the audit turned up
- GSF `XOffset` is the image corner, not the scan centre: every replay GSF sat half a scan off.
- The legacy step scan fills `[x, y]`; its ADC/DAC panels and ADC files were transposed against
  the noise panel and the topography GSF, and the grid-spectroscopy click read the spectrum of the
  pixel mirrored across the diagonal.
- Y offsets were converted with the X calibration (same numbers today, wrong after calibration).
- Replay TIFF/GSF of down sweeps lacked the up/down calibration the screen applies.

## 2026-07-15 — the marathon session

### The defining bug: continuous scans swept 1/16 the commanded area
`scan_controller._nm_to_xy_lsb_span` converted nm → **16-bit DAC LSB**, but
the firmware's scan positions live in **20-bit sigma-delta space** (position
unit = DAC LSB × 16). So every continuous scan physically covered **1/16**
of what was asked — a "30 nm" scan was really ~1.9 nm, a featureless patch,
which is why continuous scans showed only noise stripes while the legacy
engine (which drives DACs directly in 16-bit units) found real morphology.
Fix: ×16 in the nm→units conversion. **This was the root cause behind weeks
of "continuous can't reproduce the legacy image."**

### The continuous Y geometry: fold, don't flip
`dy = dx / pixelsPerLine`, so **one line-counter cycle (2·H lines) is a full
Y up-AND-down triangle**: lines `0..H-1` ascend, `H..2H-1` descend back over
the *same* rows. The display/replay must **fold** the descending half onto
the ascending rows. An earlier "flip alternate frames" model was wrong and
painted every feature twice, mirrored — producing a fake breathing
"accordion" that looked like piezo hysteresis. True Y hysteresis is ~1 row.
Frame geometry: image is `(px/2)×(px/2)`; Dan's 512-px default → 256×256.

### The Err channel was rendering morphology *inverted*
Constant-height display used the firmware's **log-error** channel
(`log|I| − log setpoint`), which shows real structure with inverted,
log-compressed contrast (correlation −0.99 vs. ground truth in simulation).
Linearizing it back to current (through the firmware's exact log table)
restores a pixel-perfect match (+1.00). Display now linearizes in
constant-height mode and shows raw feedback-error only when CC is engaged.

### Feedback sign was inverted → constant-current was a plunge machine
The ISR integer-PI error term was `measured − setpoint`; the proven legacy
convention is `setpoint − measured`. The flip made constant-current
**positive feedback**: engaging CC in contact railed Z to full extension and
drove the tip into the sample (~950 motor steps of stored elastic strain
that kept re-pressing for minutes). Fixed in firmware (FW 5.2). Feedback-
armed approach (engage CC + single motor steps) is now the safe approach.

### Z direction: high DAC = toward the sample
The firmware approach sweeps the Z DAC **upward** to find the surface, so
**higher DAC = smaller gap = more current**. The Z slider was first labeled
backwards (called the crash direction "Retracted"). Corrected labels
(▲ Away / ▼ Toward sample) and inverted the slider so **down = toward the
sample**, matching intuition and the hardware.

### Every pixel must be reconstructible from disk
The most-trusted images (legacy scans) were the *only* data never saved —
parsed, drawn, and discarded. General principle now enforced: **log the raw
stream verbatim at the parse choke point, before rendering, with per-record
flushing**, plus a sidecar of all machine state (geometry, bias, Z, current,
gain) needed to reproduce the view. Added `scst_logger` (legacy),
`frame_logger` (continuous), `status_logger` (200 Hz true-time thread),
`raw_logger` (25 kHz). Never screenshot as a substitute for recording.

### Recording is an independent service, not a viewer feature
Recording is tied to the **serial port being open**, not to any tab. The
Stability tab is a *consumer* of the same feed, manually triggered. Writes
happen on a dedicated thread fed from the serial reader, so GUI load,
rendering, or a hung event loop can't stall or lose data. Timestamps are the
firmware clock, so gaps never distort time.

### One firmware state, faithfully mirrored everywhere
Widgets used to show "what I last typed," not what the hardware actually is —
so a stale on-screen bias got fired at the DAC (a plunge setup), and the Z
spinbox read 32768 while real Z was 53150. Now the firmware status stream is
the single source of truth; every DAC/bias widget mirrors it live (backing
off only while the operator is actively editing).

### Single reader per serial port
Two `SerialReaderThread`s on one port race `read()` and corrupt both streams
(a dual-reader race once froze the GUI at 19 GB from a runaway allocation off
a garbage frame header). Scans hand the port between readers; the recorder
re-arms after. Reader has desync guards (reject impossible frame sizes).

### Preamp gain is an operator setting, not a magic number
`adc_to_amp` multiplies by a **preamp-gain** class attribute set from a GUI
dropdown (1X / 5X), persisted. At 5X the same current gives 5× the counts and
the ADC rails at ~20 nA instead of ~102 nA. A wrong gain silently 5×-scales
every reported current.

### Bench realities that masked software (worth ruling out first)
- A **missing grounding clip** turned the rig into an antenna: ±65 nA
  bipolar telegraph noise, mains-locked vertical streaks. Reattaching it
  dropped peak disturbance ~2000×. Check the ground before blaming code.
- **Blunt/crashed tips** convolve away everything below ~10–20 nm and give
  bistable snap-in contact (no stable open-loop gap). A sharp tip is the real
  resolution upgrade; software only manages around a bad one.
- **5–10 Hz floor/building vibration** dominates the current spectrum and
  paints jittery horizontal texture — feedback (constant current) absorbs it
  into Z; averaging (Samples/px) does not (wrong timescale).
- Horizontal "distortion" in raster images is usually **line-to-line
  baseline drift** (1/f), fixed by Gwyddion's *Align Rows*, not an X-axis
  problem.

### Operational
- **Graceful-quit the app; never force-kill** — a hard kill mid-transmission
  wedges the Teensy USB serial (spews `0x7f`, clock frozen). Recovery: a
  firmware **reflash reboots it** without touching the board.
- Firmware command framing is fragile (4-char, no terminator/checksum); a
  garbage serial burst can be misparsed as a command. Magnitude sanity limits
  on MTMV are a pending firmware hardening.
- The **research harness** models beat guessing: it correctly showed preamp
  bandwidth alone doesn't erase morphology at the tested scan size, redirecting
  the hunt to the real (16×) bug.
