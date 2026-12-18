# C1 · Settle watch (10 min)

**Question:** how fast are Z creep and lateral drift falling after the approach, and toward what? Dec 4 showed −137 → −62 DAC counts/s and 0.27 → 0.06 nm/s, but no curve long enough to say whether it reaches zero.

**Design within 10 minutes:**
- C1 measures the first 10 minutes actively, with no commands sent.
- Z logging then continues in the background under C2–C6 (C7). Setpoint and gain steps shift Z by a step, but the slope between steps still traces the curve. The settle fit uses those stretches with step offsets as free parameters.
- Repeating C1 after every approach, across sessions, adds curves.

**Entry:** handover GO. Baseline configuration. No motor moves since the approach.

## Timeline

| T+ | Action | Telemetry check | Redline / action |
|---|---|---|---|
| 0:00 | Note `C1 start; approach at hh:mm:ss`. Raw tap `RAWD 8` if not on; stability log on | DIAG / raw status: no drops after 30 s | R5: raw tap to windows |
| 0:00–10:00 | **No commands.** Every 30 s: Z (median over 2 s of status), current shares, frames OK. After every completed same-direction sweep pair: feature shift (quick-look, P0.6) | Z creep (counts/s) over the last 60 s; lateral shift per sweep | R1–R4 as in the README |
| 10:00 | Note `C1 end: creep a → b counts/s, drift c → d px/sweep, first repeating sweep #n`. Hold point | — | — |

## Result line at the hold point

`C1: Z creep −137 → −40 counts/s (τ ≈ 4 min by eye), lateral 13 → 4 px/sweep, repeats from sweep #6; proceed to C2 (KI ladder)`. Those numbers are an example only.

## Proceed rule

- Go to C2 when the Z creep at 10 min is below half its first-minute value (slowing).
- If it has not slowed, propose a C1 repeat (another 10 min) before C2: gain steps on a fast-creeping gap mix drift into the ladder.

## Results

| Date | Recording(s) | t since approach at start | Creep first min / last min (counts/s) | Drift first / last (px per sweep) | Repeats from | Notes |
|---|---|---|---|---|---|---|
| | | | | | | |
