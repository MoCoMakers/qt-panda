"""Pilot (read-only): what unit is the Z recorded in scan lines?  (Oct 29 data)

Firmware: each pixel's Z is the mean of z_pos, the 20-bit internal position (POSITION_BITS 20);
the 16-bit DAC gets z_pos through a 4-bit sigma-delta, so DAC code = z_pos / 16 + 32768
(stm_firmware.hpp, sigma_delta.hpp).  If so, line Z = 16 * (DAC - 32768).
Data check: the 200 Hz status stream reports the DAC code the firmware wrote (dac_z).  For every
line of the constant-current scans, take the status sample nearest the line's arrival time and
compare it with the line's last pixels (the end of the line is what the status saw last).
Fit line_z = a * (dac_z - 32768) + b.  a = 16 means 20-bit position units; a = 1 means DAC codes.
    python z_units.py
"""
import glob
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import data_paths      # noqa: E402
import frame_logger    # noqa: E402

FOLDER = os.path.join(data_paths.DATA_ROOT, "2026-Oct-29")
rows = []
for csvp in sorted(glob.glob(os.path.join(FOLDER, "image_stability_*.csv"))):
    t0 = int(os.path.basename(csvp).split("_")[2]) / 1000.0
    a = np.genfromtxt(csvp, delimiter=",", skip_header=1, usecols=(0, 4, 8))   # elapsed_s, dac_z, cc
    sess = os.path.basename(csvp).split("_s")[-1].split(".")[0]
    st_t, st_z, st_cc = a[:, 0] + t0, a[:, 1], a[:, 2]
    for fp in sorted(glob.glob(os.path.join(FOLDER, f"scan_*_s{sess}.frames"))):
        for r in frame_logger.read_records(fp):
            k = int(np.clip(np.searchsorted(st_t, r["t"]), 1, len(st_t) - 1))
            k = k if abs(st_t[k] - r["t"]) < abs(st_t[k - 1] - r["t"]) else k - 1
            if abs(st_t[k] - r["t"]) > 0.05 or st_cc[k] < 0.5:
                continue
            z = np.asarray(r["z"], float)
            dz = st_z[k]
            if 200 < dz < 65335:                                  # skip DAC rails
                rows.append((dz - 32768, float(z[-8:].mean()), os.path.basename(fp)[5:18]))
x = np.array([r[0] for r in rows]); y = np.array([r[1] for r in rows])
a, b = np.polyfit(x, y, 1)
r = np.corrcoef(x, y)[0, 1]
print(f"{len(rows)} lines with a status sample within 50 ms, feedback on, DAC off the rails")
print(f"line_z = {a:.2f} * (dac_z - 32768) + {b:.0f}    r = {r:.4f}")
for f in sorted(set(r[2] for r in rows)):
    m = np.array([r[2] == f for r in rows])
    if m.sum() > 20:
        aa, bb = np.polyfit(x[m], y[m], 1)
        print(f"   {f}: n={m.sum():4d}  slope {aa:6.2f}  offset {bb:8.0f}")
print("z_pos units (a=16) predicted: line_z = 16 * (dac - 32768); DAC units (a=1): line_z = dac - 32768")
