# O2 · I–z curve for 2κ (operator-led, 10 min)

**Question:** the tunnelling decay 2κ for this tip and surface. Every height in nm (apparent height, slice spacing) currently assumes 2κ = 20.5 /nm.

**Operator-led; only after P0 has rehearsed `DIME`/`DIGE` on the host emulator.** `DIME z_start z_end z_step` sweeps Z between two DAC values and `DIGE` returns the curve. Depending on the range, that moves Z toward the sample. Not before C1 shows slow creep: a creeping gap distorts the curve.

| T+ | Step | Notes |
|---|---|---|
| 0:00 | Note `O2 start`. HALT the scan at a flat spot (HALT stops in place, D62); feedback on | — |
| 0:30 | Operator chooses the Z range: **retract-direction only first**, from the current Z outward by a small span (a few hundred DAC counts), small step | Current must stay above the floor for at least part of the span |
| 1:00 | `DIME` / `DIGE`; Claude plots ln I against Z immediately | Slope = 2κ in /DAC count, then /nm with the nominal 3 nm/V |
| 3:00 | Repeat twice at the same spot; once at a second spot | Spread = repeatability |
| 7:00 | Note `O2 end: 2κ = … ± …` (nominal Z scale). Resume scanning | Feed into the report's apparent-height and slice numbers |
