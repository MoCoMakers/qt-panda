# System identification and phenomena study (roadmap #2, 2026-10-24)

**Question (operator).** How does the true state of the system (the gold sample, the junction, the scanner) relate to what we record? Which substrate facts and which model components does reliable reconstruction actually need, and what can existing data tell us versus what needs the bench?

**Tags.**
- `measured`: from our recordings, by the scripts here.
- `fitted`: a model parameter adjusted to match measured signatures.
- `literature`: external source, cited.
- `hypothesis`: proposed, not yet tested.

**Data.** All 32 `.frames` recordings (Sep 17, Sep 24, Oct 8, Oct 22): 4,342 sweeps, 1,706 of them imaged. Read-only; sweep numbers are the day player's.

**Scripts** (this folder; deterministic; outputs are git-ignored JSON):

| Script | Output | What it does |
|---|---|---|
| `zstate.py` | `zstate.json` | Z regime of every recorded line |
| `loop_identity.py` | `loop_identity.json` | firmware loop identity fit per recording |
| `catalogue.py` | `catalogue.json` | file-level census: current shares, Z drift, slow-axis tones |
| `catalogue2.py` | `catalogue2.json` | per-sweep, regime-aware artifact metrics |
| `summarize.py` | `summary.json` | rank tests and line-rate tables |
| `dome.py` | `dome.json`, `dome.png` | origin of the Sep 24 trace/retrace dome (OI-18) |
| `simfit.py` | `simfit.json` | which simulator input reproduces the real regime |
| `ident.py` | `ident.json` | which parameters v1 data can identify |
| `regime.py` | `regime.json` | junction window and line-rate × gain × offset map |

---

## 1 · Top findings

> **Correction (operator, 2026-10-24, D49):** the currently loaded sample IS Au(111), and calibration uses it. Finding 1 below was inferred from an older sample-prep note and is superseded for the current sample. The data-derived findings (2-10) are unchanged; on Au(111) the measured relief beyond the junction window points to steps, an unflattened or contaminated surface in air, or tip effects.

1. ~~**The sample is not a crystalline Au(111) reference.**~~ (superseded, see the correction above) `measured` (repo) + `literature`
   - It is 24-karat gold leaf laid on a nickel-plated NdFeB magnet, imaged in air, not annealed (`documentation/docs-for-ai/meeting-notes/Documentation/25. Prepping a Sample Disk.md`; Sep 24 journal: "gold sample").
   - Gold leaf is about 0.1 µm thick and made by beating ([Britannica](https://www.britannica.com/art/gold-leaf); [researchsquare SEM/RBS, 92–127 nm](https://www.researchsquare.com/article/rs-66101/v2)).
   - The Au(111) herringbone (22×√3) and wide flat terraces are reported on clean or annealed Au(111): UHV sputter/anneal, or flame-annealed films on mica with ~150 nm terraces. Unannealed films show only 2–10 nm terraces ([arXiv 1407.5408](https://arxiv.org/pdf/1407.5408); [arXiv 1911.00283](https://arxiv.org/pdf/1911.00283); [escholarship](https://escholarship.org/content/qt8790n4vd/qt8790n4vd.pdf); [arXiv 1204.2573](https://arxiv.org/pdf/1204.2573)).
   - **Consequence:** the calibration features the docs plan to use on this sample (herringbone ~6.3 nm, atoms 0.288 nm) should not be expected. Monatomic steps (~2.35 Å) on (111) facets are plausible.
   - Ambient gold commonly shows apparent barriers far below the work function, from water and adsorbate layers plus mechanical tip–sample interaction ([US patent 4868396](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/4868396); [KoreaScience 2002](https://koreascience.kr/article/JAKO200202727134134.pdf); [EPL 2001](https://epljournal.edpsciences.org/10.1209/epl/i2001-00338-1)). So κ = 1.025 Å⁻¹ is an assumption with a wide range.

2. **The firmware loop model is exact on real data.** `measured` (`loop_identity.py`)
   - Between consecutive pixels, ΔZ = a·(e_k + e_k+1)/2 + b·(e_k+1 − e_k), with a = spp·KIGA/65536 and Kp = 0.
   - It fits every constant-current recording with R² = 0.998.
   - Oct 22 gives spp = 19.07–19.13 at every gain, i.e. an ISR of 100.4–100.6 kHz. This confirms CR7 (sidecar 4) and the real 19.
   - b/a = 1/(2·spp) exactly, which is the firmware's tick ordering, not a proportional gain.
   - The gain the loop ran with equals the journaled KIGA, so there is no KPGA zeroing (agrees with A13).

3. **The Sep 24 Z dome (OI-18) is the integral of the recorded error; the loop is not mis-modelled.** `measured` (`dome.py`)
   - Z rebuilt from the error channel alone reproduces the real lag profile: correlation 0.99999, the same peak-to-peak on #1586 (947 vs 947 units) and #1802–#1805 (102–186).
   - On #1588–#1590 the rebuilt size is exactly 2× real, which reveals spp = 3 (a mid-file line-rate change), not 6.
   - So the open question becomes "what drives the error", not "why is the loop different".

4. **The junction is out of range for most of every constant-current scan.** `measured`
   - #1586–#1599: 49–59% of pixels mostly no-current and 20–28% mostly clipped. #1802–#1812: 48–53% and 20–31%.
   - Trace and retrace differ along X in a line-locked way (rms 0.07–0.14 of share).
   - The loop then integrates bounded, saturated errors: a relay-like regime that the earlier simulator never entered (82–100% in range).

5. **One cause explains both the missing dome (OI-18) and the usable-current gap (A12): surface relief larger than the junction window.** `fitted` (`simfit.py`)
   - With the loop exact, the simulator matches #1802–#1812 when the synthetic gold truth's relief is doubled (~3.8 Å rms, ~15.5 Å from 2nd to 98th percentile over 27 nm).
   - It then gives lost 0.51 / clipped 0.21 (real 0.50 / 0.27) and dome 82 units (real 100–185).
   - A 158.7 Hz Z vibration of ≤ 0.5 Å barely changes these statistics.
   - Earlier truths were built from the error channel, which saturates, so they compress relief into the window. That is why the simulator was too clean.

6. **The junction window is about 3.1 Å today, and only 0.07–1.35 Å of it lies on the "tip too far" side.** `measured` arithmetic with assumed κ (`regime.json`)
   - The current is measurable from the floor (the 55-count phantom offset under `abs()`; with F4, 5σ of noise ≈ 20 counts) up to the 32,767-count clip.

   | Setpoint | Far side now | Far side with F4 | Close side | Total now / F4 |
   |---|---|---|---|---|
   | 100 pA | none (trap) | 0.23 Å | 3.38 Å | — / 3.61 Å |
   | 200 pA | 0.07 Å | 0.57 Å | 3.04 Å | 3.12 / 3.61 Å |
   | 500 pA | 0.52 Å | 1.01 Å | 2.60 Å | 3.12 / 3.61 Å |
   | 1000 pA | 0.86 Å | 1.35 Å | 2.26 Å | 3.12 / 3.61 Å |

7. **At the speeds and gains we use, about 40–45% of ticks carry no height information whatever the settings.** `fitted` regime (`regime.py`)
   - Swept: 196 / 65 / 20 lines/s × KIGA 1.14 / 4.6 × offset as now / removed. Valid ticks stay 53–62%.
   - Why: nanometre features pass the tip faster than the loop's 18–72 Hz crossover can follow.
   - F4 adds 2–5 points of valid ticks and raises error-channel fidelity at slow lines (0.79 → 0.88). Tracking would need lines slower than roughly 1–3 lines/s at 27 nm.
   - **Real data agree on direction:** valid share falls with line rate (Spearman ρ = −0.31, n = 1,783 CC-active sweeps).

8. **The Z state was not what the flags said.** `measured` (`zstate.py`, `catalogue2.py`)
   - Sep 24 has 2,150 complete sweeps: 1,624 CC-active, 276 with Z clamped at +rail, 239 Z frozen (constant height), 11 retracted.
   - **Across all days, 97% of the 277 Z-at-rail sweeps carry no signal** (> 95% of pixels lost or clipped): the tip could not reach the surface, or sat in contact at full extension, while the status reported constant current.
   - **Across all days, 67% of the 367 constant-height sweeps carry no signal.**
   - Sep 24 runs of 20 or more sweeps, in day-player numbering:
     - Z at rail: #108–#170, #192–#400 (including the 50 nm, 195 Hz files) and #1228–#1477.
     - Z frozen: #0–#31, #431–#690, #903–#984, #1180–#1211, #1478–#1513, #1958–#2122, #3036–#3056 and #3070–#4002.
   - The good-tip set used everywhere (#1572–#1957, including #1586 and #1808) is CC-active, so those results stand.

9. **Effects on earlier results.** `measured`
   - **PR1's constant-height groups:** "30 nm 15 ms CH" is Z at rail with 100% clipped current (no real edges). "30 nm 31 ms CH" is mostly 96–100% no-current. So "the trace/retrace shift is present even at constant height" rests on very few sweeps with signal. PR1's constant-current conclusions are unaffected: all its CC groups are CC-active.
   - **HY1 and PR1 shift readings:** the simulator shows a 7 px trace/retrace shift in the error channel with zero hysteresis and commanded positions, from the saturated regime alone (`ident.py` base). Constant-current error-channel shifts are therefore not a clean position measure. Only constant-height frames with in-range current are.

10. **v1 data can identify about four parameter combinations, not all parameters.** `fitted` (`ident.py`; singular values 14.3, 5.9, 4.2, 2.3, then 0.35, 0.02, 0.02)

    | Parameter | Identifiable from v1? | What breaks the tie |
    |---|---|---|
    | relief × κ | only the product (cos = 1.00 between the two) | Z calibration (step height) or I(z) spectroscopy |
    | scan offset | nearly degenerate with the setpoint (0.95), which the journal fixes | v2 `sum_adc` measures it directly |
    | preamp f3dB | yes, strongly (trace/retrace shift; 3× lower bandwidth = +14 px at 202 lines/s) | CN5 noise roll-off for an independent value |
    | KIGA | yes (dome, L rms), and the loop identity measures it exactly | — |
    | ADC noise | no effect on any v1 observable | irrelevant at 4–8 counts |
    | 158.7 Hz Z vibration | weak, partly degenerate with relief | T7, halted holds |
    | lateral hysteresis, resonance, amplifier lag | not in J (no position reference in v1 data) | a lattice or known-pitch sample, cross-hatch pairs |

## 2 · Artifact catalogue

| Artifact | Signature (measured) | Candidate causes | Distinguishable now? |
|---|---|---|---|
| Trace/retrace dome in Z | = ∫ error (finding 3); peak-to-peak ~1,490 units at < 15 lines/s, 220 at 15–45, 83 at 45–90, 126 at > 90 (CC-active medians); grows with KIGA × line period (ρ = 0.18) | relay integration of saturated error (fitted: relief beyond window); X–Z coupling and creep (hypothesis, not needed to fit) | **yes**: loop vs input separated; X–Z coupling remains possible at the 2× level |
| Missing current (lost / clipped) | CC-active medians 36–55% lost, 2–13% clipped by rate bin; Oct 22 64–75% lost (crashed tip) | junction window 3.1 Å vs relief and tracking (fitted); tip state; ambient contamination (literature) | relief × κ only as a product; the tip is not separable from v1 |
| Up/down sweep offset (8.4 px, Oct 22) | from report v1/v2 | R19 slip (now corrected), drift shear (registered), slow-axis hysteresis | after correction and registration: HY2 on the bench |
| Horizontal streaks / Z anisotropy | Z row/column gradient ratio 1,046 at < 15 lines/s, 755 at 15–45, 183–260 at > 45; error channel 1.7–15 | per-line Z offsets accumulated by the integrator (slow lines integrate longer); Z drift (ZD1); 158.7 Hz ringing (Oct 15 tone) | partly: anisotropy falls with line rate (ρ = −0.32); tone attribution needs v2 ticks |
| Line-locked share of the error | 0.01–0.25 (low) vs Z 0.1–0.37 | the error is mostly surface plus saturation; Z adds the integrator | yes |
| ~3 Hz row wobble (CN3) | Oct 15 report; here, slow-axis tones on Oct 22 scatter 0.4–4.5 Hz with no common line | mechanical (lever, plate), HVAC, loop/drift interplay | **bracketed**: needs v2 ticks (exact line times) and T6 holds |
| 202.9 / 61.5 Hz raw-tap lines (CN4) | from raw captures (not in frames) | status stream at 200 Hz (aliased), stepper driver, fans | **bracketed**: needs raw captures with STRM varied (CN4 plan) |
| In-line tones in Z (sweep spectra, coarse bins) | most common: ~200, ~130–190, a cluster at 750–800, ~2,980, ~5,950 Hz | 158.7 Hz resonance and harmonics; preamp or amplifier ringing; spectral leakage | **tentative**: resolution = line rate; needs v2 ticks or the raw tap |
| Z drift (ZD1) | file-level drift ±300–800 units/s on Oct 22, −20 to +450 on Sep 24 active runs; earlier split: +39 codes/s same-sample | thermal (operator), creep after Z moves, the loop's on/off balance (gain-dependent) | partly: gain and time are confounded on Oct 22 (OI-16) |
| X–Y stage drift | 66 pm/s (Oct 22), 0.23 px/s (Sep 24): report v2 | mechanical settling, thermal | measured; model in use |
| Double tip | not re-tested here (`analysis/oct22/double_tip.py` exists) | multiple apices: duplicated features at a fixed offset ([Straton et al.](https://pdxscholar.library.pdx.edu/phy_fac/242); [arXiv 1409.5111](https://arxiv.org/pdf/1409.5111)) | existing test; repeat on v2 data |
| Tip changes | the error repeat correlation is 0.55 at > 90 lines/s (Sep 24 good tip) vs 0.01–0.15 elsewhere (other days, slower, Oct 22 crashed tip) | apex change, adsorbate pickup (ambient) | confounded by day and tip; a repeat-correlation step is the detector |
| Z-at-rail / frozen-Z sweeps | finding 8 | tip out of reach, contact, feedback off | **yes**: deterministic from Z alone |

## 3 · What reliable reconstruction needs (ranked by impact)

1. **Current in range** (junction window vs local relief and tracking error). This dominates on this sample: about 45% of ticks carry no height information at any speed or gain tried, and nothing downstream recovers it (ladder: ≥ 0.99 only where the current is valid). Levers, in order:
   - a flatter substrate or smaller windows on one terrace;
   - the F4 offset fix (+0.5 Å on the far side, better fidelity);
   - setpoint choice (finding 6);
   - slower lines (tracking needs about 1–3 lines/s at 27 nm).
2. **A correct loop and timing model.** Have it (finding 2). v2 ticks make the timing exact per line.
3. **Actual lateral positions** (hysteresis plus lateral dynamics). Worth 13–29 points in the ladder (`SIMULATION.md` §5.3). Needs a position reference: a lattice or a known pitch.
4. **Drift registration.** Measured and cheap; ~0 points lost when known.
5. **Z scale** (κ or step height). Only for absolute heights; morphology shape and the combined estimate's ranking do not need it, because the relief × κ degeneracy cancels in shape.
6. **Preamp bandwidth.** Minor at ≥ 6 kHz; identifiable.
7. **ADC noise.** Irrelevant at 4–8 counts.

**Substrate facts that matter, in order:**
1. Flat terraces wider than the scan window, so the relief stays inside ~3 Å. This decides whether the current stays in range.
2. A known lattice or period for lateral scale and hysteresis (HOPG 0.246 nm is the standard ambient reference: [SPI HOPG note](https://www.2spi.com/catalog/documents/TECHNICAL_NOTE_HOPG.pdf), [arXiv 2311.05345](https://arxiv.org/pdf/2311.05345), [arXiv 2209.04491](https://arxiv.org/pdf/2209.04491)).
3. A known step height for Z (Au(111) ~2.35 Å; HOPG 3.35 Å).

Gold leaf gives only an unreliable version of (3).

## 4 · Bench tests that would settle the open parameters (ranked)

| # | Test | Measures | Expected signature / decision |
|---|---|---|---|
| 1 | **Calibration sample:** HOPG (or flame-annealed Au(111) on mica) next to the gold leaf | lateral scale, hysteresis (lattice distortion across the line), Z scale (steps), terrace-limited relief | flat terraces keep lost + clipped < 10% at 1000 pA (window 3.1 Å); lattice FFT gives nm/V |
| 2 | **v2 frames** (LFMT 2) on any CC scan | the true offset (`sum_adc` of lost ticks), exact valid / clip / lost per bin, tick times | offset −50 to −64 counts (OI-3); valid share replaces the pixel-mean proxy used here |
| 3 | **Setpoint ladder** 200 / 500 / 1000 / 2000 pA on one area, KIGA fixed | junction window model (finding 6) | lost share falls and clipped share rises with setpoint, as in the table; F4 later shifts the far side by +0.5 Å |
| 4 | **I(z) spectroscopy** at a halted point | κ (apparent barrier): breaks the relief × κ tie | ambient gold may give 0.5–1 eV, far below 5 eV (literature): κ ≈ 0.4–0.5 Å⁻¹ would double every height |
| 5 | **Constant-height frames with current in range** (choose the height so lost and clipped are each < 10%; slow lines ≥ 100 ms; 10 / 30 / 60 nm) | fast-axis hysteresis without the loop | a mid-line separation of 0–6% (HY1) measured cleanly |
| 6 | **KIGA × line-rate grid** on one area, changed at Y turnarounds (T3) | dome = ∫ error; tracking limit | dome peak-to-peak grows with KIGA × line period; valid share rises only below ~3 lines/s |
| 7 | **Halted raw-capture noise spectrum** (CN5) | preamp f3dB, 158.7 Hz | roll-off ≥ 6 kHz (PR1) |
| 8 | **Large-area survey** (≥ 200 nm) of the gold leaf before zooming | grain and terrace size of this sample | terrace sizes decide usable window sizes |
| 9 | Z sine sweep (R14), tap test (T7) | 158.7 Hz source | the simulator says ≤ 0.5 Å of vibration barely affects current loss; larger amplitudes would show as lost share rising when halted |

## 5 · Gaps

**Phenomena with no model component:**
- Relief beyond the window in the truths (now fitted, but only as relief × κ).
- Regime transitions (Z rail, frozen) are not flagged anywhere in the data or GUI.
- Slow-line Z streakiness is not reproduced quantitatively.
- The 750–800 Hz tone cluster and the in-line tones generally.
- Ambient junction physics: a low and variable barrier, mechanical interaction and contamination on gold leaf (κ is a constant in the model).
- Tip changes.

**Model components with no supporting evidence yet:**
- The 158.7 Hz resonance applied laterally (measured only in Z).
- The 3 kHz HV amplifier.
- Hysteresis shape (the simulator gives a flat shift, real loops dome).
- Creep (not modelled).

**Bracketed:** CN3 (3 Hz wobble) and CN4 (raw-tap lines) need v2 ticks or raw captures; the double-tip test was not repeated.

## 6 · Implications for the build plan (for the main session)

1. **Add a deterministic Z-regime and current-validity classifier** to `reconstruct.py` / `sweep_index`, the replay player and the live status (D40):
   - classes: CC-active, Z at +rail, Z frozen, retracted, plus the lost / clipped share;
   - flag no-signal sweeps.

   Sep 24 had 276 sweeps flagged constant current that carried no signal.
2. **Live warning** when the lost or clipped share (v2 counts; a pixel-mean proxy for v1) exceeds a threshold. That share is the main quality limiter.
3. **Simulator truths:** stop deriving height truths from the saturated error channel. Use a relief scale fitted to the regime (relief × κ ≈ 2× the synthetic), and record it as an assumption (A14).
4. **Operator decision:** a calibration sample (HOPG is cheap and standard for ambient STM). It unlocks bench tests 1, 5 and 8 and the lateral-position lever, the largest remaining one.
5. **F4 (offset removal, signed current)** gains +0.5 Å of far-side window and +0.1 error fidelity at slow lines in simulation. Worth keeping on the firmware list.
