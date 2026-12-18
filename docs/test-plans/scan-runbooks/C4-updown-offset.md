# C4 · Up/down (slow-axis) offset per line rate (6 min)

**Question:** how far ▲ and ▼ sweeps disagree along the slow axis at each rate. Dec 4: 15 ± 3 rows at 10 Hz and 9 ± 1 rows at 90 Hz, against −1 recorded. Until this is set, live and replay views smear features between alternating sweeps.

**Entry:** C2/C3 gains in place. Baseline 30 nm, 256 px. A spot with at least one clear feature (the operator's choice from H1, or the C1 field).

## Timeline

| T+ | Command | Hold | Check | Redline / action |
|---|---|---|---|---|
| 0:00 | Note `C4 start`. 10 Hz, 256 px (baseline) | 2 ▲▼ pairs: 100 s | features visible in both directions | R1–R4 |
| 1:45 | Note `C4 step 2: 20 Hz`. `{"line_rate_hz":20}` (new recording) | 2 pairs: ~50 s | measured share ≥ 50 % | R2: back to 10 Hz, hold |
| 2:40 | Note `C4 step 3: 45 Hz`. `{"line_rate_hz":45}` | 3 pairs: ~35 s | as above | R2 |
| 3:20 | Back to 10 Hz | — | — | — |
| 3:30 | Quick-look: ▲→▼ and ▼→▲ feature shifts per rate, drift removed from the same-direction pairs | ≤ 1.5 min | offset per rate, with its scatter | — |
| 5:00 | Note `C4 end: offset 10 Hz r1 rows, 20 Hz r2, 45 Hz r3`. **Proposal** (no change yet): set the live raster's up/down calibration (D64) to the value for the rate in use; the operator decides | — | — | — |
| ≤ 6:00 | Hold point | — | — | — |

**Reading:**
- **Roughly constant across rates:** hysteresis-like. Set one value and check by scanning a smaller field later.
- **Growing at slower rates (as on Dec 4):** creep at the reversal. Add an optional settle pause at reversal to the firmware backlog.

## Results

| Date | Recordings | 10 Hz | 20 Hz | 45 Hz | Set in GUI? | Notes |
|---|---|---|---|---|---|---|
| | | | | | | |
