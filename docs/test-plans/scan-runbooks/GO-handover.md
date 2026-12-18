# GO/NO-GO · Handover poll (1 min)

Claude reads each item from telemetry and states it. The operator confirms. Any NO-GO keeps control with the operator.

| # | Item | GO when | Status |
|---|---|---|---|
| G1 | Firmware alive | VERS answers; status arriving at 200 Hz; DIAG clean (no overruns, no refused commands since the last check) | |
| G2 | Scan state | Continuous constant-current raster running at the baseline or the operator's chosen settings | |
| G3 | In range | Measured share ≥ 50 % over the last sweep; clipped < 20 %; Z not within 5 % of either rail | |
| G4 | Motor | Idle; no motor command in the last 60 s | |
| G5 | Recording | Frames writing with no dropped lines; journal active | |
| G6 | Bridge | `GET /health` OK; the last `POST /note` landed in the journal | |
| G7 | Operator | Present and monitoring for the whole sequence; the STOP word agreed | |
| G8 | Time since approach | Noted (C1 needs it) | |

Operator: **GO** (note `HANDOVER GO hh:mm:ss`) or **NO-GO** (reason noted).
