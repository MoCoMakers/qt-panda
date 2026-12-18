# Reference: "The PVC Scanning Tunneling Microscope" (Tom Ekkens, hackaday.io project 29332)

**Source:** hackaday.io project 29332, build log, 7 entries dated 2018-01-15 to 2018-03-29. Archived copy:
https://web.archive.org/web/20210412073144/https://hackaday.io/project/29332/log
**Added:** 2026-10-30, from text the operator pasted. The log's photos were not retrieved: the Wayback
Machine returned only its loading page to a command-line download. Save them by hand into
`software/pc/qtpanda/tests/_tmp/hackaday_29332/` (gitignored) to review them.
**What it is:** "An easy-to-build scanning tunneling microscope" (also called the studentSTM), PVC housing.
The scanner type and its drive voltages are not in the pasted text.

## What the log reports

| Topic | Their numbers |
|---|---|
| Largest field of view | "about 3600 nm" (stated as the largest the STM has); one penny image is labelled 4200 nm |
| DVD+R sample | Track lines 740 nm (spec); 731 nm measured optically at 800×. STM image about 2500 nm across showed the same ~740 nm spacing |
| DVD+R imaging settings | Bias 600 mV; about 500 ms per line. "If we move too fast, the image blurs but if we don't move fast enough, external noise is worse." Tip sharpness made a large difference |
| DVD+R preparation | Cut with scissors; remove the clear plastic layer, keeping the label side with the metal foil; cut a piece just smaller than a #10 washer; foil up; fix with conductive tape or glue; good electrical contact between foil and washer |
| Aluminium foil (shiny side) | Field 2500 nm, 400 ms per line. Bias 3000 mV gave "excellent detail"; 600 mV was "completely worthless"; −600 mV and 2000 mV were worse than 3000 mV. Features: a major ridge plus ridges and bumps of 100–300 nm (matching an SEM image of about 3600 nm) |
| Aluminium foil preparation | On a washer held by the stage magnet; extra silver-paint contacts were not necessary |
| US penny (new, shiny) | Cleaned with methanol; laid on the holder (gravity). Bias +1 V, 300 ms per line; fields 4200 nm and 600 nm; ridges and bumps down to about 20 nm. AFM reference (15 µm field): ridges about 4000 nm apart, bumps 700 nm and smaller |
| Optical view for the approach | USB "ear-cleaning" borescope (640×480, 1.5 cm focus, about $12) in a 7/32" hole in the housing, aimed at the tip end |
| Data acquisition | NI PCI-6229 card (about $375 used, Jan 2018) with a cut VHDCI cable; pin map for X, Y, Z, bias, tunnel current and stepper in the log |

## Why it matters for qt-panda (our reading, not established)

- **Field size:** a comparable hobby STM reports fields of about 2.5–3.6 µm. That is the same order as our
  disc-physics guess for our scanner (about 0.4–1.2 µm at today's ±3 V on the X/Y pads), and far above
  the software's "50 nm" label. Their scanner and voltages are unknown, so this is not a calibration.
- **DVD+R as the first ruler:** they used it exactly for this, and measured the 740 nm spacing with the STM.
  It needs the foil layer exposed and electrically connected. It suits fields of a few µm; at our estimated
  field it would show about 0.5–1.6 tracks.
- **Aluminium in air does image at µm scale with a high bias (1–3 V).** This corrects our earlier statement
  that aluminium's oxide makes STM impossible: it rules out atomic work, not µm-scale imaging at high bias.
- **Their operating point differs from ours:** bias 0.6–3 V and 300–500 ms per line, against our −7 mV and
  100 ms per line (10 lines/s) on 2026-10-29. Slower lines also ease the slope catch-up seen on Oct 29.
- **The borescope** is a cheap way to watch the tip during the approach.

## Open

- Their scanner design (disc, tube or other) and drive voltages, to compare nm per volt.
- The photos (DVD, foil and penny images; the borescope view).
