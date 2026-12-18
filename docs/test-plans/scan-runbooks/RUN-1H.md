# One-hour bench run: image first, then measure (Mecca Pogo head)

Written 2026-12-10, an hour before the bench. It replaces the C1–C6 sequence in [README](README.md) **for a 1-hour session**. C2/C3/C6, the bias steps and O2 are deferred: the data does not support them yet (see "Cut, and why").

**Reading of "no oxidization":** the images come **first**, human-driven, in the first 20 minutes after the approach, while tip and surface are freshest. Everything that only measures the rig comes after.

**The single number driving the plan.** After each approach on Dec 4, Z crept toward the retract rail and used up the range within **7–10 minutes**. The rows show headroom: 1 = mid-range, 0 = on the rail.

| Approach (Dec 4) | Headroom just after | Headroom at end | Minutes | Creep, 16-bit DAC counts/s (first min → last) |
|---|---|---|---|---|
| 2 (19:45:20) | 1.00 (#18) | 0.08 (#49, 19:52:07) | 6.8 | −150…−250 → −25…−50 |
| 3 (20:00:41) | 0.77 (#53) | 0.07 (#87, 20:10:28) | 9.8 | −55 → −15…−25 |

So **each approach buys about 7–10 minutes of imaging**. That is the unit the plan is built in. The source is the `head` / `dZ/s` columns of `python analysis/quicklook.py 2026-Dec-04`.

## Grounded facts the plan uses (all Dec 4; n = 1 day)

| # | Fact | Evidence | Used for |
|---|---|---|---|
| F1 | Z runs out in 7–10 min after an approach (table above) | quicklook `head` | Phase lengths; the re-centre trigger |
| F2 | Morphology only repeats at the **30 nm** field, and only from ~4 min after the approach. #43–#49 lock on a steady drift (−15…−27 rows, −30…−55 cols per same-direction pair, reg r 0.19–0.28). Earlier sweeps jump randomly | quicklook `dy dx reg r`; report "#43 on" (registered r 0.34–0.58) | When to expect the first real image; when to stop calling it noise |
| F3 | 1–3 nm fields read ~100 % in range but **never repeat** (reg r ≤ 0.19, random shifts). Drift (≥ 0.06 nm/s ≈ 1.5 nm per 25 s sweep) is the size of the field | quicklook #71–#86 | Keep the field **≥ 15 nm** for imaging. Small fields are not "better tracking" |
| F4 | Clean imaging at 10 Hz: vibration rows 3–15 % in #40–#49. At 90 Hz: 7–86 %, but that was the first minute after the approach | quicklook `vib` | Baseline is 10 Hz. The rate question stays open (confounded) |
| F5 | Back-offs of 10–100 steps re-closed into contact (19:37:46, 19:52:36, 19:53:21). The −2000 at the end ended in contact (no clipping before it: Z −487k at 20:10:33, then on the rail at 20:10:48). **Only the 900-step back-off (19:58) cleared and stayed clear**, and approach 3 then needed 321 steps | scan notes; quicklook #86–#88 | The re-centre move is the one that worked; small back-offs are not used |
| F6 | Clipping in the clean stretch was 3–8 % and **rose** as the slice sank (#40 0.04 → #48 0.08). Lost (< 30 pA) was 10–16 % | facts.json, quicklook | Setpoint-down step (away from the sample) is the one parameter test with a measured motive |
| F7 | Power order: ADC read 0 until analog power (19:24:45). After a Teensy power cycle the DACs came up unconfigured (ADC +9,200 at +40 mV) until RSET | scan notes | Pre-flight |
| F8 | APRH 80 gave two instant false trips (adc 2, −2) at 19:45. APRH 90 tripped cleanly at 20:00:41 | scan notes | Verify a trip by Z dependence, not the held current |

## Timeline (60 min)

Shown live during the run: `python analysis/quicklook.py --last 8` from `software/pc/qtpanda` (reads today's folder; ~8 s; safe while recording). Claude runs it after every sweep and posts one line.

### 0–20 min · Phase A: operator images (human-driven; Claude read-only + notes)

| T+ | Who | Action | Done / decision |
|---|---|---|---|
| 0:00 | Op | Analog power **before** anything else (F7). Open the port (journal and 200 Hz status start). RSET. Check that the ADC at idle is near 0 and the bias sign is right | ADC idle sane; bias set |
| 0:03 | Op | Approach, APRH 90 (F8). Check the trip by Z dependence: Z moves and current follows. A held value alone doesn't count | Note the trip time: **the 7–10 min clock starts** |
| 0:05 | Op | CC raster **30 nm, 10 Hz**, 500 pA, −40 mV, KI 4 (the Dec 4 settings; KI 4 is the GUI's per-ISR-rate default, the only value with data on this head, and **unvalidated** for this tip: D7's decided default is 3.07 until a good tip confirms 4.6). Leave it alone for 4 sweeps (~100 s) | Claude: in-range, vib, `head`, creep per sweep |
| 0:07–0:14 | Op | **Manual ladders, 2 sweeps (~50 s) per rung, one change at a time. Order: hold the baseline until LOCK, then 1d KI first (the one unvalidated loop setting; its result sets the default for the rest of the run), then 1b setpoint, then 1a field last (geometry changes start new recordings and reset the repeat check).** Claude posts one quick-look line per rung. Rungs before ~4 min after the approach are judged on in-range / clip / lost only (on Dec 4 nothing repeated earlier, F2). **1a field:** 30 → 20 → 15 nm: where does repeatability break? (30 repeated, 3 never did, F3). **1b setpoint (away only):** 500 → 350 → 250 → 500 pA: clip / lost / in-range (F6). **Never below 200 pA (D6: loop runaway below ~170 pA until the offset fix F4; the ISR still uses abs()).** **1d KI ladder (T3 design, D7), only after LOCK:** KIGA changed while scanning (`/scan/settings {"ki":…}` or the Ki box, no halt), ABA around the running value: 4 → 3.07 → 4 → 4.6 → 4, 2 sweeps each (~4 min). Judge on clip / lost / in-range, reg r and vib. Ceiling 4.6 (9 oscillated on the old head; stop at once on ringing or growing Z jitter). **1c optional rate:** 10 → 20 Hz (F4 confounded). No KP rungs (see Cut) | Claude posts "LOCK" when 2 consecutive same-direction pairs give a shift within ~10 px of each other and reg r ≥ 0.18 (F2) |
| 0:14 | Op + Claude | **Result A1 (the early result): first repeatable image.** "LOCK" means two same-direction sweeps show the same surface after shifting one by the drift: the live version of the report's drift calculation, valid only once the shift is steady and reg r ≥ 0.18. Report the registered error-trace pair and the drift in px/s. (The up/down offset needs an up vs a down sweep; it comes later, from Phase B recordings) | Saved recording name in the journal note `A1 result: ...` |
| ~0:12–0:16 | Op | **Re-centre when `head` < 0.20** (the projected `rail` < ~2 min), not later. The only move that held on Dec 4 (F5): back-off 900, wait ~30 s for the current to stay at the floor, re-approach (APRH 90) | Note the time and steps. Claude logs Z and current through it (O1 data, n=2) |
| 0:16–0:20 | Op | Image again, 30 nm / 10 Hz, on the same or a new spot | **Result A2:** a second locked pair, or "no lock" with the reason (vibration, drift, still settling) |

Phase A ends at 20 min with: ≥ 1 locked image (or a clear no-lock reason), the creep curve for 1–2 approaches, and 1 replicate of the 900-step re-centre.

### 20–45 min · Phase B: measurements (Claude sends settings only; the operator keeps the motor)

Entry: a fresh approach (re-centre first if `head` < 0.6, so the whole Phase B block fits one approach), handover GO ([GO-handover](GO-handover.md), plus `POST /gate {"enabled": true}`).

| T+ | Who | Action | Measures (quicklook) | Stop |
|---|---|---|---|---|
| 0:20 | Claude | Note `B start`. 30 nm, 10 Hz, 500 pA: **no commands** for 4 sweeps (100 s) | Creep curve (n+1), lateral drift, F2 lock time | Op STOP; `head` < 0.2 → hand back for re-centre |
| 0:22 | Claude | *Repeat of ladder 1b on a settled approach, if Phase A ran it before the 4-min settle; otherwise skip to 0:28.* **Setpoint 350 pA** (`/scan/settings {"setpoint_pa":350}`, away from the sample), 2 sweeps | clip, lost, in-range vs the 500 pA sweeps; outline growth (F6) | lost > 50 % for a full sweep → 500 pA, hold |
| 0:23 | Claude | **250 pA**, only if 350 kept in-range ≥ 70 %; 2 sweeps. **Floor 200 pA (D6)** | same | same |
| 0:25 | Claude | Back to **500 pA**, 2 sweeps (drift check: same shares as at 0:20?) | ABA check | — |
| 0:27 | Claude | Hold point: one line, e.g. `B: 500/350/250 pA → clip 5/3/2 %, lost 12/15/20 %, keep 350`. Operator decides what to keep | — | — |
| 0:28–0:40 | Op or Claude | Continue imaging at the kept setpoint on the best spot. The 10 Hz up/down offset falls out of these recordings (C4 at one rate) | Up/down offset; image repeat | re-centre at `head` < 0.2 (operator) |
| 0:40–0:45 | Claude | Raw tap check: `POST /raw/start {"decim":8}` for 60 s during a sweep, then `/raw/stop`. If `/raw/status` shows drops, stop | Does continuous 12.5 kHz capture survive scanning? Needed before any vibration spectrum (C7) | drops → stop, note |

### 45–55 min · Phase C (optional, operator-led): spring-back replicate

Only if the operator wants it. One 900-step back-off from a tracking state; Claude logs Z and current for 2 min. This is O1 with the one N that held on Dec 4, giving n=2 or n=3. **Don't use small N** (F5: 40 steps went to contact within 0.3 s).

### 55–60 min · Safing ([S1](S1-safing-handback.md))

Settings back to baseline or to what was kept; raw tap off; summary note; handback. The end state is the operator's call. On Dec 4, both a ~2000-step end retract and small back-offs ended in contact. The 900-step move is the only one with a clean record.

## Cut, and why

| Item | Why it's out of a 1-hour run |
|---|---|
| C2 KI ladder as a Claude-run procedure | **Kept as manual ladder 1d (T3 design, D7, Dec 8 report "high")**: decided earlier, so it stays. Caveat to record with the result: in the Dec 4 data the clipping followed the creep (F6), and 25 s steps vs 2–7 s vibration bursts may not resolve a difference. A flat ladder is a result (the gain is not the limit), not a failure |
| C3 KP ladder | The Dec 8 report puts it after KI ("then try a small P term"). No KP ≠ 0 data on this head. The firmware P term is Kp·err/65536 per tick, with no scale tied to KI; the ladder values are unknown. Needs the simulator first |
| C6 line-rate ladder | The 90 vs 10 Hz difference is confounded with time since approach (F4), and 10 Hz works. Low impact for imaging today |
| Bias steps (C5 part 2) | Changes the imaging condition. `/bias` takes DAC counts, not mV; the conversion isn't rehearsed |
| O2 I–z curve | Moves Z; `DIME`/`DIGE` not rehearsed on the emulator |
| Fields < 15 nm for imaging | F3: in range, but nothing repeats |
| Small back-offs (10–100 steps) | F5: re-closed into contact 3 times |

## What is still not established (say so in the results)

- n = 1 day. The 7–10 min budget, the lock threshold (reg r ≥ 0.18) and the vibration threshold all come from Dec 4 only.
- Lengths are nominal (piezo not calibrated). Heights in nm assume 2κ = 20.5 /nm.
- The quicklook lock is sweep-to-sweep. The report's r 0.34–0.58 was against a registered composite, a stronger test; run the report's method afterwards.
- Redlines R1/R3 are not automated (P0.3, P0.8 open). In Phase B the operator watches the live view and owns STOP. Claude's polling is seconds apart, and Dec 4 contact happened within 0.3 s.

## Results (fill in at the bench)

| Item | Value | Recording / note |
|---|---|---|
| Approach trip(s) | | |
| Minutes from approach to `head` 0.2, per approach | | |
| First LOCK (min after approach), drift px/s | | |
| A1 / A2 image | | |
| 900-step re-centre: current to floor after (s), re-approach steps | | |
| Setpoint 500/350/250: clip / lost / in-range | | |
| KI 3.07 / 4 / 4.6: clip / lost / in-range / reg r / vib | | |
| Up/down offset at 10 Hz (rows) | | |
| Raw tap 12.5 kHz during scan: drops? | | |
