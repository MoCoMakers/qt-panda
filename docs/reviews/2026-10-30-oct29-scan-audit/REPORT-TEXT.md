# Oct 29 Scan Audit — take-home (v7, outsider overview; plain text of https://claude.ai/artifact/3fezSxcmTgtBq9pkQYCbHm)

NOTHING IS DECIDED. Measurements and working hypotheses from one session.

1. The recording is sound: exact line timing and labels on every file; one burst of 74 lines lost
   (motor move during a scan).                                                        [solid]
2. X-fast and Y-fast scans of the same spot, minutes apart, agree: height rises steeply along Y
   (about 0.4–0.85 nm/nm, nominal calibration) and is nearly flat along X (−0.2 to +0.06). [solid]
3. The bright/noisy Y-fast look tracks that steepness: the height control lags while climbing, so
   the current overshoots going up and drops out coming back; per scan the error follows the climb
   (r = 0.98, 11 settled scans).                                                       [strong]
4. A stable pattern exists: a smooth dome or dish (2–4 nm over 50 nm, mostly parabolic) along every
   scan line, identical out and back, line after line; it switched dome/dish/flat within minutes.
   Sample or scanner bow?                                                              [open]
5. Why steep along Y, and what the dome is: open. Hypotheses and deciding tests: sample tilt (turn
   the sample 90°), tip off the bending axis (turn the tip 180°), scanner bow (scan a flat graphite
   terrace), slow-axis drift/creep (alternate X-/Y-fast on one spot), scan pickup in the current
   (alternate X-/Y-fast in air). Catch-up test: alternate 5/10/20 lines/s on one spot.
Next: mechanical standards (squareness, repeatable mount, tip on axis, stiffness), graphite
calibration, then the decisive scans, then fine morphology.

---- Earlier technical versions (v1–v6) follow. Superseded where they say fine morphology "does not
repeat": the along-line dome/dish (item 4) was removed by their levelling. ----

# Oct 29 Scan Audit — findings (v1–v6)

Scope: sweeps #84–#115 (19:39–19:50; CC, −6.96 mV, 500 pA, KI 4, 50 nm, 256 px per direction) and
all 15 scan files of 2026-10-29 (FW 5.7, new sample + base plate).

## Main finding (tilt_lag.py, pickup.py): the loop lags on a slope, steepest along Y
Raw current per pixel (sum_adc over all 19 samples): in the 19:48 cross-hatch (X, Y, X, Y in time),
trace − retrace = −4.5, +16.9, −5.1, +19.3 nA; Y-fast trace current climbs 5 → 30 nA along each
line. Across all 12 CC frames 19:39–19:50 (every rotation + cross-hatch), trace − retrace follows
the Z slope along the fast axis with r = −0.96: 90° scan slope −133 → +37.4 nA; cross-hatch Y −43 →
+16.9 nA; 0°/180° X frames −16…+19 → −5…+3 nA. Uphill the current clips (loud yellow), downhill it
is lost. Cause of the slope not settled: sample tilt along Y (new base plate) or Y→Z coupling;
the X slope also wanders (+57 just after the approach). The 18:44 air cross-hatch (0 V) Y frame is
11× louder too (|I| 1.76 vs 0.15 nA) but has one X→Y switch during changing ADC noise: not
separable from time. The repeatable spatial signal is this slope and the loop's response; the
morphology tests below removed it on purpose (plane + line levelling). Far row bands: same place
no better than other places. Next: level check of the sample; measure X and Y slope (0° + 90°
frame) and set SROT so the fast axis runs level (today's average: ~12° from X); slower lines.

## Where the slope comes from (slope_days.py, slope_history.py): Y-axis locked, sign moves
Oct 22 vs Oct 29 alone looked like one fixed geometry (Y/X −5.5 vs −4.1, same signs). All days
(Sep 17, Sep 24, Oct 22, Oct 29; rotated scans turned to sample axes; angles are unit-free): in 22
of 23 scan files Y is steeper than X (files as units, p ≈ 6e-6); Sep 24 X within ±13 in every
file, 643/646 pairs Y-dominant. Sign not fixed: Sep 24 six files −Y, four +Y; Sep 17 +Y; Oct 22,
Oct 29 −Y; across days direction not consistent (p = 0.39). Candidates: tip off the stem's flex
axis with an offset that changes with the apex (crashes); a bowed scanner (slope depends on Y
offset; all files at offset 0, untested); before FW 5.7 Y was always slow, so uneven Z drift or Y
creep coupling could add (left-over drift term 0.1–0.6 of the slope). Drift-free Y measurements
(Oct 29 90°, 15°, 180°) agree (−86…−96°). Test session: same spot 0° + 90° at start and after a
re-approach; tip turned 180° once; three or four Y offsets.

## Verdict
- Real data: yes. Exact tick spacing on every line (9,728 = 512 px × 19 samples, 10.28 Hz), flags
  match settings, every pixel holds 19 samples; one block of 74 lines lost (cause below).
- Real morphology: not detectable. Images are the feedback loop's time behaviour:
  - tracked current in only 9–42% of pixels (lost 40–60%, clipped 5–23%);
  - streaks along the fast axis: neighbour correlation 0.999 along a line vs 0.26–0.72 across lines
    (Z), 0.80–0.94 vs 0.05–0.55 (current). Pixel 190 µs; Z stays correlated 25–40 px (5–8 ms);
    lines are 97 ms apart, so they are nearly independent;
  - same-row test (up row r vs down row r+k): flat; #113/#114 dips at k = 0;
  - right vs wrong orientation: right scores on average 0.05 below wrong (0° pairs), 0.06 above
    (cross-hatch);
  - rotation test: 1 of 5 scans peaks at its own angle (#98, 15°); #87 (45°) peaks at 55°.
- Weak hints for a retest: #98 rotation match; a large-scale blob shared by #113/#114.

## Why up and down sweeps look alike (updown_repeat.py)
They match where they were scanned close in time, not where the sample is the same. Band next to
the turnaround (rows 0–12 s apart) vs far band (37–50 s apart): #94/#95 0.57 vs 0.16; #103/#104
0.46 vs −0.07; #104/#105 (turnaround at low rows) 0.37 vs −0.20; #113/#114 0.74 vs 0.25;
#111/#112 0.40 vs 0.23. #104 matches #103 at its top and #105 at its bottom: the match follows the
turnaround. Line shape along the scan line: up/down within a frame r 0.72–0.90, across the run
median 0.06 (drifts with time); removing it roughly halves the whole-image match. Exception:
#97/#98 (15°) matches best far from the turnaround (0.56), re-examine first.

## Cross-hatch X vs Y
X frames look alike and Y frames look alike because each frame is smooth independent line traces
laid along its fast axis: shared texture, not shared features. All XX, YY, XY feature matches are at
their wrong-orientation baseline. Ruled out: wrong transpose (0 flag mismatches over 1,587 lines; no
orientation of 8 stands out, 0.04–0.25), X/Y gain mismatch (best stretch varies in direction pair to
pair), drift (±40 px search). With real tracking, features common to X and Y frames are surface;
streaks that turn with the fast axis are the loop.

## Bugs
1. FIXED: row alignment ran across the scan lines of Y-fast (transposed) frames, in replay
   (`reconstruct.display`) and live (`live_raster`); now `reconstruct.align_lines`; test
   `test_row_align_follows_the_scan_lines_of_a_transposed_frame`.
2. OPEN firmware: APRH accepted mid-scan (19:03:59, 19:04:02, CH raster); the two running lines are
   +202 ticks. Refuse APRH while scanning/ramping; GUI disables Approach during a scan.
3. OPEN firmware: MTMV −1000 mid-scan (19:14:38) blocked loop() 7.3 s; scan kept running, 74 lines
   never sent; tip moved mid-image. Refuse MTMV while scanning or make it non-blocking + mark lines.
4. OPEN PC: CFG reply to the first RUN after the flash (18:44) lost while the reader printed raw ISR
   bytes as text; sidecar has no fw_settings, D65 check never ran, no warning. Warn when no CFG
   arrives within 1 s of RUN; resync the binary stream before RUN.
5. GAP display: rotated rasters shown in scan axes; add sample-axes view or the angle in the title.
6. FIXED: bundle `from replay import sweep_index` (flat layout) now falls back.
7. TEST: e2e spiral test failed once under full-suite load, passed 4/4 alone.

## Scan types audited
CH raster + cross-hatch (18:44, no CFG report), CH raster, CH→CC raster with manual Z/motor/APRH,
CC raster, spiral_arch (Z at rail, no signal), long CC raster (74 lines lost), rasters at
0/45/90/0/15/180/0°, spokes (256/97; matches the raster no better in its own orientation), CC
cross-hatch. No torn or CRC-bad lines, no flag or path-id mismatches anywhere.

## Next
1. Tracking above ~90% before judging morphology: −6.96 mV at 500 pA = 14 MΩ (very close). Larger
   bias (+40 mV default or 50–100 mV) and/or 100–200 pA, then retune KI.
2. Judge the tip (18:58 approach at 0 V ended pinned with Z retracted).
3. Repeat the rotation series and one cross-hatch pair: the decisive tests.
