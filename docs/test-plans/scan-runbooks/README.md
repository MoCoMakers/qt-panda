# Operations plan: Mecca Pogo head, post-approach test procedures (living)

**For a 1-hour session use [RUN-1H](RUN-1H.md)** (2026-12-10): image first, a narrowed set of procedures grounded in the Dec 4 data. Quick-look tool (P0.6): `python analysis/quicklook.py --last 8` from `software/pc/qtpanda`.

Drafted 2026-12-08 from the Dec 4 #17–#51 analysis (`docs/reviews/2026-12-08-dec04-approach2/`). The session runs like spacecraft operations:
1. The human investigates first (the approach, hands-on observation, "toy" time).
2. A formal go/no-go hands control to Claude.
3. Claude runs short scripted procedures through the copilot bridge, each with a timeline, telemetry limits (redlines), hold points and a pre-planned abort.
4. Control comes back to the operator at the end, or at any moment the operator says so.

**Hard limits:**
- Every procedure is **10 minutes or less**, including set-up and safing.
- No procedure approaches or moves toward the sample. APRH and toward-sample motor moves stay operator-only.
- Nothing runs without the operator's GO.

## Phases

| Phase | Who | What | Time |
|---|---|---|---|
| **P0 · Pre-session** | Claude, offline | [P0](P0-pre-session.md): rehearse every procedure on the emulator, fix the KP ladder from the firmware scaling, prepare quick-look tools | before the bench day |
| **H1 · Human investigation** | Operator; Claude watches read-only | [H1](H1-human-investigation.md): power-up checks, approach, free exploration ("toy"), observations logged | operator's pace |
| **GO/NO-GO · Handover** | Operator decides | [Handover poll](GO-handover.md): entry criteria checked out loud; operator says GO | 1 min |
| **C · Claude procedures** | Claude, operator monitoring | Short procedures below, in order, each ending at a hold point | ≤ 10 min each |
| **S · Safing and handback** | Claude, then operator | [S1](S1-safing-handback.md): back to baseline settings, raw tap off, summary note, control back | 2 min |

## Procedure sequence (Claude-run unless marked)

| Order | ID | Procedure | Budget | Needs |
|---|---|---|---|---|
| 1 | [C1](C1-settle-watch.md) | Settle watch: Z creep and lateral drift after the approach, no commands | 10 min | GO |
| 2 | [C2](C2-pid-ki-ladder.md) | **PID calibration 1: KI ladder (ABA)** | 6 min | C1 done, creep slowing |
| 3 | [C3](C3-pid-kp-ladder.md) | **PID calibration 2: small P term** | 6 min | C2 found a clean KI; KP ladder fixed in P0 |
| 4 | [C4](C4-updown-offset.md) | Up/down offset per line rate | 6 min | best gains from C2/C3 |
| 5 | [C5](C5-setpoint-bias-slices.md) | Setpoint and bias steps: out of near-contact; slice calibration | 7 min | — |
| 6 | [C6](C6-line-rate-ladder.md) | Line-rate ladder | 7 min | — |
| 7 | [C8](C8-zoom-series.md) | **Zoom series: same location, 50 → 30 → 15 → 8 → 4 → back up (lateral calibration)** (added 2026-12-17) | ≤ 10 min | LOCK at 30 nm, headroom ≥ 0.6 |
| bg | [C7](C7-vibration-background.md) | Vibration bursts and settle telemetry: raw tap and notes, running under C1–C6 | 0 extra | — |
| opt | [O1](O1-spring-back.md) | Spring-back after a back-off (**operator-led**) | 10 min | end of session |
| opt | [O2](O2-iz-kappa.md) | I–z curve for 2κ (**operator-led**, rehearsed in P0) | 10 min | C1 settled or slow |

Core sequence C1–C6: about 42 minutes with the hold points. Each procedure ends at a **hold point**: Claude posts a one-line result and the proposed next step, and the operator says GO, REPEAT, SKIP or STOP. If the operator is busy, nothing proceeds.

## Flight rules (all procedures)

**Authority**
- The operator can say STOP at any time. Claude then sends HALT (or reverts the last step, if the procedure names a revert) and holds.
- Claude sends only the commands in the procedure's timeline, at the times listed. No improvisation. A deviation needs a new GO.
- Control is shared: never quit or restart the GUI, and never close the port, without the operator.

**Telemetry Claude watches:**
- `GET /samples`: 200 Hz status (ADC, current, Z DAC).
- `GET /status`.
- `GET /frames/status`: lines arriving, drops.
- `GET /raw/status`: raw tap drops.
- The journal: firmware CFG acknowledgements of every setting change (V2.9).

**Command verification.** After each setting change Claude waits for the firmware's CFG report ("firmware applied …"). No acknowledgement within 2 s means HOLD; no further commands go out.

**Redlines (any procedure)** — each condition, then the action, which comes before anything else:

| Redline | Condition | Action |
|---|---|---|
| R1 contact | clipped current ≥ 94 nA in > 50 % of status samples over 2 s, or Z at the retract rail with current saturated | **RTRC, HALT**, note, hold for the operator |
| R2 lost range | current < 30 pA in > 90 % of samples over 5 s, or Z at the extension rail | revert the procedure's last step; if not recovered in 10 s, HALT and hold |
| R3 oscillation | Z or error ringing: status Z peak-to-peak over 1 s > 3× the step's baseline, or a narrow line in the raw-tap spectrum not present at baseline | revert gains to the reference at once, hold |
| R4 firmware stall | HALT, RTRC or VERS unanswered for 2 s, or no status for 2 s | stop sending; hold for the operator (Nov 12 recovery notes) |
| R5 data loss | frames dropping lines, or raw tap dropping samples (DIAG) | raw tap to the window schedule or off; continue only if frames are clean |

**No motor moves in C1–C7.** Every back-off on Dec 4 restarted the settling, and some re-closed the gap into contact (19:37:46, 19:52:36, 19:53:21, 20:10:33).

**Notes are the timeline.** Every procedure start, step, hold, redline and bench event gets a journal note (`POST /note`), using the form `C2 step 3: KI 6`. The timeline builder and the analysis key on these.

## Baseline configuration (the reference all procedures return to)

| Item | Value |
|---|---|
| Mode | Constant current, raster |
| Scan | 30 nm (nominal), 256 px, 10 Hz requested (10.3 lines/s realised, ~25 s per sweep) |
| Setpoint, bias | as after the approach (Dec 4: 500 pA, −40 mV) |
| KI, KP | KI 4 (the GUI default, 16 × 25000 / ISR Hz), KP 0, unless C2/C3 adopt new values |
| Raw tap | `RAWD 8` (12.5 kHz) continuous if DIAG stays clean; else 10 s windows every 2 min |
| Stability log | on |

Geometry changes (size, pixels, rate) start a new recording; setpoint and gain changes do not (V2.11).

## Measures (same definitions as the Dec 4 report)

| Measure | Definition | Dec 4 reference |
|---|---|---|
| Measured / clipped / lost share | 30 pA ≤ I < 94 nA / ≥ 94 nA / < 30 pA | 77–92 % / 0–8 % / 5–30 % per sweep |
| Z creep | slope of Z (status DAC counts) against time, motor still | −137 counts/s (first minute), −62 counts/s (next 6 min) |
| Lateral drift | feature or fiducial shift between same-direction sweeps | 0.27 → 0.06 nm/s (nominal) |
| Vibration rows | row second difference of ln I along the slow axis above ×1.71 | 50 % (90 Hz), 24 % (10 Hz) |
| Feature-scale repeat | band-passed (2–20 px) error-trace correlation with the registered composite of the others, against the unregistered control | 0.34–0.58 in #43–#48 |
| Up/down offset | ▲ vs ▼ row shift beyond drift | 15 ± 3 rows (10 Hz), 9 ± 1 (90 Hz); sidecar −1 |

Lengths are nominal (nothing on this piezo is calibrated). Morphology is judged on the error trace (D27, D35).

## Copilot routes used

| Action | Route |
|---|---|
| Scan settings | `POST /scan/settings {"scan_size_nm":30,"pixels_per_line":256,"line_rate_hz":10,"setpoint_pa":500,"ki":4,"kp":0}` (send only the keys that change) |
| Run CC / halt / retract | `POST /scan/run {"mode":"cc"}` / `POST /scan/halt` / `POST /scan/retract` |
| Bias | `POST /bias` (route exists; body checked in P0) |
| Raw tap | `POST /raw/start {"decim":8}` / `POST /raw/stop` |
| Stability log | `POST /stab/start` / `POST /stab/stop` |
| Note | `POST /note {"text":"..."}` |
| Telemetry | `GET /samples?n=400`, `GET /status`, `GET /frames/status`, `GET /raw/status`, `GET /journal?n=50` |

Launch: `main.py --port COM5 --copilot 8765` from `software/pc/qtpanda`.
