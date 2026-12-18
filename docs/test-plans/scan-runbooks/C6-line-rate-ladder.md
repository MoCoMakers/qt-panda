# C6 · Line-rate ladder (7 min)

**Question:** how fast can this head scan before vibration rows and lost tracking take over? Dec 4: 50 % vibration rows at the 90 Hz request, against 24 % at 10 Hz, early in the settle. C6 repeats that comparison on a settled head with the tuned loop.

**Entry:** C1–C5 done. Settings from C2/C3/C5. 30 nm.

## Timeline (each rate is a new recording)

| T+ | Command | Hold | Check | Redline / action |
|---|---|---|---|---|
| 0:00 | Note `C6 start: 10 Hz (ref)`. 256 px | 1 pair (50 s) | reference shares and vibration rows | R1–R4 |
| 0:55 | Note `C6 step 2: 20 Hz`. `{"line_rate_hz":20}` | 2 pairs (~50 s) | shares | R2: back to 10 Hz, hold |
| 1:50 | Note `C6 step 3: 45 Hz`. `{"line_rate_hz":45}` | 4 pairs (~45 s) | shares | R2 |
| 2:40 | Note `C6 step 4: 90 Hz`. `{"line_rate_hz":90}` — only if 45 Hz kept a measured share ≥ 50 % | 6 pairs (~35 s) | shares; dropped lines (frames status) | R2 / R5 |
| 3:20 | Note `C6 step 5: 10 Hz (ref)`. `{"line_rate_hz":10}` | 1 pair | same as step 1? (tip or surface changed?) | — |
| 4:15 | Quick-look: per rate, measured share, vibration rows, ▲▼ feature agreement, dropped lines | ≤ 1.5 min | — | — |
| 5:45 | Note `C6 end: usable up to x Hz`. Back to baseline | — | — | — |
| ≤ 7:00 | Hold point | — | — | — |

## Results

| Date | Recordings | 10 | 20 | 45 | 90 | 10 again | Usable up to | Notes |
|---|---|---|---|---|---|---|---|---|
| | | meas / vib / repeat | | | | | | |
