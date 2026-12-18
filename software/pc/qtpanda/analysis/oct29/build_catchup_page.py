"""Build the shareable 'Slope Catch-up' page from out/catchup_uncertainty.json.

    python catchup_uncertainty.py && python build_catchup_page.py
        ->  docs/reviews/2026-10-30-slope-catchup/index.html

Everything on the page comes from the recorded lines: per frame the trace/retrace current and Z
profiles along the line, the frame's catch-up error and slope with block-bootstrap intervals, and
the angle fits with two kinds of interval (lines resampled inside frames; whole frames resampled).
"""
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", ".."))
DEST = os.path.join(REPO, "docs", "reviews", "2026-10-30-slope-catchup")
os.makedirs(DEST, exist_ok=True)
U = json.load(open(os.path.join(HERE, "out", "catchup_uncertainty.json")))
Z = U["z_nm_per_unit"]


def label(f):
    if f["transposed"]:
        return "cross-hatch, Y-fast frame"
    if f["rot"]:
        return f"rotated scan, SROT {f['rot']}°"
    return "raster, X-fast"


frames = [{"id": f["id"], "t": f["t"], "frame": f["frame"], "what": label(f), "theta": f["theta"],
           "settling": f["settling"], "lines": f["lines"],
           "d": round(f["d"], 2), "d_ci": [round(v, 2) for v in f["d_ci"]], "d_sd": round(f["d_line_sd"], 2),
           "d_p": [round(v, 2) for v in f["d_line_p10_p90"]],
           "h": round(-f["s"] * Z, 4), "h_ci": [round(-v * Z, 4) for v in reversed(f["s_ci"])],
           "h_sd": round(f["s_line_sd"] * Z, 4),
           "tr": f["trace_profile_nA"], "rt": f["retrace_profile_nA"], "z": [-v for v in f["z_profile_nm"]]}
          for f in U["frames"]]


def fit(sel):
    th = np.radians([f["theta"] for f in sel])
    C, S = np.cos(th), np.sin(th)
    if np.ptp(np.mod(np.degrees(th), 180)) < 1:
        return None
    hx, hy = np.linalg.lstsq(np.c_[C, S], np.array([f["h"] for f in sel]), rcond=None)[0]
    M = np.c_[C, S, np.ones_like(C)]
    if np.linalg.matrix_rank(M) < 3:
        return None
    A, B, c = np.linalg.lstsq(M, np.array([f["d"] for f in sel]), rcond=None)[0]
    return math.degrees(math.atan2(hy, hx)) % 360, math.degrees(math.atan2(B, A)) % 360


def circ(a):
    a = np.radians(a)
    m = math.degrees(math.atan2(np.sin(a).mean(), np.cos(a).mean())) % 360
    dv = (np.degrees(a) - m + 180) % 360 - 180
    return m, [m + float(np.percentile(dv, 2.5)), m + float(np.percentile(dv, 97.5))], dv


angle = {}
rng = np.random.default_rng(7)
for lab, sel in (("settled", [f for f in frames if not f["settling"]]), ("all", frames)):
    uz, ue = fit(sel)
    fz, fe, bad = [], [], 0
    for _ in range(2000):
        r = fit([sel[i] for i in rng.integers(0, len(sel), len(sel))])
        if r is None:
            bad += 1
            continue
        fz.append(r[0]); fe.append(r[1])
    mz, ciz, dz = circ(fz)
    me, cie, de = circ(fe)
    L = U[lab]
    angle[lab] = {"n": len(sel), "upZ": uz, "upE": ue,
                  "lineZ": [(v + 180) % 360 for v in L["up_z_ci"]][::1], "lineE": L["up_e_ci"],
                  "frameZ": ciz, "frameE": cie, "degenerate": bad,
                  "histZ": np.histogram(dz, bins=np.arange(-90, 91, 5))[0].tolist(),
                  "histE": np.histogram(de, bins=np.arange(-90, 91, 5))[0].tolist(),
                  "loo": L["loo"], "resid": L["resid"],
                  "r": float(np.corrcoef([f["h"] for f in sel], [f["d"] for f in sel])[0, 1])}
# the line-resampling Z interval in catchup_uncertainty.json is for raw Z (uphill of -surface): turn it
st = U["settled"]
angle["settled"]["lineZ"] = [st["up_z_ci"][0], st["up_z_ci"][1]]
angle["all"]["lineZ"] = [U["all"]["up_z_ci"][0], U["all"]["up_z_ci"][1]]
data = {"frames": frames, "angle": angle}
A = angle["settled"]


def deg(v):
    return f"{v % 360:.0f}°"


html = f"""<title>Slope Catch-up</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@500;700&family=Public+Sans:wght@400;600&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: lab notebook. Result strip; the measurements themselves (one card per scan); slope vs error; angle fits; how sure the angle is; the 3D plane. */
:root {{
  --bg: #f4f6f7; --panel: #ffffff; --fg: #15202a; --muted: #5a6876; --rule: #d3dbe1;
  --accent: #6a4fb3; --neg: #1f78a8; --pos: #d0661c; --band: #e7ecf0; --surface: #dfe7ec; --surface2: #c9d5dc;
  --display: "Archivo", "Helvetica Neue", Arial, sans-serif;
  --body: "Public Sans", "Segoe UI", Roboto, sans-serif;
  --mono: "JetBrains Mono", Consolas, "Courier New", monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #10161b; --panel: #172027; --fg: #e2e8ed; --muted: #97a6b2; --rule: #2a3741;
  --accent: #b39cf0; --neg: #5fb4e0; --pos: #f2a061; --band: #1f2a32; --surface: #22303a; --surface2: #2c3c48; color-scheme: dark }} }}
:root[data-theme="dark"] {{
  --bg: #10161b; --panel: #172027; --fg: #e2e8ed; --muted: #97a6b2; --rule: #2a3741;
  --accent: #b39cf0; --neg: #5fb4e0; --pos: #f2a061; --band: #1f2a32; --surface: #22303a; --surface2: #2c3c48; color-scheme: dark }}
body {{ background: var(--bg); color: var(--fg); font: 16px/1.6 var(--body); }}
.wrap {{ max-width: 1080px; margin: 0 auto; padding-block: 36px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }}
h1, h2, h3 {{ font-family: var(--display); text-wrap: balance; line-height: 1.2; }}
h1 {{ font-size: 2.1rem; margin: 4px 0 8px; }}
h2 {{ font-size: 1.3rem; margin: 44px 0 8px; padding-top: 16px; border-top: 1px solid var(--rule); }}
p {{ max-width: 72ch; }}
.eyebrow {{ font: 600 .72rem/1 var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }}
.lead {{ font-size: 1.06rem; }}
.mono {{ font-family: var(--mono); font-size: .86em; }}
.muted {{ color: var(--muted); }}
.small {{ font-size: .86rem; }}
.strip {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 20px 0 6px; }}
.tile, .card {{ background: var(--panel); border: 1px solid var(--rule); border-radius: 8px; padding: 14px 16px; min-width: 0; }}
.tile .k {{ font: 600 .72rem/1.25 var(--mono); letter-spacing: .05em; text-transform: uppercase; color: var(--muted); }}
.tile .v {{ font: 700 1.8rem/1.15 var(--display); margin-top: 6px; font-variant-numeric: tabular-nums; }}
.tile .s {{ color: var(--muted); font-size: .86rem; }}
.grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }}
.meas h3 {{ font: 600 .9rem/1.3 var(--display); margin: 0; }}
.meas .sub {{ font: .74rem/1.4 var(--mono); color: var(--muted); }}
.meas svg {{ width: 100%; height: auto; display: block; margin-top: 4px; }}
.meas .nums {{ font: .78rem/1.5 var(--mono); font-variant-numeric: tabular-nums; margin-top: 4px; }}
.meas.settling {{ opacity: .62; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
.two > * {{ min-width: 0; }}
.chart svg {{ width: 100%; height: auto; display: block; }}
.chart h3 {{ font: 600 .95rem/1.3 var(--display); margin: 0 0 4px; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: .8rem; color: var(--muted); margin: 0 0 6px; }}
.sw {{ display: inline-block; width: 18px; height: 4px; border-radius: 2px; vertical-align: 3px; margin-right: 6px; }}
.dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; vertical-align: -1px; margin-right: 6px; }}
.stage {{ display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr); gap: 18px; align-items: start; }}
canvas#plane {{ width: 100%; aspect-ratio: 4 / 3; display: block; touch-action: none; cursor: grab; border-radius: 6px; background: var(--panel); }}
.ctl {{ display: grid; gap: 14px; }}
.ctl label {{ display: grid; gap: 4px; font-size: .9rem; }}
.ctl .row {{ display: flex; justify-content: space-between; gap: 8px; }}
input[type=range] {{ width: 100%; accent-color: var(--accent); }}
.toggle {{ display: flex; gap: 8px; align-items: flex-start; font-size: .9rem; }}
.readout {{ font: .86rem/1.6 var(--mono); background: var(--bg); border: 1px solid var(--rule); border-radius: 6px; padding: 10px 12px; font-variant-numeric: tabular-nums; }}
.tbl {{ overflow-x: auto; margin-top: 10px; }}
table {{ border-collapse: collapse; width: 100%; font-size: .85rem; background: var(--panel); }}
th, td {{ padding: 6px 10px; border-bottom: 1px solid var(--rule); text-align: left; white-space: nowrap; }}
th {{ font: 600 .72rem/1.2 var(--mono); color: var(--muted); letter-spacing: .03em; }}
td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
tr.settling td {{ color: var(--muted); }}
.tip {{ position: fixed; pointer-events: none; background: var(--fg); color: var(--bg); font: 12px/1.45 var(--mono);
  padding: 6px 8px; border-radius: 4px; opacity: 0; transition: opacity .1s; z-index: 5; max-width: 300px; }}
ul.notes li {{ margin: 6px 0; max-width: 72ch; }}
:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
@media (max-width: 900px) {{ .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
@media (max-width: 680px) {{ .stage, .two, .strip, .grid {{ grid-template-columns: 1fr; }} h1 {{ font-size: 1.7rem; }} }}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; }} }}
</style>

<div class="wrap">
<p class="eyebrow">qt-panda · bench 2026-10-29 · 19:39–19:50 · constant current, −6.96 mV, 500 pA, 50 nm, 10 lines/s</p>
<h1>Slope Catch-up</h1>
<p class="lead">When a scan line runs uphill, the feedback loop falls behind: the tip gets too close and the current overshoots, then drops out on the way back. The gap between trace and retrace current is that catch-up error. Below are the measurements themselves, scan by scan, then what they say about the direction of the slope and how sure that is.</p>

<div class="strip">
  <div class="tile"><div class="k">Error tracks slope, per scan</div><div class="v">r = {A['r']:.2f}</div><div class="s">{A['n']} settled scans; no angle fitting involved</div></div>
  <div class="tile"><div class="k">Uphill, from the height (Z)</div><div class="v">{deg(A['upZ'])}</div><div class="s">95%: {deg(A['frameZ'][0])}–{deg(A['frameZ'][1])} (resampling whole scans)</div></div>
  <div class="tile"><div class="k">Uphill, from the error alone</div><div class="v">{deg(A['upE'])}</div><div class="s">95%: {deg(A['frameE'][0])}–{deg(A['frameE'][1])}; too few angles to pin it down</div></div>
</div>
<p class="muted small">Angles in sample axes from +X toward +Y; height shown peaks-up (surface = −Z). Slopes in nm of height per nm along the line with the nominal calibrations (Z 3 nm/V, X/Y 5 nm/V, unverified).</p>

<h2>The measurements, scan by scan</h2>
<p>Each card is one frame: the mean current along the scan line going out (trace) and coming back (retrace), averaged over all its lines, and the mean height along the line. The shaded gap is the catch-up error. Uphill scans have trace above retrace; downhill scans the reverse.</p>
<div class="legend"><span><span class="sw" style="background:var(--pos)"></span>trace current</span><span><span class="sw" style="background:var(--neg)"></span>retrace current</span><span><span class="sw" style="background:var(--fg)"></span>height along the line</span><span>faded: first two minutes after the approach</span></div>
<div class="grid" id="cards"></div>

<h2>Slope against error, one point per scan</h2>
<div class="two">
<div class="card chart"><div class="legend"><span><span class="dot" style="background:var(--fg)"></span>settled scan, 95% interval</span><span><span class="dot" style="background:var(--panel);border:2px solid var(--fg)"></span>settling</span><span><span class="sw" style="background:var(--band)"></span>10–90% of single lines</span></div>
<svg id="c-sd" viewBox="0 0 480 330" role="img" aria-label="Catch-up error against slope, per scan"></svg></div>
<div><p>Each scan's error interval is narrow because it averages hundreds of lines; single lines scatter widely (the grey bars). The relation holds per scan, whatever its angle: a steeper uphill slope along the line gives a larger trace − retrace gap. This is the core evidence that the error is catch-up on the slope.</p>
<p class="muted small">Intervals: block bootstrap over each scan's lines (blocks of 16 consecutive lines, 1000 resamples).</p></div>
</div>

<h2>Every scan angle against one tilted plane</h2>
<p>On one tilted plane the slope a scan line feels is the steepness times cos(scan angle − uphill direction). Turning the scan away from uphill lowers it along a cosine, through zero at the level direction, negative beyond. The catch-up error has to follow the same cosine, so the way the error changes with angle encodes the direction: where it peaks is uphill, where it crosses zero is level.</p>
<p>A single tilted plane gives a cosine in scan angle. Left: the height slope each scan felt, with the plane fit. Right: the error, with a cosine fitted to the error alone, and the plane's prediction (dashed).</p>
<div class="two">
  <div class="card chart"><h3>Slope along the scan line</h3><svg id="c-s" viewBox="0 0 480 300" role="img" aria-label="Slope versus scan angle"></svg></div>
  <div class="card chart"><h3>Catch-up error (trace − retrace)</h3><svg id="c-e" viewBox="0 0 480 300" role="img" aria-label="Error versus scan angle"></svg></div>
</div>
<p class="muted small">Only four distinct angles were scanned in the settled period (0°, 15°, 90°, 180°), with one scan each at 90° (SROT), 90° (cross-hatch) and 180°.</p>

<h2>How sure is the angle</h2>
<div class="two">
<div class="card chart"><h3>Uphill direction, resampling whole scans</h3><div class="legend"><span><span class="sw" style="background:var(--fg)"></span>from the height</span><span><span class="sw" style="background:var(--accent)"></span>from the error alone</span></div>
<svg id="c-h" viewBox="0 0 480 260" role="img" aria-label="Bootstrap distribution of the uphill direction"></svg></div>
<div>
<p><strong>From the height:</strong> {deg(A['upZ'])}, 95% {deg(A['frameZ'][0])}–{deg(A['frameZ'][1])}. <strong>From the error alone:</strong> {deg(A['upE'])}, 95% {deg(A['frameE'][0])}–{deg(A['frameE'][1])}. The central values agree within {abs((A['upE'] - A['upZ'] + 180) % 360 - 180):.0f}°, but the error-only direction is loose: it needs a cosine and an offset from four angles, and only one scan each sits at 90° and 180°.</p>
<p>Noise inside each scan is not the limit: resampling lines inside scans gives ±1° ({deg(A['lineZ'][0])}–{deg(A['lineZ'][1])} from the height). Scans sit 1 to {max(abs(r['s_resid_se']) for r in A['resid']):.0f} times their own error bar off the plane, so the tilt itself wanders from minute to minute; at 0° alone the slope moved between {min(f['h'] for f in frames if f['theta'] == 0 and not f['settling']):+.2f} and {max(f['h'] for f in frames if f['theta'] == 0 and not f['settling']):+.2f} nm/nm within six minutes.</p>
<p>A rotation series of six or more angles (0°, 30°, … 150°) taken one after another would pin the direction from the error alone as well.</p>
</div>
</div>
<div class="tbl"><table><thead><tr><th>time</th><th>scan</th><th>angle</th><th>lines</th><th>error (nA), 95%</th><th>single-line SD</th><th>slope (nm/nm), 95%</th><th>off the plane</th><th>dropping it moves the angle (height / error)</th></tr></thead><tbody id="rows"></tbody></table></div>
<p class="muted small">"Off the plane": distance from the fitted cosine in units of the scan's own error bar. Leave-one-out shifts are for the settled set.</p>

<h2>The plane, in 3D</h2>
<div class="stage">
  <div class="card">
    <div class="legend"><span><span class="sw" style="background:var(--pos)"></span>trace above retrace (uphill)</span><span><span class="sw" style="background:var(--neg)"></span>below (downhill)</span><span><span class="sw" style="background:var(--accent)"></span>your angle</span></div>
    <canvas id="plane" width="900" height="675" aria-label="Fitted surface plane with every scan line drawn on it"></canvas>
    <p class="muted small" style="margin:6px 0 0">Drag to turn. Each line is one scan's fast axis through the field centre, coloured and thickened by its measured error.</p>
  </div>
  <div class="card ctl">
    <label for="ang"><span class="row"><span>Try a scan angle</span><span class="mono" id="ang-v">90°</span></span>
      <input id="ang" type="range" min="0" max="359" step="1" value="90"></label>
    <div class="readout" id="pred"></div>
    <label for="ex"><span class="row"><span>Height exaggeration</span><span class="mono" id="ex-v">1×</span></span>
      <input id="ex" type="range" min="0.25" max="3" step="0.25" value="1"></label>
    <label class="toggle" for="incl"><input id="incl" type="checkbox"> Include the four frames from the first two minutes after the approach (19:39, 19:40)</label>
    <p class="muted small" style="margin:0" id="fitnote"></p>
  </div>
</div>

<h2>What this shows, and what it does not</h2>
<ul class="notes">
<li><strong>Shows:</strong> the error is the loop catching up on the slope. Per scan, error and slope go together (r = {A['r']:.2f}), and an uphill line always has trace current above retrace.</li>
<li><strong>Shows:</strong> the surface rises toward about {deg(A['upZ'])} ({deg(A['frameZ'][0])}–{deg(A['frameZ'][1])}), close to +Y. The level direction is about {deg(A['upZ'] - 90)} from X, so plain X-fast scanning is close to level and Y-fast scanning is the worst case.</li>
<li><strong>Does not pin down:</strong> the direction from the error alone (95% {deg(A['frameE'][0])}–{deg(A['frameE'][1])}): too few scan angles. And the tilt is not fixed: it wanders between scans by more than their noise.</li>
<li><strong>Does not show:</strong> why the tilt lies along the scanner's Y axis; its sign has flipped between earlier days. Candidates: a tip off the scanner's flex axis, a bowed scanner, a slow-axis time effect on older days.</li>
</ul>
<p class="muted small">Source: <span class="mono">software/pc/qtpanda/analysis/oct29/</span> catchup_uncertainty.py (per-line measurements, intervals) and build_catchup_page.py. Part of the Oct 29 scan audit.</p>
</div>
<div class="tip" id="tip"></div>

<script>
const D = {json.dumps(data)};
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const NS = "http://www.w3.org/2000/svg";
const tip = document.getElementById("tip");
const rad = d => d * Math.PI / 180, deg = r => r * 180 / Math.PI, wrap = a => ((a % 360) + 360) % 360;
function showTip(e, t) {{ tip.textContent = t; tip.style.opacity = 1; tip.style.left = Math.min(e.clientX + 12, innerWidth - 310) + "px"; tip.style.top = (e.clientY + 12) + "px"; }}
function hideTip() {{ tip.style.opacity = 0; }}
function el(t, a, p) {{ const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; }}
function txt(p, x, y, s, o) {{ const e = el("text", Object.assign({{x, y, fill: css("--muted"), "font-size": 11, "font-family": css("--mono")}}, o || {{}}), p); e.textContent = s; return e; }}
function hover(node, t) {{ node.addEventListener("mousemove", e => showTip(e, t)); node.addEventListener("mouseleave", hideTip); }}
const sgn = v => (v >= 0 ? "+" : "") + v;

// ---------------------------------------------------------------- fit (same model as the Python builder)
function lsq(rows, ys) {{
  const n = rows[0].length, A = Array.from({{length: n}}, () => Array(n).fill(0)), b = Array(n).fill(0);
  rows.forEach((r, i) => {{ for (let a = 0; a < n; a++) {{ b[a] += r[a] * ys[i]; for (let c = 0; c < n; c++) A[a][c] += r[a] * r[c]; }} }});
  for (let i = 0; i < n; i++) {{ let p = i; for (let k = i + 1; k < n; k++) if (Math.abs(A[k][i]) > Math.abs(A[p][i])) p = k;
    [A[i], A[p]] = [A[p], A[i]]; [b[i], b[p]] = [b[p], b[i]];
    for (let k = i + 1; k < n; k++) {{ const f = A[k][i] / A[i][i]; for (let c = i; c < n; c++) A[k][c] -= f * A[i][c]; b[k] -= f * b[i]; }} }}
  const x = Array(n).fill(0);
  for (let i = n - 1; i >= 0; i--) {{ let s = b[i]; for (let c = i + 1; c < n; c++) s -= A[i][c] * x[c]; x[i] = s / A[i][i]; }}
  return x;
}}
function doFit(incl) {{
  const F = D.frames.filter(f => incl || !f.settling), th = F.map(f => rad(f.theta));
  const [hx, hy] = lsq(th.map(t => [Math.cos(t), Math.sin(t)]), F.map(f => f.h));
  const [A, B, c] = lsq(th.map(t => [Math.cos(t), Math.sin(t), 1]), F.map(f => f.d));
  const mx = F.reduce((a, f) => a + f.h, 0) / F.length, md = F.reduce((a, f) => a + f.d, 0) / F.length;
  let sxy = 0, sxx = 0, syy = 0; F.forEach(f => {{ sxy += (f.h - mx) * (f.d - md); sxx += (f.h - mx) ** 2; syy += (f.d - md) ** 2; }});
  return {{ hx, hy, A, B, c, k: sxy / sxx, b0: md - (sxy / sxx) * mx, r: sxy / Math.sqrt(sxx * syy), n: F.length, upZ: wrap(deg(Math.atan2(hy, hx))), upE: wrap(deg(Math.atan2(B, A))) }};
}}
let F = null;
const slope = a => F.hx * Math.cos(rad(a)) + F.hy * Math.sin(rad(a));
const errFit = a => F.A * Math.cos(rad(a)) + F.B * Math.sin(rad(a)) + F.c;
const errPred = a => F.b0 + F.k * slope(a);

// ---------------------------------------------------------------- measurement cards
function cards() {{
  const box = document.getElementById("cards"); box.replaceChildren();
  D.frames.forEach(f => {{
    const c = document.createElement("div"); c.className = "card meas" + (f.settling ? " settling" : "");
    c.innerHTML = `<h3>${{f.t}} · ${{f.what}}</h3><div class="sub">fast axis ${{f.theta}}° · frame ${{f.frame}} · ${{f.lines}} lines</div>`;
    const W = 300, H = 120, m = {{l: 34, r: 6, t: 8, b: 16}}, svg = el("svg", {{viewBox: `0 0 ${{W}} ${{H + 64}}`}}, c);
    const all = f.tr.concat(f.rt); let lo = Math.min(...all), hi = Math.max(...all); const pd = (hi - lo) * .08 || 1; lo -= pd; hi += pd;
    const n = f.tr.length, sx = i => m.l + i / (n - 1) * (W - m.l - m.r), sy = v => H - m.b - (v - lo) / (hi - lo) * (H - m.t - m.b);
    let gap = ""; for (let i = 0; i < n; i++) gap += (i ? "L" : "M") + sx(i) + " " + sy(f.tr[i]);
    for (let i = n - 1; i >= 0; i--) gap += "L" + sx(i) + " " + sy(f.rt[i]);
    el("path", {{d: gap + "Z", fill: f.d >= 0 ? css("--pos") : css("--neg"), "fill-opacity": .16}}, svg);
    [[f.tr, css("--pos")], [f.rt, css("--neg")]].forEach(([v, col]) => {{
      el("path", {{d: v.map((y, i) => (i ? "L" : "M") + sx(i) + " " + sy(y)).join(""), fill: "none", stroke: col, "stroke-width": 2}}, svg); }});
    txt(svg, m.l - 4, sy(hi - pd) + 4, (hi - pd).toFixed(0), {{"text-anchor": "end", "font-size": 10}});
    txt(svg, m.l - 4, sy(lo + pd) + 2, (lo + pd).toFixed(0), {{"text-anchor": "end", "font-size": 10}});
    txt(svg, m.l, H - 2, "current (nA) along the line →", {{"font-size": 10}});
    // height profile, own panel (no second axis)
    const zt = H + 6, zh = 42; let zlo = Math.min(...f.z), zhi = Math.max(...f.z); if (zhi - zlo < 1e-6) zhi = zlo + 1e-6;
    const szy = v => zt + zh - (v - zlo) / (zhi - zlo) * zh;
    el("path", {{d: f.z.map((y, i) => (i ? "L" : "M") + sx(i) + " " + szy(y)).join(""), fill: "none", stroke: css("--fg"), "stroke-width": 1.6}}, svg);
    txt(svg, m.l, zt + zh + 14, `height along the line: ${{(f.z[n - 1] - f.z[0]).toFixed(1)}} nm over 50 nm`, {{"font-size": 10}});
    const nums = document.createElement("div"); nums.className = "nums";
    nums.innerHTML = `error ${{sgn(f.d.toFixed(1))}} nA [${{f.d_ci[0].toFixed(1)}}, ${{f.d_ci[1].toFixed(1)}}] · line SD ${{f.d_sd.toFixed(1)}}<br>slope ${{sgn(f.h.toFixed(3))}} nm/nm [${{f.h_ci[0].toFixed(3)}}, ${{f.h_ci[1].toFixed(3)}}]`;
    c.appendChild(nums); box.appendChild(c);
  }});
}}

// ---------------------------------------------------------------- generic axes
function frame(svg, W, H, m, xd, yd, xl, yl, xt, yt, xf, yf) {{
  svg.replaceChildren();
  const sx = v => m.l + (v - xd[0]) / (xd[1] - xd[0]) * (W - m.l - m.r), sy = v => H - m.b - (v - yd[0]) / (yd[1] - yd[0]) * (H - m.t - m.b);
  yt.forEach(v => {{ el("line", {{x1: m.l, x2: W - m.r, y1: sy(v), y2: sy(v), stroke: Math.abs(v) < 1e-12 ? css("--muted") : css("--rule"), "stroke-width": 1}}, svg);
    txt(svg, m.l - 6, sy(v) + 4, yf(v), {{"text-anchor": "end"}}); }});
  xt.forEach(v => txt(svg, sx(v), H - m.b + 16, xf(v), {{"text-anchor": "middle"}}));
  txt(svg, (m.l + W - m.r) / 2, H - 4, xl, {{"text-anchor": "middle", "font-size": 12, "font-family": css("--body")}});
  txt(svg, 13, (m.t + H - m.b) / 2, yl, {{"text-anchor": "middle", "font-size": 12, "font-family": css("--body"), transform: `rotate(-90 13 ${{(m.t + H - m.b) / 2}})`}});
  return [sx, sy];
}}
const nice = (lo, hi, k) => {{ const st = Math.pow(10, Math.floor(Math.log10((hi - lo) / k))); const s = [1, 2, 5, 10].map(q => q * st).find(q => (hi - lo) / q <= k + 1);
  const out = []; for (let v = Math.ceil(lo / s) * s; v <= hi + 1e-12; v += s) out.push(+v.toFixed(6)); return out; }};

function chartSD() {{
  const svg = document.getElementById("c-sd"), W = 480, H = 330, m = {{l: 52, r: 12, t: 10, b: 40}};
  const xs = D.frames.flatMap(f => [f.h_ci[0], f.h_ci[1]]), ys = D.frames.flatMap(f => [f.d_p[0], f.d_p[1]]);
  const xd = [Math.min(...xs) - .03, Math.max(...xs) + .03], yd = [Math.min(...ys) - 3, Math.max(...ys) + 3];
  const [sx, sy] = frame(svg, W, H, m, xd, yd, "slope along the line (nm/nm, + = uphill)", "trace − retrace (nA)", nice(xd[0], xd[1], 5), nice(yd[0], yd[1], 6), v => v.toFixed(1), v => v.toFixed(0));
  el("line", {{x1: sx(0), x2: sx(0), y1: sy(yd[0]), y2: sy(yd[1]), stroke: css("--muted"), "stroke-width": 1}}, svg);
  el("line", {{x1: sx(xd[0]), x2: sx(xd[1]), y1: sy(F.b0 + F.k * xd[0]), y2: sy(F.b0 + F.k * xd[1]), stroke: css("--accent"), "stroke-width": 1.5, "stroke-dasharray": "5 4"}}, svg);
  D.frames.forEach(f => {{
    el("line", {{x1: sx(f.h), x2: sx(f.h), y1: sy(f.d_p[0]), y2: sy(f.d_p[1]), stroke: css("--band"), "stroke-width": 7, "stroke-linecap": "round"}}, svg);
    el("line", {{x1: sx(f.h), x2: sx(f.h), y1: sy(f.d_ci[0]), y2: sy(f.d_ci[1]), stroke: css("--fg"), "stroke-width": 2}}, svg);
    el("line", {{x1: sx(f.h_ci[0]), x2: sx(f.h_ci[1]), y1: sy(f.d), y2: sy(f.d), stroke: css("--fg"), "stroke-width": 2}}, svg);
    el("circle", {{cx: sx(f.h), cy: sy(f.d), r: 5, fill: f.settling ? css("--panel") : css("--fg"), stroke: css("--fg"), "stroke-width": 2}}, svg);
    hover(el("circle", {{cx: sx(f.h), cy: sy(f.d), r: 12, fill: "transparent"}}, svg),
      `${{f.t}} ${{f.what}} (${{f.theta}}°): slope ${{f.h.toFixed(3)}} nm/nm, error ${{f.d.toFixed(1)}} nA [${{f.d_ci[0]}}, ${{f.d_ci[1]}}]; single lines 10–90%: ${{f.d_p[0]}} to ${{f.d_p[1]}}`);
  }});
  txt(svg, W - m.r - 4, m.t + 14, `r = ${{F.r.toFixed(2)}} (${{F.n}} scans)`, {{"text-anchor": "end", fill: css("--fg"), "font-size": 12}});
}}

function chartAngle(id, val, ci, curves, yl, yf) {{
  const svg = document.getElementById(id), W = 480, H = 300, m = {{l: 56, r: 12, t: 10, b: 40}};
  const ys = D.frames.flatMap(f => ci(f)).concat(...curves.map(c => Array.from({{length: 73}}, (_, i) => c.f(i * 5))));
  let lo = Math.min(...ys), hi = Math.max(...ys); const pd = (hi - lo) * .06; lo -= pd; hi += pd;
  const [sx, sy] = frame(svg, W, H, m, [0, 360], [lo, hi], "scan angle (fast axis, from +X)", yl, [0, 90, 180, 270, 360], nice(lo, hi, 6), v => v + "°", yf);
  curves.forEach(c => {{ let d = ""; for (let a = 0; a <= 360; a += 3) d += (a ? "L" : "M") + sx(a) + " " + sy(c.f(a));
    el("path", {{d, fill: "none", stroke: c.color, "stroke-width": 2, "stroke-dasharray": c.dash || ""}}, svg); }});
  const ang = +document.getElementById("ang").value;
  el("line", {{x1: sx(ang), x2: sx(ang), y1: m.t, y2: H - m.b, stroke: css("--accent"), "stroke-dasharray": "3 4"}}, svg);
  const off = {{}};
  D.frames.forEach(f => {{ const k = f.theta; off[k] = (off[k] || 0) + 1; const x = sx(f.theta) + (off[k] - 1) * 7 - 7;
    const [a, b] = ci(f);
    el("line", {{x1: x, x2: x, y1: sy(a), y2: sy(b), stroke: css("--fg"), "stroke-width": 2}}, svg);
    el("circle", {{cx: x, cy: sy(val(f)), r: 4.5, fill: f.settling ? css("--panel") : css("--fg"), stroke: css("--fg"), "stroke-width": 2}}, svg);
    hover(el("circle", {{cx: x, cy: sy(val(f)), r: 11, fill: "transparent"}}, svg), `${{f.t}} ${{f.what}}: ${{yf(val(f))}} [${{yf(a)}}, ${{yf(b)}}]${{f.settling ? " (settling)" : ""}}`);
  }});
}}

function chartHist() {{
  const svg = document.getElementById("c-h"), W = 480, H = 260, m = {{l: 44, r: 12, t: 10, b: 40}};
  const A = D.angle[document.getElementById("incl").checked ? "all" : "settled"];
  const mx = Math.max(...A.histZ, ...A.histE);
  const [sx, sy] = frame(svg, W, H, m, [-90, 90], [0, mx * 1.08], "difference from the central direction (°)", "resamples", [-90, -45, 0, 45, 90], nice(0, mx, 4), v => (v > 0 ? "+" : "") + v + "°", v => v.toFixed(0));
  const bw = (sx(5) - sx(0)) / 2 - 1;
  A.histZ.forEach((v, i) => el("rect", {{x: sx(-90 + i * 5), y: sy(v), width: bw, height: sy(0) - sy(v), fill: css("--fg")}}, svg));
  A.histE.forEach((v, i) => el("rect", {{x: sx(-90 + i * 5) + bw + 1, y: sy(v), width: bw, height: sy(0) - sy(v), fill: css("--accent")}}, svg));
}}

function table() {{
  const A = D.angle["settled"], loo = Object.fromEntries(A.loo.map(l => [l.t + "|" + l.theta + "|" + l.dz, l]));
  const looById = {{}}; A.loo.forEach((l, i) => looById[i] = l);
  const res = {{}}; A.resid.forEach(r => res[r.id] = r);
  const settled = D.frames.filter(f => !f.settling);
  document.getElementById("rows").innerHTML = D.frames.map(f => {{
    const i = settled.indexOf(f), l = i >= 0 ? A.loo[i] : null, r = res[f.id];
    return `<tr class="${{f.settling ? "settling" : ""}}"><td>${{f.t}}</td><td>${{f.what}}${{f.settling ? " (settling)" : ""}}</td><td class="num">${{f.theta}}°</td><td class="num">${{f.lines}}</td>` +
      `<td class="num">${{sgn(f.d.toFixed(1))}} [${{f.d_ci[0].toFixed(1)}}, ${{f.d_ci[1].toFixed(1)}}]</td><td class="num">${{f.d_sd.toFixed(1)}}</td>` +
      `<td class="num">${{sgn(f.h.toFixed(3))}} [${{f.h_ci[0].toFixed(3)}}, ${{f.h_ci[1].toFixed(3)}}]</td>` +
      `<td class="num">${{r ? Math.abs(r.s_resid_se).toFixed(0) + "×" : "—"}}</td><td class="num">${{l ? sgn(l.dz) + "° / " + sgn(l.de) + "°" : "—"}}</td></tr>`; }}).join("");
}}

// ---------------------------------------------------------------- 3D plane
const cv = document.getElementById("plane"), g = cv.getContext("2d");
let az = rad(-35), elv = rad(32);
function project(x, y, z, W, H, s) {{ const ca = Math.cos(az), sa = Math.sin(az), ce = Math.cos(elv), se = Math.sin(elv);
  const X = x * ca - y * sa, Y = x * sa + y * ca; return [W / 2 + X * s, H * 0.56 - (Y * se + z * ce) * s, Y * ce - z * se]; }}
function drawPlane() {{
  const W = cv.width, H = cv.height, s = W / 95, ex = +document.getElementById("ex").value, h = (x, y) => (F.hx * x + F.hy * y) * ex;
  g.clearRect(0, 0, W, H); const N = 10, L = 25, quads = [];
  for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) {{ const x0 = -L + 2 * L * i / N, x1 = x0 + 2 * L / N, y0 = -L + 2 * L * j / N, y1 = y0 + 2 * L / N;
    const P = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].map(([x, y]) => project(x, y, h(x, y), W, H, s)); quads.push({{P, z: P.reduce((a, p) => a + p[2], 0) / 4, alt: (i + j) % 2}}); }}
  quads.sort((a, b) => b.z - a.z).forEach(q => {{ g.beginPath(); q.P.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath();
    g.fillStyle = q.alt ? css("--surface2") : css("--surface"); g.fill(); g.strokeStyle = css("--rule"); g.lineWidth = 1; g.stroke(); }});
  const o = project(-L, -L, h(-L, -L), W, H, s);
  [["X", L, -L], ["Y", -L, L]].forEach(([n, x, y]) => {{ const p = project(x, y, h(x, y), W, H, s); g.strokeStyle = css("--muted"); g.lineWidth = 2;
    g.beginPath(); g.moveTo(o[0], o[1]); g.lineTo(p[0], p[1]); g.stroke(); g.fillStyle = css("--fg"); g.font = "600 22px " + css("--mono"); g.fillText("+" + n, p[0] + 6, p[1] + 6); }});
  const incl = document.getElementById("incl").checked, maxd = Math.max(...D.frames.map(f => Math.abs(f.d))), seen = {{}};
  D.frames.filter(f => incl || !f.settling).forEach(f => {{ const t = rad(f.theta), dx = Math.cos(t), dy = Math.sin(t), R = 23;
    const a = project(-dx * R, -dy * R, h(-dx * R, -dy * R) + .3, W, H, s), b = project(dx * R, dy * R, h(dx * R, dy * R) + .3, W, H, s);
    g.strokeStyle = f.d >= 0 ? css("--pos") : css("--neg"); g.globalAlpha = f.settling ? .45 : .85; g.lineWidth = 2 + 8 * Math.abs(f.d) / maxd; g.lineCap = "round";
    g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke(); g.globalAlpha = 1;
    if (!seen[f.theta]) {{ seen[f.theta] = 1; g.fillStyle = css("--fg"); g.font = "18px " + css("--mono"); g.fillText(f.theta + "°", b[0] + 8, b[1] + 6); }} }});
  const ta = rad(+document.getElementById("ang").value), tx = Math.cos(ta), ty = Math.sin(ta), R3 = 24;
  const p0 = project(-tx * R3, -ty * R3, h(-tx * R3, -ty * R3) + .6, W, H, s), p1 = project(tx * R3, ty * R3, h(tx * R3, ty * R3) + .6, W, H, s);
  g.setLineDash([10, 8]); g.strokeStyle = css("--accent"); g.lineWidth = 3; g.beginPath(); g.moveTo(p0[0], p0[1]); g.lineTo(p1[0], p1[1]); g.stroke(); g.setLineDash([]);
  const u = rad(F.upZ), q0 = project(0, 0, h(0, 0) + .6, W, H, s), q1 = project(Math.cos(u) * 16, Math.sin(u) * 16, h(Math.cos(u) * 16, Math.sin(u) * 16) + .6, W, H, s);
  g.strokeStyle = css("--fg"); g.fillStyle = css("--fg"); g.lineWidth = 3; g.beginPath(); g.moveTo(q0[0], q0[1]); g.lineTo(q1[0], q1[1]); g.stroke();
  const an = Math.atan2(q1[1] - q0[1], q1[0] - q0[0]); g.beginPath(); g.moveTo(q1[0], q1[1]);
  g.lineTo(q1[0] - 16 * Math.cos(an - .4), q1[1] - 16 * Math.sin(an - .4)); g.lineTo(q1[0] - 16 * Math.cos(an + .4), q1[1] - 16 * Math.sin(an + .4)); g.closePath(); g.fill();
  g.font = "600 18px " + css("--body"); g.fillText("uphill", q1[0] + 8, q1[1] - 8);
}}
let drag = null;
cv.addEventListener("pointerdown", e => {{ drag = [e.clientX, e.clientY, az, elv]; cv.setPointerCapture(e.pointerId); }});
cv.addEventListener("pointermove", e => {{ if (!drag) return; az = drag[2] + (e.clientX - drag[0]) * .01; elv = Math.max(rad(5), Math.min(rad(85), drag[3] + (e.clientY - drag[1]) * .01)); drawPlane(); }});
cv.addEventListener("pointerup", () => drag = null);

// ---------------------------------------------------------------- update
function update() {{
  const incl = document.getElementById("incl").checked; F = doFit(incl);
  const a = +document.getElementById("ang").value, sl = slope(a);
  document.getElementById("ang-v").textContent = a + "°";
  document.getElementById("ex-v").textContent = (+document.getElementById("ex").value) + "×";
  document.getElementById("pred").innerHTML = `slope along the line  <strong>${{sgn(sl.toFixed(2))}}</strong> nm/nm (${{deg(Math.atan(Math.abs(sl))).toFixed(0)}}° ${{sl >= 0 ? "uphill" : "downhill"}})<br>` +
    `predicted catch-up   <strong>${{sgn(errPred(a).toFixed(1))}}</strong> nA (from the plane)<br>error-only cosine    ${{sgn(errFit(a).toFixed(1))}} nA`;
  document.getElementById("fitnote").textContent = incl ? `Fit with all ${{F.n}} frames: uphill ${{F.upZ.toFixed(0)}}° from the height, ${{F.upE.toFixed(0)}}° from the error. The tilt was still changing in the first two minutes, so these frames pull the fit.`
    : `Fit with the ${{F.n}} settled frames: uphill ${{F.upZ.toFixed(0)}}° from the height, ${{F.upE.toFixed(0)}}° from the error alone.`;
  chartSD();
  chartAngle("c-s", f => f.h, f => f.h_ci, [{{f: slope, color: css("--accent")}}], "slope (nm/nm)", v => (+v).toFixed(2));
  chartAngle("c-e", f => f.d, f => f.d_ci, [{{f: errFit, color: css("--accent")}}, {{f: errPred, color: css("--muted"), dash: "6 5"}}], "trace − retrace (nA)", v => (+v).toFixed(0));
  chartHist(); drawPlane();
}}
["ang", "ex", "incl"].forEach(id => document.getElementById(id).addEventListener("input", update));
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {{ cards(); update(); }});
new MutationObserver(() => {{ cards(); update(); }}).observe(document.documentElement, {{attributes: true, attributeFilter: ["data-theme"]}});
cards(); table(); update();
</script>
"""
with open(os.path.join(DEST, "index.html"), "w", encoding="utf-8") as f:
    f.write(html)
print("written", os.path.join(DEST, "index.html"), len(html) // 1024, "KB")
print("settled: upZ %.1f (frames %.1f..%.1f, lines %.1f..%.1f)  upE %.1f (frames %.1f..%.1f)  r %.3f" % (
    A["upZ"], *A["frameZ"], *A["lineZ"], A["upE"], *A["frameE"], A["r"]))
