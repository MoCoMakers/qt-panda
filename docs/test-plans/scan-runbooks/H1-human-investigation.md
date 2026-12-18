# H1 · Human investigation (operator; Claude read-only)

**Goal:** the operator brings the rig to a tracking state and explores freely. Claude watches telemetry and keeps the log but sends no commands except journal notes.

| # | Step | Who | Record | Status |
|---|---|---|---|---|
| H1.1 | Power-up order checks: analog power **before** relying on readings (Dec 4: ADC read 0 until 19:24:45); after any power cycle, Reset (RSET) to configure the DACs (dead bias or wrong-sign current otherwise) | Operator | Time of analog power on and of RSET; ADC at idle | open |
| H1.2 | Recording on: port open (journal and 200 Hz status start automatically) | Operator | Session id | open |
| H1.3 | Approach (APRH) | **Operator only** | Threshold, steps, trip time | open |
| H1.4 | First scans and exploration ("toy"): any size, rate, offset; the operator looks for a clean spot | Operator | Notes on what was tried and seen | open |
| H1.5 | Claude's parallel log: every 2 min, status Z and current, in-range impression, and a note of any bursts seen on the live image | Claude, read-only | Notes `H1 obs: ...` | open |
| H1.6 | Operator picks the spot and settings for the procedures (or accepts the baseline) | Operator | Chosen offsets / settings | open |

H1 ends when the operator calls the handover poll ([GO-handover](GO-handover.md)).
