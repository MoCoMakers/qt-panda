# C8 · Zoom series: one location, several scan sizes (lateral calibration) (≤ 10 min)

Added 2026-12-17 at the operator's request ("same location, different scales of scan size, useful for calibration").

**Question:** does the commanded scan size scale the image as commanded (linearity of X and Y), and what is the absolute nm/V on this piezo? Nothing lateral is calibrated yet: `piezo_x/y_nm_per_v` = 5.0 is nominal; report px, DAC counts and ratios, and label any nm as nominal until this series gives a scale.

**Two products:**
1. **Relative scale (needs any fixed features):** register each smaller field inside the larger one, fitting scale and shift separately in X and Y. The measured ratio against the commanded ratio gives linearity, X/Y asymmetry and any offset of the centre.
2. **Absolute scale (needs known lengths on Au(111)):** herringbone period ~6.3 nm (the stripe pairs, along ⟨11-2⟩), atomic spacing 0.288 nm, monatomic step height 0.235 nm (for Z). Only claim these if they are seen and repeat; otherwise report relative scale only.

**Entry:** LOCK at 30 nm (two same-direction sweeps repeat after the drift shift, quick-look reg r ≥ 0.18), Z headroom ≥ 0.6 so the whole series fits one approach, and preferably one distinctive feature in the field (a step edge, a defect, an island) that should survive every zoom.

## Rules that make the series usable

- **Same centre:** X/Y offsets are not touched during the series. Only `scan_size_nm` changes. Rotation 0, raster, same pixels per line (256), same setpoint, bias, KI and control rate.
- **Same line rate (10 Hz)** for every size, so the tip speed scales with the size. Note it; a constant-speed series is a separate test.
- **Two sweeps per size (one ▲, one ▼)**, so the up/down offset and the drift are measurable at each size.
- **Return to the start size at the end (ABA):** the shift between the first and last 30 nm images measures the drift over the series. Correct the "same location" for it.
- Each size change starts a new recording (V2.11). Note every step: `C8 step n: <size> nm`.
- Fields under 15 nm did not repeat on Dec 4 (F3, drift ≈ field size). The small fields are for the lattice and the herringbone, not for the registration chain; register the chain at ≥ 15 nm.
- Max field 50 nm (nominal, ±2^19 of the 20-bit position range).

## Timeline (one ▲▼ pair at 10 Hz, 256 rows ≈ 50 s)

| T+ | Command (`POST /scan/settings`) | Hold | Check | Redline / action |
|---|---|---|---|---|
| 0:00 | Note `C8 start: 30 nm, centre xo/yo = …` (read from `/status`) | 1 pair | reference | R1–R4 |
| 0:55 | `{"scan_size_nm":50}` | 1 pair | the 30 nm field sits in the middle | R2: back to 30, hold |
| 1:50 | `{"scan_size_nm":30}` | 1 pair | — | — |
| 2:45 | `{"scan_size_nm":15}` | 1 pair | the feature still in view? | lost the feature: back to 30, hold |
| 3:40 | `{"scan_size_nm":8}` | 1 pair | herringbone stripes (~6.3 nm)? | — |
| 4:35 | `{"scan_size_nm":4}` (only if 8 nm was clean) | 1 pair | atomic rows (0.288 nm)? | — |
| 5:30 | `{"scan_size_nm":15}` | 1 pair | the chain back up | — |
| 6:25 | `{"scan_size_nm":30}` | 1 pair | ABA: drift over the series | — |
| 7:20 | `{"scan_size_nm":50}` (optional) | 1 pair | ABA at the largest field | — |
| ≤ 8:30 | Note `C8 end`. Hold point: one line with the ratios seen in quick-look | — | — | — |

If the Z headroom drops below 0.2 mid-series: stop, the operator re-centres; the series restarts at 30 nm (the location will have moved).

## Analysis (after the session)

- Error trace first (D27/D35); Z only for the step heights.
- Register 15 ⊂ 30 ⊂ 50 (scale + shift, X and Y fitted separately, ▲ and ▼ separately), corrected for the drift from the ABA pair.
- FFT of the 8 nm and 4 nm fields for the herringbone and the lattice; compare with a faster-rate repeat at the same field if one was taken (fixed spatial frequency = sample, fixed time frequency = pickup, e.g. the 12.3 Hz comb found 2026-12-17).
- Report: commanded vs measured ratio per axis, the nm/V that follows if the Au lengths are seen, and what is not established.

## Results

| Date | Recordings | Sizes run | Measured ratio X / Y (vs commanded) | Drift over the series | Herringbone / lattice seen | nm/V (if absolute) | Notes |
|---|---|---|---|---|---|---|---|
| 2026-12-17 | #104–#127 (C8 notes 19:23–19:34), FW 5.9 at 100 kHz, 512 px, 10 Hz | 30-50-30-15-8-4-15-30-50 | All 12 adjacent pairs matched above the rotated control (NCC 0.30–0.61 vs 0.12–0.30): X 0.9–1.1, Y 0.9–1.1 (one 1.4 outlier at 8→15); scale holds to ~±5–10 % (fit grid 0.05) | 50 nm ABA: r 0.74 at (−7, −2) px | No herringbone at 20/40 nm (peaks follow the step/terrace shapes); no 0.288 nm lattice | none (relative only) | Offsets move the field ~1.2× the scan-size scale (OFFMAP 20:08: +X → image right, +Y → image down, no swap). Analysis: `analysis/dec17/compute.py` zoom block |
