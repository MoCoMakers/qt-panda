"""Builds docs/reviews/2026-12-17-dec17-au111/index.html (self-contained) and REPORT-TEXT.md from
compute.py's facts.json, fig/*.png and viewer_data.json.  The page style and the WebGL viewer are
taken from the Dec 4 report's builder (analysis/dec04_approach2/build_report.py), read as text.

    python analysis/dec17/build_report.py
"""
import os, re, json, html, base64, math
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
R = os.path.join(REPO, "docs", "reviews", "2026-12-17-dec17-au111")
F = json.load(open(os.path.join(R, "facts.json"), encoding="utf-8"))
VD = open(os.path.join(R, "viewer_data.json"), encoding="utf-8").read()
SRC = open(os.path.join(HERE, "..", "dec04_approach2", "build_report.py"), encoding="utf-8").read()
CSS = re.search(r'CSS = """(.*?)"""', SRC, re.S).group(1)
JS = re.search(r'JS = r"""(.*?)"""', SRC, re.S).group(1)
JS = JS.replace("${it.rate < 20 ? '10 Hz' : '90 Hz'} request", "${it.rate.toFixed(2)} lines/s")


def img(name):
    p = os.path.join(R, "fig", name)
    return "data:image/png;base64," + base64.b64encode(open(p, "rb").read()).decode()


SECTIONS = []


def sec(id_, h, body):
    SECTIONS.append((id_, h, body))


def fig(name, cap, wide=True):
    return f'<figure class="{"wide" if wide else ""}"><img src="{img(name)}" alt="{html.escape(re.sub("<[^>]+>", "", cap))[:180]}"><figcaption>{cap}</figcaption></figure>'


def table(head, rows, cls=""):
    h = "".join(f"<th>{x}</th>" for x in head)
    b = "".join("<tr>" + "".join(f"<td>{'' if c is None else c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'


f2 = lambda v: "–" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.2f}"
pc = lambda v: "–" if v is None else f"{v * 100:.0f}%"
RF = F["rate_fix"]; BA, BS, AF = RF["before_all"], RF["before_settled"], RF["after"]
DR = F["drift"]
dkeys = list(DR)
D25 = next((DR[k] for k in dkeys if DR[k]["isr_khz"] < 50), None)
D100 = next((DR[k] for k in dkeys if DR[k]["isr_khz"] > 50), None)
REP = F["repeat"]
r100 = [x["r_registered"] for x in REP if x["isr_khz"] > 50 and x["r_registered"] is not None]
r25s = [x["r_registered"] for x in REP if x["isr_khz"] < 50 and x["r_registered"] is not None][-6:]
u100 = [x["r_unregistered"] for x in REP if x["isr_khz"] > 50 and x["r_unregistered"] is not None]
far = [x["r_far_control"] for x in REP if x["r_far_control"] is not None and x["isr_khz"] > 50]
SW = F["sweeps"]
first, last = F["range"]
t_first, t_last = SW[0]["time"], SW[-1]["time"]
FE = F["features"]
f100 = sum(1 for f in FE if f["n_ok"] - f["n_ok_25k"] >= max(1, (f["n_tried"] - f["n_tried_25k"]) - 1))
n100 = len([s for s in SW if s["isr_khz"] > 50])
tilt100 = np.array([s["tilt_efolds_per_nm"] for s in SW if s["isr_khz"] > 50 and s["inr"] > .5], float)
tiltz100 = np.array([s["tilt_z_counts_per_nm"] for s in SW if s["isr_khz"] > 50 and s["inr"] > .5], float)
tilt25 = np.array([s["tilt_efolds_per_nm"] for s in SW if s["isr_khz"] < 50 and s["inr"] > .3], float)
PX = F["pickup_pixel_stream"]; PR = F["pickup_raw"]
FFT = F["fft"]
ZM = F["zoom"]
speed = D100["speed_px_s"] if D100 else None

TITLE = (f"Dec 17, Au(111), #{first}–#{last}: once the loop ran at 100 kHz the tip tracked {pc(AF['inr'])} of the field "
         f"and the same surface came back every sweep")
SUB = (f"{t_first}–{t_last}, Mecca Pogo rig, stainless steel piezo, FW 5.9, 30 nm nominal field, 256 px, "
       f"500 pA setpoint, KI 4, KP 0, −75 mV. #{first}–#89 ran with the control loop at 25 kHz (the flashed firmware's boot "
       f"default); from #90 it ran at 100 kHz (SETD 10), at the same spot and with the same settings. "
       f"Built {F['built']} from a snapshot copy of the day folder; lengths are nominal.")
KEY = [
    ("In range, 25 → 100 kHz", f"{pc(BS['inr'])} → {pc(AF['inr'])}", f"settled #{BS['sweeps'][1:]} vs #{AF['sweeps'][1:]}"),
    ("Lost (< 30 pA)", f"{pc(BS['lost'])} → {pc(AF['lost'])}", "share of measured pixels"),
    ("Repeat, registered", f"r {min(r100):.2f}–{max(r100):.2f}", f"100 kHz sweeps vs composite; unregistered {min(u100):.2f}–{max(u100):.2f} (the top value is the frame reference)"),
    ("Lateral motion", f"{speed:.2f} px/s" if speed else "–", f"{D100['speed_nm_s_nominal']:.3f} nm/s nominal, 4 sweeps" if D100 else ""),
    ("Up/down offset", f"{D100['rows']['updown_px']:+.1f} rows" if D100 else "–", f"{D100['cols']['updown_px']:+.1f} cols (± {D100['rows']['updown_se']:.1f})" if D100 else ""),
    ("Au(111) lattice / herringbone", "not seen", "30 nm fields; needs the C8 small fields"),
]

# ------------------------------------------------------------------ summary
sec("summary", "Findings", f"""
<ol class="find">
<li><b>The control-rate fix is the main result.</b> After the reflash the firmware booted at 25 kHz with 4 samples per pixel (its default; the GUI expected 100 kHz).
At 25 kHz the loop held the current in range on only {pc(BS['inr'])} of the field (settled #{BS['sweeps'][1:]}); {pc(BS['lost'])} read no current and {pc(BS['clip'])} clipped.
At 100 kHz, same spot and settings, {pc(AF['inr'])} was in range, {pc(AF['lost'])} lost and {pc(AF['clip'])} clipped. Rows flagged as vibration fell from {pc(BS['vib'])} to {pc(AF['vib'])},
and the median row jitter from {BS['row_jitter_median_efolds']:.2f} to {AF['row_jitter_median_efolds']:.2f} e-folds of current.</li>
<li><b>Morphology verdict: real and repeatable in the 100 kHz sweeps.</b> Each 100 kHz sweep correlates with the registered composite of the others at r {min(r100):.2f}–{max(r100):.2f}
(feature scale, error trace), against {min(far):.2f}–{max(far):.2f} for a far-offset control. The up-only and down-only composites agree at r {F['composite_up_vs_down_r']:.2f}.
The surface shows a straight diagonal boundary with a smooth, low-contrast region on one side, a bright (high-current) ridge running down the field and a textured region with
islands of 2–7 nm (nominal). The same boundary and ridge are visible in the 25 kHz sweeps (composite of #84–#89 vs the 100 kHz composite: r {F['composite_25k_vs_100k_r']:.2f}),
where the middle of the field read no current.</li>
<li><b>{len(FE)} features detected, {f100} of them matched in every (or all but one) 100 kHz sweep.</b> In the 25 kHz sweeps the same templates match mostly in #87–#89 only.</li>
<li><b>Lateral motion at 100 kHz: {D100['rows']['v_px_s']:+.3f} rows/s and {D100['cols']['v_px_s']:+.3f} columns/s</b> (fit rms {D100['rows']['rms_px']:.2f} px over 4 sweeps),
about {D100['speed_nm_s_nominal']:.3f} nm/s nominal. The up/down offset is {D100['rows']['updown_px']:+.1f} ± {D100['rows']['updown_se']:.1f} rows, close to Dec 4's 15 ± 3 rows at the same line rate.</li>
<li><b>The current gradient (tilt) is of the same size as on Dec 10</b>: median {np.nanmedian(tilt100[:, 0]):+.3f} e-folds/nm along X and {np.nanmedian(tilt100[:, 1]):+.3f} along Y (nominal) at 100 kHz,
against about −0.065 e-folds/nm along X in the Dec 10 Au fields (opposite sign along X here). Only 4 sweeps; whether it changes with time, as on Dec 10, is not tested yet. The Z plane slopes {np.nanmedian(tiltz100[:, 0]):+.0f} and {np.nanmedian(tiltz100[:, 1]):+.0f} DAC counts/nm (X, Y).</li>
<li><b>No Au(111) lattice and no herringbone in these 30 nm fields.</b> The 2D spectra have no 6-fold peaks near 0.288 nm (104 cycles per field, close to the 128-row Nyquist limit)
and no peak at 6.3 nm (4.8 cycles per field, inside the steep low-frequency fall-off). The strongest peaks are row stripes (kx ≈ 0: noise from one row to the next, i.e. in time).</li>
<li><b>Pickup:</b> in tunnelling, every strong low-frequency line in the current (pixel stream and raw tap) sits exactly on a harmonic of that recording's own line rate
(12/12 peaks in both blocks): the surface repeating once per line. The 12.335 Hz comb, 60 Hz and the 18 kHz alias seen in today's open-air scan are not above the floor
in the 100 kHz tunnelling data ({PX[list(PX)[-1]]['open_air_pickups']['open-air comb 12.335 Hz']['x_over_floor']}×, {PX[list(PX)[-1]]['open_air_pickups']['mains 60 Hz']['x_over_floor']}× the floor).</li>
<li><b>C8 zoom series ({ZM['status']}):</b> {len([p for p in ZM.get('pairs', []) if p.get('accepted')])} of {len(ZM.get('pairs', []))} adjacent-size pairs matched above control; see the zoom section for the per-axis scale.</li>
</ol>
<h3>Not established</h3>
<ul>
<li>That the 25 → 100 kHz change alone caused the improvement: the line rate also changed (12.2 → 10.3 lines/s, because samples per pixel went 4 → 19) and the tip had 70 s more to settle.
The jump happens across one HALT/RUN with no step in between, which argues for the loop, but a back-switch (ABA) was not run.</li>
<li>What the diagonal boundary and the ridge are (a step, a grain boundary, a tip change, contamination): no height scale is calibrated and Z (secondary) has not been read in nm.</li>
<li>Whether this is the Au(111) surface at all: lattice and herringbone were not resolved, and 30 nm fields at 256 px cannot resolve the lattice along the rows.</li>
<li>Any absolute length: every nm here is nominal (5 nm/V, 3 nm/V). The C8 zoom series is the planned scale check.</li>
<li>Only 4 full 100 kHz sweeps are in this snapshot: the motion and up/down numbers rest on 4 points.</li>
</ul>""")

sec("viewer", "3D morphology, sweep by sweep", f"""
<p class="lede">Drag to orbit, scroll to zoom, arrow keys to step. <b>Default: the error trace</b> (ln current, D27/D35): relief rises with current, colour follows the player (dark = high current).
<i>−Z only</i> is the loop's Z, line-levelled (secondary; for the composites, which have no Z, it repeats the error relief). <b>Registered</b> shifts each sweep by its registration
offset so the surface stays still. <b>Registered composite</b> jumps to the 100 kHz composite (then the ▲-only and ▼-only versions on the slider).</p>
<div id="v3d" class="viewer">
  <canvas id="gl"></canvas>
  <div class="hud" id="hud"></div>
  <div class="ctl">
    <label class="sl"><span>Sweep</span><input id="sw" type="range" min="0" max="0" value="0"></label>
    <button id="play" type="button">Play</button>
    <div class="seg" role="group" aria-label="jump"><button data-j="comp" type="button">Registered composite</button></div>
    <div class="seg" role="group" aria-label="surface"><button data-h="er" class="on">Error trace</button><button data-h="hz">−Z only</button></div>
    <div class="seg" role="group" aria-label="colour"><button data-c="e" class="on">Colour: error trace</button><button data-c="h">height</button><button data-c="lab">domains</button></div>
    <label class="chk"><input id="reg" type="checkbox"> Registered</label>
    <label class="sl"><span>Vertical ×</span><input id="ex" type="range" min="2" max="60" value="15"></label>
  </div>
  <div class="legend" id="legend"></div>
</div>
<p class="note">Holes = out of range (below 30 pA or clipped). Domains colour: blue = in range, red = rows above the vibration threshold. 128 × 128 grids (2× downsampled). Sweeps with under 15 % in range are left out.</p>""")

sec("timeline", "What happened, in time", fig("f1_timeline.png",
    f"<b>#{first}–#{last}.</b> Z row median (16-bit DAC counts), in-range share per row, row jitter (red above the Dec 4 threshold of 0.539 e-folds) and the clipped (red) / lost (grey) "
    f"share per row. The dotted line is the HALT, SETD 10 and RUN between #89 and #90. Z moved toward extension through the whole window "
    f"({', '.join(f'{k.split()[0][-4:]}: {v:+.1f}' for k, v in F['creep_counts_s_per_block'].items())} counts/s per recording)."))

rows = [[f"#{x['sweeps'].split('-')[0][1:]}–{x['sweeps'].split('-')[1]}", x["n"], pc(x["inr"]), pc(x["lost"]), pc(x["clip"]), pc(x["vib"]), f"{x['row_jitter_median_efolds']:.2f}", f2(x["r_registered"])]
        for x in (BA, BS, AF)]
cont = "".join(f"<li>{c['a']} → {c['b']} ({c['dir']}, {c['dt_s']} s apart): shifted {c['d_rows']:+d} rows, {c['d_cols']:+d} columns; {c['a']} against the 100 kHz composite r {c['r_a_vs_post_composite']:.2f}.</li>" for c in RF["continuity"])
sec("ratefix", "The control-rate fix: 25 kHz vs 100 kHz at the same spot", f"""
<p class="lede">The firmware boots at a 40 µs tick (25 kHz). The GUI sends SETD at port open, but after the 18:57 reflash the firmware kept 40 µs (the journal shows the
GUI's own mismatch note "dt_us 10→40, spp 19→4" at every RUN). KI 4 integrates per tick, so the integral action per second was a quarter of the Dec 4 / Dec 10 baseline,
and each pixel averaged 4 samples instead of 19. The line also ran faster ({RF['before_line_rate_hz']} vs {RF['after_line_rate_hz']} lines/s): the GUI's 10.28 is computed for 100 kHz.</p>
{table(["sweeps", "n", "in range", "lost", "clipped", "vibration rows", "row jitter (e-folds)", "repeat r (registered)"], rows, "stack")}
{fig("f3_ratefix.png", "<b>Before and after.</b> Bars: shares for all 25 kHz sweeps, the settled last six, and the 100 kHz sweeps. Images: the last full 25 kHz sweep and the first 100 kHz sweep of the same direction (error trace, player convention; blue tint = out of range).")}
<h3>Same place across the fix</h3><ul>{cont}</ul>
<p class="note">The registration places both blocks in one frame, so the 100 kHz sweeps are the same spot, a few tens of pixels on. Repeat r in the 25 kHz block climbs from ~0.15 (#{first}) to ~0.4 (#89) as the tip settled; the jump to {pc(AF['inr'])} in range happens at the switch.</p>""")

srows = [[s["n"], s["time"], ("▲" if s["dir"] == "up" else "▼") + ("~" if s["partial"] else ""), f"{s['isr_khz']:.0f}", s["spp"], f"{s['line_rate_hz']:.2f}", f"{s['size_nm']:.0f}",
          pc(s["inr"]), pc(s["lost"]), pc(s["clip"]), pc(s["vib"]), f2(s["head"]), "–" if s["dZ_counts_s"] is None else f"{s['dZ_counts_s']:+.0f}",
          "–" if not s["shift"] else f"{s['shift'][0]:+d}, {s['shift'][1]:+d}", f2(s["r_registered"]), f2(s["r_unregistered"]),
          f"{s['tilt_efolds_per_nm'][0]:+.3f} / {s['tilt_efolds_per_nm'][1]:+.3f}"] for s in SW]
sec("sweeps", "Every sweep", f"""
{fig("f2_contact.png", "<b>Error trace of every sweep</b> (player convention: dark = high current; dimmed = out of range, olive where no current). Orange titles: 25 kHz loop. Blue: 100 kHz.")}
{table(["#", "time", "dir", "loop kHz", "spp", "lines/s", "nm", "in range", "lost", "clip", "vib", "Z head", "dZ/s", "shift (rows, cols)", "r reg", "r unreg", "ln I slope X / Y (e/nm)"], srows, "stack")}
<p class="note">Settings for all: 500 pA, KI 4, KP 0, −75 mV, 256 px. <i>Z head</i>: (MAX_Z + median Z)/MAX_Z (1 = mid-range; above 1 = toward extension). <i>dZ/s</i>: 16-bit DAC counts per second since the previous sweep. <i>shift</i>: registration offset against the 100 kHz composite (frame of #{F['frame']['reference'][1:]}).</p>""")

sec("repeat", "Does the surface repeat? Registered composite", f"""
{fig("f6_repeat.png", f"<b>Each sweep against the registered composite of the other 100 kHz sweeps</b> (band-pass 1–10 px ln I). Bars: at the registered offset. Grey dots: no shift. Crosses: a far offset (60 rows, 80 columns) as a control. Orange = 25 kHz, blue = 100 kHz.")}
{fig("f10_composites.png", f"<b>Registered composites</b> (band-passed ln I, bright = higher current, white = no data or clipped): all 100 kHz sweeps, up only, down only (r {F['composite_up_vs_down_r']:.2f} between them), and the settled 25 kHz sweeps #84–#89 in the same frame (r {F['composite_25k_vs_100k_r']:.2f} against the 100 kHz composite).")}""")

frows = [[f["id"], f["sign"], f"{f['strength_sd']:.1f}", f"{f['y']}, {f['x']}", f"{f['extent_nm_nominal'][0]:.1f} × {f['extent_nm_nominal'][1]:.1f}", f["area_px"],
          f"{f['n_ok'] - f['n_ok_25k']}/{f['n_tried'] - f['n_tried_25k']}", f"{f['n_ok_25k']}/{f['n_tried_25k']}"] for f in FE]
sec("features", "Feature detection and tracking", f"""
<p class="lede">Method: {html.escape(F['features_method'])}.</p>
{fig("f5_features.png", "<b>Features on the 100 kHz composite and their match in every sweep.</b> Left: composite with the 33 × 33 px patches. Right: NCC score per feature and sweep; ✓ = accepted.")}
{table(["feature", "sign", "strength (SD)", "centre (row, col)", "extent rows × cols (nm, nominal)", "area (px)", "matched, 100 kHz", "matched, 25 kHz"], frows, "stack")}
<p class="note">All features are high-current spots or ridges. The 25 kHz sweeps rarely match because the middle of the field read no current there; matches start at #87–#89.</p>""")

drows = []
for k, v in DR.items():
    drows.append([k.split()[0], f"{v['isr_khz']:.0f}", len(v["sweeps"]), f"{v['rows']['v_px_s']:+.3f} ± {v['rows']['v_se']:.3f}", f"{v['cols']['v_px_s']:+.3f} ± {v['cols']['v_se']:.3f}",
                  "–" if v["rows"]["updown_px"] is None else f"{v['rows']['updown_px']:+.1f} ± {v['rows']['updown_se']:.1f}",
                  "–" if v["cols"]["updown_px"] is None else f"{v['cols']['updown_px']:+.1f} ± {v['cols']['updown_se']:.1f}",
                  f"{v['rows']['rms_px']:.1f} / {v['cols']['rms_px']:.1f}", f"{v['speed_nm_s_nominal']:.3f}"])
sec("drift", "Lateral motion and the up/down offset", f"""
{fig("f4_offsets.png", "<b>Registration offset of every sweep against the 100 kHz composite</b>, rows and columns, ▲ up and ▼ down. Faded: r < 0.2 (not used in the fit). Grey: fitted motion.")}
{table(["recording", "loop kHz", "sweeps", "rows/s", "cols/s", "up/down rows", "up/down cols", "fit rms rows / cols (px)", "speed nm/s (nominal)"], drows, "stack")}
<p class="note">Model per axis: offset = v·t + u·[down sweep] + c. The 25 kHz fit is poor (rms ~{D25['rows']['rms_px']:.0f} px) because many of its sweeps registered on the field edges only; its numbers are not used in the findings. Lateral sample motion is reported in px/s; it is not called thermal.</p>""" if D25 else "")

sec("tilt", "Current gradient and Z plane (Au tilt check)", f"""
{fig("f7_tilt.png", "<b>Plane fit per sweep</b> over in-range pixels: ln I slope (e-folds per nm, nominal) and Z slope (16-bit DAC counts per nm, nominal), ● along X (fast axis), □ along Y (slow axis).")}
<p>At 100 kHz: ln I slope {np.nanmedian(tilt100[:, 0]):+.3f} (X) and {np.nanmedian(tilt100[:, 1]):+.3f} (Y) e-folds/nm; Z plane {np.nanmedian(tiltz100[:, 0]):+.0f} (X) and {np.nanmedian(tiltz100[:, 1]):+.0f} (Y) counts/nm.
At 25 kHz the ln I slopes scatter ({np.nanmin(tilt25[:, 0]):+.2f} to {np.nanmax(tilt25[:, 0]):+.2f} along X) because the in-range pixels sit at the field edges.
On Dec 10 the Au fields had about −0.065 e-folds/nm along X, changing with time. Here the slopes are of similar size, with the opposite sign along X. A tilt of the sample and a slope the loop does not fully follow would both look like this; which one it is, is not established.</p>""")

orows = []
for lab_, v in FFT.items():
    for p in v["off_axis_peaks"][:6]:
        other = list(p["same_k_other_rate"].items())[0] if p["same_k_other_rate"] else ("–", None)
        orows.append([lab_, f"{p['ky']}, {p['kx']}", f"{p['rel']:.1f}", f"{p['period_nm_nominal']:.2f}", f"{other[1]}" if other[1] is not None else "–"])
sec("au111", "Au(111) checks: lattice and herringbone", f"""
{fig("f8_fft.png", "<b>Mean 2D power of the plane-removed, line-levelled ln I</b> per block (cycles per 30 nm field on both axes, nominal). Dashed circles: 6.3 nm (herringbone) and 0.288 nm (lattice). Markers: where the open-air 12.335 Hz comb (○) and 60 Hz (□) would land if present. Right: radial median power.")}
<p>The two blocks are a natural rate pair (12.2 and 10.3 lines/s at the same field): a peak from the sample keeps its (ky, kx) in both, a peak from something periodic in time moves.
The strongest off-axis peaks (|kx| and |ky| > 3) and their strength at the same k in the other block:</p>
{table(["block", "ky, kx", "× radial median", "period (nm, nominal)", "same k, other block (×)"], orows, "stack")}
<p class="note">Verdict: no peak set with the 6-fold symmetry of the lattice, and nothing at the herringbone period above the low-frequency fall-off. The listed off-axis peaks are 15–40× the radial median at single points, sit close to the ky axis (mostly row-to-row noise) and are only partly present at the same k in the other block. Not established as sample structure. Resolving the lattice needs smaller fields (C8 4 nm: 0.288 nm = 14 cycles per field); the herringbone needs 8–15 nm.</p>""")

prow = []
for r, v in PX.items():
    oa = v["open_air_pickups"]
    prow.append([f"pixel stream {r[-4:]}", f"{v['isr_khz']:.0f}", f"{v['line_rate_hz']:.3f}", v["top_peaks_on_line_harmonics"],
                 f"{oa['open-air comb 12.335 Hz']['x_over_floor']}" + ("" if oa['open-air comb 12.335 Hz']['separable_from_line_harmonic'] in (True, "True") else " (on 1× line)"),
                 f"{oa['mains 60 Hz']['x_over_floor']}", "–"])
for k, v in PR.items():
    on = sum(1 for p in v["top_peaks"] if abs(p["over_line_rate"] - round(p["over_line_rate"])) < 0.01)
    prow.append([f"raw tap {k}", "25" if "@ 25" in k else "100", f"{v['line_rate_hz']:.3f}", f"{on}/{len(v['top_peaks'])}",
                 f"{v['open_air_12_335']['x']}" + ("" if v['open_air_12_335']['separable'] in (True, "True") else " (on 1× line)"), f"{v['mains_60']['x']}",
                 f"{v['alias_18kHz']} at {v['alias_18kHz_at_hz']:.0f} Hz"])
sec("pickup", "Pickup in tunnelling vs today's open-air scan", f"""
{fig("f9_pickup.png", "<b>Current as a time series.</b> Top: per-pixel current in time order (each recording). Dotted lines: harmonics of that recording's line rate. Bottom: raw tap during tunnelling; red dotted lines: the open-air 12.335 Hz comb.")}
{table(["source", "loop kHz", "line rate (Hz)", "top peaks on line harmonics", "12.335 Hz (× floor)", "60 Hz (× floor)", "18 kHz alias (× floor)"], prow, "stack")}
<p class="note">In tunnelling the current repeats once per line (the surface along the line, plus trace/retrace), so harmonics of the line rate dominate. At 25 kHz the line rate (12.207 Hz) is too close to 12.335 Hz to separate them at this resolution. At 100 kHz the open-air comb, mains and the 18 kHz alias are all at the floor. They may still be present below the tunnelling signal; the open-air reference (see the open-air analysis of the same day) is the place to measure them. The raw sidecar of the 25 kHz block records 100 kHz; the true rate there was 25 kHz (corrected here).</p>""")

ZP = ZM.get("pairs", [])
ZACC = [p for p in ZP if p.get("accepted")]
zrows = [[p["small"], p["big"], p.get("dir", ""), f"{p['small_nm']:g} → {p['big_nm']:g}", f"{p.get('ncc', p.get('score', 0)):.2f}",
          f"{p.get('ncc_control_rot180', float('nan')):.2f}", "yes" if p.get("accepted") else "no",
          f"{p['scale_x_measured_over_commanded']:.2f}", f"{p['scale_y_measured_over_commanded']:.2f}"] for p in ZP]
if ZACC:
    _sx = np.array([p["scale_x_measured_over_commanded"] for p in ZACC]); _sy = np.array([p["scale_y_measured_over_commanded"] for p in ZACC])
    zsum = (f"{len(ZACC)} of {len(ZP)} pairs beat the rotated-template control by ≥ 0.10. Across them, measured/commanded scale: "
            f"X {np.median(_sx):.2f} (range {_sx.min():.2f}–{_sx.max():.2f}), Y {np.median(_sy):.2f} (range {_sy.min():.2f}–{_sy.max():.2f}). "
            "A value of 1.00 means the image scales exactly as commanded between those two field sizes.")
else:
    zsum = (f"None of the {len(ZP)} pairs beat the rotated-template control by 0.10: no relative scale is established from this series. "
            "The small fields do not contain enough fixed structure that is also visible in the next larger field (or the spot moved between sizes).")
sec("zoom", "C8 zoom series: relative scale", f"""
<p><b>Status: {ZM['status']}.</b> Sizes present: {', '.join(f'{s:g} nm' for s in ZM['sizes_present'])}. C8 sweeps used: {len(ZM.get('c8_sweeps', []))}.</p>
<p><b>{zsum}</b></p>
{table(["small", "large", "dir", "nm", "NCC", "control (rot 180°)", "accepted", "scale X", "scale Y"], zrows, "zoom") if zrows else ""}
<p class="note">Method: {html.escape(ZM.get('method', ''))}. Lengths stay nominal: this is a ratio between commanded sizes, not an absolute calibration.
An absolute nm/V needs a known length (Au(111) herringbone ~6.3 nm, lattice 0.288 nm) resolved in the small fields; see the FFT section.</p>""")

sec("method", "Method and rebuild", f"""
<ul>
<li>Data: a snapshot copy of the day folder (<code>{html.escape(F['data_folder'])}</code>), never the live folder. Sweep numbering = quick-look numbering for 2026-Dec-17.</li>
<li>Measures as in the Dec 4 report and <code>analysis/quicklook.py</code>: in range = 30 pA ≤ I &lt; 94 nA and Z off the rails; vibration row = slow-axis second difference of ln I above 0.539 e-folds; registration = masked FFT cross-correlation of band-passed ln I.</li>
<li>Composite and repeat: registered against the composite of the other 100 kHz sweeps (two passes), leave-one-out r, with an unregistered and a far-offset control.</li>
<li>Rebuild on a refreshed snapshot: <code>python replay/make_bundle.py 2026-Dec-17 --out TeamUpdate/DataSyncArchive/replay-bundle-2026-Dec-17-early</code> (from software/pc/qtpanda, after the session),
then <code>QTPANDA_DATA=&lt;bundle&gt;/data python &lt;bundle&gt;/sweep_index.py &lt;bundle&gt;/data/2026-Dec-17</code>, then
<code>python analysis/dec17/compute.py 74</code> and <code>python analysis/dec17/build_report.py</code> with the same QTPANDA_DATA.</li>
</ul>""")

nav = "".join(f'<a href="#{i}">{h}</a>' for i, h, _ in SECTIONS)
body = "".join(f'<section id="{i}" class="band"><h2>{h}</h2>{b}</section>' for i, h, b in SECTIONS)
keys = "".join(f'<div class="k"><div class="kl">{a}</div><div class="kv">{b}</div><div class="kn">{c}</div></div>' for a, b, c in KEY)
page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dec 17 Au(111) sweeps {first}–{last}</title>
<style>{CSS}</style>
<script>new MutationObserver(()=>{{for(const c of document.querySelectorAll('.stack td:not([data-l])')){{let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}}}).observe(document,{{childList:true,subtree:true}})</script>
</head><body>
<header class="band"><h1>{html.escape(TITLE)}</h1><p class="sub">{html.escape(SUB)}</p><div class="keys">{keys}</div></header>
<nav class="scroll">{nav}</nav>
{body}
<footer class="band note">Built by <code>software/pc/qtpanda/analysis/dec17/</code> (compute.py, build_report.py). Facts: <code>facts.json</code> beside this page. Viewer and page style reused from the Dec 4 report.</footer>
<script type="application/json" id="vd">{VD}</script>
<script>{JS}</script>
</body></html>"""
open(os.path.join(R, "index.html"), "w", encoding="utf-8").write(page)


def strip(s):
    s = re.sub(r"<figure.*?<figcaption>(.*?)</figcaption></figure>", r"\n[Figure] \1\n", s, flags=re.S)
    s = re.sub(r"<li>", "\n- ", s); s = re.sub(r"<tr>", "\n| ", s); s = re.sub(r"</t[dh]>", " | ", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(re.sub(r"\n{3,}", "\n\n", s)).strip()


md = [f"# {TITLE}\n\n{SUB}\n"] + [f"- **{a}:** {b} ({c})" for a, b, c in KEY]
for i, h, b in SECTIONS:
    if i == "viewer":
        b = b.split('<div id="v3d"')[0] + "(Interactive 3D viewer: see index.html.)"
    md.append(f"\n## {h}\n\n{strip(b)}\n")
open(os.path.join(R, "REPORT-TEXT.md"), "w", encoding="utf-8").write("\n".join(md))
open(os.path.join(R, "README.md"), "w", encoding="utf-8").write(
    f"# Dec 17 Au(111), #{first}–#{last}: control-rate fix, repeatable morphology, drift, features, Au checks\n\n"
    "- `index.html`: self-contained report with the offline WebGL 3D viewer (open in any browser).\n"
    "- `REPORT-TEXT.md`: plain-text copy. `facts.json`: every number on the page. `viewer_data.json`: viewer data. `fig/`: figures.\n"
    "- Built from a snapshot copy (`TeamUpdate/DataSyncArchive/replay-bundle-2026-Dec-17-early/data`), not the live folder.\n"
    "- Rebuild (from `software/pc/qtpanda`, with `QTPANDA_DATA` set to the snapshot bundle's `data` folder): refresh the snapshot with "
    "`python replay/make_bundle.py 2026-Dec-17 --out TeamUpdate/DataSyncArchive/replay-bundle-2026-Dec-17-early`, index it with the bundle's "
    "`sweep_index.py <bundle>/data/2026-Dec-17`, then `python analysis/dec17/compute.py 74` and `python analysis/dec17/build_report.py`.\n"
    "- C8 zoom series section: pending a refreshed snapshot.\n- Artifact: not published yet.\n")
print("wrote", os.path.join(R, "index.html"), os.path.getsize(os.path.join(R, "index.html")) // 1024, "KB")
