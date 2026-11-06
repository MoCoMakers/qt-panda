# Slope Catch-up — findings (plain text of https://claude.ai/artifact/SkdtMTVhHa9i6qwtNEHZQK)

Data: Oct 29, 19:39–19:50, constant current, −6.96 mV, 500 pA, KI 4, 50 nm, 10 lines/s.
15 frames (11 settled, 4 within two minutes of the approach): rasters at SROT 0/15/45/90/180°,
cross-hatch X- and Y-fast frames. All values from the recorded lines (catchup_uncertainty.py):
per line, catch-up error = mean trace current − mean retrace current (sum_adc over all 19 samples
per pixel) and slope = least-squares slope of the trace Z along the line; per frame, mean and 95%
interval by block bootstrap over lines (blocks of 16, 1000 resamples).

Step 1, no angles: per frame, error tracks slope, r = 0.978 (11 settled), 0.976 (all 15). Frame
errors are precise (e.g. 90° SROT +37.4 nA [34.0, 40.9]) though single lines scatter (SD 4–13 nA).

Step 2, angles: one tilted plane gives slope(θ) = steepness · cos(θ − uphill); the error must follow
the same cosine (peak = uphill, zero = level).
- Uphill from the height: 94° (95%: 87–102° resampling whole frames; 93–95° resampling lines only).
- Uphill from the error alone: 93° (95%: 65–140°): only four distinct settled angles (0, 15, 90,
  180°), one frame each at 90° SROT, 90° cross-hatch and 180°, so the cosine plus offset is loose.
- Leave one frame out: angle moves ≤ 2.5° (height) / ≤ 1.3° (error).
- Frames sit 1–22× their own error bar off the plane: the tilt wanders minute to minute (0° slope
  between about −0.09 and +0.21 nm/nm within six minutes). Line noise is not the limit.
- Level direction ≈ 4° from X: X-fast is close to level; Y-fast is the worst case.
- Earlier tilt_lag.py slopes came from index tilt pairs matched to frames by sweep number; for some
  frames that matching was wrong (e.g. 19:48 frame 2: +231 per-line vs −79 index units/nm).
  The per-line values replace them.

Not shown: why the tilt lies along the scanner's Y axis (sign flips between days). Next: a rotation
series every 30° on one spot after the tip settles, to pin the error-only direction.
