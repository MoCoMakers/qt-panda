"""Page template for build_overview.py.  __DATA__, __UPZ__, __NFR__ are filled in by the builder."""

TEMPLATE = r"""<title>Oct 29 Scan Audit</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@500;700&family=Public+Sans:ital,wght@0,400;0,600;1,400&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: an explainer for readers new to the project. Status banner, 60-second summary, glossary,
   then one figure per idea (each with a plain caption), open questions, next steps, technical appendix. */
:root {
  --bg: #f4f6f7; --panel: #ffffff; --fg: #15202a; --muted: #5a6876; --rule: #d3dbe1;
  --accent: #6a4fb3; --x: #1f78a8; --y: #d0661c; --mid: #e4e9ed; --shade: #9aa8b3; --open: #8a5a00; --openbg: #fff4dc;
  --display: "Archivo", "Helvetica Neue", Arial, sans-serif;
  --body: "Public Sans", "Segoe UI", Roboto, sans-serif;
  --mono: "JetBrains Mono", Consolas, "Courier New", monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #10161b; --panel: #172027; --fg: #e2e8ed; --muted: #97a6b2; --rule: #2a3741;
  --accent: #b39cf0; --x: #5fb4e0; --y: #f2a061; --mid: #2a3640; --shade: #56656f; --open: #f2c46b; --openbg: #2b2416; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #10161b; --panel: #172027; --fg: #e2e8ed; --muted: #97a6b2; --rule: #2a3741;
  --accent: #b39cf0; --x: #5fb4e0; --y: #f2a061; --mid: #2a3640; --shade: #56656f; --open: #f2c46b; --openbg: #2b2416; color-scheme: dark }
body { background: var(--bg); color: var(--fg); font: 16px/1.65 var(--body); }
.wrap { max-width: 1060px; margin: 0 auto; padding-block: 36px 72px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
h1, h2, h3 { font-family: var(--display); text-wrap: balance; line-height: 1.2; }
h1 { font-size: 2.2rem; margin: 6px 0 10px; }
h2 { font-size: 1.4rem; margin: 52px 0 10px; padding-top: 18px; border-top: 1px solid var(--rule); }
h3 { font-size: 1.05rem; margin: 22px 0 6px; }
p, li { max-width: 70ch; }
.eyebrow { font: 600 .72rem/1 var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }
.mono { font-family: var(--mono); font-size: .86em; }
.muted { color: var(--muted); } .small { font-size: .87rem; }
.banner { background: var(--openbg); border: 1px solid var(--open); border-radius: 8px; padding: 14px 18px; margin: 18px 0; }
.banner strong { color: var(--open); }
.card { background: var(--panel); border: 1px solid var(--rule); border-radius: 8px; padding: 16px 18px; min-width: 0; }
.take { display: grid; gap: 10px; counter-reset: t; padding: 0; list-style: none; }
.take li { background: var(--panel); border: 1px solid var(--rule); border-radius: 8px; padding: 12px 16px 12px 52px; position: relative; max-width: none; }
.take li::before { counter-increment: t; content: counter(t); position: absolute; left: 16px; top: 12px; font: 700 1.1rem/1.4 var(--display); color: var(--accent); }
.tag { font: 600 .68rem/1 var(--mono); padding: 3px 6px; border-radius: 3px; border: 1px solid currentColor; margin-left: 6px; vertical-align: 2px; white-space: nowrap; }
.t-solid { color: #2e7d4f; } .t-open { color: var(--open); }
dl.gloss { display: grid; grid-template-columns: max-content 1fr; gap: 6px 18px; margin: 0; }
dl.gloss dt { font-weight: 600; } dl.gloss dd { margin: 0; color: var(--muted); }
figure { margin: 18px 0; } figcaption { color: var(--muted); font-size: .88rem; margin-top: 8px; max-width: 72ch; }
.chart svg { width: 100%; height: auto; display: block; }
.legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: .82rem; color: var(--muted); margin: 0 0 6px; }
.sw { display: inline-block; width: 12px; height: 12px; border-radius: 2px; vertical-align: -1px; margin-right: 6px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; } .two > * { min-width: 0; }
.explore { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr); gap: 16px; align-items: start; }
canvas#s3d { width: 100%; aspect-ratio: 4 / 3; display: block; touch-action: none; cursor: grab; border-radius: 6px; }
.ctl { display: grid; gap: 12px; } .ctl label { display: grid; gap: 4px; font-size: .9rem; }
.row { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
input[type=range] { width: 100%; accent-color: var(--accent); }
.seg { display: flex; flex-wrap: wrap; gap: 6px; }
.seg button { font: 600 .8rem/1 var(--body); padding: 7px 10px; border-radius: 6px; border: 1px solid var(--rule); background: var(--bg); color: var(--fg); cursor: pointer; }
.seg button[aria-pressed="true"] { background: var(--fg); color: var(--bg); border-color: var(--fg); }
.toggle { display: flex; gap: 8px; align-items: center; font-size: .9rem; }
.readout { font: .85rem/1.6 var(--mono); background: var(--bg); border: 1px solid var(--rule); border-radius: 6px; padding: 10px 12px; font-variant-numeric: tabular-nums; }
.ramp { display: inline-block; width: 80px; height: 8px; border-radius: 2px; vertical-align: 0; margin: 0 6px; background: linear-gradient(90deg, var(--x), var(--mid), var(--y)); }
.mini { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.mini .card { padding: 10px 12px; } .mini svg { width: 100%; height: auto; display: block; }
.mini h4 { font: 600 .8rem/1.3 var(--display); margin: 0; } .mini .sub { font: .72rem/1.4 var(--mono); color: var(--muted); }
.tbl { overflow-x: auto; margin: 10px 0; }
table { border-collapse: collapse; width: 100%; font-size: .87rem; background: var(--panel); }
th, td { padding: 8px 10px; border-bottom: 1px solid var(--rule); text-align: left; vertical-align: top; }
th { font: 600 .72rem/1.3 var(--mono); color: var(--muted); letter-spacing: .03em; }
td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
details { background: var(--panel); border: 1px solid var(--rule); border-radius: 8px; padding: 12px 16px; margin: 12px 0; }
summary { cursor: pointer; font-weight: 600; }
.tip { position: fixed; pointer-events: none; background: var(--fg); color: var(--bg); font: 12px/1.45 var(--mono); padding: 6px 8px; border-radius: 4px; opacity: 0; z-index: 5; max-width: 300px; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
@media (max-width: 760px) { .two, .explore { grid-template-columns: 1fr; } dl.gloss { grid-template-columns: 1fr; } h1 { font-size: 1.75rem; } }
</style>

<div class="wrap">
<p class="eyebrow">qt-panda scanning tunnelling microscope · bench session 29 October 2026</p>
<h1>Oct 29 Scan Audit</h1>
<p>A home-built scanning tunnelling microscope was run for the first time with new firmware, a new sample and a new base plate. Its images came out very differently depending on which direction the tip was scanned. This page explains what we measured, what that suggests, and what is still open.</p>

<div class="banner"><strong>Nothing here is decided.</strong> These are measurements and working hypotheses from one session. The cause of the effects below (a tilted sample, the scanner bending, the tip sitting off-centre, or something else) is not settled, and each idea comes with the test that would decide it.</div>

<h2 style="border:0;padding-top:0;margin-top:28px">In 60 seconds</h2>
<ol class="take">
<li><strong>The recording is sound.</strong> Every scan line arrived with exact timing and correct labels; only one burst of 74 lines was lost, and we know why. <span class="tag t-solid">solid</span></li>
<li><strong>Scanning along Y looks very different from scanning along X.</strong> On the same spot, a few minutes apart, both directions agree: the height rises steeply along Y (0.36–0.85 nm/nm) and is nearly flat along X (−0.21 to +0.06). In 4 of 5 same-spot pairs the middle 90% of Y and X values do not overlap; the separation is 2.6–18 standard deviations. <span class="tag t-solid">solid</span></li>
<li><strong>The bright, noisy look of the Y scans tracks that steepness.</strong> The tip's height control cannot keep up while climbing a steep line, so the signal overshoots on the way up and drops out on the way back. Scan by scan, this error follows the climb: r = __R__ (95% CI __RLO__–__RHI__, __RN__ scans). <span class="tag t-solid">strong</span></li>
<li><strong>There is a stable, repeating pattern in about half the scans:</strong> a smooth dome or dish along each scan line (clear in 9 of 17: 1.9–15.7 nm high, a parabola explains 70–97%), identical going and coming back, line after line. <span class="tag t-solid">solid</span> It could be the sample, or the scanner swinging the tip on a slight arc. <span class="tag t-open">open</span></li>
<li><strong>Why the surface looks steep along Y, and what the dome is, are not known.</strong> The tests that would tell are listed below; most need a flat reference sample and a calibrated scanner. <span class="tag t-open">open</span></li>
</ol>

<details><summary>Words used on this page</summary>
<dl class="gloss" style="margin-top:10px">
<dt>STM</dt><dd>A sharp tip is held about a nanometre above a surface. A tiny electrical current (the tunnelling current) flows across the gap and is extremely sensitive to the gap size.</dd>
<dt>Feedback (height control)</dt><dd>The instrument moves the tip up and down to keep the current constant. The tip height it needs is the "height" image.</dd>
<dt>Scan line, fast and slow axis</dt><dd>The tip sweeps quickly along one direction (the fast axis), steps a little in the other (the slow axis), and repeats. A picture is a stack of lines.</dd>
<dt>Trace and retrace</dt><dd>Each line is swept out (trace) and back (retrace). On a well-behaved instrument both give the same heights.</dd>
<dt>Catch-up error</dt><dd>The difference between the current going out and coming back. It grows when the height control falls behind.</dd>
<dt>Rotated scan, cross-hatch</dt><dd>Ways to change the scan direction: rotate the whole pattern by an angle, or alternate frames with X fast and Y fast.</dd>
<dt>nm/nm</dt><dd>Slope: nanometres of height per nanometre across. Our absolute values rest on calibration constants that have not been checked yet.</dd>
</dl></details>

<h2>How a scan works, and why direction matters on a slope</h2>
<figure class="card"><svg id="diag" viewBox="0 0 960 360" role="img" aria-label="Diagram: scanning along X versus along Y on a surface tilted along Y"></svg>
<figcaption>Left: the tip sweeps along X. On a surface rising toward +Y, each line is nearly level, so the height control keeps up. Middle: the tip sweeps along Y, so every line climbs the full slope in a twentieth of a second. Right: what climbing looks like from the side. Going uphill the tip lags and gets too close (current overshoots); going downhill it lags and pulls too far (current drops out).</figcaption></figure>

<h2>Same spot, both directions: one shared slope</h2>
<p>The clearest test uses scans of the same 50 nm patch taken minutes apart without moving the sample. An X-fast scan measures the X slope along its lines and the Y slope across them; a Y-fast scan does the reverse. If one surface shape is behind both, the two kinds of scan must agree.</p>
<figure class="card chart"><div class="legend"><span><span class="sw" style="background:var(--x)"></span>slope along X</span><span><span class="sw" style="background:var(--y)"></span>slope along Y</span><span>filled: measured along the lines (one value per line)</span><span>outlined: measured across the lines (one value per column, up and down sweeps averaged)</span><span>box: middle 50% · whiskers: middle 90% · line: median · ◆ mean</span></div>
<svg id="c-same" viewBox="0 0 960 320" role="img" aria-label="Distributions of slope along X and Y measured by X-fast and Y-fast scans of the same spot"></svg>
<figcaption>Both kinds of scan see a large Y slope and a small X slope. When Y is measured along the line it comes out 13–34% smaller than when measured across lines on the same spot (0.36 vs 0.42 and 0.55; 0.63 vs 0.85), which is what a lagging height control would do: it under-follows a fast climb. Note: neighbouring lines are not independent, so the n below overstates the evidence; the boxes show spread, not precision.</figcaption></figure>
<div class="tbl"><table><thead><tr><th>scans (time)</th><th>fast axis</th><th>slope along X: mean ± SD (n)</th><th>median [IQR]</th><th>slope along Y: mean ± SD (n)</th><th>median [IQR]</th><th>gap, in SDs</th></tr></thead><tbody id="same-t"></tbody></table></div>

<h2>The error follows the slope, scan by scan</h2>
<div class="two">
<figure class="card chart" style="margin:0"><svg id="c-sd" viewBox="0 0 480 330" role="img" aria-label="Catch-up error against slope, one point per scan"></svg></figure>
<div><p>Each point is one scan frame (hundreds of lines). Across the horizontal axis: how steeply that scan's lines climbed. Up the vertical axis: how much the current going out exceeded the current coming back. Steeper climbs give bigger errors, in both X and Y scans and at every scan angle tried.</p>
<p class="small muted">Thick bars: 95% interval of each scan's mean (resampling blocks of 16 consecutive lines). Thin lines: middle 50% of single lines (spread). Hollow: scans in the first two minutes after the tip was brought in, while it was still settling.</p>
<p class="small">Across the __RN__ settled scans: r = __R__, 95% CI __RLO__–__RHI__ (Fisher interval; scans treated as independent).</p></div>
</div>
<details><summary>Per-scan statistics (n lines, mean ± SD, median and interquartile range)</summary>
<div class="tbl"><table><thead><tr><th>time</th><th>scan</th><th>angle</th><th>lines</th><th>error (nA): mean ± SD</th><th>median [IQR]</th><th>95% CI of mean</th><th>climb (nm/nm): mean ± SD</th><th>median [IQR]</th></tr></thead><tbody id="sd-t"></tbody></table></div></details>

<h2>Explore it in 3D</h2>
<p>The surface is our best estimate from these scans: one tilted plane plus the average fine relief. It is an estimate, not ground truth; no independent reference scan exists. Step through the real scans to see where each one's error sits, or pick any angle to see what the plane predicts.</p>
<div class="explore">
  <div class="card"><div class="legend"><span>error:</span><span>−<span class="ramp"></span>+</span><span>arrows: scan direction</span></div>
    <canvas id="s3d" width="960" height="720" aria-label="Estimated surface with scan errors"></canvas>
    <p class="muted small" style="margin:6px 0 0">Drag to turn. 48 nm square; heights use unchecked calibration constants.</p></div>
  <div class="card ctl">
    <div class="seg" role="group" aria-label="View">
      <button type="button" id="v-lines" aria-pressed="true">All scan lines</button>
      <button type="button" id="v-layer" aria-pressed="false">One real scan's error</button></div>
    <label for="lay"><span class="row"><span>Real scan</span><span class="mono" id="lay-v"></span></span>
      <input id="lay" type="range" min="0" max="0" step="1" value="0"></label>
    <label for="ang"><span class="row"><span>Try a scan angle</span><span class="mono" id="ang-v"></span></span>
      <input id="ang" type="range" min="0" max="359" step="1" value="90"></label>
    <div class="readout" id="info"></div>
    <label class="toggle" for="relief"><input id="relief" type="checkbox"> Add the average fine relief (weakly reproducible)</label>
    <label for="ex"><span class="row"><span>Height exaggeration</span><span class="mono" id="ex-v"></span></span>
      <input id="ex" type="range" min="0.25" max="4" step="0.25" value="1"></label>
  </div>
</div>

<h2>The stable pattern: a dome or dish along every line</h2>
<p>Averaging each scan's lines (after removing each line's overall height) leaves a smooth profile along the line. It is the same going out and coming back, and the same from one line to the next. In most scans a simple curve (a parabola) describes 70–97% of it. Over the eight minutes it switched between a dome, a dish and nearly flat.</p>
<div class="mini" id="mini"></div>
<p class="small muted">Each panel: average height along the scan line over 256 lines, in scan direction, tilt removed (dark line); shaded band: middle 50% of single lines. Peak-to-peak in nm and the share explained by a parabola. Clear dome or dish (at least 1.5 nm and 70% parabolic): 9 of 17. Order: time.</p>
<p>A scanner that swings the tip on a slight arc (bow) draws exactly this kind of curve into every line, but a fixed bow would not flip between dome and dish every couple of minutes. A real curved surface drifting under the tip could flip, but rarely looks this close to a perfect parabola. <strong>Open.</strong></p>

<h2>Open questions and how to settle them</h2>
<div class="tbl"><table><thead><tr><th>Idea</th><th>For it</th><th>Against it</th><th>Test that decides</th></tr></thead><tbody>
<tr><td><strong>The sample sits tilted</strong> (e.g. the new base plate)</td><td>Slope behaves like one tilted plane at every scan angle; both scan directions agree</td><td>Older days, on other samples and plates, show the slope along the same Y axis, with its sign flipping</td><td>Turn the sample 90° on its holder: a sample tilt moves to X</td></tr>
<tr><td><strong>The tip is off the scanner's bending axis</strong></td><td>Would tie the slope to the scanner's Y axis on every day</td><td>A fixed offset would keep the same sign; ours flips between days</td><td>Turn the tip 180°: an off-axis tip flips the sign; photograph it from two sides</td></tr>
<tr><td><strong>The scanner bows</strong> (tip on an arc)</td><td>The along-line dome/dish is close to a perfect parabola and identical both ways</td><td>The shape flips between dome and dish within minutes</td><td>Scan a known-flat reference (a graphite terrace): bow still draws the curve</td></tr>
<tr><td><strong>Effects that build up over time on the slow axis</strong> (drift, creep)</td><td>On older days Y was always the slow axis</td><td>Scans with Y as the fast axis today still show the Y slope</td><td>Alternate X-fast and Y-fast scans of one spot several times</td></tr>
<tr><td><strong>Scan signal leaking into the current</strong></td><td>One Y-fast scan in air (no tip–surface current possible) was 11× noisier</td><td>Only one such comparison, while noise was changing anyway</td><td>Alternate X-fast and Y-fast scans in air, several times</td></tr>
</tbody></table></div>
<p>The catch-up explanation itself has a direct test that needs no new sample: on one spot, alternate sweeps at 5, 10 and 20 lines per second without re-approaching. If the error comes from the height control lagging on a slope, halving the speed halves it.</p>

<h2>What would make the next session decisive</h2>
<ol>
<li><strong>Mechanical standards for the scanner and its holder:</strong> sample plane square to the scanner within about 1–2°, a mount that seats the same way every time, the tip straight and on the scanner's axis, and a stiff tip-to-sample path (first resonance well above today's 159 Hz).</li>
<li><strong>Characterise the scanner on a flat graphite sample:</strong> bow, X/Y-to-height crosstalk, and the calibration of all three axes (graphite's 0.246 nm atom spacing and 0.335 nm step height).</li>
<li><strong>Run the decisive scans:</strong> 0° and 90° on one spot at the start and after a re-approach, a rotation every 30°, the speed alternation, and the air test.</li>
<li><strong>Then look at fine surface shape</strong>, with the height control tuned so going and coming back agree.</li>
</ol>

<h2>Appendix</h2>
<details><summary>Recording audit: every scan file of the day</summary>
<p class="small">Checked against the instrument's own settings report: line sequence, timing (expected 9,728 ticks per line, 10.28 lines per second), frame structure and labels. No timing errors, no corrupted lines, no label mismatches.</p>
<div class="tbl"><table><thead><tr><th>file</th><th>scan type</th><th>mode</th><th>lines</th><th>sweeps</th><th>ticks/line</th><th>lines lost</th><th>settings report</th></tr></thead><tbody id="hdr"></tbody></table></div>
<p class="small muted">CC: constant current (height control on). CH: constant height (control off, tip in air).</p></details>
<details><summary>Software and firmware issues found</summary>
<ul class="small">
<li><strong>Fixed:</strong> line-by-line levelling worked across, instead of along, the scan lines of Y-fast frames (replay and live view).</li>
<li><strong>Fixed:</strong> the replay bundle missed three modules and an import path; the replay player crashed on notes containing braces.</li>
<li><strong>Open, firmware:</strong> an approach is accepted in the middle of a scan; a motor move during a scan blocks the line output (the 74 lost lines).</li>
<li><strong>Open, PC:</strong> the first scan after a firmware update lost its settings report without warning.</li>
<li><strong>Display gap:</strong> rotated scans are shown in scan axes, not sample axes.</li>
</ul></details>
<details><summary>How the numbers were made</summary>
<p class="small">All values come from the recorded lines: per line, the catch-up error (mean current out minus back) and the height slope along the line; per scan, means with 95% intervals from resampling blocks of 16 consecutive lines. Box plots: box from the 25th to the 75th percentile, whiskers from the 5th to the 95th, median line, mean marked. SD describes spread between lines; the interval describes how well the mean is known. Lines in one scan are not independent (neighbours share drift and loop state), so statements use whole scans as the unit where it matters, and correlation intervals treat scans as independent. Directions are angles in sample axes from +X toward +Y. Slopes and heights use the nominal calibration constants (height 3 nm/V, lateral 5 nm/V), which have not been verified. Scripts: <span class="mono">software/pc/qtpanda/analysis/oct29/</span>. Deeper technical pages: Slope Catch-up and Error Layers.</p></details>
</div>
<div class="tip" id="tip"></div>

<script>
const D = __DATA__;
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const NS = "http://www.w3.org/2000/svg", tip = document.getElementById("tip"), rad = d => d * Math.PI / 180, deg = r => r * 180 / Math.PI;
const wrap = a => ((a % 360) + 360) % 360, sgn = v => (v >= 0 ? "+" : "") + v;
function el(t, a, p) { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; }
function tx(p, x, y, s, o) { const e = el("text", Object.assign({x, y, fill: css("--muted"), "font-size": 12, "font-family": css("--body")}, o || {}), p); e.textContent = s; return e; }
function hov(n, t) { n.addEventListener("mousemove", e => { tip.textContent = t; tip.style.opacity = 1; tip.style.left = Math.min(e.clientX + 12, innerWidth - 310) + "px"; tip.style.top = (e.clientY + 12) + "px"; }); n.addEventListener("mouseleave", () => tip.style.opacity = 0); }
function hex(c) { c = c.replace("#", ""); if (c.length === 3) c = c.split("").map(x => x + x).join(""); return [0, 2, 4].map(i => parseInt(c.slice(i, i + 2), 16)); }
function mix(a, b, t) { return a.map((v, i) => Math.round(v + (b[i] - v) * t)); }
function div(v, s) { if (v === null || !isFinite(v)) return null; const t = Math.max(-1, Math.min(1, v / s)), m = hex(css("--mid")); return t >= 0 ? mix(m, hex(css("--y")), t) : mix(m, hex(css("--x")), -t); }

// ------------------------------------------------------------- least squares (plane and cosine fits)
function lsq(rows, ys) { const n = rows[0].length, A = Array.from({length: n}, () => Array(n).fill(0)), b = Array(n).fill(0);
  rows.forEach((r, i) => { for (let a = 0; a < n; a++) { b[a] += r[a] * ys[i]; for (let c = 0; c < n; c++) A[a][c] += r[a] * r[c]; } });
  for (let i = 0; i < n; i++) { let p = i; for (let k = i + 1; k < n; k++) if (Math.abs(A[k][i]) > Math.abs(A[p][i])) p = k; [A[i], A[p]] = [A[p], A[i]]; [b[i], b[p]] = [b[p], b[i]];
    for (let k = i + 1; k < n; k++) { const f = A[k][i] / A[i][i]; for (let c = i; c < n; c++) A[k][c] -= f * A[i][c]; b[k] -= f * b[i]; } }
  const x = Array(n).fill(0); for (let i = n - 1; i >= 0; i--) { let s = b[i]; for (let c = i + 1; c < n; c++) s -= A[i][c] * x[c]; x[i] = s / A[i][i]; } return x; }
const SET = D.frames.filter(f => !f.settling);
const [HX, HY] = lsq(SET.map(f => [Math.cos(rad(f.theta)), Math.sin(rad(f.theta))]), SET.map(f => f.h));
const mH = SET.reduce((a, f) => a + f.h, 0) / SET.length, mD = SET.reduce((a, f) => a + f.d, 0) / SET.length;
let sxy = 0, sxx = 0, syy = 0; SET.forEach(f => { sxy += (f.h - mH) * (f.d - mD); sxx += (f.h - mH) ** 2; syy += (f.d - mD) ** 2; });
const K = sxy / sxx, B0 = mD - K * mH, RR = sxy / Math.sqrt(sxx * syy), UP = wrap(deg(Math.atan2(HY, HX)));
const slope = a => HX * Math.cos(rad(a)) + HY * Math.sin(rad(a));

// ------------------------------------------------------------- diagram
function diagram() {
  const svg = document.getElementById("diag"); svg.replaceChildren();
  const panel = (x0, fastX, title) => {
    const s = 220, y0 = 70;
    const grad = el("linearGradient", {id: "g" + x0, x1: 0, y1: 1, x2: 0, y2: 0}, el("defs", {}, svg));
    el("stop", {offset: 0, "stop-color": css("--mid")}, grad); el("stop", {offset: 1, "stop-color": css("--shade")}, grad);
    el("rect", {x: x0, y: y0, width: s, height: s, fill: `url(#g${x0})`, stroke: css("--rule"), rx: 4}, svg);
    for (let k = 0; k < 7; k++) { const c = 18 + k * 31;
      if (fastX) { el("path", {d: `M${x0 + 14} ${y0 + s - c} H${x0 + s - 14}`, stroke: css("--fg"), "stroke-width": 2, fill: "none", "marker-end": "url(#arr)"}, svg); }
      else { el("path", {d: `M${x0 + c} ${y0 + s - 14} V${y0 + 14}`, stroke: css("--fg"), "stroke-width": 2, fill: "none", "marker-end": "url(#arr)"}, svg); } }
    tx(svg, x0 + s / 2, y0 - 34, title, {"text-anchor": "middle", fill: css("--fg"), "font-weight": 600, "font-size": 15});
    tx(svg, x0 + s / 2, y0 - 14, fastX ? "each line nearly level: easy" : "each line climbs the slope: hard", {"text-anchor": "middle"});
    tx(svg, x0 + s + 8, y0 + 14, "high", {}); tx(svg, x0 + s + 8, y0 + s, "low", {});
    tx(svg, x0, y0 + s + 22, "X →", {"font-family": css("--mono")}); tx(svg, x0 - 26, y0 + 8, "↑ Y", {"font-family": css("--mono")});
  };
  const defs = el("defs", {}, svg), mk = el("marker", {id: "arr", viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse"}, defs);
  el("path", {d: "M0 0 L10 5 L0 10 z", fill: css("--fg")}, mk);
  panel(40, true, "Scan along X (fast)"); panel(340, false, "Scan along Y (fast)");
  // side view
  const x0 = 650, y0 = 290, w = 280;
  el("path", {d: `M${x0} ${y0} L${x0 + w} ${y0 - 150} L${x0 + w} ${y0 + 10} L${x0} ${y0 + 10} Z`, fill: css("--mid"), stroke: css("--shade")}, svg);
  el("path", {d: `M${x0 + 10} ${y0 - 26} Q ${x0 + 140} ${y0 - 70} ${x0 + w - 10} ${y0 - 160}`, stroke: css("--y"), "stroke-width": 3, fill: "none", "stroke-dasharray": "7 5"}, svg);
  el("path", {d: `M${x0 + 10} ${y0 - 26} Q ${x0 + 140} ${y0 - 120} ${x0 + w - 10} ${y0 - 200}`, stroke: css("--x"), "stroke-width": 3, fill: "none", "stroke-dasharray": "7 5"}, svg);
  tx(svg, x0, 66, "Side view of one Y line", {fill: css("--fg"), "font-weight": 600, "font-size": 15});
  tx(svg, x0, 88, "orange: tip path going uphill, lags low: too close", {}); tx(svg, x0, 106, "blue: tip path coming back, lags high: too far", {});
  tx(svg, x0 + w / 2, y0 + 34, "surface rising along Y", {"text-anchor": "middle"});
}

// ------------------------------------------------------------- same-spot bars
function same() {
  const svg = document.getElementById("c-same"); svg.replaceChildren(); const W = 960, H = 320, m = {l: 64, r: 16, t: 16, b: 56};
  const vals = D.same.flatMap(p => [...p.X_dist.q, ...p.Y_dist.q]), lo = Math.min(0, ...vals) - .05, hi = Math.max(...vals) + .05;
  const sy = v => H - m.b - (v - lo) / (hi - lo) * (H - m.t - m.b), gw = (W - m.l - m.r) / D.same.length;
  for (let v = Math.ceil(lo * 5) / 5; v <= hi + 1e-9; v += .2) { el("line", {x1: m.l, x2: W - m.r, y1: sy(v), y2: sy(v), stroke: Math.abs(v) < 1e-9 ? css("--muted") : css("--rule")}, svg); tx(svg, m.l - 8, sy(v) + 4, v.toFixed(1), {"text-anchor": "end", "font-family": css("--mono"), "font-size": 11}); }
  tx(svg, 16, (m.t + H - m.b) / 2, "slope (nm/nm)", {"text-anchor": "middle", transform: `rotate(-90 16 ${(m.t + H - m.b) / 2})`});
  D.same.forEach((p, k) => { const cx = m.l + gw * (k + .5), bw = Math.min(40, gw / 4);
    [["X", p.X_dist, css("--x"), -1], ["Y", p.Y_dist, css("--y"), 1]].forEach(([ax, s, col, side]) => { const fast = ax === p.fast, x = cx + side * (bw / 2 + 6), q = s.q;
      el("line", {x1: x, x2: x, y1: sy(q[0]), y2: sy(q[4]), stroke: col, "stroke-width": 2}, svg);
      [q[0], q[4]].forEach(v => el("line", {x1: x - bw / 4, x2: x + bw / 4, y1: sy(v), y2: sy(v), stroke: col, "stroke-width": 2}, svg));
      el("rect", {x: x - bw / 2, y: sy(q[3]), width: bw, height: Math.max(1.5, sy(q[1]) - sy(q[3])), rx: 2, fill: fast ? col : css("--panel"), stroke: col, "stroke-width": 2.5}, svg);
      el("line", {x1: x - bw / 2, x2: x + bw / 2, y1: sy(q[2]), y2: sy(q[2]), stroke: fast ? css("--panel") : col, "stroke-width": 2.5}, svg);
      el("path", {d: `M${x} ${sy(s.mean) - 5} l5 5 l-5 5 l-5 -5 z`, fill: css("--fg"), stroke: css("--panel"), "stroke-width": 1}, svg);
      hov(el("rect", {x: x - bw / 2 - 4, y: m.t, width: bw + 8, height: H - m.b - m.t, fill: "transparent"}, svg),
        `${p.pair} (${p.fast}-fast, ${p.t}), slope along ${ax}, measured ${fast ? "along lines" : "across lines"}: mean ${s.mean.toFixed(3)} ± ${s.sd.toFixed(3)} SD, n = ${s.n}; median ${q[2].toFixed(3)}, middle 50% ${q[1].toFixed(3)}..${q[3].toFixed(3)}, middle 90% ${q[0].toFixed(3)}..${q[4].toFixed(3)}`); });
    tx(svg, cx, H - m.b + 20, `${p.pair}`, {"text-anchor": "middle", fill: css("--fg"), "font-family": css("--mono"), "font-size": 12});
    tx(svg, cx, H - m.b + 38, `${p.fast}-fast · ${p.t}`, {"text-anchor": "middle", "font-size": 12}); });
  const f3 = v => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(3);
  document.getElementById("same-t").innerHTML = D.same.map(p => { const X = p.X_dist, Y = p.Y_dist, gap = (Y.mean - Math.abs(X.mean)) / Math.sqrt((X.sd ** 2 + Y.sd ** 2) / 2);
    return `<tr><td class="mono">${p.pair} (${p.t})</td><td>${p.fast}</td><td class="num">${f3(X.mean)} ± ${X.sd.toFixed(3)} (${X.n})</td><td class="num">${f3(X.q[2])} [${f3(X.q[1])}, ${f3(X.q[3])}]</td>` +
      `<td class="num">${f3(Y.mean)} ± ${Y.sd.toFixed(3)} (${Y.n})</td><td class="num">${f3(Y.q[2])} [${f3(Y.q[1])}, ${f3(Y.q[3])}]</td><td class="num">${gap.toFixed(1)}</td></tr>`; }).join("");
}

// ------------------------------------------------------------- error vs slope
function sd() {
  const svg = document.getElementById("c-sd"); svg.replaceChildren(); const W = 480, H = 330, m = {l: 54, r: 12, t: 12, b: 44};
  const xs = D.frames.flatMap(f => [f.hq[1], f.hq[3]]), ys = D.frames.flatMap(f => [f.dq[1], f.dq[3]]);
  const xd = [Math.min(...xs) - .04, Math.max(...xs) + .04], yd = [Math.min(...ys) - 4, Math.max(...ys) + 4];
  const sx = v => m.l + (v - xd[0]) / (xd[1] - xd[0]) * (W - m.l - m.r), sy = v => H - m.b - (v - yd[0]) / (yd[1] - yd[0]) * (H - m.t - m.b);
  for (let v = Math.ceil(yd[0] / 10) * 10; v <= yd[1]; v += 10) { el("line", {x1: m.l, x2: W - m.r, y1: sy(v), y2: sy(v), stroke: v === 0 ? css("--muted") : css("--rule")}, svg); tx(svg, m.l - 6, sy(v) + 4, v, {"text-anchor": "end", "font-family": css("--mono"), "font-size": 11}); }
  for (let v = Math.ceil(xd[0] * 5) / 5; v <= xd[1]; v += .2) tx(svg, sx(v), H - m.b + 16, v.toFixed(1), {"text-anchor": "middle", "font-family": css("--mono"), "font-size": 11});
  tx(svg, (m.l + W - m.r) / 2, H - 6, "how steeply the scan lines climbed (nm/nm)", {"text-anchor": "middle"});
  tx(svg, 14, (m.t + H - m.b) / 2, "catch-up error (nA)", {"text-anchor": "middle", transform: `rotate(-90 14 ${(m.t + H - m.b) / 2})`});
  el("line", {x1: sx(xd[0]), x2: sx(xd[1]), y1: sy(B0 + K * xd[0]), y2: sy(B0 + K * xd[1]), stroke: css("--accent"), "stroke-dasharray": "5 4", "stroke-width": 1.5}, svg);
  D.frames.forEach(f => { const col = /Y-fast/.test(f.what) || f.theta === 90 ? css("--y") : css("--x");
    el("line", {x1: sx(f.h), x2: sx(f.h), y1: sy(f.dq[1]), y2: sy(f.dq[3]), stroke: col, "stroke-width": 1, "stroke-opacity": .55}, svg);
    el("line", {x1: sx(f.hq[1]), x2: sx(f.hq[3]), y1: sy(f.d), y2: sy(f.d), stroke: col, "stroke-width": 1, "stroke-opacity": .55}, svg);
    el("line", {x1: sx(f.h), x2: sx(f.h), y1: sy(f.dci[0]), y2: sy(f.dci[1]), stroke: col, "stroke-width": 3.5}, svg);
    el("line", {x1: sx(f.hci[0]), x2: sx(f.hci[1]), y1: sy(f.d), y2: sy(f.d), stroke: col, "stroke-width": 3.5}, svg);
    el("circle", {cx: sx(f.h), cy: sy(f.d), r: 5.5, fill: f.settling ? css("--panel") : col, stroke: col, "stroke-width": 2}, svg);
    hov(el("circle", {cx: sx(f.h), cy: sy(f.d), r: 12, fill: "transparent"}, svg), `${f.t} ${f.what} (angle ${f.theta}°), ${f.lines} lines: climb ${f.h.toFixed(3)} ± ${f.hsd.toFixed(3)} SD; error ${f.d.toFixed(1)} ± ${f.dsd.toFixed(1)} SD nA, mean's 95% CI ${f.dci[0].toFixed(1)}..${f.dci[1].toFixed(1)}${f.settling ? " (settling)" : ""}`); });
  tx(svg, W - m.r - 4, m.t + 14, `r = ${D.rstats.r.toFixed(2)} [${D.rstats.lo.toFixed(2)}, ${D.rstats.hi.toFixed(2)}], ${D.rstats.n} scans`, {"text-anchor": "end", fill: css("--fg")});
  const p2 = v => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(2), p3 = v => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(3);
  document.getElementById("sd-t").innerHTML = D.frames.map(f => `<tr${f.settling ? ' class="muted"' : ""}><td>${f.t}</td><td>${f.what}${f.settling ? " (settling)" : ""}</td><td class="num">${f.theta}°</td><td class="num">${f.lines}</td>` +
    `<td class="num">${p2(f.d)} ± ${f.dsd.toFixed(2)}</td><td class="num">${p2(f.dq[2])} [${p2(f.dq[1])}, ${p2(f.dq[3])}]</td><td class="num">${p2(f.dci[0])} .. ${p2(f.dci[1])}</td>` +
    `<td class="num">${p3(f.h)} ± ${f.hsd.toFixed(3)}</td><td class="num">${p3(f.hq[2])} [${p3(f.hq[1])}, ${p3(f.hq[3])}]</td></tr>`).join("");
  tx(svg, m.l + 6, m.t + 14, "blue: X-direction scans · orange: Y-direction", {"font-size": 11});
}

// ------------------------------------------------------------- 3D explorer
const cv = document.getElementById("s3d"), g = cv.getContext("2d"); let az = rad(-35), elv = rad(34), view = "lines";
const N = D.grid.n, HW = D.grid.half_nm, ST = 2 * HW / (N - 1);
function proj(x, y, z, W, H, s) { const ca = Math.cos(az), sa = Math.sin(az), ce = Math.cos(elv), se = Math.sin(elv); const X = x * ca - y * sa, Y = x * sa + y * ca; return [W / 2 + X * s, H * .57 - (Y * se + z * ce) * s, Y * ce - z * se]; }
function scaleOf(map) { const v = map.flat().filter(x => x !== null).map(Math.abs).sort((a, b) => a - b); return v.length ? Math.max(v[Math.floor(v.length * .95)], 1e-6) : 1; }
function draw3d() {
  const W = cv.width, H = cv.height, s = W / 88, ex = +document.getElementById("ex").value, Hm = document.getElementById("relief").checked ? D.morph : D.plane;
  const lay = D.layers[+document.getElementById("lay").value], ov = view === "layer" ? lay.E_map : null, sc = ov ? scaleOf(ov) : 1, shade = hex(css("--shade")), base = hex(css("--mid"));
  g.clearRect(0, 0, W, H); const hz = (i, j) => (Hm[j][i] || 0) * ex, X = i => -HW + i * ST, Y = j => -HW + j * ST, st = 2, quads = [];
  for (let j = 0; j < N - st; j += st) for (let i = 0; i < N - st; i += st) {
    const P = [[i, j], [i + st, j], [i + st, j + st], [i, j + st]].map(([a, b]) => proj(X(a), Y(b), hz(a, b), W, H, s));
    const lx = (hz(i + st, j) - hz(i, j)) / (st * ST), ly = (hz(i, j + st) - hz(i, j)) / (st * ST), light = Math.max(0, Math.min(1, .55 + .35 * (-lx * .7 + ly * .7)));
    let col = ov ? div(ov[j + 1][i + 1], sc) : null; col = col ? mix(col, shade, (1 - light) * .3) : mix(base, shade, 1 - light);
    quads.push({P, z: P.reduce((a, p) => a + p[2], 0) / 4, col}); }
  quads.sort((a, b) => b.z - a.z).forEach(q => { g.beginPath(); q.P.forEach((p, k) => k ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.fillStyle = `rgb(${q.col})`; g.fill(); g.strokeStyle = `rgba(${q.col},.9)`; g.stroke(); });
  const hAt = (x, y) => { const i = Math.round((x + HW) / ST), j = Math.round((y + HW) / ST); return (Hm[Math.max(0, Math.min(N - 1, j))][Math.max(0, Math.min(N - 1, i))] || 0) * ex + .8; };
  const line = (phi, off, len, col, w, dash) => { const p = rad(phi), dx = Math.cos(p), dy = Math.sin(p), nx = -dy, ny = dx;
    const ax = nx * off - dx * len, ay = ny * off - dy * len, bx = nx * off + dx * len, by = ny * off + dy * len;
    const a = proj(ax, ay, hAt(ax, ay), W, H, s), b = proj(bx, by, hAt(bx, by), W, H, s);
    g.setLineDash(dash || []); g.strokeStyle = col; g.lineWidth = w; g.lineCap = "round"; g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke(); g.setLineDash([]); return b; };
  if (view === "lines") { const maxd = Math.max(...D.frames.map(f => Math.abs(f.d))), seen = {};
    SET.forEach(f => { const b = line(f.theta, 0, 22, f.d >= 0 ? css("--y") : css("--x"), 2 + 9 * Math.abs(f.d) / maxd);
      if (!seen[f.theta]) { seen[f.theta] = 1; g.fillStyle = css("--fg"); g.font = "18px " + css("--mono"); g.fillText(f.theta + "°", b[0] + 8, b[1] + 6); } }); }
  else { [-14, 0, 14].forEach(o => { const b = line(lay.phi, o, 12, css("--fg"), 2.5); }); }
  line(+document.getElementById("ang").value, 0, 23, css("--accent"), 3, [10, 8]);
  const o = proj(-HW, -HW, hz(0, 0), W, H, s);
  [["+X", N - 1, 0], ["+Y", 0, N - 1]].forEach(([n, i, j]) => { const q = proj(X(i), Y(j), hz(i, j), W, H, s); g.strokeStyle = css("--muted"); g.lineWidth = 2; g.beginPath(); g.moveTo(o[0], o[1]); g.lineTo(q[0], q[1]); g.stroke(); g.fillStyle = css("--fg"); g.font = "600 20px " + css("--mono"); g.fillText(n, q[0] + 6, q[1] + 6); });
}
let drag = null;
cv.addEventListener("pointerdown", e => { drag = [e.clientX, e.clientY, az, elv]; cv.setPointerCapture(e.pointerId); });
cv.addEventListener("pointermove", e => { if (!drag) return; az = drag[2] + (e.clientX - drag[0]) * .01; elv = Math.max(rad(8), Math.min(rad(85), drag[3] + (e.clientY - drag[1]) * .01)); draw3d(); });
cv.addEventListener("pointerup", () => drag = null);
function explorer() {
  const lay = D.layers[+document.getElementById("lay").value], a = +document.getElementById("ang").value, sl = slope(a);
  document.getElementById("lay-v").textContent = `${lay.n} · ${lay.T ? "Y-fast" : "rotated " + lay.rot + "°"} · ${lay.dir}`;
  document.getElementById("ang-v").textContent = a + "°"; document.getElementById("ex-v").textContent = document.getElementById("ex").value + "×";
  document.getElementById("info").innerHTML = (view === "layer"
    ? `scan ${lay.n}: lines run at ${lay.phi}°<br>average climb ${sgn(lay.g.toFixed(2))} nm/nm, average error ${sgn(lay.E.toFixed(1))} nA<br>pixel match, error vs its own climb: ${lay.r_own.toFixed(2)} (chance ${lay.r_null.toFixed(2)})<br>`
    : `all settled scans: line colour = error, width = size<br>`) +
    `<br>plane fit: uphill toward ${UP.toFixed(0)}°<br>at ${a}°: climb ${sgn(sl.toFixed(2))} nm/nm → predicted error ${sgn((B0 + K * sl).toFixed(1))} nA`;
  draw3d();
}

// ------------------------------------------------------------- along-line profiles
function minis() {
  const box = document.getElementById("mini"); box.replaceChildren();
  D.profiles.forEach(p => { const c = document.createElement("div"); c.className = "card";
    const kind = p.para < .5 || p.pp < 1.2 ? "nearly flat / irregular" : p.curv < 0 ? "dome" : "dish";
    c.innerHTML = `<h4>${p.n} · ${p.time}</h4><div class="sub">${p.T ? "Y-fast" : p.rot ? "rotated " + p.rot + "°" : "X-fast"} · ${p.dir} · ${kind}</div>`;
    const W = 160, H = 70, svg = el("svg", {viewBox: `0 0 ${W} ${H + 14}`}, c), v = p.prof, lo = Math.min(...v, ...p.b25), hi = Math.max(...v, ...p.b75), r = Math.max(hi - lo, .5);
    const sy = y => 6 + (1 - (y - (lo + hi) / 2 + r / 2) / r) * (H - 12), sx = i => 4 + i / (v.length - 1) * (W - 8);
    el("path", {d: p.b75.map((y, i) => (i ? "L" : "M") + sx(i) + " " + sy(y)).join("") + p.b25.map((y, i) => "L" + sx(p.b25.length - 1 - i) + " " + sy(p.b25[p.b25.length - 1 - i])).join("") + "Z", fill: css("--mid")}, svg);
    el("line", {x1: 4, x2: W - 4, y1: sy((lo + hi) / 2), y2: sy((lo + hi) / 2), stroke: css("--rule")}, svg);
    el("path", {d: v.map((y, i) => (i ? "L" : "M") + sx(i) + " " + sy(y)).join(""), fill: "none", stroke: css("--fg"), "stroke-width": 2}, svg);
    tx(svg, 4, H + 12, `${p.pp.toFixed(1)} nm · curve fit ${Math.round(p.para * 100)}%`, {"font-size": 10, "font-family": css("--mono")});
    box.appendChild(c); });
}

// ------------------------------------------------------------- appendix table
document.getElementById("hdr").innerHTML = D.headers.map(h => `<tr><td class="mono">${h.file}</td><td>${h.type}</td><td>${h.mode}</td><td class="num">${h.lines}</td><td class="num">${h.sweeps}</td><td class="num">${h.ticks}</td><td class="num">${h.lost || "—"}</td><td>${h.cfg ? "yes" : "missing"}</td></tr>`).join("");

// ------------------------------------------------------------- wiring
const lay = document.getElementById("lay"); lay.max = D.layers.length - 1;
["lay", "ang", "ex", "relief"].forEach(id => document.getElementById(id).addEventListener("input", explorer));
[["v-lines", "lines"], ["v-layer", "layer"]].forEach(([id, v]) => document.getElementById(id).addEventListener("click", () => { view = v; document.querySelectorAll(".seg button").forEach(b => b.setAttribute("aria-pressed", String(b.id === id))); explorer(); }));
function all() { diagram(); same(); sd(); explorer(); minis(); }
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", all);
new MutationObserver(all).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
all();
</script>
"""
