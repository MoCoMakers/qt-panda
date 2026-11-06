# Drift measurement from one scan direction only: impact (2026-10-26)

Operator question: should feature (fiducial) drift detection compare only frames scanned in the same direction, so scanner distortion (hysteresis) between directions doesn't contaminate drift, while staying consistent image to image?

Method: `direction_study.py` re-runs the matcher and consensus rules of `fiducial_drift.py`, unchanged, under four pairings. Indexes are built in memory, and nothing is written next to the recordings (checked: no file in the day folders changed).

- **A**, today: consecutive pairs (always up↔down) plus skip-one pairs. Z = forward+back average. Up/down offset fitted per run.
- **B**: same-Y-direction pairs only (2 and 4 sweeps apart). Z = forward+back. No offset term.
- **C**: as B, with Z on forward lines only, so the fast axis is one direction too. The error channel already uses forward lines only.
- **D**: up sweeps only, Z forward only.

Raw tables: `direction_study.md` (Oct 22 #20–#31, Sep 24 #1586–#1599) and `ds_1800.md` (Sep 24 #1800–#1815). The "sweeps placed" column only follows one chain from the first sweep, so it understates coverage; ignore it.

## Findings

1. **Up↔down comparisons are the weak link.**
   - Consecutive (up↔down) pairs lock 6/9 on Oct 22, 0/13 on Sep 24 #1586–#1599 and 2/15 on Sep 24 #1800–#1815.
   - Same-direction pairs two sweeps apart lock 4–5/8, 10–11/12 and 12/14 on the same runs.
   - The up and down images of one area differ enough that the matcher often can't find the same features in both. That is direction-dependent distortion, as the operator expects.
2. **Where up↔down pairs do lock, they bring inconsistency.**
   - Oct 22, variant A: the fitted up/down offset is −8.0 ± 1.7 rows / +2.0 ± 0.8 columns, and triangle closure misses by a median 15.5 px. The offset term absorbs whatever doesn't fit.
   - Sep 24 #1800, variant A fits a +41 px column offset from two locks: the fit is soaking up error, not measuring hysteresis.
3. **Same-direction drift agrees with today's estimate and is tighter.**
   - Oct 22 rows: A −0.547 ± 0.041 px/s; C −0.532 ± 0.011 px/s (4× smaller standard error). Fit rms 2.7 → 0.4 px.
   - Sep 24 #1586: A −0.42 ± 0.18 (10 locks), B −0.50 ± 0.10 (15), C −0.59 ± 0.12 (17), D −0.50 ± 0.11 (7).
   - Sep 24 #1800, columns: A −1.02 ± 0.34, B −0.93 ± 0.16, C −1.00 ± 0.15, D −0.83 ± 0.26.
4. **Forward-only Z (C) vs forward+back Z (B)** locked as often or more on every run (5 vs 5 of 14, 17 vs 15 of 22, 19 vs 18 of 26). In two places it moved the row estimate beyond the error bars: Sep 24 #1800, −0.19 ± 0.04 vs −0.01 ± 0.07; Sep 24 #1586, −0.59 vs −0.50, within error. Averaging forward and back blends two fast-axis distortions into one image. Which value is right can't be told without ground truth; a bench test with a known offset step would decide it (HY3-style).
5. **Up-only (D) adds no accuracy over both same-direction chains (C) and halves the data.** Using up↔up *and* down↔down keeps one drift sample per frame (the two chains interleave) while each comparison stays within one direction.
6. **Cost: the time gap doubles.** Same-direction partners are two frames apart (Oct 22: about 50 s; Sep 24: 3–7 s). Features have to survive that long. Four frames apart, locks fall sharply on Oct 22 (0–1/6, damaged tip, features decorrelating) but hold on Sep 24 (5–7/10–12). With a good tip and normal frame times, a gap of two frames is fine.
7. **Size of the per-frame skew drift leaves inside a frame** (rate × frame time): Oct 22 0.53 px/s × 24.8 s ≈ 13 rows (≈ 1.5 nm of a 30 nm frame); Sep 24 #1586 ≈ 2 rows; Sep 24 #1800 ≈ 1.3 columns. Correcting drift only between frames (D63) leaves this as one uniform skew per frame. It matters for slow frames like Oct 22.

## Recommendation (for D64, operator to confirm)

- **Default:** same-direction pairs, an up chain and a down chain, with each channel on forward lines only (variant C).
- **Joining the chains:** the stored up/down calibration places the down chain relative to the up chain, as a known value rather than a fitted one. The two chains then double as a running check of that calibration: their offset at matching times should equal it.
- **Up↔down matching** stays available as a diagnostic (hysteresis measurement), not as a drift input.
- **Bench follow-up:** a known offset step (XOFS), tracked with B vs C, decides whether forward-only or forward+back Z is closer to the truth.

Limits: three runs, 10–16 sweeps each; one of them (Oct 22) with a damaged tip. Standard errors come from the fit residuals, with no allowance for correlated errors.

## Built (2026-10-26, D64)

The recommendation is now the default in `drift_chains.py`, which `fiducial_drift.py` uses: same-direction chains, forward-line Z, the up/down calibration from each recording's sidecar, and up<->down pairs as a check only. It adds strict per-fiducial row times. Both the default raster and the pre-D64 pairing (`--pairing mixed --z-lines both`) are verified on synthetic sweeps with known drift and offset (tests/test_drift_chains.py). Bench V6.16 (calibrate on FW 5.7) and V6.17 (known offset step: forward vs both) are added.
