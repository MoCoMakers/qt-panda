# C5 · Setpoint and bias steps: out of near-contact; slice calibration (7 min)

**Question:** do safer settings keep the features inside the ADC range, and how does the high-current outline change with setpoint? A known gap change gives the slice its height scale.

On Dec 4, −40 mV and 500 pA was ~80 MΩ, and the ridges read 5–10 nA with some pixels clipping (10–94 nA is 4 down to 0.4 MΩ). The Oct 22 report proposed setpoint steps as the slice calibration (C3 there): each halving of the setpoint moves the slice by ln 2 / 2κ, about 34 pm at 2κ = 20.5 /nm.

**Only steps that move the tip away are in this procedure:** larger bias magnitude, lower setpoint. Raising the setpoint above the starting value needs an operator GO.

**Entry:** C2–C4 done. Baseline geometry (30 nm, 256 px, 10 Hz) on a spot with features. Bias route confirmed (P0.7).

## Timeline (one ▲▼ pair is 50 s)

| T+ | Command | Hold | Check | Redline / action |
|---|---|---|---|---|
| 0:00 | Note `C5 start: 500 pA, −40 mV` | 1 pair | reference outlines | R1–R4 |
| 0:55 | Note `C5 step 2: 250 pA`. `{"setpoint_pa":250}` | 1 pair | shares; outlines shrink? | R2: back to 500, hold |
| 1:50 | ~~125 pA~~ **removed 2026-12-10: below the D6 floor (≥ ~200 pA until the offset fix F4; loop runaway below ~170 pA)**. Hold at 250 instead | 1 pair | as above | R2: back to 250, hold |
| 2:45 | `{"setpoint_pa":500}` (reference again) | 1 pair | outlines back to step 1? (drift check) | — |
| 3:40 | Note `C5 step 5: −100 mV`. Bias −100 mV | 1 pair | clipping falls? current more inside range? | R2: −40 mV, hold |
| 4:35 | Note `C5 step 6: −200 mV`. Bias −200 mV — only if −100 mV improved and stayed in range | 1 pair | as above | R2: −100 mV, hold |
| 5:30 | Quick-look: outline area against setpoint (dA per halving), shares per step | ≤ 1 min | — | — |
| 6:30 | Note `C5 end: best = …; slice step per halving = … nm² outline change`. Propose the setpoint and bias to keep (operator decides); stay on the safest setting that kept the features | — | — | — |
| ≤ 7:00 | Hold point | — | — | — |

## Results

| Date | Recording | Shares at 500/250 pA (125 removed, D6) | Outline area per step | Shares at −40/−100/−200 mV | Kept | Notes |
|---|---|---|---|---|---|---|
| | | | | | | |
