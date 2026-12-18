"""Build the Oct 29 scan-audit report page from out/audit.json (scan_audit.py).

    python build_report.py   ->  docs/reviews/2026-10-30-oct29-scan-audit/index.html
"""
import base64
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", ".."))
DEST = os.path.join(REPO, "docs", "reviews", "2026-10-30-oct29-scan-audit")
os.makedirs(DEST, exist_ok=True)
r = json.load(open(os.path.join(HERE, "out", "audit.json")))


def img(name):
    with open(os.path.join(HERE, "out", name), "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode()


# chart data ------------------------------------------------------------------
aniso = []
for n, v in r["C7_aniso_all"].items():
    f = v["fast"]; s = "y" if f == "x" else "x"
    aniso.append({"n": n, "fast": f, "valid": v["valid"],
                  "z_along": v["z_levelled"][f]["r1"], "z_across": v["z_levelled"][s]["r1"],
                  "e_along": v["err_raw"][f]["r1"], "e_across": v["err_raw"][s]["r1"]})
rowpair = [{"pair": f"{c['up']}/{c['down']}", "n": max((k[2] for k in c["curve"]), default=0),
            "curve": [[k, v] for k, v, _ in c["curve"] if v is not None]}
           for c in r["C6_rowpair"] if c["curve"] and max(k[2] for k in c["curve"]) >= 20]
repeat = [{"a": p["a"], "b": p["b"], "dt": p["dt_s"], "m": p["s2"]["ncc"], "w": p["s2"]["null_max"]}
          for p in r["C1_repeat"]["pairs"] if p["s2"]["ncc"] > -1]
xh = [{"kind": p["kind"], "a": p["a"], "b": p["b"], "m": p["s2"]["ncc"], "w": p["null_s0"]}
      for p in r["C3_crosshatch"]["pairs"] if p["s2"]["ncc"] > -1]

def _rot_ok(c):
    return abs(abs(c["best_phi"]) - c["rot_deg"]) <= 5 or (c["rot_deg"] == 180 and abs(c["best_phi"]) >= 175)


rot_tested = [c for c in r["C2_rotation"]
              if c["best"] > -1 and max(c["at_plus"] or -2, c["at_minus"] or -2) > -1]
rot_rows = "".join(
    f"<tr><td>{c['scan']}</td><td>{c['rot_deg']}°</td><td>{c['ref']}</td><td>{c['best_phi']}°</td>"
    f"<td class='num'>{c['best']:.2f}</td><td class='num'>{max(c['at_plus'], c['at_minus']):.2f}</td>"
    f"<td class='num'>{c['median']:.2f}</td><td>{'yes' if _rot_ok(c) else 'no'}</td></tr>"
    for c in rot_tested)
rot_pass = sum(_rot_ok(c) for c in rot_tested)

A_rows = []
for a, b in zip(r["A_headers"], r["B_index"]):
    kind = ({1: "spiral (Archimedean)", 4: "spokes"}.get(a["path_id_fw"]) if a["path_id_fw"] else "raster")
    if a["path_id_fw"] is None:
        kind = "raster"
    extra = []
    if a["seq"] == 1 or (a["fw_settings"] is False and b["transposed"]):
        extra.append("cross-hatch")
    if a["rot_deg"]:
        extra.append(f"rot {a['rot_deg']:g}°")
    mode = "CC" if a["cc"] else ("CH" if a["cc"] == 0 else "CH (no report)")
    issues = []
    if not a["fw_settings"]:
        issues.append("no CFG report")
    if a["missing_lines"]:
        issues.append(f"{a['missing_lines']} lines lost")
    if a["tick_off_mode"]:
        issues.append(f"{a['tick_off_mode']} lines +{a['tick_off_values'][0] - a['tick_per_line_mode']} ticks")
    ok = all(v in (0, None) for v in (a["flag_transposed_mismatch"], a["flag_rotated_mismatch"],
                                      a["path_id_mismatch"], a["torn"], a["crc_bad"]))
    A_rows.append(
        f"<tr><td class='mono'>{a['file'][5:18]}</td><td>{kind}{' · ' + ', '.join(extra) if extra else ''}</td>"
        f"<td>{mode}</td><td class='num'>{a['records']}</td><td class='num'>{b['sweeps']} ({b['full']})</td>"
        f"<td class='num'>{a['tick_per_line_mode']}</td><td>{'ok' if ok else 'MISMATCH'}</td>"
        f"<td>{'; '.join(issues) or '—'}</td></tr>")

data = json.dumps({"aniso": aniso, "rowpair": rowpair, "repeat": repeat, "xh": xh})

# the loud Y frames: slope along the fast axis vs trace/retrace current (tilt_lag.py)
tl_path = os.path.join(HERE, "out", "tilt_lag.json")
tl_rows, tl = "", None
if os.path.exists(tl_path):
    tl = json.load(open(tl_path))
    for t in tl["rows"]:
        if t["slope_fast"] is None:
            continue
        fast = {0: "X", 90: "Y", 180: "X (reversed)"}.get(t["fast_axis_deg"], f"{t['fast_axis_deg']}°")
        tl_rows += (f"<tr><td class='mono'>{t['file'][-6:]} f{t['frame']}</td><td>{t['rot']}°{' · cross-hatch Y' if t['transposed'] else ''}</td>"
                    f"<td>{fast}</td><td class='num'>{t['slope_fast']:.0f}</td>"
                    f"<td class='num'><strong>{t['trace_minus_retrace_nA']:+.1f}</strong></td>"
                    f"<td class='num'>{t['lost']:.2f}</td><td class='num'>{t['clip']:.2f}</td></tr>")
    tl_data = [{"s": t["slope_fast"], "d": t["trace_minus_retrace_nA"],
                "lbl": f"{t['rot']}° f{t['frame']}{' Y' if t['transposed'] else ''}"} for t in tl["rows"]
               if t["slope_fast"] is not None]
else:
    tl_data = []
data = json.dumps({"aniso": aniso, "rowpair": rowpair, "repeat": repeat, "xh": xh, "tl": tl_data})
tl_r = f"{tl['corr_slope_vs_trace_minus_retrace']:.2f}" if tl else "n/a"

# why up and down look alike (updown_repeat.py)
ud_path = os.path.join(HERE, "out", "updown_repeat.json")
ud_rows = ""
if os.path.exists(ud_path):
    ud = json.load(open(ud_path))
    for p in ud["pairs"]:
        b = p["bands"]
        near, far = (b[-1], b[0]) if p["turnaround_at"] == "high rows" else (b[0], b[-1])
        ud_rows += (f"<tr><td>{p['pair']}</td><td>{p['turnaround_at']}</td>"
                    f"<td class='num'><strong>{near['with_shape']:.2f}</strong></td>"
                    f"<td class='num'>{far['with_shape']:.2f}</td>"
                    f"<td class='num'>{p['profile_corr']:.2f}</td>"
                    f"<td class='num'>{p['whole_with_shape']:.2f} → {p['whole_shape_removed']:.2f}</td></tr>")

html = f"""<title>Oct 29 Scan Audit</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@500;700&family=Public+Sans:ital,wght@0,400;0,600;1,400&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: one reading column (~70ch) with full-width figures and tables; lab-report hierarchy. */
:root {{
  --bg: #f5f7f8; --panel: #ffffff; --fg: #17202a; --muted: #5b6875; --rule: #d5dde3;
  --accent: #21718a; --s1: #21718a; --s2: #c46a1b; --warn: #a14a00; --bad: #b3261e; --good: #2e7d4f;
  --display: "Archivo", "Helvetica Neue", Arial, sans-serif;
  --body: "Public Sans", "Segoe UI", Roboto, sans-serif;
  --mono: "JetBrains Mono", Consolas, "Courier New", monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #11171c; --panel: #182128; --fg: #e3e9ee; --muted: #9aa8b4; --rule: #2b3842;
  --accent: #5fb8d1; --s1: #5fb8d1; --s2: #f0a35e; --warn: #f0a35e; --bad: #ff8a80; --good: #7fd19b; color-scheme: dark }} }}
:root[data-theme="dark"] {{
  --bg: #11171c; --panel: #182128; --fg: #e3e9ee; --muted: #9aa8b4; --rule: #2b3842;
  --accent: #5fb8d1; --s1: #5fb8d1; --s2: #f0a35e; --warn: #f0a35e; --bad: #ff8a80; --good: #7fd19b; color-scheme: dark }}
body {{ background: var(--bg); color: var(--fg); font: 16px/1.6 var(--body); }}
.wrap {{ max-width: 980px; margin: 0 auto; padding-block: 40px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }}
.col {{ max-width: 70ch; }}
h1, h2, h3 {{ font-family: var(--display); text-wrap: balance; line-height: 1.2; }}
h1 {{ font-size: 2.1rem; margin: 0 0 6px; }}
h2 {{ font-size: 1.35rem; margin: 48px 0 10px; padding-top: 18px; border-top: 1px solid var(--rule); }}
h3 {{ font-size: 1.05rem; margin: 26px 0 6px; }}
.meta {{ color: var(--muted); font-size: .9rem; margin: 0 0 28px; }}
.eyebrow {{ font: 600 .72rem/1 var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }}
.verdict {{ background: var(--panel); border: 1px solid var(--rule); border-left: 4px solid var(--warn);
  padding: 18px 22px; border-radius: 6px; margin: 18px 0 8px; }}
.verdict p {{ margin: 6px 0; }}
.mono {{ font-family: var(--mono); font-size: .85em; }}
.num {{ font-variant-numeric: tabular-nums; text-align: right; }}
.tbl {{ overflow-x: auto; margin: 12px 0; }}
table {{ border-collapse: collapse; width: 100%; font-size: .86rem; background: var(--panel); }}
th, td {{ padding: 7px 10px; border-bottom: 1px solid var(--rule); text-align: left; vertical-align: top; }}
th {{ font-family: var(--mono); font-weight: 600; font-size: .74rem; letter-spacing: .03em; color: var(--muted); }}
figure {{ margin: 18px 0; }}
figcaption {{ color: var(--muted); font-size: .86rem; margin-top: 6px; max-width: 70ch; }}
.chart {{ background: var(--panel); border: 1px solid var(--rule); border-radius: 6px; padding: 10px 12px 6px; }}
.chart svg {{ width: 100%; height: auto; display: block; }}
.legend {{ display: flex; gap: 18px; flex-wrap: wrap; font-size: .82rem; color: var(--muted); margin: 0 0 4px; }}
.sw {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; vertical-align: -1px; }}
.tip {{ position: fixed; pointer-events: none; background: var(--fg); color: var(--bg); font: 12px/1.4 var(--mono);
  padding: 6px 8px; border-radius: 4px; opacity: 0; transition: opacity .1s; z-index: 5; }}
.bug {{ background: var(--panel); border: 1px solid var(--rule); border-radius: 6px; padding: 12px 16px; margin: 10px 0; }}
.bug h3 {{ margin: 0 0 4px; }}
.tag {{ font: 600 .7rem/1 var(--mono); padding: 3px 6px; border-radius: 3px; border: 1px solid currentColor; margin-right: 6px; }}
.fixed {{ color: var(--good); }} .open {{ color: var(--bad); }} .gap {{ color: var(--warn); }}
img.panel {{ width: 100%; border: 1px solid var(--rule); border-radius: 6px; background: #fff; }}
.grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
.grid2 > * {{ min-width: 0; }}
@media (max-width: 720px) {{ .grid2 {{ grid-template-columns: 1fr; }} h1 {{ font-size: 1.7rem; }} }}
:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
</style>

<div class="wrap">
<p class="eyebrow">qt-panda · bench 2026-10-29 · FW 5.7 · new sample + base plate</p>
<h1>Oct 29 Scan Audit</h1>
<p class="meta">Sweeps #84–#115 (19:39–19:50, constant current, −6.96 mV, 500 pA, KI 4, 50 nm, 256 px per direction) and every scan file of the day. Source: <span class="mono">software/pc/qtpanda/analysis/oct29/scan_audit.py</span>, results in <span class="mono">out/audit.json</span>.</p>

<div class="col">
<h2 style="border:0;margin-top:8px;padding-top:0">Are we getting real data and real morphology?</h2>
<div class="verdict" style="border-left-color:var(--bad)">
<p><strong>Main finding: the loop lags on a slope, and the slope is steepest along Y.</strong> Across all 12 constant-current frames (every rotation and the cross-hatch), the difference between trace and retrace current follows the Z slope along that frame's fast axis with r = {tl_r}. Scanning uphill the current runs into clipping (the loud yellow Y frames); downhill it is lost. This one effect explains the loud Y-fast frames, most of the untracked pixels, and the large-scale picture that repeats from sweep to sweep.</p>
</div>
<div class="verdict">
<p><strong>Real data: yes.</strong> The recording is intact: every line has the exact tick spacing, the flags match the settings, every pixel holds its 19 samples, and only one block of 74 lines was lost (cause found, below).</p>
<p><strong>Repeatable spatial signal: yes, the slope.</strong> The large-scale picture (tilt and the loop's response to it) repeats across up and down sweeps, frames and rotations.</p>
<p><strong>Fine morphology: not detectable yet.</strong> With the slope removed, what is left is dominated by the feedback loop's own time behaviour. Every test for fine surface features came out at chance level.</p>
</div>
<p>Three findings carry this verdict:</p>
<ul>
<li><strong>The tip tracked the current in only 9–42% of pixels.</strong> In the rest the current was lost (no tunnelling) or clipped (too close). In those pixels Z is the loop hunting, not height.</li>
<li><strong>The images are streaks along the fast axis.</strong> Along a scan line, neighbouring pixels correlate at 0.999; across lines, 0.26–0.72 for Z and 0.05–0.55 for the current. A real surface at 0.195 nm per pixel looks about the same in x and y.</li>
<li><strong>Nothing repeats as a surface would.</strong> The same physical row in the up and down sweep matches no better than any other row. A rotated scan does not line up with the 0° scan when rotated back. Scores for the right orientation match scores for deliberately wrong ones.</li>
</ul>
<p>Two weak hints are worth a second look under better tracking: the 15° pair (#98 matches best when rotated back by exactly 15°), and a broad shared blob in #113/#114 at large scale. Neither survives the row-pair test.</p>
</div>

<h2>The loud Y-fast frames: the loop falls behind on a slope</h2>
<div class="col">
<p>Each recorded pixel carries the raw current summed over its 19 samples, so trace and retrace current can be compared directly. In the cross-hatch at 19:48 the frames alternate X, Y, X, Y in time, and the pattern alternates with them: X-fast frames have trace − retrace ≈ −5 nA, Y-fast frames +17 to +19 nA, with the trace current climbing from about 5 to 30 nA along each Y-fast line. Drift cannot do that; the scan axis does.</p>
<p>Across every constant-current frame from 19:39 on, the asymmetry follows the Z slope along the fast axis (from the replay index's tilt fit): r = {tl_r}. The 90° scan runs its fast axis along Y, has the steepest slope (−133 Z units/px) and the largest asymmetry (+37 nA). The 0° frames run along X, the gentle direction, and stay within a few nA. At 10 lines/s and KI 4 the loop cannot follow a steep slope, so uphill the current runs into clipping and downhill it is lost.</p>
<p><strong>Where the slope comes from: locked to the Y axis on every day, but its sign moves.</strong> Every day with constant-current scans was checked (<span class="mono">slope_history.py</span>; rotated scans turned back to sample axes; direction is unit-free, so firmware changes in Z units do not matter). In 22 of 23 scan files the slope is steeper along Y than along X (files as independent units: p ≈ 6·10⁻⁶), including the good-scan days: Sep 24 has X within ±13 in every file while Y runs to hundreds or thousands (643 of 646 up/down pairs). The sign is not fixed: Sep 24 has six files toward −Y and four toward +Y, Sep 17 is +Y, Oct 22 and Oct 29 are −Y; across days the direction is not consistent (p = 0.39).</p>
<p>So the coupling is axial and real, but not one fixed geometry. Candidates on this quadrant-disc scanner: a tip off the stem's flex axis (sideways bending then also lifts or lowers it) whose offset changes when the apex changes after crashes; a bowed scanner, where the local slope depends on where along Y the scan sits (every file so far was at zero offset, so this is untested); or, for days before FW 5.7 when Y was always the slow axis, a time effect on the slow axis (uneven Z drift, Y creep coupling into Z) that up/down pairing does not fully cancel (left-over drift term 0.1–0.6 of the slope). The only drift-free Y measurements, Oct 29's 90°, 15° and 180° scans, agree with each other (−86° to −96°).</p>
<p>One session settles it: the same spot at 0° and 90° at the start, again after a re-approach (does the sign hold?); the tip turned 180° once (does it flip?); three or four Y offsets (a bow changes the slope with offset, a tilt or tip offset does not).</p>
<p>The 18:44 air cross-hatch (0 V, no tunnelling possible) also has an 11× louder Y-fast frame (mean |I| 1.76 nA against 0.15 nA). That scan has only one X→Y switch and the ADC noise was changing on its own at the time, so it does not separate axis from time.</p>
</div>
<figure class="chart" id="c-tl"><svg viewBox="0 0 900 320" role="img" aria-label="Trace minus retrace current versus slope along the fast axis"></svg></figure>
<figcaption>One dot per constant-current frame, 19:39–19:50. Slope along the fast axis in Z units per pixel (replay index tilt fit, scan frame).</figcaption>
<div class="tbl"><table><thead><tr><th>frame</th><th>scan</th><th>fast axis</th><th>slope</th><th>trace − retrace (nA)</th><th>lost</th><th>clipped</th></tr></thead><tbody>{tl_rows}</tbody></table></div>

<h2>What the images are made of</h2>
<div class="col"><p>Each dot is one full sweep. A pixel takes 190 µs, so one 512-pixel line takes about 0.1 s. Along a line, Z changes slowly: it stays correlated over 25–40 pixels, about 5–8 ms. Across lines, each line comes 97 ms after the previous one, much longer than that, so neighbouring lines are nearly independent. A surface would tie them together; time-domain noise does not.</p></div>
<figure class="chart" id="c-aniso"><div class="legend"><span><span class="sw" style="background:var(--s1)"></span>along the scan line (lag 1)</span><span><span class="sw" style="background:var(--s2)"></span>across scan lines (lag 1)</span></div><svg viewBox="0 0 900 300" role="img" aria-label="Neighbour correlation along and across scan lines, per sweep"></svg></figure>
<figcaption>Z channel, levelled per line, tracked pixels only. Y-fast sweeps (#111, #112) are measured along their own scan lines (columns). The error channel shows the same split, more strongly (along 0.80–0.94, across 0.05–0.55).</figcaption>

<figure><img class="panel" alt="Levelled Z of sweeps 84 to 100, tracked pixels only" src="{img('montage_z.png')}"><figcaption>Levelled Z (peaks bright), tracked pixels only; white = current lost or clipped. Every frame is streaks along its own fast axis; the Y-fast frames (#111, #112, #115) are the same texture turned 90°.</figcaption></figure>

<h2>Tests only a real surface passes</h2>
<h3>1 · Same row, up vs down</h3>
<div class="col"><p>Line r of an up sweep is compared with line r + k of the down sweep of the same frame (best match within ±8 px along the line, averaged over rows). A real surface peaks at k ≈ 0, the same physical row. Here the curves are flat or wander, and #113/#114 even dips at k = 0 below its neighbours.</p></div>
<figure class="chart" id="c-row"><div class="legend" id="row-legend"></div><svg viewBox="0 0 900 280" role="img" aria-label="Row-pair correlation versus row offset"></svg></figure>
<figcaption>Only pairs with at least 20 comparable rows are drawn. #94/#95 and #103/#104 had 3–5 such rows (too few tracked pixels).</figcaption>

<h3>Why up and down sweeps still look alike</h3>
<div class="col"><p>Up and down sweeps of one frame look repeatable in the player. They match where they were scanned close together <em>in time</em>, not where the sample is the same. The rows next to the turnaround are scanned 0–12 s apart; the far band 37–50 s apart. Each image was split into four row bands and matched band by band.</p>
<p>#104 settles it: it matches #103 at its top rows (where #103 ended and #104 began) and #105 at its bottom rows (where #104 ended and #105 began), and anticorrelates at the other end. A surface would make #104 match both neighbours everywhere. The second ingredient is the line shape: inside a frame the average profile along the scan line correlates 0.72–0.90 between up and down (same trace direction, same loop state), but only 0.06 (median) across the whole run, so it drifts with time too. Removing it roughly halves the whole-image match.</p>
<p>The exception is #97/#98 (15°), which matches best far from the turnaround (0.56). Together with its rotation result, it is the first pair to re-examine once tracking works.</p></div>
<div class="tbl"><table><thead><tr><th>pair</th><th>turnaround</th><th>band at turnaround</th><th>far band</th><th>line-shape r</th><th>whole image, shape removed</th></tr></thead><tbody>{ud_rows}</tbody></table></div>

<h3>2 · Right orientation vs deliberately wrong orientation</h3>
<div class="col"><p>For each pair of 0° sweeps, the best masked correlation over shifts (σ = 2 px) is plotted against the best correlation after turning one image by 90° or mirroring it. Real repeated features sit well above the diagonal. Here the points straddle it: on average the right orientation scores 0.05 <em>below</em> the wrong one for the 0° pairs, and 0.06 above it for the cross-hatch pairs.</p></div>
<figure class="chart" id="c-rep"><div class="legend"><span><span class="sw" style="background:var(--s1)"></span>0° sweep pairs (#84–#114)</span><span><span class="sw" style="background:var(--s2)"></span>cross-hatch pairs (#109–#115)</span></div><svg viewBox="0 0 900 360" role="img" aria-label="Correlation in the right orientation versus wrong orientation"></svg></figure>

<h3>3 · Rotation</h3>
<div class="col"><p>A surface rotates with the sample; scan artifacts stay with the scan. A scan made at angle θ should match the 0° reference best after rotating it back by θ (every angle from −180° to 175° in 5° steps is tried). {rot_pass} of {len(rot_tested)} pass: #98 (15°) peaks exactly at its angle; #87 (45°) peaks at 55°, near but not at it. #88 had too few tracked pixels to test.</p></div>
<div class="tbl"><table><thead><tr><th>scan</th><th>SROT</th><th>reference</th><th>best angle</th><th>best r</th><th>r at ±θ</th><th>median r</th><th>at θ?</th></tr></thead><tbody>{rot_rows}</tbody></table></div>

<h2>Case study: why X-fast and Y-fast cross-hatch frames differ</h2>
<div class="col">
<p>The cross-hatch run (#109–#115) alternates X-fast frames (#109, #110, #113, #114) with Y-fast frames (#111, #112, #115). X frames look like each other, Y frames look like each other, and X and Y look nothing alike.</p>
<p><strong>Cause: the picture is the fast axis, not the sample.</strong> Each image is a set of independent, smooth line traces laid side by side along the fast axis. X frames all share horizontal streak texture; Y frames share the same texture turned vertical. The resemblance within a type is shared texture statistics, not shared features. Matching features scores at chance for every combination:</p>
</div>
<figure class="chart" id="c-xh"><div class="legend"><span><span class="sw" style="background:var(--s1)"></span>matched orientation</span><span><span class="sw" style="background:var(--s2)"></span>wrong orientation</span></div><svg viewBox="0 0 900 300" role="img" aria-label="Cross-hatch pair correlations by pair type"></svg></figure>
<figcaption>X↔X, Y↔Y and X↔Y pairs (σ = 2 px) against the same pair in a wrong orientation (σ = 0). All three groups overlap their own wrong-orientation baseline.</figcaption>
<div class="col">
<p><strong>Ruled out:</strong></p>
<ul>
<li><em>Wrong transpose in the reconstruction.</em> The firmware marked every odd-frame line transposed and no even-frame line (0 mismatches over 1,587 lines). The replay turns those frames back, and none of the 8 orientations (identity, 90/180/270°, both flips, transpose, anti-transpose) stands out: every score is 0.04–0.25, and the best orientation changes from pair to pair. With no real features, orientation cannot be confirmed from these images either; it rests on the header flags and the bit-exact path tests.</li>
<li><em>X/Y piezo gain mismatch.</em> Stretching the axes by up to ±10% raises the scores a little for every pair, but in different directions (1.05×0.95, 0.95×1.05, 1.05×0.95, 1.1×0.95) and only to 0.19–0.34. That is the shift search fitting noise, not a consistent gain difference.</li>
<li><em>Drift between frames.</em> The shift search covers ±40 px (±7.8 nm) and finds no consistent offset.</li>
</ul>
<p><strong>What to expect once tracking works:</strong> a real surface will look the same in both frame types after the transpose. Cross-hatch is then a strong check: features present in both X and Y frames are surface; streaks that turn with the fast axis are the loop.</p>
</div>
<figure><img class="panel" style="max-width:520px" alt="Cross-hatch frames 109, 111 and 113 at two smoothing levels" src="{img('crosshatch_lowpass.png')}"><figcaption>#109 (X-fast), #111 (Y-fast), #113 (X-fast), raw and smoothed (σ = 4 px). Smoothing does not bring out common structure.</figcaption></figure>

<h2>Scan-type audit: every file of the day</h2>
<div class="col"><p>Checked against the firmware's own settings report: line sequence, tick spacing (expected 9,728 ticks = 512 pixels × 19 samples), lines per frame, transposed/rotated/path flags, sample bookkeeping per pixel, and how the replay split each file into sweeps.</p></div>
<div class="tbl"><table><thead><tr><th>file</th><th>scan type</th><th>mode</th><th>lines</th><th>sweeps (full)</th><th>ticks/line</th><th>flags</th><th>issues</th></tr></thead><tbody>{''.join(A_rows)}</tbody></table></div>
<div class="col"><p>Not checkable from today's data: the spiral (#31–#32, 19:10) ran with Z at the rail (no current), and the spokes frame (#107) matches the raster before it no better in its own orientation (0.36) than in others (0.18–0.38). Its geometry rests on the path tests.</p></div>

<h2>Bugs found</h2>
<div class="bug"><h3><span class="tag fixed">FIXED</span>Row alignment ran across the scan lines of Y-fast frames</h3>
<p>Replay (<span class="mono">reconstruct.display</span>) and the live view aligned image rows; on a cross-hatch odd frame the scan lines are columns, so line offsets stayed and real structure was flattened. Both now align along the scan lines (<span class="mono">reconstruct.align_lines</span>); regression test <span class="mono">test_row_align_follows_the_scan_lines_of_a_transposed_frame</span>.</p></div>
<div class="bug"><h3><span class="tag open">OPEN · FIRMWARE</span>An approach is accepted in the middle of a scan</h3>
<p><span class="mono">APRH 90 1</span> at 19:03:59 and 19:04:02 ran during the constant-height raster ("applied ok=1"): motor step plus a Z sweep inside a running image. The two lines that were running are 202 ticks (2 ms) long. Proposal: refuse APRH while scanning or ramping (as DACX is), and have the GUI disable Approach during a scan.</p></div>
<div class="bug"><h3><span class="tag open">OPEN · FIRMWARE</span>A motor move during a scan loses lines and moves the tip mid-image</h3>
<p><span class="mono">MTMV -1000</span> at 19:14:38 during the CC raster blocked the main loop for 7.3 s; the scan kept running (tick gap = exactly 75 lines) but 74 lines were never sent. Proposal: refuse MTMV while scanning, or make it non-blocking and mark the lines.</p></div>
<div class="bug"><h3><span class="tag open">OPEN · PC</span>Settings report lost silently when the serial reader is out of sync</h3>
<p>The first RUN after the flash (18:44 cross-hatch) sent <span class="mono">CFGR 1</span>, but the reply arrived while the reader was printing raw ISR bytes as text, so the sidecar has no firmware settings and the D65 check never ran. Nothing warned. Proposal: if no CFG arrives within 1 s of RUN, journal and show "no firmware settings report"; resync the binary stream before RUN.</p></div>
<div class="bug"><h3><span class="tag gap">GAP · DISPLAY</span>Rotated rasters are shown in scan axes</h3>
<p>By design the image stays in the scan frame (flag 0x04), so a 45° scan looks unrotated next to a 0° one. A "show in sample axes" option, or at least the angle in the title, would prevent misreading rotation series.</p></div>
<div class="bug"><h3><span class="tag fixed">FIXED</span>Bundled replay could not reach <span class="mono">reconstruct.Run</span></h3>
<p><span class="mono">from replay import sweep_index</span> fails in the flat bundle; now falls back to <span class="mono">import sweep_index</span>.</p></div>
<div class="bug"><h3><span class="tag gap">TEST</span>End-to-end spiral test is load-sensitive</h3>
<p>Failed once inside the full suite (with the firmware host tests running), passed 4 of 4 on its own. Worth a longer timeout or a wait on the frame count.</p></div>

<h2>Next on the bench</h2>
<div class="col"><ol>
<li><strong>Take the slope out of the fast axis.</strong> Check the sample is level on the new base plate. Then measure the slope along X and Y with one 0° and one 90° frame, and set SROT so the fast axis runs along the level direction (the settled Oct 29 frames put it about 2° from X, so X-fast is already close; the slopes drift, so measure fresh). Interactive plane: <a href="https://claude.ai/artifact/SkdtMTVhHa9i6qwtNEHZQK">Slope Catch-up</a>. Slower lines also help the loop follow.</li>
<li><strong>Get tracking above ~90% of pixels before judging morphology.</strong> −6.96 mV at 500 pA asks for a 14 MΩ gap, very close to the surface; the current was lost 40–60% and clipped 5–23% of the time. Try a larger bias (the new +40 mV default, or 50–100 mV) and/or a lower setpoint (100–200 pA), then retune KI.</li>
<li><strong>Judge the tip.</strong> The 18:58 approach at 0 V ended with the current pinned and Z fully retracted (possible contact).</li>
<li><strong>Then repeat the rotation series and one cross-hatch pair.</strong> They are the decisive tests: a real surface rotates with the sample and looks the same in X- and Y-fast frames.</li>
</ol></div>

<h2>Method</h2>
<div class="col"><p class="meta" style="margin:0">Images from the replay's own loader (slip-corrected rows, recorded up/down calibration dx 0, dy −1). Tracked pixel: error channel inside the "no current" and "clipped" limits the index uses. Levelling: median per scan line (along the fast axis), then a plane. Matching: masked normalised cross-correlation with a shift search, overlap ≥ 15%. Wrong-orientation baselines use the same search. Rotation: bilinear rotation of image and mask in 5° steps. All numbers are in <span class="mono">out/audit.json</span>.</p></div>
</div>
<div class="tip" id="tip"></div>

<script>
const D = {data};
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const NS = "http://www.w3.org/2000/svg";
const tip = document.getElementById("tip");
function el(t, a, p) {{ const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; }}
function show(ev, txt) {{ tip.textContent = txt; tip.style.opacity = 1; tip.style.left = (ev.clientX + 12) + "px"; tip.style.top = (ev.clientY + 12) + "px"; }}
function hide() {{ tip.style.opacity = 0; }}
function axes(svg, W, H, m, xd, yd, xl, yl, xticks, yticks, xfmt) {{
  const sx = v => m.l + (v - xd[0]) / (xd[1] - xd[0]) * (W - m.l - m.r);
  const sy = v => H - m.b - (v - yd[0]) / (yd[1] - yd[0]) * (H - m.t - m.b);
  const g = el("g", {{}}, svg);
  for (const t of yticks) {{ el("line", {{x1: m.l, x2: W - m.r, y1: sy(t), y2: sy(t), stroke: css("--rule"), "stroke-width": 1}}, g);
    el("text", {{x: m.l - 8, y: sy(t) + 4, "text-anchor": "end", fill: css("--muted"), "font-size": 12, "font-family": css("--mono")}}, g).textContent = t; }}
  for (const t of xticks) {{ el("text", {{x: sx(t), y: H - m.b + 18, "text-anchor": "middle", fill: css("--muted"), "font-size": 12, "font-family": css("--mono")}}, g).textContent = xfmt ? xfmt(t) : t; }}
  el("text", {{x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle", fill: css("--muted"), "font-size": 12}}, g).textContent = xl;
  el("text", {{x: 14, y: (m.t + H - m.b) / 2, transform: `rotate(-90 14 ${{(m.t + H - m.b) / 2}})`, "text-anchor": "middle", fill: css("--muted"), "font-size": 12}}, g).textContent = yl;
  return [sx, sy];
}}
function dot(svg, x, y, color, txt, r) {{
  const c = el("circle", {{cx: x, cy: y, r: r || 5, fill: color, stroke: css("--panel"), "stroke-width": 2}}, svg);
  const hit = el("circle", {{cx: x, cy: y, r: 11, fill: "transparent"}}, svg);
  hit.addEventListener("mousemove", e => show(e, txt)); hit.addEventListener("mouseleave", hide);
}}
function draw() {{
  document.querySelectorAll(".chart svg").forEach(s => s.replaceChildren());
  // anisotropy
  {{ const svg = document.querySelector("#c-aniso svg"), W = 900, H = 300, m = {{l: 56, r: 16, t: 14, b: 44}};
    const n = D.aniso.length;
    const [sx, sy] = axes(svg, W, H, m, [-0.5, n - 0.5], [0, 1], "sweep", "neighbour correlation", [], [0, 0.25, 0.5, 0.75, 1]);
    D.aniso.forEach((a, i) => {{
      el("text", {{x: sx(i), y: H - m.b + 18, "text-anchor": "middle", fill: css("--muted"), "font-size": 11, "font-family": css("--mono")}}, svg).textContent = a.n.slice(1);
      el("line", {{x1: sx(i), x2: sx(i), y1: sy(a.z_across), y2: sy(a.z_along), stroke: css("--rule"), "stroke-width": 2}}, svg);
      dot(svg, sx(i), sy(a.z_along), css("--s1"), `${{a.n}} (${{a.fast}}-fast): along ${{a.z_along.toFixed(3)}}, tracked ${{Math.round(a.valid * 100)}}%`);
      dot(svg, sx(i), sy(a.z_across), css("--s2"), `${{a.n}}: across ${{a.z_across.toFixed(2)}}; current across ${{a.e_across.toFixed(2)}}`);
    }}); }}
  // row pair
  {{ const svg = document.querySelector("#c-row svg"), W = 900, H = 280, m = {{l: 56, r: 110, t: 14, b: 44}};
    const [sx, sy] = axes(svg, W, H, m, [-30, 30], [-0.1, 0.8], "row offset k (down row = up row + k)", "mean line correlation", [-30, -20, -10, 0, 10, 20, 30], [0, 0.2, 0.4, 0.6, 0.8]);
    el("line", {{x1: sx(0), x2: sx(0), y1: sy(-0.1), y2: sy(0.8), stroke: css("--muted"), "stroke-dasharray": "3 4"}}, svg);
    const cols = ["--s1", "--s2", "--accent", "--muted"];
    const leg = document.getElementById("row-legend"); leg.replaceChildren();
    D.rowpair.forEach((p, j) => {{
      const c = css(cols[j % cols.length]);
      el("path", {{d: p.curve.map((q, i) => (i ? "L" : "M") + sx(q[0]) + " " + sy(q[1])).join(" "), fill: "none", stroke: c, "stroke-width": 2}}, svg);
      p.curve.forEach(q => {{ const h = el("circle", {{cx: sx(q[0]), cy: sy(q[1]), r: 7, fill: "transparent"}}, svg);
        h.addEventListener("mousemove", e => show(e, `${{p.pair}} k=${{q[0]}}: ${{q[1].toFixed(3)}}`)); h.addEventListener("mouseleave", hide); }});
      const last = p.curve[p.curve.length - 1];
      el("text", {{x: sx(last[0]) + 6, y: sy(last[1]) + 4, fill: css("--fg"), "font-size": 12, "font-family": css("--mono")}}, svg).textContent = p.pair;
      const s = document.createElement("span"); s.innerHTML = `<span class="sw" style="background:${{c}}"></span>${{p.pair}} (${{p.n}} rows)`; leg.appendChild(s);
    }}); }}
  // repeat scatter
  {{ const svg = document.querySelector("#c-rep svg"), W = 900, H = 360, m = {{l: 56, r: 16, t: 14, b: 44}};
    const [sx, sy] = axes(svg, W, H, m, [-0.25, 0.75], [-0.25, 0.75], "best correlation, wrong orientation (baseline)", "best correlation, right orientation", [-0.2, 0, 0.2, 0.4, 0.6], [-0.2, 0, 0.2, 0.4, 0.6]);
    el("line", {{x1: sx(-0.25), y1: sy(-0.25), x2: sx(0.75), y2: sy(0.75), stroke: css("--muted"), "stroke-dasharray": "4 4"}}, svg);
    el("text", {{x: sx(0.62), y: sy(0.66) - 6, fill: css("--muted"), "font-size": 12}}, svg).textContent = "equal";
    D.repeat.forEach(p => dot(svg, sx(p.w), sy(p.m), css("--s1"), `${{p.a}} vs ${{p.b}} (${{Math.round(p.dt)}} s): right ${{p.m}}, wrong ${{p.w}}`, 4));
    D.xh.forEach(p => dot(svg, sx(p.w), sy(p.m), css("--s2"), `${{p.kind}} ${{p.a}} vs ${{p.b}}: right ${{p.m}}, wrong ${{p.w}}`, 4)); }}
  // slope vs trace-retrace
  if (D.tl.length) {{ const svg = document.querySelector("#c-tl svg"), W = 900, H = 320, m = {{l: 56, r: 16, t: 14, b: 44}};
    const xs = D.tl.map(p => p.s), ys = D.tl.map(p => p.d);
    const xd = [Math.floor(Math.min(...xs) / 20) * 20 - 10, Math.ceil(Math.max(...xs) / 20) * 20 + 10];
    const yd = [Math.floor(Math.min(...ys) / 10) * 10 - 5, Math.ceil(Math.max(...ys) / 10) * 10 + 5];
    const xt = []; for (let v = Math.ceil(xd[0] / 50) * 50; v <= xd[1]; v += 50) xt.push(v);
    const yt = []; for (let v = Math.ceil(yd[0] / 10) * 10; v <= yd[1]; v += 10) yt.push(v);
    const [sx, sy] = axes(svg, W, H, m, xd, yd, "slope along the fast axis (Z units per pixel)", "trace − retrace current (nA)", xt, yt);
    el("line", {{x1: sx(0), x2: sx(0), y1: sy(yd[0]), y2: sy(yd[1]), stroke: css("--muted"), "stroke-dasharray": "3 4"}}, svg);
    D.tl.forEach(p => dot(svg, sx(p.s), sy(p.d), p.lbl.endsWith("Y") || p.lbl.startsWith("90") ? css("--s2") : css("--s1"),
      `${{p.lbl}}: slope ${{p.s.toFixed(0)}}, trace−retrace ${{p.d.toFixed(1)}} nA`, 6));
    const big = D.tl.reduce((a, b) => Math.abs(b.d) > Math.abs(a.d) ? b : a);
    el("text", {{x: sx(big.s) + 10, y: sy(big.d) + 4, fill: css("--fg"), "font-size": 12}}, svg).textContent = big.lbl + " scan (fast axis along Y)";
  }}
  // cross-hatch strip
  {{ const svg = document.querySelector("#c-xh svg"), W = 900, H = 300, m = {{l: 56, r: 16, t: 14, b: 44}};
    const kinds = ["XX", "YY", "XY"], lbl = {{XX: "X-fast vs X-fast", YY: "Y-fast vs Y-fast", XY: "X-fast vs Y-fast"}};
    const [sx, sy] = axes(svg, W, H, m, [-0.5, 2.5], [-0.1, 0.5], "", "best correlation", [], [0, 0.1, 0.2, 0.3, 0.4, 0.5]);
    kinds.forEach((k, i) => {{
      el("text", {{x: sx(i), y: H - m.b + 20, "text-anchor": "middle", fill: css("--fg"), "font-size": 13}}, svg).textContent = lbl[k];
      D.xh.filter(p => p.kind === k).forEach((p, j, arr) => {{
        const off = (j - (arr.length - 1) / 2) * 14;
        dot(svg, sx(i) - 40 + off, sy(p.m), css("--s1"), `${{p.a}} vs ${{p.b}}: ${{p.m}}`);
        dot(svg, sx(i) + 40 + off, sy(p.w), css("--s2"), `${{p.a}} vs ${{p.b}} wrong orientation: ${{p.w}}`);
      }});
    }}); }}
}}
draw();
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
new MutationObserver(draw).observe(document.documentElement, {{attributes: true, attributeFilter: ["data-theme"]}});
</script>
"""

with open(os.path.join(DEST, "index.html"), "w", encoding="utf-8") as f:
    f.write(html)
print("written", os.path.join(DEST, "index.html"), len(html) // 1024, "KB")
