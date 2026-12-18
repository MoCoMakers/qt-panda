# C3 · PID calibration 2: small P term (6 min)

**Question:** does a small proportional term let the loop follow features within a line (less clipping, less "constant-height" look) without ringing? On Dec 4 KP was 0 throughout. KPGA keeps the integral (A7).

**Entry:**
- C2 done; KI fixed at the chosen value (KI*).
- **KP values fixed in P0.4.** There is no agreed scale today, so the values below are placeholders until P0.4 fills them in.
- 128 px, as in C2.

## Timeline (ABA with KP 0 as the reference)

| T+ | Command | Hold | Check | Redline / action |
|---|---|---|---|---|
| 0:00 | Note `C3 start (KI*=…)`. `{"pixels_per_line":128,"kp":0}`; run (cc) | first sweep | measured share ≥ 50 % | R2 |
| 0:20 | Note `C3 step 1: KP 0 (ref)` | 25 s | — | — |
| 0:45 | Note `C3 step 2: KP p1`. `{"kp":p1}` (P0.4: "barely visible") | 25 s | shares; ringing | **R3: KP 0 at once**, hold |
| 1:10 | `{"kp":0}` | 25 s | back to the reference | — |
| 1:35 | Note `C3 step 4: KP p2`. `{"kp":p2}` — only if p1 was clean | 25 s | shares; ringing | R3: KP 0, hold |
| 2:00 | `{"kp":0}` | 25 s | — | — |
| 2:25 | Note `C3 step 6: KP p3`. `{"kp":p3}` (P0.4: "half-way to ringing") — only if p2 was clean and better than p1 | 25 s | shares; ringing | R3: KP 0, hold |
| 2:50 | `{"kp":0}` | 25 s | — | — |
| 3:15 | Quick-look (P0.6) | ≤ 1 min | as in C2, plus within-line Z following (Z variation along lines against error variation) | — |
| 4:15 | Back to 256 px at KI* and the chosen KP (0 if none clearly better). Note `C3 end: KP y chosen (…)` | ~1 min | first sweep clean | — |
| ≤ 6:00 | Hold point | — | — | — |

**Watch for:**
- **High-frequency ringing:** P acts on every tick. Use the raw tap spectrum, not only the 200 Hz status: a 158.7 Hz line aliases in 200 Hz data.
- **More vibration rows:** P passes the bursts straight to Z.

## Results

| Date | Recording | KP 0 (refs) | p1 | p2 | p3 | Chosen | Notes |
|---|---|---|---|---|---|---|---|
| | | | | | | | |
