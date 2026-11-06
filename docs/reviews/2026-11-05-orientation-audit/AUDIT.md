# Orientation audit: from scan ticks to what the GUI shows (2026-11-05)

**Why:** on 2026-11-05 the cross-hatch analysis proved that `replay_frames.py` paints Y-fast frames untransposed. The operator asked for an audit of every scan path's reconstruction before any display correction is made.

**Standard audited against (operator, 2026-11-05):** by the time anything is rendered, every correction has been applied. The view is consistent, and the top-left of the surface always renders top-left, as an observer would see it.

**Method:** three parallel code audits (ground truth, consumers, history), each read-only. The lead then checked the key claims in the code. Marks used below:
- ✔: checked in the code by the lead.
- ◐: from the audits' code reading, not traced or run.

Nothing was run: this environment has no Python. Fuller notes are in `software/pc/qtpanda/tests/_tmp/audit_2026-11-05/` (gitignored).

---

## 1 · Summary

1. **The standard was never written down, and the shared view was never built.**
   - D31, "live view and replay share one reconstruction pipeline", is still marked *approved, not built* (`docs/DECISIONS.md:76`) ✔.
   - `reconstruct.py` became a toolkit of fold helpers instead of one "records → corrected image" step.
   - Orientation is a setting that callers pass by hand in about five places. The default means "not transposed" (`reconstruct.py:254`, `add_line(..., flags=0)`) ✔.
2. **The transpose flag was dropped by design.** Build plan B2 says `read_frames()` "still yields `(t, line, z, e)` for any version" (`pipeline-v2-build-plan.md:60`) ✔. A test enforces it: `test_v1_and_v2_logs_read_identically` (`tests/test_frame_v2.py:93`) ✔. Every display path built on `read_frames`, or on the flag-less `lineReady` signal, is therefore blind to cross-hatch.
3. **The live view and the sweep player get plain raster and cross-hatch right.** Their base orientation matches the red box: DAC (x_min, y_min) is top-left, with row-major order and invertY (`live_raster.py:374-380`) ✔.
4. **Rotated rasters are shown in scan axes, with no label, everywhere.** This is deliberate: `FLAG_ROTATED … (the image stays in scan-frame axes)` (`reconstruct.py:45`) ✔. It violates the standard; at 180° the image is upside down.
5. **Rotation combined with cross-hatch is broken in the instrument itself, not only in the display.** The firmware rotates, then swaps (`scan_path_fw.hpp:222-231`) ✔. Swap·R(θ) = R(−θ)·Swap, so odd frames scan at 90°−θ instead of 90°+θ, and even and odd frames show the surface 2θ apart. At 45° both frames have the same fast axis. Each frame boundary also jumps by √2·S·|sin θ|. The GUI allows the combination (`scan_panel.py:117-123`).
6. **The physical orientation is unknown.** No document says which way +X or +Y on the DAC moves the tip over the sample as seen from above. Even the code-to-volts sign and range of the X/Y DAC are inconsistent across the docs (±3 V vs ±5 V). The red box is a DAC-frame convention, not an observer view. "As an observer would see it" therefore needs one bench measurement (§6, D-g).

## 2 · Ground truth (what the instrument does)

Source: FW 5.7 code, with the Python twin `scan_paths.py`. The two agree on every item below. Positions are in DAC LSB ×16 (`stm_firmware.hpp:46-50`).

| Mode | Mapping | Identified in the recording by |
|---|---|---|
| Raster | Both counters start at −LIMIT, climbing. In each line, the first half of the bins is the trace (X rising), the second half the retrace (X falling). Lines 0…H−1 sweep up (Y rising), lines H…2H−1 sweep down. One 512-line frame = Y+ then Y− with 256 px per line. "Up" means the DAC code is rising. | 'G' record, path 0. Only the sidecar's VERS tells FW 5.6 (R19 line slip) from 5.7. |
| Rotation (SROT) | About the applied offset: x' = xo + (u·c − v·s)>>15, y' = yo + (u·s + v·c)>>15. +θ turns counter-clockwise with Y up, which looks **clockwise on the red box** (Y down) ✔. | Flag 0x04; sidecar `cos_q15`/`sin_q15` |
| Cross-hatch (SSEQ 1) | Odd frames, counted from RUN (RUN resets the count, `stm_firmware.hpp:788,844` ✔), are swapped **after** the rotation ✔. At θ=0: Y is fast, X is slow, and the stored (line, bin) maps to (X, Y). | Flag 0x01 and frame parity ('G' records only) |
| Paths 1–5 (spirals, loops, spokes, rose) | One segment = one 'V' line of ppl bins. There are no trace/retrace halves. Angle 0 points along +X, and positive sense is counter-clockwise. | path_id, sidecar params, `fw_settings` |
| Offsets | With RAMP 1, a change slews and the affected lines carry flag 0x08. With RAMP 0, the offset jumps and **no flag is set** ◐. | Flag 0x08, CFG ticks |

Gaps in the contract ◐:
- Raster size, line rate and samples/pixel can change while a scan runs, with no new recording (`main.py:3501-3512`). After that, bin edges stay shifted until the next RUN, and the sidecar no longer describes the frame.
- 'F' recordings (LFMT 1) carry no flags or frame index.
- Positions past the DAC range are clamped with no flag in the data.
- Flag 0x08 is undocumented.
- Y is converted to nm with the X calibration (`scan_controller.py:77-79`).

## 3 · Consumers (where the standard fails)

| Consumer | Cross-hatch | Rotated raster | Non-raster | Up/down, trace | On-screen origin | Shared code? |
|---|---|---|---|---|---|---|
| Live raster display | OK | **scan axes, unlabelled** ✔ | OK (stage-frame grid) | OK | = red box ✔ | yes |
| Compare Sweeps (up/down advice) | **wrong**: residual measured on screen axes, applied to fold axes (`live_raster.py:643-645`) ✔ | scan axes | n/a | see left | as live | partly |
| Save frame | buffer as shown | scan axes | grid copied | raw, no metadata | row 0 top | yes |
| Superscan (`main.py:3879-3957`) | **wrong**: `lineReady` has no flags ◐ | scan axes | **silent garbage** ◐ | up only | as live; GSF row 0 top | duplicates the fold |
| sweep_player display + PNG/GIF | OK (majority flag, `sweep_index.py:195`) | **scan axes, label silent** | OK (gridded) | OK | = red box | yes |
| sweep_player TIFF/GSF | OK | scan axes | XReal = scan size | **down sweeps lack the up/down cal** ◐ | row 0 top | partly |
| `replay_frames.py` | **wrong** ✔ (`:43`, `:123`) | ignored | **silent garbage** | offline cal 0; `--live` uses today's ini | row 0 top | fed without flags |
| `daylog` / `make_bundle` | point the operator to `replay_frames` ◐ | | | | | |
| `lattice_fft` | parity fallback, CRC-bad lines used ◐ | FFT in scan axes | **silent** ◐ | stacks up+down, no cal | upper | `sweep_image` |
| `analysis/fiducial_drift.py` | **silent**: the path refusal is skipped (`:63`) ◐ | scan axes | **silent** | rows | upper | |
| `surface_profile.fast_angle` | wrong when rotation and cross-hatch are combined (`:45-48`) ◐ | | | | | not wired to the GUI yet |
| `drift_chains` | refuses clearly, if given a block | scan axes (documented) | refuses | raw by design | | |
| Legacy step-scan | noise panel transposed vs ADC/DAC; topography GSF `.T`, ADC GSF not; extent rect puts the Y range on the horizontal axis ◐ | | | | | |
| `analysis/oct29/slope_days.py:38` | skips rotated files by `sin`, which is 0 at 180°, so a 180° scan is included unrotated and its slope sign flips ◐ | | | | | |

Other analysis scripts with their own flag-less fold, so they would mishandle new cross-hatch or path data (fine on their pre-5.7 data):
- `sysid/catalogue*.py`, `sysid/dome.py`
- `oct22/ladder_analysis.py`, `oct22/ki_ladder.py`
- the two mock-ups

### Defects ranked by how likely they mislead the operator
1. **`replay_frames.py`.**
   - It paints Y-fast frames untransposed.
   - Its default `--height 256` mis-folds any recording that is not 512 px.
   - It paints CRC-bad lines.
   - Its up/down cal is not the recorded one.
   - `daylog` recommends this tool.
2. **Compare Sweeps on Y-fast frames.** The advice alternates every frame. Dialling in the odd-frame value applies a wrong calibration to both parities, and it is recorded in the sidecar.
3. **Superscan with cross-hatch.** It stacks transposed and plain frames into a plausible blur and saves it as GSF.
4. **Rotation combined with cross-hatch.** Wrong in the instrument (§1.5); the live view's right-click recenter is also wrong on odd frames ◐.
5. **Rotated rasters shown in scan axes** in live view, replay and exports, with no label.
6. **TIFF/GSF exports of down sweeps** lack the up/down offset the screen applies.
7. **`fiducial_drift`, `lattice_fft`, `slope_days`** treat transposed or non-raster frames as raster, silently.
8. **Legacy step-scan** views disagree with each other.

## 4 · How it happened

The chronology is from RESUME, DECISIONS and file times. Nothing after `a3772c3` (2026-10-23) is committed, so git cannot date any of it.

| Date | Event |
|---|---|
| 10-23 | `replay_frames` moved onto `LiveFold.add_line(line, z, e)`. Comment: "replay == live by construction" (`replay_frames.py:32`). The file has not changed since. |
| 10-24 | SSEQ and the transpose flag added. `read_frames` became a wrapper that keeps the old 4-tuple. |
| 10-25 | Cross-hatch selectable in the GUI (D50). |
| 10-26 | Pre-bench audit A10 found the problem in two places only: main.py live-grid routing and `sweep_index`. Its fix added `flags=0` as an **optional argument**, so every untouched caller kept working and stayed untransposed. "Verified" was by an agent. The same day, a knowledge-transfer page claimed equivalence tests prove the single pipeline "pixel for pixel". |
| 10-30 | Row align ran across the scan lines of Y-fast frames. That audit wrote "ruled out: wrong transpose", using a morphology test with no power. It logged "rotated rasters shown in scan axes" as an open gap. |
| 11-05 | `replay_frames` bug proven: the third miss. |

**Root cause (structural):** there is no single step that turns line records into a corrected image and carries its orientation with it.
- **Orientation is passed by hand.** It is a boolean that each caller supplies, and the default means "not transposed".
- **The metadata is dropped.** Two backward-compatible APIs (`read_frames`, `lineReady`) lose it.
- **Fixes were too narrow.** Each one was scoped to where its audit looked, not to every consumer.
- **The standard wasn't written.** The only written display rule is "dark = valleys" (D8, OI-4).

**Why the tests didn't catch it:**
- Equivalence gate 3 checks `replay_frames` against a frozen copy of the old fold, using flag-less lines, so it locks the bug in.
- Gate 2 compares `LiveFold` with `LiveRaster`, which calls `LiveFold`. The test is circular.
- `test_frame_v2:93` forces the flag drop.
- `test_pipeline_paths_v7` builds its expected image with the same convention as the code.
- No test feeds a known asymmetric surface through every consumer and checks that it renders top-left.
- The bench items for cross-hatch and paths (V5.x, V6.4) are still open.

## 5 · Data from 2026-11-05 affected

| Run | What is affected |
|---|---|
| Cross-hatch run, 18:58–19:09 | Live view and sweep_player show it correctly. `replay_frames` does not. The rotation report (`tests/_tmp/cal_2026-11-05/rotation/`) used the correct transpose. |
| Stitching pass 2, raster 90° (`scan_1793924379142` onward) | Every view shows it in scan axes. Rotated back into the red-box frame, scan +X is DAC +Y. Analysis must apply this from the sidecar. |
| Stitching pass 3, cross-hatch 0° (`scan_1793924870337` onward) | Correct in live view and sweep_player. Any Compare Sweeps advice read during it alternated by parity. |

## 6 · Proposed correction (for decision before any code)

1. **One observer-image stage** (new module): `records + sidecar + calibration → ObserverImage(data, extent_nm, transforms_applied, warnings)`.
   - It applies, in order: CRC drop, parity transpose (from flags, as a required input), up/down and retrace correction in the frame's own axes, inverse rotation, non-raster gridding, and the hardware mapping DAC → observer.
   - An incremental form serves the live view.
   - Multiples of 90° are exact array operations; other angles are resampled onto the observer grid (rotated footprint, empty corners).
2. **Every consumer** listed in §3 goes through it, or refuses clearly:
   - live panels;
   - Compare Sweeps, measured and applied in observer axes, then converted explicitly;
   - Save frame;
   - Superscan;
   - sweep_player display and all exports;
   - `lattice_fft`, `fiducial_drift`, `surface_profile`;
   - `replay_frames`, retired or ported.

   Display code accepts only an `ObserverImage`. Flag-less readers stay for non-image uses only. No orientation input has a default.
3. **On-screen label** of the chain applied (e.g. "cross-hatch odd frame: transposed back · rotation −90° undone · DAC→observer: unverified").
4. **Golden test:** an asymmetric synthetic surface (e.g. an "F" glyph) sampled by the emulator at true positions, run through every consumer and every export.
   - Modes: raster, 90°, 180°, 30°, cross-hatch, spiral.
   - It asserts the glyph renders upright with its top-left marker top-left.
   - The expected images are computed from positions, never from the code's own convention.

### Decisions needed (operator)
- **D-a** Adopt the standard as a written decision: "Rendered = all corrections applied; the surface's top-left renders top-left as an observer sees it."
- **D-b** Rotated rasters: rotate back into the observer frame (recommended, per the standard), or keep scan axes with a clear label.
- **D-c** Rotation + cross-hatch: block the combination in the GUI now (recommended). Later, either fix the firmware to swap before rotating, or leave it blocked.
- **D-d** Up/down calibration per parity (X-fast vs Y-fast), since X and Y hysteresis need not match.
- **D-e** `replay_frames.py`: retire it and point `daylog`/`make_bundle` at sweep_player (recommended), or port it.
- **D-f** Raster geometry changes while scanning: force HALT → RUN with a new recording, so every recording has one fixed geometry.
- **D-g** Physical orientation: one bench check of which way +X and +Y DAC move the tip as seen from above. For example, step a large X offset, then a Y offset, with the tip retracted, and watch the tip under the camera or microscope. Until then the observer frame = the red-box DAC frame, labelled "physical orientation unverified".

### Process changes (from the history audit)
1. **Inventory consumers.** Every new header or sidecar field gets a consumer inventory by grep (`read_frames`, `lineReady`, `add_line`, `fold_row`) and a test per consumer.
2. **Extend old tests with new formats.** When a format changes, add new-format cases to the legacy equivalence gates; don't only freeze old behaviour. Remove tests that compare code with itself.
3. **Back "ruled out" with real tests.** Don't mark a cause ruled out with a test that has no power. Re-verify agent-found and agent-fixed items independently.
4. **Keep the bench list current.** Commit at milestones (13 days of uncommitted work left nothing to audit), and update the bench list after each bench day.
