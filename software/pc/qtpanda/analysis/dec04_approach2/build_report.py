"""Build the self-contained investigation page (index.html) and its plain-text copy
(REPORT-TEXT.md) from compute.py's facts.json, figures and viewer_data.json.

    python build_report.py
"""
import os, json, base64, html

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
R = os.path.join(REPO, "docs", "reviews", "2026-12-08-dec04-approach2")
F = json.load(open(os.path.join(R, "facts.json"), encoding="utf-8"))
VD = open(os.path.join(R, "viewer_data.json"), encoding="utf-8").read()


def img(name):
    return "data:image/png;base64," + base64.b64encode(open(os.path.join(R, "fig", name), "rb").read()).decode()


dr, fs, ff = F["drift"], F["features_slow"], F["features_fast"]
vs, vf = F["vib_slow"], F["vib_fast"]
es, ef = F["episodes_slow"], F["episodes_fast"]
ts, tf = F["vib_tests_slow"], F["vib_tests_fast"]
cr = F["z_creep"]; th = F["vib_threshold"]; cp = F["composite"]
NX = F["net_xy"]; SLC = F["slices"]; MO = F["morphology"]
MF = {f["id"]: f for f in MO["features"]}
NMPX = 30 / 256


def nm(px_s):
    return f"{abs(px_s) * NMPX:.3f}"


offs = fs["per_sweep_offset"]
o35, o51 = offs.get("#35"), offs.get("#51")
span_rows = (o35[0] - o51[0]) if (o35 and o51) else None
span_cols = (o35[1] - o51[1]) if (o35 and o51) else None
vbc = ts["vib_share_by_current_pA"]
spec_s = F.get("spec_slow", {}); spec_f = F.get("spec_fast", {})
peak_s = spec_s.get("top_ratio_hz", [[None, None]])

SLIDE_NM = ((span_rows or 0) ** 2 + (span_cols or 0) ** 2) ** .5 * NMPX
TITLE = f"Dec 4, #17–#51: the vibration comes in bursts of time, and the sample slid about {SLIDE_NM:.0f} nm under the tip while it settled"
SUB = ("Approach 2 window, 19:45:31–19:53:20, Mecca Pogo rig, −40 mV, 500 pA setpoint, KI 4, 30 nm nominal field. "
       "#17–#34 at the 90 Hz request (97.7 lines/s); #35–#51 at 10 Hz (10.3 lines/s). All sizes nominal (piezo not calibrated).")

KEY = [
    ("Net lateral drift, whole window", f"{NX['net_len_nm']:.0f} nm", f"{NX['first']} → {NX['last']} in {NX['seconds']:.0f} s, pointing {NX['direction_deg']:.0f}° (image left); sizes nominal"),
    ("Lateral drift, 10 Hz block", f"{nm((dr['slow']['rows']['v_px_s']**2 + dr['slow']['cols']['v_px_s']**2) ** .5)} nm/s",
     f"{dr['slow']['rows']['v_px_s']:+.2f} rows, {dr['slow']['cols']['v_px_s']:+.2f} cols px/s (fiducials); features {fs.get('median_velocity_px_s')}"),
    ("Lateral drift, 90 Hz block", f"{nm((dr['fast']['rows']['v_px_s']**2 + dr['fast']['cols']['v_px_s']**2) ** .5)} nm/s",
     f"{dr['fast']['rows']['v_px_s']:+.2f} rows, {dr['fast']['cols']['v_px_s']:+.2f} cols px/s; about 4× faster; 11–57 s after the approach"),
    ("Rows in vibration", f"{vf['vib_row_share']:.0%} → {vs['vib_row_share']:.0%}",
     f"90 Hz block → 10 Hz block; threshold: a row's current differs from its neighbours by > ×{th['threshold_factor']:.2f}"),
    ("Clean stretches (10 Hz)", f"~{es['clean_gap_median_s']} s",
     f"median clean gap between long bursts; bursts median {es['long_dur_median_s']} s, longest {es['long_dur_max_s']} s"),
    ("Z creep, motor still", f"{cr['fast']['counts_per_s']:.0f} → {cr['slow_pre_backoff']['counts_per_s']:.0f}",
     "DAC counts/s, 90 Hz block → 10 Hz block before the −40 back-off: still settling"),
]

SECTIONS = []


def sec(id_, h, body):
    SECTIONS.append((id_, h, body))


def fig(name, cap, wide=True):
    return f'<figure class="{"wide" if wide else ""}"><img src="{img(name)}" alt="{html.escape(cap[:120])}"><figcaption>{cap}</figcaption></figure>'


def table(head, rows, cls=""):
    th_ = "".join(f"<th>{h}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table class="{cls}"><thead><tr>{th_}</tr></thead><tbody>{tr}</tbody></table></div>'


sec("summary", "What the window shows", f"""
<ol class="find">
<li><b>The domains are mostly bursts in time, not places on the sample.</b> A vibration burst paints a band of rows across the whole image; the clean areas are the rows scanned between bursts. In the 10 Hz block the vibration share varies {ts['row_profile_var'] / max(ts['col_profile_var'], 1e-9):.1f}× more from row to row (time) than from column to column (place). After the drift is removed, the vibration masks of different sweeps overlap only slightly more than chance (Jaccard {ts['registered_overlap_jaccard']} vs {ts['row_shifted_null_jaccard']} for a row-shifted control). They are not tied to features.</li>
<li><b>The vibration is quieter in the 10 Hz block.</b> {vf['vib_row_share']:.0%} of rows are flagged in the 90 Hz block and {vs['vib_row_share']:.0%} in the 10 Hz block. At 10 Hz the long bursts last {es['long_dur_median_s']} s (median, up to {es['long_dur_max_s']} s) with ~{es['clean_gap_median_s']} s clean between them. The cleanest run is #42–#46: {', '.join(f"#{s['n']} {s['vib_share_of_inrange']:.0%}" for s in F['sweeps'] if 42 <= s['n'] <= 46)} of measured pixels flagged.</li>
<li><b>It leans on the gap.</b> At 10 Hz, the flagged share rises with the current: {vbc['share'][0]:.0%} at {vbc['edges_pA'][0]}–{vbc['edges_pA'][1]} pA, {vbc['share'][2]:.0%} at {vbc['edges_pA'][2]}–{vbc['edges_pA'][3]} pA, {vbc['share'][-1]:.0%} above {vbc['edges_pA'][-2]} pA. The lowest bin is close to the floor, where gap motion barely changes the reading, so read only the steady rise above ~300 pA as gap dependence. In time the vibration is external; it shows most where the tip is closest.</li>
<li><b>Vibration rows carry broadband excess power above a few hundred hertz in the 10 Hz block.</b> Along each line, vibration rows have {spec_s.get('broadband_ratio_median')}× the ln-current power of clean rows (median over frequency). The ratio climbs from ~1 below 100 Hz to a ×3–4 plateau from ~600 Hz up to the 2.6 kHz limit, highest near {peak_s[0][0]:.0f} Hz (×{peak_s[0][1]}). In the 90 Hz block the excess is only ×{spec_f.get('broadband_ratio_median')}: there the disturbance shows as line-to-line jumps (below the ~98 Hz line rate) more than ripple within a line. No single sharp resonance stands out. The raw 100 kHz tap recorded nothing while scanning (only before #17, ~0.4 s in range), too little to settle the frequency.</li>
<li><b>The sample slid steadily left and up the frame, fast at first and then slower.</b> Two independent methods agree: fiducial hopping (the existing <code>fiducial_drift.py</code>) and tracking eight individual features. The 10 Hz block drifted {nm((dr['slow']['rows']['v_px_s']**2 + dr['slow']['cols']['v_px_s']**2) ** .5)} nm/s and the 90 Hz block, which started 11 s after the approach (19:45:20), {nm((dr['fast']['rows']['v_px_s']**2 + dr['fast']['cols']['v_px_s']**2) ** .5)} nm/s. From #35 to #51 the field moved about {span_rows:.0f} rows and {span_cols:.0f} columns ({span_cols * NMPX:.0f} nm nominal sideways), over half the frame. This decays like the Z creep (−137 → −62 DAC counts/s). It looks like the head settling after the approach, the same settling as in the Dec 4 notes.</li>
<li><b>Up and down sweeps disagree by ~{dr['slow']['rows']['updown_px']:.0f} rows at 10 Hz (~{dr['fast']['rows']['updown_px']:.0f} at 90 Hz).</b> The recorded up/down calibration says −1 row. Features sit on two parallel tracks (▲ and ▼). It lies along the slow axis, so it is not the fast-axis feedback lag. Slow-axis hysteresis or creep of the new piezo after each reversal is a candidate; it is not measured. The live view will smear features between up and down sweeps until this is measured and set.</li>
<li><b>Morphology, judged on the error trace (D27, D35):</b> two parallel diagonal high-current ridges on a low-current plain; see the verdict below. Only the clean stretch #43–#48 repeats at feature scale.</li>
<li><b>Overall, a surface feature moved {NX['net_len_nm']:.0f} nm almost straight to the image left</b> between {NX['first']} and {NX['last']} ({NX['seconds']:.0f} s, {NX['direction_deg']:.0f}°). The up/down offset is removed and the two blocks are joined across the rate change by extrapolation. In the 90 Hz block the feature also moved down at about {abs(NX['fast_block']['v_nm_s'][1]):.2f} nm/s; in the 10 Hz block that turned into a slow drift up, so nearly all of the net motion is sideways.</li>
<li><b>Vertical drift by slice stacking (the Oct 22 contour-map model), on the clean sweeps #40–#48.</b> The high-current outlines (≥ {SLC['threshold_pA']/1000:.0f} nA) grow from {SLC['outline_area_nm2'][0]:.0f} to ~{max(SLC['outline_area_nm2']):.0f} nm² and nest: each lies {min(x['inside'] for x in SLC['nesting']):.0%}–{max(x['inside'] for x in SLC['nesting']):.0%} inside the next, against {min(x['chance'] for x in SLC['nesting']):.0%}–{max(x['chance'] for x in SLC['nesting']):.0%} by chance. Stacked in time order, they agree for {SLC['consistency']:.0%} of points, against {SLC['consistency_shuffled_median']:.0%} for shuffled orders (95th percentile {SLC['consistency_shuffled_p95']:.0%}) and {SLC['consistency_reverse_time']:.0%} for reversed time. So the slice sinks into the surface over time. Measured from the current at the same sample points, though, it sank only ~{abs(SLC['level_nm'][-1])*1000:.0f} pm. Over the same time the loop retracted Z by {SLC['loop_minusZ_nm'][-1]:.1f} nm (nominal) at those points, {SLC['loop_rate_nm_s']:.3f} nm/s. The vertical drift is large, and the loop follows it to within ~50 pm. On these steep features that small lag is enough to grow the outlines tenfold.</li>
</ol>""")

ftab = [[f["id"], f"{f['length_nm']} × {f['width_nm']}", f"{f['area_nm2']}", f"{f['angle_deg']:+.0f}°", f"({f['centre_rc'][0]}, {f['centre_rc'][1]})", f"{f['persistence']:.0%} of {f['sweeps_covering']}", f"{f['median_current_pA']/1000:.1f} nA"] for f in MO["features"]]
loo_txt = ", ".join(f"#{x['n']} {x['r']:.2f}" for x in MO["loo_registered"] if x["r"] is not None)
sec("verdict", "What the morphology was", f"""
<p class="lede"><b>Verdict, from the error trace.</b> During the clean 10 Hz stretch, the surface under the tip was a low-current plain covering ~{MO['low_persistent_frac']:.0%} of the area. One long high-current ridge crossed it: <b>M1</b>, {MF['M1']['length_nm']:.0f} × {MF['M1']['width_nm']:.0f} nm (nominal), running down and to the right at {MF['M1']['angle_deg']:+.0f}°, high in {MF['M1']['persistence']:.0%} of the sweeps that covered it. A shorter parallel ridge, <b>M2</b> ({MF['M2']['length_nm']:.0f} × {MF['M2']['width_nm']:.0f} nm, {MF['M2']['angle_deg']:+.0f}°), lies about 12 nm across from it, up and to the right. Two small knobs, M3 and M4, sit at the ridge's ends. In 3D: <b>two parallel ridges standing above a flat plain</b>. That is the ground truth this data can support.</p>
<p><b>What is established.</b> Positions, shapes, orientation and ranking (ridge above plain). The up-only and down-only composites agree at feature scale (band-passed 2–20 px, r = {MO['r_up_vs_down_bandpass']}). In the clean stretch, each registered sweep matches the composite of the others better than the unregistered control (registered: {loo_txt}). So the ridges ride the sample, not the scan.</p>
<p><b>What is not.</b></p>
<ul><li><b>Height in nanometres.</b> The whole visible current band is {MO['current_span_efolds']} e-folds, ≈{MO['current_span_nm_if_2k_20_5']:.2f} nm only if 2κ = 20.5 /nm. The ridges therefore stand at most a few tenths of a nanometre above the plain. Z cannot sharpen that (D35), and the loop retracted ~10 nm during the block for other reasons (Z creep).</li>
<li><b>Exact widths.</b> The outlines grow as the slice sinks (slice section), so the widths belong to the slice level, not to the surface.</li>
<li><b>Anything before #43.</b> #35–#42 do not repeat at feature scale (r ≤ 0.23): vibration, fast early drift, and a slice still sinking.</li>
<li><b>The plain's edge on the right.</b> Unfiltered, even unregistered frames correlate as well as registered ones (median r {MO['loo_full_unregistered_median']} vs {MO['loo_full_registered_median']}). A large-scale, scan-locked current gradient therefore sits under everything, and the bright right side is partly that. Also, drift mostly along the ridges hides some of the motion.</li></ul>
{fig("f11_morphology.png", f"<b>Registered error-trace composite #35–#49</b> (player convention: error, dark = high current), up-only and down-only versions, and the share of sweeps reading ≥ 3 nA at each point with the persistent features outlined.")}
{table(["feature", "length × width (nm)", "area (nm²)", "orientation", "centre (row, col) in #46", "high in", "median current"], ftab, "stack")}
{fig("f12_repeat.png", "<b>Each sweep against the composite of the others, feature scale.</b> Blue: registered. Grey: the same without registration. Registration wins from #43 on, which is where the morphology is real and repeatable.", False)}""")

sec("viewer", "3D morphology, sweep by sweep", f"""
<p class="lede">Drag to orbit, scroll or pinch to zoom, arrow keys to step. <b>Default: the error trace</b>, the morphology channel (D27, D35). Relief rises with current, so closer surface stands higher. Colour follows the player: dark = high current. The relief is in e-folds of current, with no nm scale. <b>Supporting tabs:</b> <i>Apparent height</i> (−Z + ln I / 2κ, 2κ = {F['composite']['two_kappa_per_nm']} /nm assumed; secondary per D35) and <i>−Z only</i> (the loop alone). <b>Registered</b> places the 10 Hz sweeps in the frame of #{F['features_slow']['reference'][1:]} with the feature-tracked offsets, so the surface stays still and the scanned window slides. <b>Registered composite</b> (button) averages the clean pixels of all registered 10 Hz sweeps in one frame, with up-only and down-only versions after it on the slider. <b>Drift-stacked terraces</b> (button) show the slice-model surface built from #40–#48 (section below), coloured by the first slice that contains each point. Its height span is only ~0.05 nm, so raise Vertical × for it.</p>
<div id="v3d" class="viewer">
  <canvas id="gl"></canvas>
  <div class="hud" id="hud"></div>
  <div class="ctl">
    <label class="sl"><span>Sweep</span><input id="sw" type="range" min="0" max="0" value="0"></label>
    <button id="play" type="button">Play</button>
    <div class="seg" role="group" aria-label="jump"><button data-j="comp" type="button">Registered composite</button><button data-j="terr" type="button">Drift-stacked terraces</button></div>
    <div class="seg" role="group" aria-label="surface"><button data-h="er" class="on">Error trace</button><button data-h="h">Apparent height (secondary)</button><button data-h="hz">−Z only</button></div>
    <div class="seg" role="group" aria-label="colour"><button data-c="e" class="on">Colour: error trace</button><button data-c="h">height</button><button data-c="lab">domains</button></div>
    <label class="chk"><input id="reg" type="checkbox"> Registered (10 Hz sweeps)</label>
    <label class="sl"><span>Vertical ×</span><input id="ex" type="range" min="2" max="60" value="15"></label>
  </div>
  <div class="legend" id="legend"></div>
</div>
<p class="note">Out-of-range pixels (below 30 pA or clipped) are holes. Each sweep's height is line-levelled (median of measured pixels) and plane-removed, which also removes the Z creep. Heights come from 2× downsampled 128 × 128 grids.</p>""")

sec("domains", "Vibration domains", f"""
<p>Index per row: the second difference of ln I along the slow axis, |row − mean(row above, row below)|, median over the row's measured pixels. It cancels smooth slopes and feature edges, and it rises when a whole line jumps relative to its neighbours. The threshold, ×{th['threshold_factor']:.2f} in current ({th['threshold_efolds']} e-folds), is twice the clean-noise mode of the 10 Hz block. The same threshold applies to both blocks. A pixel belongs to a domain when the index averaged over 5 rows × 25 columns around it passes the threshold.</p>
{fig("f2_domains.png", "<b>Error trace per sweep, tinted.</b> Blue = measured and clean, red = vibration, dark = no current (below 30 pA) or clipped. <i>Look at:</i> the red comes in horizontal bands (time), and #40–#48 are mostly blue, the cleanest stretch of the window. #50–#51 follow the −40 back-off at 19:52:36.")}
{fig("f3_vibration.png", "<b>Character of the vibration.</b> Left: per row, the share of measured pixels flagged. The 10 Hz block piles up at 0 and 1, so whole rows go noisy together. Second: burst lengths. Third: autocorrelation of the flag; it decays without a clear repeat period. Right: power ratio of ln I along the line, vibration rows over clean rows, against temporal frequency.")}
{fig("f7_spectra.png", "<b>Along-line ln-current spectra</b>, vibration and clean rows, both blocks on one time-frequency axis. The 90 Hz block resolves 195 Hz–25 kHz; the 10 Hz block 21 Hz–2.6 kHz.", False)}
{table(["test", "10 Hz block", "90 Hz block", "reading"], [
    ["row-profile variance / column-profile variance", f"{ts['row_profile_var']} / {ts['col_profile_var']}", f"{tf['row_profile_var']} / {tf['col_profile_var']}", "time dominates at 10 Hz; mixed at 90 Hz, where most rows are noisy"],
    ["overlap of registered vibration masks (Jaccard)", f"{ts['registered_overlap_jaccard']} (null {ts['row_shifted_null_jaccard']})", f"{tf['registered_overlap_jaccard']} (null {tf['row_shifted_null_jaccard']})", "barely above chance: not tied to places on the sample"],
    ["flagged share by current, pA bins " + ", ".join(f"{a}–{b}" for a, b in zip(vbc['edges_pA'][:-1], vbc['edges_pA'][1:])), " / ".join(f"{x:.2f}" for x in vbc['share']), " / ".join(f"{x:.2f}" for x in tf['vib_share_by_current_pA']['share']), "rises with current at 10 Hz (gap-sensitive)"],
    ["rows flagged", f"{vs['vib_row_share']:.0%} of {vs['rows_scored']}", f"{vf['vib_row_share']:.0%} of {vf['rows_scored']}", ""],
    ["Z jitter, clean / vibration rows (nm nominal)", f"{vs['Jz_clean_median_nm']} / {vs['Jz_vib_median_nm']}", f"{vf['Jz_clean_median_nm']} / {vf['Jz_vib_median_nm']}", "Z follows the bursts only weakly (KI 4, no P)"],
], "stack")}""")

pairs_rows = []
for name in ("fast", "slow"):
    for p in dr[name]["pairs"]:
        pairs_rows.append([name, f"{p['a']}→{p['b']}", f"{p['dt']:.1f}", f"{p['dy']:+.1f}", f"{p['dx']:+.1f}"])
sec("drift", "Drift", f"""
<p>Two independent measures, both on the current channel:</p>
<ul><li><b>Fiducial hopping</b> (<code>analysis/fiducial_drift.py</code>, the Oct 22 / Sep 24 method). A grid of 96 px templates is matched between sweep pairs, and the error and Z channels must agree. The 10 Hz block ran in its default same-direction pairing; the 90 Hz block needed <code>--pairing mixed --z-lines both</code>, because no same-direction pair locked there. The joint fit below adds a free up/down offset.</li>
<li><b>Feature tracking</b> (new, below): 8 features per block, each followed sweep to sweep with a 41 px template. The search is centred on the drift prediction.</li></ul>
{table(["block", "method", "rows px/s", "cols px/s", "up/down offset, rows", "nm/s nominal", "pairs or tracks"], [
    ["90 Hz", "fiducial pairs", f"{dr['fast']['rows']['v_px_s']:+.2f} ± {dr['fast']['rows']['v_se']}", f"{dr['fast']['cols']['v_px_s']:+.2f} ± {dr['fast']['cols']['v_se']}", f"{dr['fast']['rows']['updown_px']:+.1f} ± {dr['fast']['rows']['updown_se']}", dr['fast']['speed_nm_s_nominal'], dr['fast']['n_pairs']],
    ["90 Hz", "features (median)", f"{ff['median_velocity_px_s'][0]:+.2f}", f"{ff['median_velocity_px_s'][1]:+.2f}", "split ▲/▼", nm((ff['median_velocity_px_s'][0]**2 + ff['median_velocity_px_s'][1]**2) ** .5), len(ff['velocity_lines'])],
    ["10 Hz", "fiducial pairs", f"{dr['slow']['rows']['v_px_s']:+.2f} ± {dr['slow']['rows']['v_se']}", f"{dr['slow']['cols']['v_px_s']:+.2f} ± {dr['slow']['cols']['v_se']}", f"{dr['slow']['rows']['updown_px']:+.1f} ± {dr['slow']['rows']['updown_se']}", dr['slow']['speed_nm_s_nominal'], dr['slow']['n_pairs']],
    ["10 Hz", "features (median)", f"{fs['median_velocity_px_s'][0]:+.2f}", f"{fs['median_velocity_px_s'][1]:+.2f}", "split ▲/▼", nm((fs['median_velocity_px_s'][0]**2 + fs['median_velocity_px_s'][1]**2) ** .5), len(fs['velocity_lines'])],
])}
<p>Sign: positive rows = a feature moves down the image; negative columns = it moves left. Up/down offset = shift from a ▼ sweep to the next ▲ sweep beyond the drift. The recorded calibration in both sidecars is −1 row.</p>
{fig("f9_net_xy.png", f"<b>The overall arrow, tip to tip.</b> Left: path of a surface feature across the image (median of tracked features per sweep, up/down offset removed), {NX['first']} to {NX['last']}, with one arrow for the net move ({NX['net_len_nm']:.1f} nm, {NX['direction_deg']:.0f}°). The dotted bridge joins the 90 Hz and 10 Hz blocks by extrapolation; no feature was matched across the rate change. The path is {NX['path_len_nm']:.0f} nm long because of per-sweep scatter (~1–2 nm per point); read the arrow, not the wiggles. Right: x and y against time. Most of the motion is sideways, fast in the first minute.")}
{fig("f4_drift_pairs.png", "<b>Every locked pair:</b> measured shift (arrow) and fit (×). In both blocks the arrows alternate between two groups (▲→▼ and ▼→▲), split by the up/down offset and pulled the same way by drift.")}
{fig("f1_timeline.png", "<b>The whole window on one time axis.</b> Z row median (creep toward the retract rail, then the −40 back-off jump at 19:52:36 and re-closing), share of measured pixels per row, the row vibration index (red above the dashed threshold), and Z jitter. The block boundary is dotted black.")}
<details><summary>All locked fiducial pairs</summary>{table(["block", "pair", "dt (s)", "Δ rows", "Δ cols"], pairs_rows)}</details>""")

ft_rows = []
for name, FF in (("10 Hz", fs), ("90 Hz", ff)):
    for p in FF["per_feature"]:
        ft_rows.append([name, f"F{p['id']}", p["sign"], f"({p['at'][0]}, {p['at'][1]})", f"{p['accepted']} / {p['tried']}", f"#{p['span'][0]}–#{p['span'][1]}", "; ".join(sorted(set(p["ended"]))) or "—"])
sec("features", "Feature tracking", f"""
<p>Features are the strongest band-passed ln-current extremes in the reference sweep (#{fs['reference'][1:]} for 10 Hz, #{ff['reference'][1:]} for 90 Hz), at least 45 px apart. Each is followed forward and backward in time. The search box (±{fs['search_px']} px) sits where the drift fit predicts, and the template is the last accepted match, so slow shape changes are followed. A match counts when its normalised correlation exceeds 0.5 and beats the next-best position by 0.05. A track ends when the prediction leaves the frame.</p>
{fig("f5_features.png", "<b>Tracked features (10 Hz block).</b> Left: reference sweep with the eight templates. Middle and right: row and column displacement from the reference for every accepted match (▲ up sweeps, ▼ down sweeps). <i>Look at:</i> the columns fall on nearly one line, which is drift. The rows separate into ▲ and ▼ tracks, which is the up/down offset.")}
{fig("f6_filmstrip.png", "<b>Each feature through the 10 Hz block</b> (band-passed ln current, 41 px crops at the tracked position). A coloured frame means accepted; grey means a weak match. Blank means the feature had left the frame.")}
{table(["block", "feature", "kind", "at (row, col)", "accepted / tried", "span", "track ended by"], ft_rows, "stack")}""")

sec("composite", "Supporting: height composite (secondary, D35)", f"""
<p>Kept for comparison only. The morphology verdict above rests on the error trace.</p>
{fig("f8_composite.png", f"<b>Apparent height averaged over the registered 10 Hz sweeps</b>, clean pixels only, in the #{fs['reference'][1:]} frame, with the error trace of #{fs['reference'][1:]} for orientation. Coverage: all {cp['all_cover']:.0%}, up {cp['up_cover']:.0%}, down {cp['down_cover']:.0%} of the frame. Up-only and down-only composites correlate at r = {cp['r_up_down_as_is']}. The soft, blocky look comes from per-sweep line levelling of a Z that creeps 25 nm (nominal) during the block. The composite is good for where things are, not for heights.")}""")

sec("slices", "Z drift by slice stacking", f"""
<p><b>The model (Oct 22, operator's contour-map reading).</b> With KI 4 and no proportional term, the loop is too slow to follow features within a line. Each sweep's current image is then close to a constant-height slice through the surface: points closer than the slice level read high current. If the tip-to-sample distance drifts, the slice moves up or down the surface between sweeps, and stacking the registered outlines in time order builds the surface as terraces. Oct 22 had to assume the order and the step size. Here the steps come from the current itself: at the same registered sample points, a median rise in ln I of Δ means the slice cut Δ/2κ lower (2κ = {SLC['two_kappa_per_nm']} /nm, assumed).</p>
<p>Input: the clean sweeps {SLC['sweeps'][0]}–{SLC['sweeps'][-1]}, only clean (blue) measured pixels and clipped pixels outside vibration rows, registered to {fs['reference']} with the feature-tracked offsets. A point counts as above the slice when its current is ≥ {SLC['threshold_pA']/1000:.0f} nA or clipped.</p>
{fig("f10_slices.png", f"<b>Slice stacking, {SLC['sweeps'][0]}–{SLC['sweeps'][-1]}.</b> 1: registered high-current outlines coloured by time; they grow outward from the same cores. 2: terrace height, the highest slice each point lies above (span {SLC['height_span_nm']*1000:.0f} pm). 3: the slice level from the current (black, nearly flat) against the loop's −Z at the same points (blue, {SLC['loop_minusZ_nm'][-1]:.1f} nm nominal). 4: share of points whose above/below bounds agree: measured order (black) vs 200 shuffled orders (grey).")}
{table(["quantity", "value", "reading"], [
    ["outline area per sweep (nm²)", ", ".join(f"{a:.0f}" for a in SLC['outline_area_nm2']), "grows ~10× over the first six sweeps, then levels off"],
    ["outline inside the next / by chance", "; ".join(f"{x['pair']} {x['inside']:.2f}/{x['chance']:.2f}" for x in SLC['nesting']), "strongly nested in time order"],
    ["bounds agree (time order, levels from current)", f"{SLC['consistency']:.2f}", f"shuffled median {SLC['consistency_shuffled_median']:.2f}, 95th pct {SLC['consistency_shuffled_p95']:.2f}; reversed time {SLC['consistency_reverse_time']:.2f}; equal steps {SLC['consistency_time_order']:.2f}"],
    ["slice level, #40 → #48", f"{SLC['level_nm'][-1]*1000:+.0f} pm", "gap closed ~45 pm, uncompensated (check: the direct #40→#48 median Δln I = +1.1 ≈ 54 pm)"],
    ["loop −Z at the same points", f"{SLC['loop_minusZ_nm'][-1]:+.1f} nm ({SLC['loop_rate_nm_s']:.3f} nm/s)", "the vertical drift the loop followed (nominal 3 nm/V)"],
    ["points bracketed from both sides", f"{SLC['points_bracketed']:.0%}", "the rest are only above, or only below, every slice"],
], "stack")}
<p><b>Reading.</b> The slice model holds in its ordering: the outlines nest the way a slowly sinking slice requires, and only time order does that. In amplitude, the drift the slice reveals is tiny (~50 pm) next to what the loop removed (~10 nm nominal, Z creep toward the retract rail). On this head the vertical drift is the gap closing by itself (the Dec 4 notes); the loop keeps up to within a twentieth of a nanometre. The terraces are a map of where the surface is highest, not a calibrated height model. Their shape does not match the line-levelled apparent-height composite (r = {SLC['r_vs_apparent_height_composite']}). That composite has lost its slow-axis height to line levelling; the terraces keep only the feature cores.</p>""")

sec("replicate", "Replicating the old work", """
<p>What exists in the repo and what this page reused, adapted or added. Everything here reruns from two commands (below).</p>
""" + table(["old work", "where", "this window"], [
    ["Fiducial drift (grid templates, two-channel agreement, robust fit)", "<code>analysis/fiducial_drift.py</code>, <code>drift_chains.py</code>", "<b>Reused as is.</b> 10 Hz default pairing; 90 Hz with <code>--pairing mixed</code>. Joint fit with an up/down term added here."],
    ["Feature persistence / drift by phase correlation, morphology report", "<code>analysis/oct22/morph_report.py</code>, <code>err_track.py</code>, <code>build_morph_html.py</code>", "<b>Re-implemented generically</b> as chained, drift-predicted template tracking of several features (the Oct 22 scripts hard-code that day and chain with <code>exec</code>)."],
    ["Contour-stack mound: slices over time (Z drift as a moving slice)", "<code>analysis/oct22/contour_stack.py</code>, <code>mound_v2/v3/v4_data.py</code>, <code>stack_shape.py</code>", "<b>Re-done generically</b> in <code>slices.py</code>: slice levels measured from the current, a nesting test against shuffled orders, and terraces in the 3D viewer."],
    ["3D pages (matplotlib <code>plot_surface</code>, three.js)", "<code>analysis/oct22/build_v2.py</code>", "<b>New WebGL viewer</b> with no CDN, so it works offline in Edge. Sweep slider, registered or as-scanned, apparent height or −Z, current/height/domain colouring, composite and terrace buttons."],
    ["Registered replay (feature stays still, window moves)", "<code>analysis/oct22/build_v2.py</code> (GIF)", "<b>Live in the viewer</b> (Registered checkbox, 10 Hz block)."],
    ["Z drift / settling split", "<code>analysis/oct22/z_drift_split.py</code>, <code>tests/_tmp/drift_1204/drift.py</code>", "Z creep rate per block from row medians (timeline figure)."],
    ["Vibration / streak diagnosis", "Sep 24 loop-lag notes, <code>analysis/oct22/banding*.py</code>", "<b>New:</b> row second-difference index, domains, burst statistics, time/place/gap tests, spectra on a common Hz axis."],
], "stack") + """
<pre><code>cd software/pc/qtpanda
python analysis/fiducial_drift.py 2026-Dec-04 17 33 --pairing mixed --z-lines both --out tests/_tmp/inv_1204/fd_mixed
python analysis/fiducial_drift.py 2026-Dec-04 35 51 --out tests/_tmp/inv_1204/fd
python analysis/dec04_approach2/compute.py
python analysis/dec04_approach2/slices.py
python analysis/dec04_approach2/morphology.py
python analysis/dec04_approach2/build_report.py</code></pre>
<p>The scripts hard-code this window (day, #17–#51, block split, reference sweeps). Turning them into a general tool means parameterising those and splitting blocks automatically at rate changes. Per D40, anything the GUI must show (domain overlay, registered replay) belongs in <code>sweep_player</code> code, not in analysis scripts.</p>""")

sec("caveats", "Caveats", f"""
<ul>
<li>All lengths are nominal: X/Y 5 nm/V, Z 3 nm/V on an uncalibrated steel piezo. The 2κ used for apparent height is assumed.</li>
<li>Per D27/D35 the error trace is the morphology channel. Apparent height and −Z are shown as supporting views only. D35 was decided on v1 frames, and the v2 retry (RC1 follow-up) is still open.</li>
<li>"Measured" means 30 pA ≤ I &lt; 94 nA. The loop is far from holding 500 pA (current spans 30 pA–30 nA), so this is a constant-height-like image with a slow Z underneath. The repo's sweep-quality "in range" (within ~±60 % of setpoint) would keep only the transition zones and was not used.</li>
<li>The 90 Hz block is mostly vibration by this threshold; its features and drift are rougher (feature residuals up to ~20 px).</li>
<li>Row times are PC arrival times fitted linearly per sweep (v2 tick timing not used); fine for seconds-scale bursts, not for sub-line timing.</li>
<li>#34 is partial (144 lines). #50 contains the −40 back-off (19:52:36). #52 (contact at 19:53:21) is outside the window.</li>
<li>The raw 100 kHz tap captured nothing during scanning (0 % over 628 s in this session; 99.7 % when idle). The only raw data near this window are 4.9 s at 19:45:26, before #17, of which ~0.4 s is in range. Its spectrum is not used.</li>
</ul>""")

sec("next", "What would settle the open points", """
<ul>
<li><b>Vibration source.</b> At the next bench, run the raw tap (RAWD 1) continuously through a clean/noisy stretch at 10 Hz. One minute gives a proper spectrum, and bursts can be matched to building or bench events. Also try a hold at fixed XY, which separates temporal vibration from anything scan-driven.</li>
<li><b>Up/down offset.</b> Measure the up/down offset at 10 Hz and 90 Hz on a tracked feature (this page has ~15 and ~9 rows) and set the calibration. Or check whether it is slow-axis hysteresis by scanning a smaller field.</li>
<li><b>Drift decay.</b> Fit an exponential to drift plus Z creep from the approach onward with the 20:05 3 nm field included, to predict when imaging becomes stable after an approach on this head.</li>
<li><b>Product.</b> A drift-registered replay mode and a vibration-domain overlay in <code>sweep_player</code> (D40), both from code on this page.</li>
</ul>""")

REC = [
 ("Mechanical", [
  ("Let the head settle before imaging.", f"Lateral drift fell from {nm((dr['fast']['rows']['v_px_s']**2 + dr['fast']['cols']['v_px_s']**2) ** .5)} to {nm((dr['slow']['rows']['v_px_s']**2 + dr['slow']['cols']['v_px_s']**2) ** .5)} nm/s and Z creep from {cr['fast']['counts_per_s']:.0f} to {cr['slow_pre_backoff']['counts_per_s']:.0f} counts/s over 7 minutes, not yet settled. Feature-scale repeat only appears from #43, about 4 minutes in. After an approach, hold with feedback on and log Z and drift until both flatten, then start images. This also gives the settling curve for this head.", "high"),
  ("Find what re-closes the gap.", "The Dec 4 notes list spring-back of the pogo-pin preload, screw/nut relaxation, or the lever settling. Run the two bench checks already written there: motor steps with the tip far back (an electrical effect?) and spring-back against back-off size. Check and re-torque the lock nuts, and repeat with the preload changed if the design allows.", "high"),
  ("Track down the vibration bursts.", f"They are temporal, seconds long (median {es['long_dur_median_s']} s at 10 Hz) and broadband above ~600 Hz, and they show more at high current. Re-check the eddy-current damped plate and brass posts for contact or shorting paths: cables touching the cage or the plate, anything bridging the isolation. A hold at fixed X/Y with the raw tap running separates bench and building sources from anything scan-driven.", "high"),
  ("Mark bursts against bench events.", "Bursts last seconds with clean gaps between them, so a note or timestamp for door, HVAC, footsteps or pumps (a GUI note key) would let them be matched afterwards. A vibration sensor on the bench would do this automatically; that is a hardware addition to decide on.", "medium"),
 ]),
 ("Live controls and settings", [
  ("Stay at 10 Hz on this head for now.", f"The 90 Hz request had {vf['vib_row_share']:.0%} vibration rows against {vs['vib_row_share']:.0%} at 10 Hz, drifted ~4× faster (early), and its features did not repeat. Move to faster lines only once the head has settled and a clean hold is confirmed.", "high"),
  ("Re-tune the loop for this head.", "At KI 4 with no proportional term the current swings 30 pA–30 nA and 4–15 % of pixels clip in the clean sweeps. The image is near constant-height, and the slice drifts ~50 pm. Run a short KI ladder at 10 Hz on one spot, judged on clipped and lost share and on feature-scale repeat (old head: KIGA 4.6 clean, 9 unstable). Then try a small P term.", "high"),
  ("Back off from near-contact settings.", f"−40 mV and 500 pA is ~80 MΩ, and the ridges read 5–10 nA with some pixels clipping (10–94 nA is 4 down to 0.4 MΩ: near contact). Try a larger bias or a lower setpoint to keep the features inside the ADC range, which also lowers the risk of the tip changing the surface. Setpoint steps at a fixed spot also calibrate the slice (Oct 22 report, C3).", "medium"),
  ("Motor moves: confirm and watch.", "Back-offs re-closed the gap within seconds (19:37:46, 19:52:36, 19:53:21). Until the cause is known, follow every back-off with a short hold and a current check before scanning. Approaches stay operator-only.", "high"),
 ]),
 ("Calibrations", [
  ("Up/down (slow-axis) offset.", f"Measured {dr['slow']['rows']['updown_px']:.0f} ± {dr['slow']['rows']['updown_se']:.0f} rows at 10 Hz and {dr['fast']['rows']['updown_px']:.0f} ± {dr['fast']['rows']['updown_se']:.0f} at 90 Hz, against −1 recorded in the sidecar. Set it from a tracked feature per rate (or a rate model). Until then, live and replay views will smear features between ▲ and ▼ sweeps.", "high"),
  ("X/Y piezo scale (nm/V) on the steel piezo.", "Every length here is nominal at 5 nm/V. Calibrate on a known lattice (graphite/gold steps) or an etched reference. Needed before any drift in nm/s or feature size is real.", "high"),
  ("Z scale and the tunnelling decay (2κ).", "Heights in nm need both. Take I–z curves at a few spots (feedback off, small Z ramp) for 2κ, and step heights of a known surface for Z nm/V. Without them the morphology stays relative (e-folds of current).", "medium"),
  ("Current floor and offset.", "The analysis assumes a 30 pA floor (from the Nov 20 review: 10–50 pA). Measure the floor with the tip retracted each session and store it in the sidecar, so masks and the error trace use it.", "medium"),
  ("Slow-axis hysteresis.", "Scan the same field with Y-up-only and Y-down-only rasters at two rates, to separate hysteresis or creep at reversal from the drift.", "low"),
 ]),
 ("Live processing (GUI, D40: in code, with status)", [
  ("Vibration-row flag, live.", f"The row index used here (second difference of ln I along the slow axis, threshold ×{th['threshold_factor']:.2f}) is cheap per line. Show it as a margin bar and an overlay, plus a status share, so the operator sees bursts as they happen.", "high"),
  ("Settling indicator.", "Compute drift live from the last same-direction sweep pair (the fiducial method) and the Z creep rate. Show 'settled' when both fall under a threshold. That turns the 'wait before imaging' rule into a light.", "high"),
  ("Error trace as the default morphology view.", "Keep D27/D35/D75: the live and replay morphology default is the error trace. Height is an option.", "high"),
  ("Registered live/replay view.", "With drift known, show sweeps in the sample frame so features stay still (the 'Registered' mode on this page), and keep a running composite of clean rows only.", "medium"),
 ]),
 ("Post-processing", [
  ("Turn this page into a tool.", "Parameterise day, sweep range, reference sweep and block split (split automatically at rate or size changes) instead of the hard-coded #17–#51. Keep compute → slices → morphology → report as one command.", "high"),
  ("Feature-scale repeatability as the standard check.", "Full-frame correlations are inflated by a scan-locked gradient (unregistered ≈ registered here). Report band-passed (2–20 px) repeat against an unregistered control on every morphology claim.", "high"),
  ("Composites from clean rows only.", "Leave vibration rows and pixels out of every composite and drift fit, as done here. Add this to fiducial_drift.py as an option.", "medium"),
  ("Remove the scan-locked gradient.", "Estimate the frame-fixed large-scale pattern as the median of unregistered frames, and subtract it before registration and averaging.", "medium"),
  ("Retry the combined height on v2 data.", "RC1's follow-up: with v2 frames (per-tick current), test whether −Z + ln I/2κ adds anything over the error trace. Keep it secondary until it does (D35).", "low"),
 ]),
 ("Firmware and recording", [
  ("Raw tap: zero coverage while scanning.", "The tap ran at full rate (RAWD 1, 100 kHz) all day and captured 99.7 % when idle. During scans it delivered nothing: 0 % over 628 s of scanning in session 1796430775431, with 163k samples dropped by the firmware and 57k block gaps. Session 3 also fell to 0 % once scanning began at 20:00. The 4.9 s used here were recorded just before #17 started. The scan lines and the full-rate tap do not fit the link together. Options: a decimated tap during scans (RAWD 8 = 12.5 kHz still covers the 0.6–2.6 kHz band), scheduled full-rate windows, or a firmware change so the tap degrades instead of vanishing. Nov 12 showed full rate plus fast lines can stall the firmware.", "high"),
  ("Keep status streaming during motor moves.", "The −2000 back-off at 20:10:33 left 14 s with no status, and the contact was only seen afterwards. A move that blocks the status stream hides exactly the events this head is prone to.", "high"),
  ("Report live X/Y DAC values.", "Status X/Y is static during scans (Nov 12 notes). Live X/Y would let drift, up/down offset and orientation be checked without image matching.", "medium"),
  ("Optional settle pause at slow-axis reversal.", "If hysteresis or creep explains the up/down offset, a short hold at each reversal (or one-direction rasters) removes it at the source.", "low"),
  ("Validate firmware changes on the host emulator first.", "Run every change on the host emulator (D67) and the path checks before flashing, as for FW 5.8.", "process"),
 ]),
 ("Session practice", [
  ("Type notes in the GUI.", "Dec 4 has no GUI notes; the narrative came from chat. A note at each change (settings, motor, bench events) makes the timeline and burst matching much easier.", "medium"),
  ("Fix the garbled 'fw:' journal notes.", "Hundreds of binary stream bytes are logged as text (Dec 4 notes). They clutter every journal search.", "low"),
 ]),
]
rows_html = ""
for area, items in REC:
    rows_html += f'<h3>{area}</h3><ul class="rec">' + "".join(
        f'<li><span class="pri p-{pr}">{pr}</span><b>{t}</b> {why}</li>' for t, why, pr in items) + "</ul>"
sec("improve", "Recommendations towards improvement", f"""
<p class="lede">What would make the next session on this head give repeatable morphology sooner, grouped by area. Priority reflects what this window showed, not effort. Nothing here has been built or changed.</p>
{rows_html}""")

# --------------------------------------------------------------------------- page
nav = "".join(f'<a href="#{i}">{h}</a>' for i, h, _ in SECTIONS)
body = "".join(f'<section id="{i}" class="band"><h2>{h}</h2>{b}</section>' for i, h, b in SECTIONS)
keys = "".join(f'<div class="k"><div class="kl">{a}</div><div class="kv">{b}</div><div class="kn">{c}</div></div>' for a, b, c in KEY)

CSS = """/*
VOICE  clinical lab report: finding first, numbers next to the claim, calm text
IDEA   an instrument logbook page: one large surface plate with its gauges beside it
PICTURE the 3D sweep viewer, large, in the first screen under the title
COLOUR  white / near-black, concrete grey planes, safety-yellow on the one live control
TYPE    Hanken Grotesk (system fallback offline), four sizes; LAYOUT one column, 1180 max
*/
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#1a1a19);--ink:light-dark(#141414,#ecebe7);--mut:light-dark(#5d5d59,#a8a7a1);--pl:light-dark(#d8d8d4,#2b2b29);--ln:light-dark(#e4e4e0,#33332f);--acc:#ffe600;--accink:#141414;--red:light-dark(#b8321f,#f07a62);--blue:light-dark(#2a5fc4,#7fa8f0)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.58 "Hanken Grotesk",system-ui,"Segoe UI",sans-serif;overflow-x:clip}
.band{padding:clamp(24px,3.4vw,52px) max(5vw,16px);max-width:1240px;margin:0 auto}
header.band{padding-bottom:12px}
h1{font-size:clamp(28px,3.6vw,44px);line-height:1.08;margin:0 0 12px;font-weight:600;text-wrap:balance;max-width:28ch}
h2{font-size:24px;line-height:1.2;margin:0 0 14px;font-weight:600}
.sub{color:var(--mut);max-width:80ch;margin:0}
.scroll{overflow-x:auto}
nav.scroll{display:flex;gap:18px;white-space:nowrap;padding:10px max(5vw,16px);border-block:1px solid var(--ln);font-size:14px;position:sticky;top:0;background:var(--bg);z-index:5}
nav a{color:var(--ink);text-decoration:none;flex:none}nav a:hover{text-decoration:underline}
@media(max-width:900px){nav.scroll{position:static}}
.keys{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1px;background:var(--ln);border:1px solid var(--ln);margin-top:22px}
.k{background:var(--bg);padding:14px 16px}.kl{font-size:13px;color:var(--mut)}.kv{font-size:26px;font-weight:600;line-height:1.2;white-space:nowrap}.kn{font-size:13px;color:var(--mut)}
.find li{margin:0 0 12px;max-width:92ch}h3{font-size:18px;margin:22px 0 8px}.rec{padding-left:0;list-style:none}.rec li{margin:0 0 10px;max-width:96ch;padding-left:84px;position:relative}.pri{position:absolute;left:0;top:2px;font-size:12px;width:72px;text-align:center;padding:1px 0;border:1px solid var(--ln)}.p-high{background:var(--acc);color:var(--accink);border-color:var(--acc)}.p-medium{background:var(--pl)}.lede{max-width:92ch}
figure{margin:22px 0}figure img{width:100%;height:auto;display:block;background:#fff;border:1px solid var(--ln)}figure:not(.wide) img{max-width:760px}
figcaption{font-size:14px;color:var(--mut);margin-top:8px;max-width:100ch}
table{border-collapse:collapse;width:100%;font-size:14px;margin:16px 0}th,td{border-bottom:1px solid var(--ln);padding:7px 10px;text-align:left;vertical-align:top}th{font-weight:600;background:var(--pl)}
td:nth-child(n+2){font-variant-numeric:tabular-nums}
code{font-size:13.5px;overflow-wrap:anywhere}pre{background:var(--pl);padding:14px;overflow-x:auto;font-size:13.5px}
details summary{cursor:pointer;margin:10px 0}
.note{font-size:14px;color:var(--mut)}
.viewer{position:relative;background:var(--pl);border:1px solid var(--ln)}
#gl{display:block;width:100%;height:clamp(360px,62vh,680px);touch-action:none;cursor:grab}
.hud{position:absolute;left:12px;top:10px;font-size:14px;line-height:1.35;pointer-events:none;background:color-mix(in srgb,var(--bg) 80%,transparent);padding:6px 9px}
.hud b{font-size:17px}
.ctl{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;padding:12px;border-top:1px solid var(--ln);background:var(--bg)}
.ctl button{font:inherit;font-size:14px;min-height:40px;padding:0 12px;border:1px solid var(--ln);background:var(--bg);color:var(--ink);cursor:pointer}
.ctl button.on{background:var(--acc);color:var(--accink);border-color:var(--acc)}
.ctl button:focus-visible,.ctl input:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
.seg{display:flex}.seg button+button{border-left:0}
.sl{display:flex;align-items:center;gap:8px;font-size:14px}.sl input{width:clamp(140px,26vw,320px);accent-color:#c9b400}
.chk{font-size:14px;display:flex;gap:6px;align-items:center}
.legend{display:flex;gap:10px;align-items:center;font-size:13px;color:var(--mut);padding:0 12px 12px;background:var(--bg);flex-wrap:wrap}
.legend .bar{height:10px;width:180px}
.sw{display:inline-block;width:12px;height:12px;vertical-align:-1px;margin-right:4px}
@media(max-width:600px){table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px}.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:8em;text-align:start}.stack td::before{content:attr(data-l);float:inline-start;width:7.5em;margin-inline-start:-8em;white-space:normal;color:var(--mut)}.stack td:empty{display:none}.kv{font-size:22px}}
"""

JS = r"""
{
const D = JSON.parse(document.getElementById('vd').textContent);
const G = D.G, NMPX = D.nm_px;
const dec = b64 => { const s = atob(b64), a = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i); return a; };
const items = D.frames.map(f => ({...f, kind: 'sweep'})).concat(D.composites.map((c, k) => ({...c, kind: 'comp', n: 'C' + (k + 1)})));
const cache = new Map();
const get = it => { if (!cache.has(it)) cache.set(it, {h: dec(it.h), hz: it.hz ? dec(it.hz) : null, e: it.e ? dec(it.e) : null, er: it.er ? dec(it.er) : null, lab: it.lab ? dec(it.lab) : null}); return cache.get(it); };
const cv = document.getElementById('gl'), gl = cv.getContext('webgl2', {antialias: true});
const hud = document.getElementById('hud'), sw = document.getElementById('sw'), ex = document.getElementById('ex'), reg = document.getElementById('reg'), legend = document.getElementById('legend');
sw.max = items.length - 1; sw.value = items.findIndex(i => i.n === 46) >= 0 ? items.findIndex(i => i.n === 46) : 0;
let hmode = 'er', cmode = 'e', yaw = -0.65, pitch = 0.95, dist = 62, playing = null;
if (!gl) { hud.textContent = 'WebGL2 is not available in this browser.'; }
else {
const vs = `#version 300 es
in vec2 p; in float hv; in float cvv; in float ok;
uniform mat4 M; uniform float ex; uniform vec2 off;
out float vc; out float vok; out vec3 wp;
void main(){ vec3 q = vec3((p.x - off.y) , hv*ex, (p.y - off.x)); wp=q; vc=cvv; vok=ok; gl_Position = M*vec4(q,1.0); }`;
const fs = `#version 300 es
precision highp float; in float vc; in float vok; in vec3 wp; uniform int cm; out vec4 o;
vec3 vir(float t){ t=clamp(t,0.,1.); return vec3(0.267,0.005,0.329)+t*(vec3(-0.18,1.25,0.55))+t*t*(vec3(1.45,-0.45,-0.83)) ; }
vec3 inf(float t){ t=clamp(t,0.,1.); vec3 a=vec3(0.0015,0.0005,0.014),b=vec3(0.73,0.21,0.33),c=vec3(0.99,0.57,0.12),d=vec3(0.99,1.0,0.64);
 return t<0.4? mix(a,b,t/0.4) : t<0.75? mix(b,c,(t-0.4)/0.35) : mix(c,d,(t-0.75)/0.25); }
void main(){ if(vok<0.5) discard;
 vec3 n = normalize(cross(dFdx(wp), dFdy(wp))); float l = 0.35 + 0.65*max(dot(n, normalize(vec3(-0.4,0.85,0.35))), 0.0);
 vec3 col = cm==0 ? inf(vc) : cm==1 ? vir(vc) : (vc<0.25? vec3(0.45): vc<0.75? vec3(0.22,0.45,0.85): vec3(0.85,0.22,0.15));
 o = vec4(col*l, 1.0); }`;
const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw gl.getShaderInfoLog(x); return x; };
const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(pr); gl.useProgram(pr);
const P = new Float32Array(G * G * 2); for (let r = 0; r < G; r++) for (let c = 0; c < G; c++) { P[(r * G + c) * 2] = (c - G / 2) * NMPX; P[(r * G + c) * 2 + 1] = (r - G / 2) * NMPX; }
const idx = new Uint32Array((G - 1) * (G - 1) * 6); let k = 0;
for (let r = 0; r < G - 1; r++) for (let c = 0; c < G - 1; c++) { const a = r * G + c; idx.set([a, a + 1, a + G, a + 1, a + G + 1, a + G], k); k += 6; }
const buf = (data, name, size) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW); const l = gl.getAttribLocation(pr, name); gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, size, gl.FLOAT, false, 0, 0); return b; };
const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
buf(P, 'p', 2); const bh = buf(new Float32Array(G * G), 'hv', 1), bc = buf(new Float32Array(G * G), 'cvv', 1), bo = buf(new Float32Array(G * G), 'ok', 1);
const ib = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idx, gl.STATIC_DRAW);
const U = n => gl.getUniformLocation(pr, n);
gl.enable(gl.DEPTH_TEST); gl.clearColor(0, 0, 0, 0);
const H = new Float32Array(G * G), C = new Float32Array(G * G), O = new Float32Array(G * G);
let off = [0, 0];
function load() {
  const it = items[+sw.value], d = get(it);
  const ER = D.er_range || [0, 1], EFOLD = 1 / 20.5;      // display: one e-fold of current per 1/2κ (relief only)
  let hk = hmode === 'er' && d.er ? 'er' : hmode === 'hz' && d.hz ? 'hz' : 'h';
  const src = d[hk];
  const lo = hk === 'er' ? 0 : hk === 'hz' ? it.zlo : it.hlo, hi = hk === 'er' ? (ER[1] - ER[0]) * EFOLD : hk === 'hz' ? it.zhi : it.hhi;
  const ce = d.er || d.e, rev = !it.elabel;
  const cs = cmode === 'e' && ce ? (it.elabel ? d.e : ce) : cmode === 'lab' && d.lab ? d.lab : src;
  for (let i = 0; i < G * G; i++) {
    const v = src[i]; O[i] = v > 0 ? 1 : 0; H[i] = v > 0 ? lo + (v - 1) / 254 * (hi - lo) : 0;
    const u = cs[i] > 0 ? (cs[i] - 1) / 254 : 0;
    C[i] = cs === d.lab ? d.lab[i] / 2 : (cmode === 'e' && rev ? 1 - u : u);
  }
  gl.bindBuffer(gl.ARRAY_BUFFER, bh); gl.bufferData(gl.ARRAY_BUFFER, H, gl.DYNAMIC_DRAW);
  gl.bindBuffer(gl.ARRAY_BUFFER, bc); gl.bufferData(gl.ARRAY_BUFFER, C, gl.DYNAMIC_DRAW);
  gl.bindBuffer(gl.ARRAY_BUFFER, bo); gl.bufferData(gl.ARRAY_BUFFER, O, gl.DYNAMIC_DRAW);
  off = reg.checked && it.off ? [it.off[0] * NMPX, it.off[1] * NMPX] : [0, 0];
  const cmi = cmode === 'e' && ce ? 0 : cmode === 'lab' && d.lab ? 2 : 1;
  gl.uniform1i(U('cm'), cmi);
  const range = hk === 'er' ? `error-trace relief, ${(ER[1] - ER[0]).toFixed(1)} e-folds of current` : `${hk === 'hz' ? '−Z only' : 'apparent height (secondary)'}, ${lo.toFixed(2)} to ${hi.toFixed(2)} nm`;
  const fell = hmode === 'er' && hk !== 'er' ? ' · no error trace for this item: showing its height' : '';
  hud.innerHTML = '';
  const t1 = document.createElement('div'), t2 = document.createElement('div'), b = document.createElement('b');
  if (it.kind === 'sweep') {
    b.textContent = `#${it.n} ${it.dir === 'up' ? '▲' : '▼'}`; t1.append(b, ` · ${it.rate < 20 ? '10 Hz' : '90 Hz'} request · t = ${it.t} s`);
    t2.textContent = `measured ${(it.inr * 100).toFixed(0)}% · vibration ${(it.vib * 100).toFixed(0)}% of measured · ${range}${fell}` + (reg.checked && !it.off ? ' · not registered' : '');
  } else { b.textContent = it.name; t1.append(b); t2.textContent = `coverage ${(it.cover * 100).toFixed(0)}% · ${range}${fell}`; }
  hud.append(t1, t2);
  legend.innerHTML = cmi === 2 ? '<span><i class="sw" style="background:#3a72d9"></i>clean</span><span><i class="sw" style="background:#d93a26"></i>vibration</span><span><i class="sw" style="background:#737373"></i>measured, not scored</span>'
    : cmi === 0 && it.elabel ? `<span>${it.elabel[0]}</span><span class="bar" style="background:linear-gradient(90deg,#000004,#bb3654,#fca50a,#fcffa4)"></span><span>${it.elabel[1]}</span><span>(colour: first slice that contains the point)</span>`
    : cmi === 0 ? '<span>94 nA (dark, high current)</span><span class="bar" style="background:linear-gradient(90deg,#000004,#bb3654,#fca50a,#fcffa4)"></span><span>30 pA / none (bright)</span><span>error trace</span>'
    : hk === 'er' ? '<span>low current</span><span class="bar" style="background:linear-gradient(90deg,#440154,#3b528b,#21918c,#5ec962,#fde725)"></span><span>high current (relief)</span>'
    : `<span>${lo.toFixed(2)} nm</span><span class="bar" style="background:linear-gradient(90deg,#440154,#3b528b,#21918c,#5ec962,#fde725)"></span><span>${hi.toFixed(2)} nm</span>`;
  draw();
}
function persp(f, a, n, fa) { const t = 1 / Math.tan(f / 2); return [t / a, 0, 0, 0, 0, t, 0, 0, 0, 0, (fa + n) / (n - fa), -1, 0, 0, 2 * fa * n / (n - fa), 0]; }
function mul(a, b) { const o = new Array(16).fill(0); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) for (let k = 0; k < 4; k++) o[j * 4 + i] += a[k * 4 + i] * b[j * 4 + k]; return o; }
function look(e, c, u) { const z = norm(sub(e, c)), x = norm(cr(u, z)), y = cr(z, x); return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, e), -dot(y, e), -dot(z, e), 1]; }
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], cr = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], norm = a => { const l = Math.hypot(...a); return [a[0] / l, a[1] / l, a[2] / l]; };
function draw() {
  const dpr = Math.min(devicePixelRatio || 1, 2), w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  gl.viewport(0, 0, cv.width, cv.height); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  const eye = [dist * Math.cos(pitch) * Math.sin(yaw), dist * Math.sin(pitch), dist * Math.cos(pitch) * Math.cos(yaw)];
  const M = mul(persp(0.75, w / Math.max(h, 1), 0.5, 500), look(eye, [0, 0, 0], [0, 1, 0]));
  gl.uniformMatrix4fv(U('M'), false, new Float32Array(M)); gl.uniform1f(U('ex'), +ex.value); gl.uniform2f(U('off'), off[0], off[1]);
  gl.drawElements(gl.TRIANGLES, idx.length, gl.UNSIGNED_INT, 0);
}
let drag = null;
cv.addEventListener('pointerdown', e => { drag = [e.clientX, e.clientY, yaw, pitch]; cv.setPointerCapture(e.pointerId); cv.style.cursor = 'grabbing'; });
cv.addEventListener('pointermove', e => { if (!drag) return; yaw = drag[2] - (e.clientX - drag[0]) * 0.008; pitch = Math.max(0.08, Math.min(1.5, drag[3] + (e.clientY - drag[1]) * 0.008)); draw(); });
cv.addEventListener('pointerup', () => { drag = null; cv.style.cursor = 'grab'; });
cv.addEventListener('wheel', e => { e.preventDefault(); dist = Math.max(15, Math.min(180, dist * Math.exp(e.deltaY * 0.001))); draw(); }, {passive: false});
sw.addEventListener('input', load); ex.addEventListener('input', draw); reg.addEventListener('change', load);
document.querySelectorAll('[data-h]').forEach(b => b.addEventListener('click', () => { hmode = b.dataset.h; document.querySelectorAll('[data-h]').forEach(x => x.classList.toggle('on', x === b)); load(); }));
document.querySelectorAll('[data-c]').forEach(b => b.addEventListener('click', () => { cmode = b.dataset.c; document.querySelectorAll('[data-c]').forEach(x => x.classList.toggle('on', x === b)); load(); }));
document.querySelectorAll('[data-j]').forEach(b => b.addEventListener('click', () => {
  const k = items.findIndex(i => i.kind === 'comp' && (b.dataset.j === 'terr' ? i.name.startsWith('drift-stacked') : i.name.includes('all sweeps')));
  if (k >= 0) { sw.value = k; load(); } }));
const play = document.getElementById('play');
play.addEventListener('click', () => { if (playing) { clearInterval(playing); playing = null; play.textContent = 'Play'; return; }
  play.textContent = 'Pause'; playing = setInterval(() => { let v = +sw.value + 1; if (v >= D.frames.length) v = 0; sw.value = v; load(); }, matchMedia('(prefers-reduced-motion: reduce)').matches ? 1600 : 700); });
document.getElementById('v3d').addEventListener('keydown', e => { if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { sw.value = Math.max(0, Math.min(items.length - 1, +sw.value + (e.key === 'ArrowRight' ? 1 : -1))); load(); } });
document.getElementById('v3d').tabIndex = 0;
const ro = new ResizeObserver(draw); ro.observe(cv);
load();
}
}
"""

page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dec 4 sweeps 17–51</title>
<meta name="claude:search" content="Investigation report on a run of scanning tunnelling microscope sweeps: where vibration appears in the images, how fast the sample drifted, and how individual surface features were tracked. Includes an interactive 3D surface viewer with a sweep slider, registration toggle and colour modes, plus figures and tables. Resembles a lab notebook analysis page.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;600&display=swap" rel="stylesheet">
<style>{CSS}</style>
<script>new MutationObserver(()=>{{for(const c of document.querySelectorAll('.stack td:not([data-l])')){{let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}}}).observe(document,{{childList:true,subtree:true}})</script>
</head><body>
<header class="band"><h1>{html.escape(TITLE)}</h1><p class="sub">{html.escape(SUB)}</p><div class="keys">{keys}</div></header>
<nav class="scroll">{nav}</nav>
{body}
<footer class="band note">Built by <code>software/pc/qtpanda/analysis/dec04_approach2/</code> (compute.py, build_report.py) from <code>TeamUpdate/data/2026-Dec-04</code>. Facts: <code>facts.json</code> beside this page.</footer>
<script type="application/json" id="vd">{VD}</script>
<script>{JS}</script>
</body></html>"""
# the summary section should come before the viewer in reading order but the viewer is the picture:
open(os.path.join(R, "index.html"), "w", encoding="utf-8").write(page)

# plain-text copy
import re
def strip(s):
    s = re.sub(r"<figure.*?<figcaption>(.*?)</figcaption></figure>", r"\n[Figure] \1\n", s, flags=re.S)
    s = re.sub(r"<li>", "\n- ", s); s = re.sub(r"<tr>", "\n| ", s); s = re.sub(r"</t[dh]>", " | ", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(re.sub(r"\n{3,}", "\n\n", s)).strip()
md = [f"# {TITLE}\n\n{SUB}\n"]
md += [f"- **{a}:** {b} ({c})" for a, b, c in KEY]
for i, h, b in SECTIONS:
    if i == "viewer":
        b = b.split('<div id="v3d"')[0] + "(Interactive 3D viewer: see index.html.)"
    md.append(f"\n## {h}\n\n{strip(b)}\n")
open(os.path.join(R, "REPORT-TEXT.md"), "w", encoding="utf-8").write("\n".join(md))
print("wrote", os.path.join(R, "index.html"), os.path.getsize(os.path.join(R, "index.html")) // 1024, "KB")
