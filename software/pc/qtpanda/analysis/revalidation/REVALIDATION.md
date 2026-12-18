# Re-validation of earlier results (RV1-RV10), 2026-10-25

List and rationale: `docs/test-plans/pre-bench-audit.md` section 6. All runs read-only (indexes built in memory, nothing on disk rebuilt). Scripts and raw outputs are in this folder (`rv*.py`, `rv*.json`, `rv6*.log`).

Verdicts: **stands** (number and conclusion hold), **refined** (conclusion holds with a narrower scope), **moves** (number or conclusion changes), **unsupported** (the data cannot carry the claim).

## Summary

| # | Earlier result | Verdict | One line |
|---|---|---|---|
| RV1 | Oct 22 v2: up/down offset 8.4 px, drift −0.56 px/s, read as slow-axis hysteresis | drift **stands**; offset **stands** (auto value corrected); hysteresis reading **unsupported** | slip correction moves the auto offset 5.7 → 8.0 px (hand value 8.4), residual rms 6.0 → 2.7 px; 84.5% of pixels are out of range, so nothing locks on in-range pixels |
| RV2 | HY1 hysteresis ~3% | constant-height number **stands**; CC dome **refined** | #931-#932 are constant height with 99.8-100% in range; the CC dome sweeps have only 11-28% in range |
| RV3 | PR1 "shift persists at constant height" | **unsupported** | its constant-height groups are railed (0% in range) or 3.8% in range; the one mostly in-range CC group (93%) was the one excluded as unreliable |
| RV4 | OI-16 Z drift +622 units/s (~39 codes/s) same-sample | **moves** | with D48 up/down pairs on tracking sweeps: +193 units/s (~12 codes/s) at the only well-sampled step (KIGA 3.067, 18 pairs); per-gain differences unresolvable (≤ 1 pair per other step) |
| RV5 | Oct 22 KIGA conclusions (4.6 recommended) | **refined** | in range only 9-23% at every step; KIGA 4.0 step never tracked (0/16 tracking, 81% clipped) |
| RV6 | Simulator: all paths ≥ 0.99 | **refined** | holds at 2 Hz (all paths ≥ 0.999) and at 10 Hz with 2000 pA (0.991-0.999); at 10 Hz / 500 pA 0.88, at 30 Hz ≤ 0.84 (raster settings sweep); Z-only fidelity drops hard with speed |
| RV7 | RC1 combined height no gain on v1 | **stands** (Sep 24), **refined** (Oct 22) | RC1's setpoints already equal the journal (320/160); on shared in-range pixels (16-23%) combined ≈ error on Sep 24, Z alone best everywhere |
| RV8 | Sep 24 streaks = loop lag | **refined**; saturation-driver hypothesis **unsupported** | streakiness rises with in-range share (ρ +0.42 Z), not falls; lag-tail proxy ρ ≈ 0; KIGA constant (1.1444) all day, so untestable |
| RV9 | Study figures for Sep 17 | **stands** | journaled setpoint 1600 (not 320) changes the shares by ≤ 4 points |
| RV10 | Day timelines / daylogs | **moves** | on-disk indexes are pre-v6; refold changes sweep counts in 8 recordings; 18 narrative labels quote old counts |

## RV1: Oct 22 up/down offset and drift (`rv1_updown.py`, `rv1.json`)

Oct 22, sweeps #20-#31 (all tracking, setpoint 160 counts; no current 58-74%, clipped 13-16%).

| Variant | Pairs locked / tried | Up/down offset Y (px) | Offset X (px) | Drift Y (px/s) | Residual rms Y (px) |
|---|---|---|---|---|---|
| Report v2 (hand / auto) | | 8.4 / 5.7 | | −0.56 | |
| stamped rows | 10 / 17 | −5.68 | 1.31 | −0.520 | 5.98 |
| slip-corrected rows | 11 / 17 | −8.04 | 1.97 | −0.547 | 2.68 |
| slip + in-range pixels only | 0 / 17 | n/a (84.5% masked) | | | |
| slip + in-range + tracking only | 0 / 17 | n/a | | | |

- The R19 slip biased the automatic offset low (5.7); slip-corrected rows give 8.0 px, matching the hand measurement, and halve the residual scatter.
- Drift is unchanged (−0.55 px/s).
- Tilt does not bias these shifts: per-row levelling removes it before registration (D48 matters for Z-drift readings, RV4).
- **No pair locks on in-range pixels**: the offset and drift come from the saturated (no current / clipped) structure. The slow-axis hysteresis reading cannot be separated from saturation effects with Oct 22 data. The "hollow" was not re-run: it was measured on the same 70%-no-current frames, so it carries the same caveat.

## RV2: HY1 hysteresis (`rv2_rv3_quality.py`, `rv2_rv3.json`)

| Set | Z state | In range (median) | Verdict |
|---|---|---|---|
| Sep 24 #931-#932, constant height | frozen | 99.8-100% | 3% mid-line separation **stands** (measured on in-range current) |
| Sep 24 #1572-#1586, CC error dome | tracking | 11-28% | dome and trace/retrace shift are saturated-regime results |
| Oct 22 #12/#23/#27, CC error dome | tracking | 14-20% | same |

## RV3: PR1 (`rv3_pr1.py`, `rv3.json`)

| Group | Mode | Z state | In range | Shift (px) |
|---|---|---|---|---|
| Sep 24 30 nm 5 ms | CC | tracking | 48% | −4.0 |
| Sep 24 30 nm 10 ms | CC | tracking | 68% | −9.2 |
| Sep 24 30 nm 15 ms | CH | **rail** | **0%** | +79 (PR1: excluded) |
| Sep 24 30 nm 20 ms | CC | tracking | **93%** | +18.5 (PR1: excluded, 114 edges) |
| Sep 24 30 nm 31 ms | CC | tracking | 16% | −13.4 |
| Sep 24 30 nm 31 ms | CH | frozen | **3.8%** | −23.0 |
| Sep 24 27 nm 5 ms (#1808) | CC | tracking | 25% | −26.0 |
| Sep 24 50 nm 5 ms | CC | tracking | 17% | −14.5 |
| Oct 22 30 nm 97 ms | CC | tracking | 14% | −6.6 |

- "Shift persists at constant height (−2.7 nm)": **unsupported**: the 31 ms constant-height group has 3.8% in range, the 15 ms one is railed.
- The best-quality group (20 ms CC, 93% in range) is the one PR1 excluded, and it has the opposite sign. The trace/retrace shift needs re-measuring on in-range edges only before it informs any correction.
- The edge-width bound (preamp ≥ 6-16 kHz) was not re-measured here; keep it, flagged as computed mostly on saturated edges.

## RV4: Z drift split (`rv4_rv5_kiga.py`, `rv4_rv5.json`)

Earlier (OI-16, #20-#31, consecutive sweeps): same-sample +622 units/s (~39 codes/s); KIGA 4.6 ~860, 2.3 ~300-620, 9 ~440.
Now (whole day, tracking sweeps, D48 up/down pairs separate tilt from Z drift):

| KIGA | Sweeps (tracking) | Pairs | Tilt Y (units/px) | Z drift (units/s) |
|---|---|---|---|---|
| 1.144 | 4 (4) | 1 | −160 | −434 |
| 2.3 | 3 (3) | 1 | −152 | +117 |
| 3.067 | 22 (21) | **18** | −93 | **+193** |
| 4.0 | 16 (0) | 0 | | |
| 4.6 | 3 (3) | 1 | −253 | +1070 |
| 9.0 | 1 (1) | 0 | | |

- At the only step with enough pairs the Z drift is ~3× lower than the first split: the first split carried tilt (time and position confounded, as OI-16 suspected).
- The per-gain pattern rests on single pairs: **unresolvable** with this data. The sweep sets differ (whole day vs #20-#31), so the delta is indicative, not like-for-like.
- Å conversions in the JSON use the simulator's placeholder Z gain (6.27e-4 Å/unit): not a calibration.

## RV5: Oct 22 KIGA table quality (`rv4_rv5.json`)

| KIGA | In range | No current | Clipped |
|---|---|---|---|
| 1.144 | 9% | 74% | 16% |
| 2.3 | 12% | 72% | 16% |
| 3.067 | 23% | 64% | 11% |
| 4.0 | 12% | 7% | **81%** (0 of 16 tracking) |
| 4.6 | 17% | 68% | 16% |
| 9.0 | 16% | 68% | 16% |

- Every image-quality comparison between gains was made with ≤ 23% of pixels in range. "2.3 smooth vs 4.6 rougher" is a statement about saturated images.
- KIGA 4.0 never tracked; no image conclusion at 4.0 is valid.
- Keep 4.6 as the operating gain for stability reasons (9 rings at 158.7 Hz, a separate measurement), not image quality. The bench setpoint ladder (study finding 6) is where gain quality gets decided.

## RV6: simulator in the corrected regime (`rv6_sim.py`, `rv6b_paths.py`, `rv6.json`, `rv6b.json`, logs)

Truth: synthetic Au(111)-like with relief ×2 (study fit, A14), the 2.35 Å step kept; Oct 22 tilt (D48); stage drift 66 pm/s; Z drift 0.39 Å/s. Z gain = placeholder (stated).

**A. Raster settings sweep (64 lines, 14 nm): combined-height correlation**

| Line rate | KIGA | 200 pA | 500 pA | 1000 pA | 2000 pA |
|---|---|---|---|---|---|
| 2 Hz | 1.144 | 0.61 | 0.93 | 0.97 | 1.00 |
| 2 Hz | 4.6 | 0.995 | 0.996 | 0.998 | 1.00 |
| 10 Hz | 1.144 | 0.41 | 0.65 | 0.77 | 0.87 |
| 10 Hz | 4.6 | 0.51 | 0.88 | 0.98 | 0.99 |
| 30 Hz | 1.144 | 0.31 | 0.44 | 0.64 | 0.65 |
| 30 Hz | 4.6 | 0.33 | 0.52 | 0.73 | 0.84 |

Old regime (gentle relief, no tilt), KIGA 4.6 / 500 pA: 1.00 / 0.991 / 0.73 at 2 / 10 / 30 Hz. The relief correction costs most at 10 Hz and low setpoints.

**B. Path comparison (full frames, 256 × 256, 14 nm), registered correlation / coverage**

| Path | 30 Hz, 1.144, 2 nA | 30 Hz, 4.6, 2 nA | 10 Hz, 4.6, 2 nA | 2 Hz, 4.6, 1 nA |
|---|---|---|---|---|
| raster | 0.967 | 0.979 | 0.996 | 1.000 |
| raster 45° | 0.946 | 0.974 | 0.996 | 1.000 |
| cross-hatch pair | 0.971 | 0.983 | 0.998 | 1.000 |
| spiral Archimedean | 0.969 | 0.986 | 0.997 | 1.000 |
| spiral Fermat | 0.966 | 0.985 | 0.996 | 1.000 |
| centre-return loops | 0.978 | 0.993 | 0.996 (97% cov.) | 0.999 (75% cov., 0.85 nm hole) |
| spokes | 0.966 (77% cov.) | 0.994 (77%) | 0.999 (77%) | 1.000 (72%) |
| rose | 0.959 (89% cov.) | 0.970 (89%) | 0.991 (86%) | 1.000 (91%) |

- Earlier "all paths ≥ 0.99" holds at ≤ 10 Hz with a 2 nA setpoint, not at 30 Hz. Ranking at speed: loops / spokes / spirals ahead of raster, but loops, spokes and rose still leave holes (conclusion unchanged).
- Z-only correlation falls from ~0.99 (2 Hz) to 0.31-0.69 (30 Hz): at speed the combined Z + current height is required.

**C. Tilt vs Z-drift separation (D48 pairs)**

| Relief | No current | Z drift est. / true (Å/s) | Tilt X est. / true (Å/px) | Tilt Y est. / true |
|---|---|---|---|---|
| ×0.5 (in range) | 25% | −0.38 / −0.39 | 0.019 / 0.013 | −0.043 / −0.056 |
| ×2 (fitted) | 58% | −0.32 / −0.39 | 0.003 / 0.013 | −0.042 / −0.056 |

Out of range the split underestimates Z drift by ~18% and loses tilt X: supports RV4's caution.

**D. Au(111) detectability (256 px)**: lattice (0.288 nm) resolvable at 8 and 14 nm, not at 30 nm (Nyquist 2.1/nm); herringbone visible at all three. Atomic-lattice calibration needs ≤ ~14 nm at 256 px.

**Bench consequences**: line rate ≤ 10 Hz with setpoint ~1-2 nA for imaging; 2 Hz for reference frames; lattice calibration at ≤ 14 nm.

## RV7: RC1 combined height on v1 (`rv7_rc1_masked.py`, `rv7.json`)

RC1 reproduced on index v6 to within 0.02 (sweeps remapped to the frozen day numbers: v6 position 1802 is now #1725). The setpoint flaw does not apply: RC1's sets used 320 (Sep 24) and 160 (Oct 22) counts, which equal the journaled SETP/CCON. In-range share with reconstruct.py thresholds is lower than RC1's mask: 23% / 20% / 16% (RC1: 50% / 44% / 27%). On the same in-range pixels for every channel, masked after alignment (repeat, median):

| Set | Z | Error | Combined | RC1 (Z / Err / Comb, unmasked) |
|---|---|---|---|---|
| Sep 24 #1802-#1812 | 0.61 | 0.21 | 0.20 | 0.94 / 0.79 / 0.78 |
| Sep 24 #1586-#1599 (all tracking) | 0.57 | 0.35 | 0.33 | 0.85 / 0.89 / 0.89 |
| Oct 22 #20-#31 | 0.13 | 0.01 | 0.10 | 0.29 / 0.36 / 0.33 |

Combined still does not beat error on Sep 24 (stands). On Oct 22 in-range pixels combined > error, but Z alone is best and all values are near noise (refined). On in-range pixels Z outranks both everywhere; part of that is the line-locked pattern (RC1 finding 3).

## RV8: Sep 24 streaks vs in-range share (`rv8_streaks.py`, `rv8.json`)

1566 complete tracking sweeps (+ subsampled frozen/rail). Streak statistic = catalogue2 anisotropy (row/column gradient ratio). KIGA is 1.1444 on every tracking sweep, so a KIGA dependence cannot be tested on Sep 24; the lag proxy varies only through line rate and px/line.

| Test (tracking, Spearman) | Z anisotropy | Error anisotropy |
|---|---|---|
| vs in-range share | +0.42 | +0.26 |
| vs line rate | -0.19 | -0.28 |
| vs lag-px proxy | -0.08 | -0.23 |
| in range, partial (line rate, scan size, px) | +0.27 | +0.06 |
| rank R^2: lag / in range / both | 0.04 / 0.18 / 0.18 | 0.08 / 0.07 / 0.11 |

Error anisotropy on in-range pixel pairs 4.5 vs 1.8 on pairs touching no-current/clipped pixels (in > out in 87% of sweeps). Frozen/rail sweeps: Z anisotropy 0, error ~1. Streaks grow with MORE in-range current, not less, and sit in the in-range (transition) pixels; the saturated regime is not the driver. Longer lag tails (faster lines) do not make sweeps streakier across the day, so lag-tail length is not what sets streak strength day-wide; the per-frame lag-band reading (#1572/#1578) is consistent but untested against KIGA.

## RV9: discovery study, Sep 17 (`rv9_sep17.py`, `rv9.json`)

152 of the study's 215 Sep 17 rows matched a v6 sweep by start time (the rest moved under the CN6 refold, RV10).

| Regime (study) | n | Setpoint study → journal (counts) | No current study → v6 | Clipped study → v6 |
|---|---|---|---|---|
| CH (v6: frozen) | 60 | 320 → 1600 | 4.0% → 0.1% | 91% → 93% |
| CC-active (v6: tracking) | 82 | 320 → 320 (40) / 1600 (42) | 34% → 32% | 19% → 22% |
| retracted | 10 | 320 → 1600 | 1.4% → 1.2% | 94% → 95% |

Shares move by ≤ 4 points; Z-state classes agree one to one. Study conclusions for Sep 17 **stand**.

## RV10: day timelines (`rv10_timelines.py`, `rv10.json`)

On-disk `.sweeps.json` files of the three narrated days are pre-v6 (no version field). They rebuild when the player or `sweep_index.py` opens the day; the timeline draft then changes for these recordings:

| Day | Recording | Full sweeps on disk → v6 | All sweeps on disk → v6 |
|---|---|---|---|
| Oct 22 | scan_1792710753070 | 8 → 16 | 12 → 20 |
| Sep 17 | scan_1789687580621 (block 1) | 42 → 72 | 47 → 78 |
| Sep 17 | scan_1789688023145 (block 2) | 160 → 97 | 168 → 105 |
| Sep 24 | scan_1790283367434 | 269 → 271 | 464 → 466 |
| Sep 24 | scan_1790284583688 | 4 → 7 | 10 → 13 |
| Sep 24 | scan_1790286110230 | 91 → 155 | 206 → 278 |
| Sep 24 | scan_1790291178043 | 481 → 445 | 742 → 687 |
| Sep 24 | scan_1790292573539 | 258 → 225 | 316 → 283 |

Narrative `TIMELINE.json` labels quoting a sweep count inside these recordings: Sep 17: 12 (block summaries and per-size counts such as "30.0 nm, 25 sweeps"), Sep 24: 5, Oct 22: 1 ("30 nm field, 12 sweeps"). Legacy day numbers stay valid (D47 keeps them, with a/b and +n suffixes), so sweep numbers quoted in reports still point at the same data. Count labels need the `/timeline` pass. **Operator decision**: rebuild the indexes and re-run `/timeline` for Sep 17, Sep 24, Oct 22. Nothing was changed on disk.

## Proposed doc changes

1. `pre-bench-audit.md` §6: add a Verdict column from the summary table.
2. `2026-10-23-open-issues-and-tests.md` OI-16: add the RV4 result (tilt-separated +193 units/s at KIGA 3.067; per-gain pattern unresolvable); learning 6 ("~+39 codes/s") gets "first split; tilt-separated ~12 codes/s (RV4)".
3. `analysis/pr1/PR1_RESULTS.md` and `analysis/hysteresis/HY1_RESULTS.md`: dated addendum (RV2/RV3 verdicts).
4. `docs/SIMULATION.md` §5: RV6 tables A/B and the bench consequences; the "≥ 0.99 on all paths" sentence gets its speed/setpoint condition.
5. `bench-validation-fw57.md`: lattice calibration at ≤ 14 nm / 256 px; in-range trace/retrace shift re-measure (RV3); setpoint ladder decides gain (RV5).
6. Oct 22 report v2: frozen; a dated addendum only if the operator wants one (offset now confirmed by the automatic value; hysteresis reading unsupported).
