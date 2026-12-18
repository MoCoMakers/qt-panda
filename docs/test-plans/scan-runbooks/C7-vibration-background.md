# C7 · Vibration bursts and settle telemetry (background, no extra time)

**Question:**
- When do bursts happen, how long do they last, and at what frequency?
- Is anything on the bench tied to them?

Dec 4: temporal bursts (not places on the sample), seconds long (median 2.3 s at 10 Hz) with ~2.5 s clean between them, broadband excess above ~600 Hz, stronger at high current. The raw tap held only ~0.4 s of in-range data, too little for a spectrum.

**Runs under C1–C6**, from handover to safing.

| Item | How | Status |
|---|---|---|
| Raw tap | `RAWD 8` (12.5 kHz) continuous; if DIAG shows drops, 10 s windows at `RAWD 1` every 2 min | open |
| Bench-event notes | The operator (or Claude, from what the operator says) notes door, footsteps, HVAC, people at the bench, with the time: `C7 event: door` | open |
| Burst notes | When a burst shows on the live image (horizontal streak band), Claude notes `C7 burst start/end` from the live view, within a few seconds | open |
| Settle telemetry | Z (status) logged throughout; every gain, setpoint or bias change is a known step for the settle fit (C1) | open |
| Fixed-position hold (optional, 2 min at the end of C6, operator GO) | 0.1 nm field (Dec 4 used down to 0.01 nm), so the tip barely moves: bursts seen there are bench or building, not scan-driven | open |

**Offline afterwards:** match bursts in the images (vibration-row index) to notes and to raw-tap spectra. Report burst rate, durations, frequency content, and any event link.
