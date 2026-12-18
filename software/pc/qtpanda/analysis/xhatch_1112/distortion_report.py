"""Nov 12 17:53-17:58 cross-hatch window: why fast sweeps of the same morphology look different.

Builds docs/reviews/2026-11-19-xhatch-distortion/index.html (figures inline) from:
  fast  scan_1794524009211 (17:53:29-17:55:33): 195.3 lines/s, 1 sample/px  (A = #40, B = #45)
  ref   scan_1794524154014 (17:55:54-17:58:39): 10.3 lines/s, ~17 samples/px (the loop can follow)
Images are rendered exactly as the replay player shows them (sweep_player.Player._disp).
    python distortion_report.py
"""
import base64, io, json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(QT)))
sys.path[:0] = [QT, os.path.join(QT, "replay")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTPANDA_SETTINGS"] = os.path.join(QT, "tests", "_tmp", "xhatch_1112_report.ini")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PySide6 import QtWidgets
import data_paths, frame_logger
import sweep_player as SP

DAY = os.path.join(data_paths.DATA_ROOT, "2026-Nov-12")
FAST = os.path.join(DAY, "scan_1794524009211_s1794523836562.frames")
REF = os.path.join(DAY, "scan_1794524154014_s1794523836562.frames")
OUT = os.path.join(REPO, "docs", "reviews", "2026-11-19-xhatch-distortion")
NM_PER_Z = 0.000305175781 * 3.0 / 16.0        # 20-bit position unit -> nm (DAC LSB/16 x V/LSB x nm/V)
NM_PER_PX = 30.0 / 256
H = 256
A_I, B_I = 40, 45

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
P = {}
for key, fp in (("fast", FAST), ("ref", REF)):
    d = SP.DayData(fp)
    P[key] = (d, SP.Player(d), list(frame_logger.read_records(fp)))


def disp(key, i, ch="error"):
    d, w, _ = P[key]
    raw, _idx, s = d.image(i, ch)
    return np.asarray(w._disp(raw, i, ch), float), s


def recs(key, i):
    d, _w, rr = P[key]
    s = d.sweeps[i][2]
    return rr[s["first_record"]: s["last_record"] + 1], s


def tag(s):
    return f"{'▲' if s['dir'] == 'up' else '▼'} {'Y' if s['transposed'] else 'X'}-fast"


def fig64(fig):
    b = io.BytesIO(); fig.savefig(b, format="png", dpi=110, bbox_inches="tight"); plt.close(fig)
    return base64.b64encode(b.getvalue()).decode()


def show(ax, img, title):
    a = np.nan_to_num(img, nan=np.nanmedian(img))
    lo, hi = np.percentile(a, [2, 98])
    ax.imshow(a, cmap="viridis", vmin=lo, vmax=hi, interpolation="nearest")
    ax.set_title(title, fontsize=8); ax.set_xticks([]); ax.set_yticks([])


def best_corr(a, b, maxs=40):
    """Pearson r of two displayed images (row medians removed) at the best shift within ±maxs."""
    def prep(x):
        x = np.nan_to_num(x, nan=np.nanmedian(x)); x = x - np.median(x, axis=1, keepdims=True)
        return (x - x.mean()) / (x.std() or 1)
    a, b = prep(a), prep(b); best = (-1, 0, 0)
    for dy in range(-maxs, maxs + 1, 2):
        for dx in range(-maxs, maxs + 1, 2):
            x = a[max(0, dy):H + min(0, dy), max(0, dx):H + min(0, dx)]
            y = b[max(0, -dy):H + min(0, -dy), max(0, -dx):H + min(0, -dx)]
            r = float(np.mean((x - x.mean()) * (y - y.mean())) / ((x.std() * y.std()) or 1))
            best = max(best, (r, dy, dx))
    return best


facts = {}
html_figs = []

# 1. reference (slow) sweeps vs fast sweeps, error + Z
fig, axs = plt.subplots(2, 4, figsize=(12, 6.4))
for k, i in enumerate(range(4)):
    img, s = disp("ref", i); show(axs[0, k], img, f"REF #{i} {tag(s)} error (10 lines/s)")
for k, i in enumerate((42, 43, A_I, B_I)):
    img, s = disp("fast", i); show(axs[1, k], img, f"FAST #{i} {tag(s)} error (195 lines/s)" + (" = A" if i == A_I else " = B" if i == B_I else ""))
html_figs.append(("Same place, slow vs fast", fig64(fig),
    "Top: the slow scan at 17:55:54 (10.3 lines/s, ~17 samples per pixel, current 60-90 % in range). "
    "Bottom: the fast scan your A and B come from (195 lines/s, 1 sample per pixel). All rendered exactly as "
    "the player shows them. The slow sweeps agree with each other far better than the fast ones (section 6)."))

fig, axs = plt.subplots(2, 4, figsize=(12, 6.4))
for k, i in enumerate(range(4)):
    img, s = disp("ref", i, "z_trace"); show(axs[0, k], img, f"REF #{i} {tag(s)} Z")
for k, i in enumerate((42, 43, A_I, B_I)):
    img, s = disp("fast", i, "z_trace"); show(axs[1, k], img, f"FAST #{i} {tag(s)} Z")
html_figs.append(("Z channel: a plane, not morphology", fig64(fig),
    "The Z channel of every sweep is dominated by the sample tilt (a gradient across the image); "
    "the morphology lives in the error channel."))

# 2. timing
rr, s = recs("fast", B_I)
tick = np.diff([r["tick"] for r in rr]).astype(float) * 10e-3
pc = np.diff([r["t"] for r in rr]) * 1e3
fig, ax = plt.subplots(1, 2, figsize=(11, 3))
ax[0].plot(tick, ".", ms=3); ax[0].set_title(f"B #{B_I}: firmware tick period per line (ms)", fontsize=9)
ax[0].set_ylim(0, 12); ax[1].plot(pc, ".", ms=3, color="C1")
ax[1].set_title(f"B #{B_I}: PC arrival interval per line (ms)", fontsize=9)
facts["tick_ms"] = float(np.median(tick)); facts["tick_spread"] = float(tick.max() - tick.min())
facts["pc_p95"] = float(np.percentile(pc, 95)); facts["pc_med"] = float(np.median(pc))
html_figs.append(("1. The 'TIMING? 120.80 lines/s' flag is not a scan distortion", fig64(fig),
    f"The firmware stamps every line at exactly {facts['tick_ms']:.2f} ms (spread {facts['tick_spread']:.3f} ms). "
    f"The PC receives them in bursts (median {facts['pc_med']:.1f} ms, 95th percentile {facts['pc_p95']:.0f} ms): "
    "USB/OS batching. The flag compares PC arrival time with the nominal rate, so it misfires here. "
    "Geometry is placed by line number, so B has no timing distortion."))

# 3. tilt: line-mean Z
fig, ax = plt.subplots(1, 2, figsize=(11, 3.4))
tilts = {}
for key, idxs, a in (("ref", range(4), ax[0]), ("fast", (42, 43, A_I, B_I), ax[1])):
    for i in idxs:
        rr, s = recs(key, i)
        zm = np.array([np.mean(r["z"][:H]) for r in rr]) * NM_PER_Z
        a.plot(zm - zm[0], label=f"#{i} {tag(s)}")
        tilts[(key, i)] = (zm.max() - zm.min())
    a.set_xlabel("line (slow axis)"); a.set_ylabel("line-mean Z (nm, rel.)"); a.legend(fontsize=7)
    a.set_title("REF (slow)" if key == "ref" else "FAST", fontsize=9)
facts["tilt_y_nm"] = float(np.median([v for (k, i), v in tilts.items() if k == "fast" and i in (42, 43)]))
facts["tilt_x_nm"] = float(np.median([v for (k, i), v in tilts.items() if k == "fast" and i in (A_I, B_I)]))
html_figs.append(("2. A large Z gradient along Y (5-9 nm across the field)", fig64(fig),
    f"Line-mean Z across a sweep. X-fast sweeps (slow axis = Y) walk ~{facts['tilt_y_nm']:.1f} nm across the 30 nm "
    "field in the fast scan and ~5-6 nm in the slow one, and the down sweep walks back: it is tied to Y position. "
    f"Y-fast sweeps (slow axis = X) move ~{facts['tilt_x_nm']:.1f} nm. But Z along a Y-fast line (section 3) changes far "
    "less than this even in the slow scan (~1.3 nm), so the gradient is only partly a sample tilt; part depends on "
    "scan speed (loop winding or scanner Y-Z coupling). Not separated yet. The REF #2 jump near line 200 is a sudden "
    "~10 nm Z step (tip or surface event). Units: 20-bit Z position, 1 unit = DAC LSB/16 = {NM_PER_Z*1e5:.2f}e-5 nm "
    "(nominal piezo 3 nm/V, unverified)."))

# 4. within-line Z: can the loop follow a Y-fast line?
fig, ax = plt.subplots(1, 2, figsize=(11, 3.4))
spans = {}
for key, i, a in (("fast", A_I, ax[0]), ("ref", 2, ax[1])):
    rr, s = recs(key, i)
    for k in (40, 128, 216):
        z = np.asarray(rr[k]["z"], float) * NM_PER_Z
        a.plot(np.arange(2 * H) * NM_PER_PX, z - z[:H].mean(), lw=0.8, label=f"line {k}")
    a.axvline(H * NM_PER_PX, color="k", lw=0.5)
    a.set_title(f"{'FAST A' if key == 'fast' else 'REF'} #{i} {tag(s)}: Z along the line (fwd | back)", fontsize=9)
    a.set_xlabel("position along the record (nm; forward then back)"); a.set_ylabel("Z (nm, rel.)"); a.legend(fontsize=7)
    spans[key] = float(np.median([np.ptp(np.asarray(r["z"][:H], float)) for r in rr]) * NM_PER_Z)
facts["span_fast"], facts["span_ref"] = spans["fast"], spans["ref"]
rr, _s = recs("fast", A_I)
slew = [np.percentile(np.abs(np.diff(np.asarray(r["z"][:H], float))), 95) for r in rr]
facts["slew_nm_per_ms_fast"] = float(np.median(slew) * NM_PER_Z / 0.01)      # 10 us per pixel
facts["needed_nm_per_ms"] = float(facts["tilt_y_nm"] / 2.56)
html_figs.append(("3. In fast Y-fast lines the loop cannot follow the tilt: it is nearly constant height", fig64(fig),
    f"Within one Y-fast line the surface rises ~{facts['tilt_y_nm']:.1f} nm, but Z moves only "
    f"~{facts['span_fast']:.2f} nm in the fast scan (median per line) against ~{facts['span_ref']:.2f} nm in the slow one. "
    "In the fast lines Z moves in straight ramps with sharp kinks: the integral-only loop (KI 4, KP 0) is slewing at "
    f"its maximum rate on a saturated error (no current or clipped), ~{facts['slew_nm_per_ms_fast']:.3f} nm/ms, while "
    f"following the Y gradient within a 2.56 ms pass would need ~{facts['needed_nm_per_ms']:.1f} nm/ms. So in A and B "
    "the tip is effectively at constant height along each line: the error image shows where the surface happens to "
    "come within tunnelling range (no current ~60 %, clipped ~15 %). Band widths and edge positions follow the "
    "line's Z level, which wanders slowly from line to line, not the morphology alone. That is why the same features "
    "grow, shrink, slant and slide between sweeps."))

# 5. fwd/back lag per sweep
def lag(rr, maxs=80):
    out = []
    for r in rr[::8]:
        a = np.asarray(r["err"][:H], float); b = np.asarray(r["err"][H:][::-1], float)
        a, b = a - a.mean(), b - b.mean(); best = (-2, 0)
        for s_ in range(-maxs, maxs + 1):
            x, y = (a[s_:], b[:H - s_]) if s_ >= 0 else (a[:H + s_], b[-s_:])
            if x.std() > 0 and y.std() > 0:
                best = max(best, (np.corrcoef(x, y)[0, 1], s_))
        if best[0] > 0.3:
            out.append(best[1])
    return np.median(out) if out else np.nan


fig, ax = plt.subplots(figsize=(11, 3.2))
L = {}
for key, n in (("fast", len(P["fast"][0].sweeps)), ("ref", len(P["ref"][0].sweeps))):
    for i in range(n):
        rr, s = recs(key, i)
        if s["partial"]:
            continue
        L[(key, i)] = (lag(rr) * NM_PER_PX, s)
for key, mk in (("fast", "o"), ("ref", "s")):
    for tr, col in ((False, "C0"), (True, "C3")):
        pts = [(s["t_start"], v) for (k, i), (v, s) in L.items() if k == key and bool(s["transposed"]) == tr]
        if pts:
            t0 = P["fast"][0].sweeps[0][2]["t_start"]
            ax.plot([p[0] - t0 for p in pts], [p[1] for p in pts], mk, color=col, ms=4,
                    label=f"{key} {'Y' if tr else 'X'}-fast")
ax.set_xlabel("s since 17:53:29"); ax.set_ylabel("fwd vs back shift (nm)"); ax.legend(fontsize=7)
fl = [v for (k, i), (v, s) in L.items() if k == "fast" and np.isfinite(v)]
rl = [v for (k, i), (v, s) in L.items() if k == "ref" and np.isfinite(v)]
facts["lag_fast"] = float(np.median(fl)); facts["lag_ref"] = float(np.median(rl)) if rl else float("nan")
html_figs.append(("4. Forward and back halves disagree by several nm: features are displaced along the fast axis", fig64(fig),
    f"Each record holds the forward and the back pass of the same line. The shift that best aligns them is "
    f"~{facts['lag_fast']:.1f} nm in the fast scan vs ~{facts['lag_ref']:.1f} nm in the slow one. "
    "Loop lag (and any piezo hysteresis) puts each feature late in the scan direction by about half of that, so the "
    "displayed pass is shifted along the fast axis, with comet-like tails behind clipped features (the horizontal streaks)."))

# 6. similarity matrix
fast_full = [i for i in range(len(P["fast"][0].sweeps)) if not P["fast"][0].sweeps[i][2]["partial"]]
sel = [i for i in fast_full if 30 <= i <= 56]
imgs = {("fast", i): disp("fast", i)[0] for i in sel}
for i in range(6):
    imgs[("ref", i)] = disp("ref", i)[0]
keys = [("ref", i) for i in range(6)] + [("fast", i) for i in sel]
M = np.full((len(keys), len(keys)), np.nan)
for a in range(len(keys)):
    for b in range(a, len(keys)):
        M[a, b] = M[b, a] = 1.0 if a == b else best_corr(imgs[keys[a]], imgs[keys[b]], 24)[0]
labs = [f"{k[0][0].upper()}{k[1]} {tag((P[k[0]][0].sweeps[k[1]][2]))}" for k in keys]
fig, ax = plt.subplots(figsize=(10, 9))
im = ax.imshow(M, cmap="magma", vmin=0, vmax=0.8)
ax.set_xticks(range(len(keys))); ax.set_xticklabels(labs, rotation=90, fontsize=6)
ax.set_yticks(range(len(keys))); ax.set_yticklabels(labs, fontsize=6); plt.colorbar(im, fraction=0.04)
groups = {}
for a in range(len(keys)):
    for b in range(a + 1, len(keys)):
        sa, sb = P[keys[a][0]][0].sweeps[keys[a][1]][2], P[keys[b][0]][0].sweeps[keys[b][1]][2]
        if keys[a][0] != keys[b][0] or sa["transposed"] != sb["transposed"]:
            continue
        g = (keys[a][0], "Y" if sa["transposed"] else "X", "same dir" if sa["dir"] == sb["dir"] else "opposite dir")
        groups.setdefault(g, []).append(M[a, b])
facts["groups"] = {" / ".join(g): (float(np.median(v)), len(v)) for g, v in sorted(groups.items())}
facts["AB"] = best_corr(imgs[("fast", A_I)], imgs[("fast", B_I)], 40)
html_figs.append(("5. Sweep-to-sweep agreement: direction matters, and slow beats fast", fig64(fig),
    "Pearson r between displayed error images (line offsets removed, best shift within ±24 px). "
    "R = slow reference, F = fast scan. Median r by group: "
    + "; ".join(f"{g}: {m:.2f} (n={n})" for g, (m, n) in facts["groups"].items())
    + f". A vs B: r = {facts['AB'][0]:.2f} at shift (rows {facts['AB'][1]}, cols {facts['AB'][2]})."))

# write page
os.makedirs(OUT, exist_ok=True)
json.dump({k: (v if not isinstance(v, tuple) else list(v)) for k, v in facts.items()},
          open(os.path.join(OUT, "facts.json"), "w"), indent=1, default=str)
sections = "\n".join(f"<section><h2>{t}</h2><p>{c}</p><img src='data:image/png;base64,{b}'></section>"
                     for t, b, c in html_figs)
summary = f"""
<ul>
<li><b>A (#40, ▲) and B (#45, ▼) are both Y-fast sweeps</b> of the cross-hatch, 8 s apart, from the
fast scan (195.3 lines/s, 1 sample/pixel, KI 4, KP 0, 500 pA, 30 nm).</li>
<li><b>Main distortion: the loop is slew-limited, so A and B are near constant-height slices.</b> Within a line Z
moves only ~{facts['span_fast']:.2f} nm, in straight max-rate ramps (~{facts['slew_nm_per_ms_fast']:.3f} nm/ms vs
~{facts['needed_nm_per_ms']:.1f} nm/ms needed). The error image shows where the surface crosses tunnelling range at the
line's current Z level; that level wanders from line to line, so features grow, shrink, slant and slide.</li>
<li><b>A 5-9 nm Z gradient tied to Y</b> (larger in the fast scan) makes this worse. It is only partly sample
tilt: lines along Y see much less of it even in the slow scan. Speed-dependent part not yet explained.</li>
<li><b>Fast-axis displacement:</b> forward and back passes disagree by ~{facts['lag_fast']:.1f} nm
(slow scan ~{facts['lag_ref']:.1f} nm): loop lag shifts features along the scan direction and draws the streaks.</li>
<li><b>Not mainly up vs down:</b> fast sweeps agree poorly with each other in every combination (median r ~0.1-0.15,
same and opposite direction alike); the slow Y-fast pair agrees at r ~0.46. A vs B r = {facts['AB'][0]:.2f}. The
distortion is speed and loop driven, not a direction-specific mapping error.</li>
<li><b>Not a distortion:</b> the "TIMING? 120.80 lines/s" flag. Firmware lines are exactly {facts['tick_ms']:.2f} ms;
only PC arrival is bursty.</li>
<li><b>To image this morphology faithfully:</b> scan slower (the 10 lines/s reference holds 60-90 % in range), or
remove the tilt first (plane / slope compensation, or rotate so the fast axis runs along the level direction X),
and/or add loop bandwidth (KP) within the stability limit.</li>
</ul>"""
html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Cross-hatch Distortions</title>
<style>body{{font-family:Segoe UI,system-ui,sans-serif;max-width:1150px;margin:24px auto;padding:0 16px;
background:#fafafa;color:#222;line-height:1.45}}h1{{font-size:22px}}h2{{font-size:17px;margin-top:28px}}
img{{max-width:100%;border:1px solid #ddd;background:#fff}}section{{margin-bottom:18px}}
.meta{{color:#666;font-size:13px}}</style></head><body>
<h1>Nov 12, 17:53-17:58: why A and B show the same morphology differently</h1>
<p class="meta">Source: TeamUpdate/data/2026-Nov-12, scan_1794524009211 (fast) and scan_1794524154014 (slow
reference). Built by software/pc/qtpanda/analysis/xhatch_1112/distortion_report.py. Physical orientation
unverified (D69/Q-g); cross-hatch odd placement as the player had it.</p>
<h2>Summary</h2>{summary}
{sections}
</body></html>"""
open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(html)
print(json.dumps(facts, indent=1, default=str))
print("wrote", os.path.join(OUT, "index.html"))
