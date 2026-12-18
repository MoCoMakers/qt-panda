# C2 · PID calibration 1: KI ladder (6 min)

**Question:** which integral gain tracks best on this head? At KI 4 and KP 0 on Dec 4, the current swung from 30 pA to 30 nA, 4–15 % of pixels clipped in the clean sweeps, the image was near constant-height, and the slice drifted ~50 pm. Old head: KIGA 4.6 clean, 9 unstable (rang at 158.7 Hz).

**Design: ABA.** Every test level is bracketed by the reference (KI 4), so the remaining drift and creep cancel in the comparison. Each step is one ▲▼ pair at **128 px** (≈12.5 s per sweep, 25 s per step). That is enough for current shares, ringing and a coarse feature check; full morphology comes in C4.

**Entry:**
- C1 done, Z creep slowing.
- Baseline settings, except 128 px for this procedure. Switching to 128 px starts a new recording; Claude notes its name.
- Ladder values confirmed in P0.5. The default ladder is KI 3, 5, 6.

## Timeline

| T+ | Command (via `/scan/settings`) | Hold | Check before the next step | Redline / action |
|---|---|---|---|---|
| 0:00 | Note `C2 start`. `{"pixels_per_line":128}`; run (cc) | until the first full sweep (~15 s) | new recording; measured share ≥ 50 % | R2: back to 256 px, hold |
| 0:20 | Note `C2 step 1: KI 4 (ref)`. `{"ki":4}` | 25 s | CFG acknowledged | — |
| 0:45 | Note `C2 step 2: KI 3`. `{"ki":3}` | 25 s | shares; no ringing | R3: KI 4, hold |
| 1:10 | `{"ki":4}` (ref) | 25 s | back to the step-1 shares within noise | if not: hold (something drifted) |
| 1:35 | Note `C2 step 4: KI 5`. `{"ki":5}` | 25 s | shares; ringing check on status Z and raw tap | R3: KI 4, hold |
| 2:00 | `{"ki":4}` (ref) | 25 s | — | — |
| 2:25 | Note `C2 step 6: KI 6`. `{"ki":6}` — **only if KI 5 showed no ringing and no rise in clipping** | 25 s | shares; ringing | R3: KI 4, hold |
| 2:50 | `{"ki":4}` (ref) | 25 s | — | — |
| 3:15 | Quick-look (P0.6) on the whole recording | ≤ 1 min | Per level: clipped, lost, measured share, Z peak-to-peak per line, vibration rows, ▲▼ feature agreement | — |
| 4:15 | Back to 256 px at the **chosen KI** (best measured share with no ringing; ties → lower KI). Note `C2 end: KI x chosen (…numbers…)` | ~1 min | first 256 px sweep clean | if no level beat KI 4: stay at 4 |
| ≤ 6:00 | Hold point | — | — | — |

## Judging a level (from the quick-look)

| Better | Worse |
|---|---|
| Higher measured share; lower clipped and lost shares | Ringing: a narrow line in the raw spectrum, Z peak-to-peak growing within lines |
| ▲ and ▼ sweeps of the pair agree (features in the same place, error trace similar) | More vibration rows than the bracketing references (the loop amplifies bursts) |
| Error-trace features sharper but still present (the loop following, not erasing) | Current walking to the clip or the floor over the 25 s |

**If the whole ladder looks the same:** the loop at these values is not the limit, and drift or vibration is. Note that and keep KI 4.

## Results

| Date | Recording | KI 3 | KI 4 (refs) | KI 5 | KI 6 | Chosen | Notes |
|---|---|---|---|---|---|---|---|
| | | meas/clip/lost/ring | | | | | |
