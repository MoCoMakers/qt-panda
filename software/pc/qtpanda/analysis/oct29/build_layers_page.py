"""Build the shareable 'Error Layers' page from out/morph_layers.json (morph_layers.py).

    python morph_layers.py && python build_layers_page.py
        ->  docs/reviews/2026-10-30-slope-catchup/layers.html

A 3D consensus surface in sample axes (fitted plane + mean relief of the settled sweeps), with
every real settled sweep as a layer at its real scan angle: its measured catch-up error map draped
on the surface, the error the consensus slope predicts, and the sweep's own slope along its trace.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", ".."))
DEST = os.path.join(REPO, "docs", "reviews", "2026-10-30-slope-catchup")
M = json.load(open(os.path.join(HERE, "out", "morph_layers.json")))

lay = M["layers"]
own = sorted(L["r_own"] for L in lay)
nul = sorted(L["r_null"] for L in lay)
con = sorted(L["r_cons"] for L in lay)
rel = sorted(L["r_relief_vs_rest"] for L in lay)
fmt = lambda v: f"{v:+.2f}"

html = f"""<title>Error Layers</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@500;700&family=Public+Sans:wght@400;600&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: one working view (3D surface + layer controls + three maps), then the evidence and its limits. */
:root {{
  --bg: #f4f6f7; --panel: #ffffff; --fg: #15202a; --muted: #5a6876; --rule: #d3dbe1;
  --accent: #6a4fb3; --neg: #1f78a8; --pos: #d0661c; --mid: #e4e9ed; --shade: #9aa8b3;
  --display: "Archivo", "Helvetica Neue", Arial, sans-serif;
  --body: "Public Sans", "Segoe UI", Roboto, sans-serif;
  --mono: "JetBrains Mono", Consolas, "Courier New", monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #10161b; --panel: #172027; --fg: #e2e8ed; --muted: #97a6b2; --rule: #2a3741;
  --accent: #b39cf0; --neg: #5fb4e0; --pos: #f2a061; --mid: #2a3640; --shade: #56656f; color-scheme: dark }} }}
:root[data-theme="dark"] {{
  --bg: #10161b; --panel: #172027; --fg: #e2e8ed; --muted: #97a6b2; --rule: #2a3741;
  --accent: #b39cf0; --neg: #5fb4e0; --pos: #f2a061; --mid: #2a3640; --shade: #56656f; color-scheme: dark }}
body {{ background: var(--bg); color: var(--fg); font: 16px/1.6 var(--body); }}
.wrap {{ max-width: 1120px; margin: 0 auto; padding-block: 32px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }}
h1, h2, h3 {{ font-family: var(--display); text-wrap: balance; line-height: 1.2; }}
h1 {{ font-size: 2rem; margin: 4px 0 8px; }}
h2 {{ font-size: 1.25rem; margin: 40px 0 8px; padding-top: 14px; border-top: 1px solid var(--rule); }}
p {{ max-width: 74ch; }}
.eyebrow {{ font: 600 .72rem/1 var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }}
.mono {{ font-family: var(--mono); font-size: .86em; }}
.muted {{ color: var(--muted); }} .small {{ font-size: .86rem; }}
.card {{ background: var(--panel); border: 1px solid var(--rule); border-radius: 8px; padding: 14px 16px; min-width: 0; }}
.work {{ display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr); gap: 16px; align-items: start; margin-top: 14px; }}
canvas#s3d {{ width: 100%; aspect-ratio: 4 / 3; display: block; touch-action: none; cursor: grab; border-radius: 6px; }}
.ctl {{ display: grid; gap: 12px; }}
.ctl label {{ display: grid; gap: 4px; font-size: .9rem; }}
.row {{ display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }}
input[type=range] {{ width: 100%; accent-color: var(--accent); }}
.seg {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.seg button {{ font: 600 .8rem/1 var(--body); padding: 7px 10px; border-radius: 6px; border: 1px solid var(--rule); background: var(--bg); color: var(--fg); cursor: pointer; }}
.seg button[aria-pressed="true"] {{ background: var(--fg); color: var(--bg); border-color: var(--fg); }}
.toggle {{ display: flex; gap: 8px; align-items: center; font-size: .9rem; }}
.layer {{ font: .86rem/1.55 var(--mono); background: var(--bg); border: 1px solid var(--rule); border-radius: 6px; padding: 10px 12px; font-variant-numeric: tabular-nums; }}
.layer strong {{ font-family: var(--body); }}
.maps {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }}
.maps figure {{ margin: 0; }}
.maps canvas {{ width: 100%; aspect-ratio: 1; display: block; border-radius: 4px; border: 1px solid var(--rule); image-rendering: pixelated; }}
.maps figcaption {{ font-size: .76rem; color: var(--muted); line-height: 1.35; margin-top: 4px; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 12px; font-size: .8rem; color: var(--muted); }}
.ramp {{ display: inline-block; width: 90px; height: 8px; border-radius: 2px; vertical-align: 0; margin: 0 6px; background: linear-gradient(90deg, var(--neg), var(--mid), var(--pos)); }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }} .two > * {{ min-width: 0; }}
.chart svg {{ width: 100%; height: auto; display: block; }}
.tip {{ position: fixed; pointer-events: none; background: var(--fg); color: var(--bg); font: 12px/1.45 var(--mono); padding: 6px 8px; border-radius: 4px; opacity: 0; z-index: 5; max-width: 300px; }}
ul.notes li {{ margin: 6px 0; max-width: 74ch; }}
:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
@media (max-width: 760px) {{ .work, .two {{ grid-template-columns: 1fr; }} h1 {{ font-size: 1.65rem; }} }}
</style>

<div class="wrap">
<p class="eyebrow">qt-panda · bench 2026-10-29 · 19:41–19:50 · 17 settled sweeps · constant current, −6.96 mV, 500 pA</p>
<h1>Error Layers</h1>
<p>The surface below is the best available estimate of the real morphology. There is no independent reference scan of this sample, so it is built from the scans themselves: the plane fitted across all scan angles, plus the average local relief of all 17 sweeps, each turned into sample axes by its real scan angle. Each layer is one real sweep at its real angle. Its catch-up error (trace current − retrace current at each pixel) is draped on the surface. Step through the layers and compare the error with the slope along that sweep's trace direction (the arrows).</p>

<div class="work">
  <div class="card">
    <div class="legend" style="margin-bottom:6px"><span>error, trace − retrace:</span><span>−<span class="ramp"></span>+ nA</span><span>arrows: trace direction</span></div>
    <canvas id="s3d" width="960" height="720" aria-label="Consensus surface with the selected sweep's error draped on it"></canvas>
    <p class="muted small" style="margin:6px 0 0">Drag to turn. 48 nm square, sample axes. Heights with the nominal calibrations (unverified).</p>
  </div>
  <div class="card ctl">
    <label for="lay"><span class="row"><span>Layer: real sweep</span><span class="mono" id="lay-v"></span></span>
      <input id="lay" type="range" min="0" max="{len(lay) - 1}" step="1" value="0"></label>
    <div class="layer" id="info"></div>
    <div><div class="small muted" style="margin-bottom:4px">Draped on the surface</div>
      <div class="seg" role="group" aria-label="Overlay">
        <button type="button" id="o-meas" aria-pressed="true">Measured error</button>
        <button type="button" id="o-pred" aria-pressed="false">Predicted from surface</button>
        <button type="button" id="o-own" aria-pressed="false">Sweep's own slope</button>
        <button type="button" id="o-none" aria-pressed="false">Height only</button></div></div>
    <label class="toggle" for="relief"><input id="relief" type="checkbox" checked> Include the average relief (off: plane only)</label>
    <label for="ex"><span class="row"><span>Height exaggeration</span><span class="mono" id="ex-v">1×</span></span>
      <input id="ex" type="range" min="0.25" max="4" step="0.25" value="1"></label>
    <div class="maps">
      <figure><canvas id="m-meas" width="64" height="64"></canvas><figcaption>Measured error</figcaption></figure>
      <figure><canvas id="m-pred" width="64" height="64"></canvas><figcaption>Predicted: surface slope along trace × gain</figcaption></figure>
      <figure><canvas id="m-own" width="64" height="64"></canvas><figcaption>Sweep's own slope along its trace</figcaption></figure>
    </div>
  </div>
</div>

<h2>What matches, layer by layer</h2>
<div class="two">
<div class="card chart"><h3 style="font-size:.95rem;margin:0 0 4px">Mean error against mean slope along the trace, per sweep</h3>
<svg id="c-mean" viewBox="0 0 480 320" role="img" aria-label="Mean error against mean slope per sweep"></svg></div>
<div class="card chart"><h3 style="font-size:.95rem;margin:0 0 4px">Pixel-by-pixel agreement inside each sweep</h3>
<div class="legend"><span><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--fg);margin-right:6px"></span>error vs its own slope</span><span><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--accent);margin-right:6px"></span>error vs the surface built from the other sweeps</span><span><span style="display:inline-block;width:10px;height:10px;border:2px solid var(--muted);border-radius:50%;margin-right:6px"></span>chance (another sweep's slope)</span></div>
<svg id="c-px" viewBox="0 0 480 300" role="img" aria-label="Pixel-level correlations per sweep"></svg></div>
</div>

<h2>How to read this</h2>
<ul class="notes">
<li><strong>The whole-sweep level is the solid evidence.</strong> Across the 17 sweeps the mean error follows the mean slope along the trace (r = {M['r_means']:.2f}, about {M['k_nA_per_slope']:.0f} nA per nm/nm), and the mean slope follows one tilted plane as the real scan angle turns. The loop cannot know the scan angle, so this is geometry: the tilt sets how much each sweep has to climb, and the error is the price of climbing.</li>
<li><strong>Pixel by pixel inside a sweep the match is strong, but partly built in.</strong> Each error map follows its own sweep's slope (r {fmt(own[1])} to {fmt(own[-1])}; chance {nul[0]:.2f}–{nul[-1]:.2f}). With an integrating loop, Z only moves while there is an error, so Z slope and error go together by construction; this shows the mechanism, not the surface.</li>
<li><strong>The fine morphology is not reproducible enough to be ground truth.</strong> The surface built from the other sweeps predicts each error map only weakly (r {fmt(con[0])} to {fmt(con[-1])}), because each sweep's local relief matches the others' average at only {fmt(rel[0])} to {fmt(rel[-1])}. Turn the relief off and the surface is just the plane; the large-scale prediction does not change.</li>
<li><strong>X and Y losses are prescribed by the slope at the large scale.</strong> Y-fast layers (SROT 90°, cross-hatch odd frames) climb about 0.34–0.57 nm per nm and carry 16–46 nA of catch-up; X-fast layers climb under 0.2 and carry a few nA.</li>
<li><strong>Decisive next test:</strong> an integrating loop holds a steady error of slope × scan speed ÷ gain while it ramps. At one fixed angle, halving the line rate, or doubling KI, must halve the catch-up error. If it does, the slope explanation is closed.</li>
</ul>
<p class="muted small">Source: <span class="mono">software/pc/qtpanda/analysis/oct29/</span> morph_layers.py, build_layers_page.py. Companion pages: Slope Catch-up, Oct 29 Scan Audit.</p>
</div>
<div class="tip" id="tip"></div>

<script>
const M = {json.dumps(M)};
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const NS = "http://www.w3.org/2000/svg", tip = document.getElementById("tip"), rad = d => d * Math.PI / 180;
const N = M.grid.n, HW = M.grid.half_nm, step = 2 * HW / (N - 1);
let overlay = "meas", az = rad(-35), elv = rad(34);
function hex(c) {{ c = c.replace("#", ""); if (c.length === 3) c = c.split("").map(x => x + x).join(""); return [0, 2, 4].map(i => parseInt(c.slice(i, i + 2), 16)); }}
function mix(a, b, t) {{ return a.map((v, i) => Math.round(v + (b[i] - v) * t)); }}
function divColor(v, s) {{ if (v === null || !isFinite(v)) return null; const t = Math.max(-1, Math.min(1, v / s));
  const mid = hex(css("--mid")); return t >= 0 ? mix(mid, hex(css("--pos")), t) : mix(mid, hex(css("--neg")), -t); }}
const L = () => M.layers[+document.getElementById("lay").value];
function scaleFor(map) {{ const v = map.flat().filter(x => x !== null).map(Math.abs).sort((a, b) => a - b); return v.length ? Math.max(v[Math.floor(v.length * .95)], 1e-6) : 1; }}
function heights() {{ return document.getElementById("relief").checked ? M.morph : M.plane_map; }}

// ---------------------------------------------------------------- 3D
const cv = document.getElementById("s3d"), g = cv.getContext("2d");
function proj(x, y, z, W, H, s) {{ const ca = Math.cos(az), sa = Math.sin(az), ce = Math.cos(elv), se = Math.sin(elv);
  const X = x * ca - y * sa, Y = x * sa + y * ca; return [W / 2 + X * s, H * .57 - (Y * se + z * ce) * s, Y * ce - z * se]; }}
function draw3d() {{
  const W = cv.width, H = cv.height, s = W / 88, ex = +document.getElementById("ex").value, Hm = heights(), lay = L();
  const ov = overlay === "meas" ? lay.E_map : overlay === "pred" ? lay.pred_map : overlay === "own" ? lay.g_map : null;
  const sc = ov ? scaleFor(ov) : 1, shade = hex(css("--shade")), base = hex(css("--mid"));
  g.clearRect(0, 0, W, H);
  const hz = (i, j) => (Hm[j][i] || 0) * ex, X = i => -HW + i * step, Y = j => -HW + j * step;
  const st = 2, quads = [];
  for (let j = 0; j < N - st; j += st) for (let i = 0; i < N - st; i += st) {{
    const P = [[i, j], [i + st, j], [i + st, j + st], [i, j + st]].map(([a, b]) => proj(X(a), Y(b), hz(a, b), W, H, s));
    const dzx = (hz(i + st, j) - hz(i, j)) / (st * step), dzy = (hz(i, j + st) - hz(i, j)) / (st * step);
    const light = Math.max(0, Math.min(1, .55 + .35 * (-dzx * .7 + dzy * .7)));
    let col = ov ? divColor(ov[j + 1][i + 1], sc) : null;
    col = col ? mix(col, shade, (1 - light) * .35) : mix(base, shade, 1 - light);
    quads.push({{P, z: P.reduce((a, p) => a + p[2], 0) / 4, col}});
  }}
  quads.sort((a, b) => b.z - a.z).forEach(q => {{ g.beginPath(); q.P.forEach((p, k) => k ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath();
    g.fillStyle = `rgb(${{q.col}})`; g.fill(); g.strokeStyle = `rgba(${{q.col}},0.9)`; g.lineWidth = 1; g.stroke(); }});
  // trace-direction arrows
  const p = rad(lay.phi), dx = Math.cos(p), dy = Math.sin(p), nx = -dy, ny = dx;
  g.strokeStyle = css("--fg"); g.fillStyle = css("--fg"); g.lineWidth = 2.5;
  for (const o of [-14, 0, 14]) {{
    const ax = nx * o - dx * 12, ay = ny * o - dy * 12, bx = nx * o + dx * 12, by = ny * o + dy * 12;
    const hAt = (x, y) => {{ const i = Math.round((x + HW) / step), j = Math.round((y + HW) / step); return (Hm[Math.max(0, Math.min(N - 1, j))][Math.max(0, Math.min(N - 1, i))] || 0) * ex + .8; }};
    const a = proj(ax, ay, hAt(ax, ay), W, H, s), b = proj(bx, by, hAt(bx, by), W, H, s);
    g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
    const an = Math.atan2(b[1] - a[1], b[0] - a[0]); g.beginPath(); g.moveTo(b[0], b[1]);
    g.lineTo(b[0] - 14 * Math.cos(an - .45), b[1] - 14 * Math.sin(an - .45)); g.lineTo(b[0] - 14 * Math.cos(an + .45), b[1] - 14 * Math.sin(an + .45)); g.closePath(); g.fill();
  }}
  const o = proj(-HW, -HW, hz(0, 0), W, H, s);
  [["+X", N - 1, 0], ["+Y", 0, N - 1]].forEach(([n, i, j]) => {{ const q = proj(X(i), Y(j), hz(i, j), W, H, s);
    g.strokeStyle = css("--muted"); g.lineWidth = 2; g.beginPath(); g.moveTo(o[0], o[1]); g.lineTo(q[0], q[1]); g.stroke();
    g.fillStyle = css("--fg"); g.font = "600 20px " + css("--mono"); g.fillText(n, q[0] + 6, q[1] + 6); }});
}}
let drag = null;
cv.addEventListener("pointerdown", e => {{ drag = [e.clientX, e.clientY, az, elv]; cv.setPointerCapture(e.pointerId); }});
cv.addEventListener("pointermove", e => {{ if (!drag) return; az = drag[2] + (e.clientX - drag[0]) * .01; elv = Math.max(rad(8), Math.min(rad(85), drag[3] + (e.clientY - drag[1]) * .01)); draw3d(); }});
cv.addEventListener("pointerup", () => drag = null);

// ---------------------------------------------------------------- 2D maps
function paint(id, map, sc) {{ const c = document.getElementById(id), x = c.getContext("2d"), im = x.createImageData(N, N), bg = hex(css("--panel"));
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {{ const col = divColor(map[N - 1 - j][i], sc) || bg, k = 4 * (j * N + i);
    im.data[k] = col[0]; im.data[k + 1] = col[1]; im.data[k + 2] = col[2]; im.data[k + 3] = 255; }}
  x.putImageData(im, 0, 0); }}

// ---------------------------------------------------------------- charts
function el(t, a, p) {{ const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; }}
function tx(p, x, y, s, o) {{ const e = el("text", Object.assign({{x, y, fill: css("--muted"), "font-size": 11, "font-family": css("--mono")}}, o || {{}}), p); e.textContent = s; return e; }}
function hov(n, t) {{ n.addEventListener("mousemove", e => {{ tip.textContent = t; tip.style.opacity = 1; tip.style.left = Math.min(e.clientX + 12, innerWidth - 310) + "px"; tip.style.top = (e.clientY + 12) + "px"; }}); n.addEventListener("mouseleave", () => tip.style.opacity = 0); }}
function charts() {{
  const sel = +document.getElementById("lay").value;
  {{ const svg = document.getElementById("c-mean"); svg.replaceChildren(); const W = 480, H = 320, m = {{l: 50, r: 12, t: 10, b: 40}};
    const xs = M.layers.map(l => l.g_mean), ys = M.layers.map(l => l.E_mean);
    const xd = [Math.min(...xs, 0) - .05, Math.max(...xs) + .05], yd = [Math.min(...ys, 0) - 4, Math.max(...ys) + 4];
    const sx = v => m.l + (v - xd[0]) / (xd[1] - xd[0]) * (W - m.l - m.r), sy = v => H - m.b - (v - yd[0]) / (yd[1] - yd[0]) * (H - m.t - m.b);
    for (let v = Math.ceil(yd[0] / 10) * 10; v <= yd[1]; v += 10) {{ el("line", {{x1: m.l, x2: W - m.r, y1: sy(v), y2: sy(v), stroke: v === 0 ? css("--muted") : css("--rule")}}, svg); tx(svg, m.l - 6, sy(v) + 4, v, {{"text-anchor": "end"}}); }}
    for (let v = Math.ceil(xd[0] * 10) / 10; v <= xd[1]; v += .1) tx(svg, sx(v), H - m.b + 16, v.toFixed(1), {{"text-anchor": "middle"}});
    tx(svg, (m.l + W - m.r) / 2, H - 4, "mean slope along the trace (nm/nm, + = uphill)", {{"text-anchor": "middle", "font-size": 12, "font-family": css("--body")}});
    tx(svg, 13, (m.t + H - m.b) / 2, "mean error (nA)", {{"text-anchor": "middle", "font-size": 12, "font-family": css("--body"), transform: `rotate(-90 13 ${{(m.t + H - m.b) / 2}})`}});
    el("line", {{x1: sx(xd[0]), x2: sx(xd[1]), y1: sy(M.b0 + M.k_nA_per_slope * xd[0]), y2: sy(M.b0 + M.k_nA_per_slope * xd[1]), stroke: css("--accent"), "stroke-dasharray": "5 4", "stroke-width": 1.5}}, svg);
    M.layers.forEach((l, k) => {{ el("circle", {{cx: sx(l.g_mean), cy: sy(l.E_mean), r: k === sel ? 8 : 5, fill: k === sel ? css("--accent") : css("--fg"), stroke: css("--panel"), "stroke-width": 2}}, svg);
      hov(el("circle", {{cx: sx(l.g_mean), cy: sy(l.E_mean), r: 12, fill: "transparent"}}, svg), `${{l.n}} ${{l.transposed ? "Y-fast" : "SROT " + l.rot + "°"}} ${{l.dir}}: slope ${{l.g_mean.toFixed(3)}}, error ${{l.E_mean.toFixed(1)}} nA`); }});
    tx(svg, W - m.r - 4, m.t + 14, `r = ${{M.r_means.toFixed(2)}} (${{M.layers.length}} sweeps)`, {{"text-anchor": "end", fill: css("--fg"), "font-size": 12}}); }}
  {{ const svg = document.getElementById("c-px"); svg.replaceChildren(); const W = 480, H = 300, m = {{l: 40, r: 10, t: 10, b: 54}}, n = M.layers.length;
    const sx = k => m.l + (k + .5) / n * (W - m.l - m.r), sy = v => H - m.b - (v + .3) / 1.3 * (H - m.t - m.b);
    [-.2, 0, .2, .4, .6, .8, 1].forEach(v => {{ el("line", {{x1: m.l, x2: W - m.r, y1: sy(v), y2: sy(v), stroke: v === 0 ? css("--muted") : css("--rule")}}, svg); tx(svg, m.l - 6, sy(v) + 4, v.toFixed(1), {{"text-anchor": "end"}}); }});
    tx(svg, 12, (m.t + H - m.b) / 2, "correlation", {{"text-anchor": "middle", "font-size": 12, "font-family": css("--body"), transform: `rotate(-90 12 ${{(m.t + H - m.b) / 2}})`}});
    M.layers.forEach((l, k) => {{ const x = sx(k);
      if (k === sel) el("rect", {{x: x - (W - m.l - m.r) / n / 2, y: m.t, width: (W - m.l - m.r) / n, height: H - m.b - m.t, fill: css("--mid")}}, svg);
      tx(svg, x, H - m.b + 14, l.n.slice(1), {{"text-anchor": "middle", "font-size": 10}}); tx(svg, x, H - m.b + 27, l.transposed ? "Y" : l.rot + "°", {{"text-anchor": "middle", "font-size": 10}});
      el("circle", {{cx: x, cy: sy(l.r_null), r: 4.5, fill: css("--panel"), stroke: css("--muted"), "stroke-width": 2}}, svg);
      el("circle", {{cx: x, cy: sy(l.r_cons), r: 4.5, fill: css("--accent")}}, svg);
      el("circle", {{cx: x, cy: sy(l.r_own), r: 4.5, fill: css("--fg")}}, svg);
      hov(el("rect", {{x: x - 10, y: m.t, width: 20, height: H - m.b - m.t, fill: "transparent"}}, svg), `${{l.n}}: own slope ${{l.r_own.toFixed(2)}}, surface from other sweeps ${{l.r_cons.toFixed(2)}}, chance ${{l.r_null.toFixed(2)}}`); }});
    tx(svg, (m.l + W - m.r) / 2, H - 6, "sweep (number, scan angle)", {{"text-anchor": "middle", "font-size": 12, "font-family": css("--body")}}); }}
}}

// ---------------------------------------------------------------- update
function update() {{
  const l = L(); document.getElementById("lay-v").textContent = `${{+document.getElementById("lay").value + 1}} / ${{M.layers.length}}`;
  document.getElementById("ex-v").textContent = (+document.getElementById("ex").value) + "×";
  document.getElementById("info").innerHTML = `<strong>${{l.n}} · ${{l.transposed ? "cross-hatch, Y-fast" : "SROT " + l.rot + "°"}} · ${{l.dir}} sweep</strong><br>` +
    `trace direction ${{l.phi}}° (${{[0, 180].includes(l.phi) ? "along X" : l.phi === 90 ? "along Y" : "diagonal"}})<br>` +
    `mean slope along trace ${{l.g_mean >= 0 ? "+" : ""}}${{l.g_mean.toFixed(3)}} nm/nm<br>mean error ${{l.E_mean >= 0 ? "+" : ""}}${{l.E_mean.toFixed(1)}} nA<br>` +
    `pixel r: own slope ${{l.r_own.toFixed(2)}} · surface ${{l.r_cons.toFixed(2)}} · chance ${{l.r_null.toFixed(2)}}`;
  const sE = scaleFor(l.E_map); paint("m-meas", l.E_map, sE); paint("m-pred", l.pred_map, sE); paint("m-own", l.g_map, scaleFor(l.g_map));
  draw3d(); charts();
}}
["lay", "ex", "relief"].forEach(id => document.getElementById(id).addEventListener("input", update));
[["o-meas", "meas"], ["o-pred", "pred"], ["o-own", "own"], ["o-none", "none"]].forEach(([id, v]) => document.getElementById(id).addEventListener("click", () => {{
  overlay = v; document.querySelectorAll(".seg button").forEach(b => b.setAttribute("aria-pressed", String(b.id === id))); draw3d(); }}));
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", update);
new MutationObserver(update).observe(document.documentElement, {{attributes: true, attributeFilter: ["data-theme"]}});
update();
</script>
"""
with open(os.path.join(DEST, "layers.html"), "w", encoding="utf-8") as f:
    f.write(html)
print("written", os.path.join(DEST, "layers.html"), len(html) // 1024, "KB")
