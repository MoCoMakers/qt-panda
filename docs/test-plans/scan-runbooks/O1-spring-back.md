# O1 · Spring-back after a back-off (operator-led, 10 min)

**Question:** after the motor backs off by N steps, how far does the gap open, and how fast and how far does it re-close by itself? On Dec 4:
- 19:37:46, 60 steps: re-closed past the full Z range in ~6 s.
- 19:52:36, −40: opened, then crept back at ~200 counts/s.
- 19:53:21, −40: contact within 0.3 s.
- 20:10:33, −2000: contact by the next sample, 14 s later.

The candidate causes are the pogo-pin preload, screw/nut relaxation and lever settling. They predict different dependence on N.

**Operator-led.** The operator sends every motor command. Claude watches and keeps the log, and states R1/R2 when they occur. If the gap opens out of range, re-approaching is the operator's decision. Run at the end of a session, since it can end in contact.

| T+ | Operator action | Claude watches | Stop |
|---|---|---|---|
| 0:00 | Note `O1 start`; scanning in CC at baseline, Z mid-range | Z, current at 200 Hz | — |
| 0:15 | Back-off 10 steps | Z jump (gap opening), then Z against time for 2 min | contact (R1): operator retracts |
| 2:30 | Back-off 20 steps | as above, 2 min | as above |
| 4:45 | Back-off 40 steps — only if the previous ones recovered and did not contact | as above, 2 min | as above |
| 7:00 | Note `O1 end` | Spring-back per N: initial jump, re-closing rate, settled offset | — |

**Before trying O1, confirm it is not electrical:** with the tip far back (current at noise after a long confirmed back-off), step the motor and watch whether the ADC pins anyway. That check is from the Dec 4 notes, also operator-led.
