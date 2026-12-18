# P0 · Pre-session preparation (Claude, offline)

**Goal:** no procedure runs on the rig for the first time. Everything below happens before the bench day, on the PC only.

| # | Item | How | Done when | Status |
|---|---|---|---|---|
| P0.1 | Bridge rehearsal | Run the GUI with `--copilot 8765` against the docker emulator (`socket://127.0.0.1:9000`) or the firmware host emulator (EMUFW, `QTPANDA_HOST_CXX`, D67). Send every route in the README's route table | Every route answers; settings land in the GUI boxes; CFG acknowledgements appear in the journal | open |
| P0.2 | Procedure dry runs | Step through C1–C6 and S1 on the emulator with the exact timelines | Each procedure finishes inside its budget; notes appear in the journal; revert commands work | open |
| P0.3 | Redline checks | On the emulator, force each redline condition where possible (clip, lost, stall by dropping the link) and check that Claude's action fires | R1–R5 actions verified, or marked "bench only" with the reason | open |
| P0.4 | **KP scaling and ladder** | Read how KPGA reaches the ISR loop (firmware source plus host emulator; KPGA keeps the integral, A7). Run the feedback simulator (`analysis/sim/`) with this head's numbers (KI 4, 100 kHz) to pick 3 KP values from "barely visible" to "half-way to ringing" | KP values written into C3's timeline with the reasoning | open |
| P0.5 | KI ladder check | With the simulator, confirm KI 3/5/6 stay stable at 10 Hz, 128 px, and estimate where ringing starts (old head: 9 rang at 158.7 Hz, 4.6 clean) | C2's ladder confirmed or adjusted | open |
| P0.6 | Quick-look tool | A small script that, after each step, reads the live recording (the frame reader tolerates a growing file) and prints per-sweep measured/clipped/lost share, vibration-row share and the up/down feature shift. **Needs building**: today's `analysis/dec04_approach2/` is hard-coded to Dec 4 | Prints a one-line result per step in < 10 s | open |
| P0.7 | Bias route | Confirm the `/bias` body and units on the emulator | C5 timeline uses the confirmed form | open |
| P0.8 | Procedure runner (optional) | A script that executes a procedure's timeline (commands at T+, telemetry checks, redline actions) and stops at hold points. Without it, Claude runs the timeline by hand through the bridge | Dry run on the emulator matches the manual run | open |
