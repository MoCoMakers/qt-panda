"""Execution-sequence report for 2026-Dec-17 (the Claude-run bench session), self-contained HTML.

    python analysis/dec17/build_execution_report.py

Writes <DATA_ROOT>/2026-Dec-17/EXECUTION-REPORT-2026-12-17.html (so make_bundle ships it) and a copy
under docs/reviews/2026-12-17-dec17-au111/execution/.  Sources: TIMELINE.json (test domains =
bracket level 4, setting changes = level 6, location = level 7), the session journals (every Claude
step is a note with src 'agent'; operator commands are src 'human'), the sweep indexes via
sweep_player.DayData (quick-look numbering and per-sweep measures, cached in tests/_tmp/dec17/), and
the figures written during the session under tests/_tmp/ (embedded as base64).  Lengths nominal.
"""
import os, sys, json, glob, html, base64, datetime, collections
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
REPO = os.path.abspath(os.path.join(QT, "..", "..", ".."))
for p in (QT, os.path.join(QT, "replay"), os.path.join(QT, "analysis")):
    if p not in sys.path:
        sys.path.insert(0, p)
import numpy as np
import data_paths
import sweep_player as sp
import reconstruct as rc
import quicklook as ql

DAYN = "2026-Dec-17"
DAY = os.path.join(data_paths.DATA_ROOT, DAYN)
TMP = os.path.join(QT, "tests", "_tmp")
TL = json.load(open(os.path.join(DAY, "TIMELINE.json"), encoding="utf-8"))
hms = lambda t: datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S")
E = html.escape

# ------------------------------------------------------------------ per-sweep measures (cached)
cache = os.path.join(TMP, "dec17", "sweep_measures.json")
if os.path.exists(cache):
    SW = json.load(open(cache, encoding="utf-8"))
else:
    D = sp.DayData(DAYN)
    SW = []
    for i, (fp, ix, s) in enumerate(D.sweeps):
        st = ix["settings"]
        row = dict(n=int(str(D.numbers[i]).lstrip("#")), rec=os.path.basename(fp)[5:18], dir=s["dir"], t=s["t_start"],
                   partial=bool(s.get("partial")), lines=s.get("lines"), size=s.get("scan_size_nm") or st.get("scan_size_nm"),
                   px=st.get("pixels_per_line"), rate=st.get("realised_line_rate_hz"))
        try:
            e = np.asarray(D.image(i, "e_trace")[0], float); z = np.asarray(D.image(i, "z_trace")[0], float)
            I = rc.linearize_err(e, rc.setlog_of(int(s.get("setpoint_lsb") or st.get("setpoint_lsb") or 160)))
            meas = np.isfinite(e); nm = max(meas.sum(), 1)
            inr = meas & (I >= ql.FLOOR_CT) & (I < ql.CLIP_CT) & (np.abs(z) < rc.MAX_Z)
            lnI = np.where(inr, np.log(np.maximum(I, 1.0)), np.nan)
            J = ql.d2_rows(lnI); ok = np.isfinite(J)
            row.update(inr=round(float(inr.sum() / nm), 3), lost=round(float(((I < ql.FLOOR_CT) & meas).sum() / nm), 3),
                       clip=round(float(((I >= ql.CLIP_CT) & meas).sum() / nm), 3),
                       vib=round(float((J[ok] > ql.VIB_THR).mean()), 3) if ok.any() else None)
        except Exception as ex:
            row.update(err=str(ex))
        SW.append(row)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    json.dump(SW, open(cache, "w", encoding="utf-8"))

# ------------------------------------------------------------------ domains from the timeline
L = collections.defaultdict(list)
for b in TL["brackets"]:
    L[b["level"]].append(b)
for v in L.values():
    v.sort(key=lambda b: b["t0"])
DOMS = L[4]


def dom_of(t):
    for i, b in enumerate(DOMS):
        if b["t0"] <= t <= b["t1"] + 1:
            return i
    return None


def setting_of(b):
    for s in L[6]:
        if abs(s["t0"] - b["t0"]) < 1:
            return s["label"]
    return ""


def detail_of(b):
    for r in TL["regions"]:
        if r["kind"] == "scanning" and abs(r["t0"] - b["t0"]) < 1:
            return r.get("detail", "").split(" | ")[-1]
    return ""


# ------------------------------------------------------------------ execution sequence from the journals
SEQ = []
for jf in sorted(glob.glob(os.path.join(DAY, "session_*.jsonl"))):
    for ln in open(jf, encoding="utf-8"):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        dd = r.get("data") or {}; src = r.get("src"); t = r.get("t")
        if r.get("type") == "note" and src == "agent":
            SEQ.append((t, "Claude", dd.get("text", "")))
        elif r.get("type") == "note" and src == "auto" and (dd.get("text", "").startswith(("firmware differs", "CLIP GUARD", "ISR rate"))
                                                            or "dropped line" in dd.get("text", "")):
            SEQ.append((t, "GUI auto", dd.get("text", "")))
        elif r.get("type") == "command" and src == "human":
            c = dd.get("cmd", "")
            if c.split(" ")[0] in ("RUN", "HALT", "APRH", "ENGA", "RTRC", "MTMV", "BIAS", "NOIS", "SCSZ"):
                who = "Claude (bridge, journaled 'human')" if c.split(" ")[0] in ("RTRC", "ENGA") and t > datetime.datetime(2026, 12, 17, 20, 30).timestamp() else "Operator"
                SEQ.append((t, who, c))
for e in TL["events"]:
    if e["label"].startswith(("Operator (chat)", "FLASH", "NOTE: RTRC")):
        SEQ.append((e["t"], "Operator chat / context", e["label"]))
SEQ.sort(key=lambda x: x[0])
# collapse repeated operator SCSZ/RUN bursts
seq2 = []
for x in SEQ:
    if seq2 and x[1] == seq2[-1][1] == "Operator" and x[0] - seq2[-1][0] < 2:
        seq2[-1] = (seq2[-1][0], "Operator", seq2[-1][2] + "; " + x[2])
    else:
        seq2.append(x)

# ------------------------------------------------------------------ recordings table
REC = collections.OrderedDict()
for s in sorted(SW, key=lambda r: r["t"]):
    REC.setdefault(s["rec"], []).append(s)


def med(v):
    v = [x for x in v if x is not None]
    return f"{np.median(v):.2f}" if v else "–"


rec_rows = []
for rec, ss in REC.items():
    full = [s for s in ss if not s["partial"] and "inr" in s]
    sizes = sorted({s["size"] for s in ss if s["size"]})
    di = dom_of(ss[0]["t"])
    oa = di is not None and DOMS[di]["label"].startswith(("Open-air", "FW 5.9 first CH"))
    rec_rows.append([rec, f"{hms(ss[0]['t'])}", f"#{ss[0]['n']}–#{ss[-1]['n']}", str(len(full)),
                     ", ".join(f"{z:g}" for z in sizes), f"{ss[0]['px']}", f"{(ss[0]['rate'] or 0):.1f}",
                     *(['n/a (open air)', '', ''] if oa else [med([s.get('inr') for s in full]), med([s.get('clip') for s in full]), med([s.get('vib') for s in full])]),
                     DOMS[di]["label"][:70] + ("…" if len(DOMS[di]["label"]) > 70 else "") if di is not None else "(between domains)"])

# ------------------------------------------------------------------ figures
FIG = [
    ("openair/scan_1797550019026_s1797549927380_moire.png", "Open-air run (18:26-18:56, FW 5.8): images, mean 2D power and pixel-stream spectrum. Pure pickup: 12.3 Hz comb (scan-only), 60 Hz, 18 kHz alias."),
    ("openair/timecourse.png", "Open-air raw tap: band strength vs time. The 12.3 Hz comb appears only after RUN; mains and 18 kHz are present throughout."),
    ("dec17/tex_116_117_167_168_183.png", "The 4 nm 'wave' (operator flag): chevron bands in rows, fixed fringe frequency along the line (~16 cycles/line = ~160 Hz) while people talked."),
    ("dec17/tex_208_209_210_213_214_215.png", "Same test in the quiet room (20:00-20:03): no chevron bands, no fixed-kx line, at 10 and 21.7 Hz."),
    ("dec17/periodicity/hb_all_185-207.png", "Herringbone hunt, 20 and 40 nm at several rates: peaks follow the step/terrace shapes; no herringbone. The 40 nm field shows the straight-edged patch at the top."),
    ("dec17/offmap_242_in_237.png", "Offset map: a 20 nm field at offset (0,+8) located inside the fresh 40 nm field: +Y offset moves the field DOWN in the displayed image."),
    ("dec17/offmap_247_in_237.png", "Patch located: the 15 nm field at (-7,-10) inside 40 nm #237; the ordered blob array in its upper half."),
    ("dec17/periodicity/patch_251-262.png", "Patch at 8 nm (10 and 21.7 Hz) and 4 nm: same spatial period at both rates and both sizes -> sample, not pickup."),
    ("dec17/stack/patch21x15_265-279.png", "8 nm, 21.7 Hz, 15-sweep registered average on the patch: LOO r 0.82-0.87, up vs down 0.89."),
    ("dec17/stack/patch4nm_293-304.png", "4 nm, 12-sweep average on the patch: LOO r 0.60-0.67."),
    ("dec17/stack/patch2p5nm_306-313.png", "2.5 nm, 8-sweep average: LOO r 0.36-0.44 (smallest field with repeatable structure); faint vertical column streaks."),
    ("dec17/stack/m7mV_8nm_385-397.png", "Best image: -7 mV / 250 pA, 8 nm, 13-sweep average, LOO r 0.84-0.94; stripe band (~0.77 nm) at the top."),
    ("dec17/stack/deep1nm_416-426.png", "1 nm: looks atomic but is two axis-aligned stripe sets (rows ~0.07 nm, X-locked 0.1 nm); up vs down r 0.25. Not atoms."),
    ("dec17/periodicity/subnm_428-454.png", "0.7 / 0.5 / 0.3 nm: X-locked 0.1 nm period (and 0.05 nm harmonic) dominates."),
]


def img(rel):
    p = os.path.join(TMP, rel.replace("/", os.sep))
    if not os.path.exists(p):
        return None
    return "data:image/png;base64," + base64.b64encode(open(p, "rb").read()).decode()


# ------------------------------------------------------------------ HTML
CSS = """
body{font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif;color:#1d232b;background:#fbfaf8;margin:0}
main{max-width:1180px;margin:0 auto;padding:28px 28px 80px}
h1{font-size:26px;margin:0 0 6px}h2{font-size:20px;margin:38px 0 10px;border-bottom:1px solid #d9d5cc;padding-bottom:4px}
h3{font-size:16px;margin:22px 0 6px}.lede{color:#4a525c;margin:0 0 14px}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0 14px}th,td{border-bottom:1px solid #e6e2da;padding:4px 7px;text-align:left;vertical-align:top}
th{background:#f1eee8;position:sticky;top:0}td.t{white-space:nowrap;font-variant-numeric:tabular-nums;color:#4a525c}
tr.Claude td:nth-child(2){color:#1f5fa8}tr.Operator td:nth-child(2){color:#8a4b08}tr.auto td:nth-child(2){color:#6b6f75}
pre{background:#f3f1ec;border:1px solid #e1ddd4;padding:10px 12px;overflow:auto;font-size:12.5px;line-height:1.45}
.k{background:#fff;border:1px solid #e1ddd4;border-radius:6px;padding:10px 14px;margin:8px 0}
figure{margin:14px 0}figure img{max-width:100%;border:1px solid #e1ddd4}figcaption{font-size:13px;color:#4a525c}
.tag{display:inline-block;font-size:11px;padding:1px 6px;border-radius:9px;background:#e9eef5;color:#1f5fa8;margin-right:4px}
nav a{margin-right:12px}code{background:#f1eee8;padding:0 3px;border-radius:3px}
"""


def table(head, rows, cls_of=None):
    h = "<table><tr>" + "".join(f"<th>{E(x)}</th>" for x in head) + "</tr>"
    for r in rows:
        cls = f' class="{cls_of(r)}"' if cls_of else ""
        h += f"<tr{cls}>" + "".join(f"<td{' class=t' if j == 0 else ''}>{E(str(x))}</td>" for j, x in enumerate(r)) + "</tr>"
    return h + "</table>"


H = [f"<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>Dec 17 execution report</title><style>{CSS}</style></head><body><main>"]
H.append("<h1>Dec 17, 2026 · Au(111) bench session: execution sequence</h1>")
H.append("<p class=lede>What Claude did while in control of the STM (19:20–21:11) and <b>why</b>: for every procedure the intent, the trigger, the question, the decision rule and the outcome, followed by every timed action, the settings, the "
         "assumptions, the algorithms as pseudocode and the key learnings. Built from the session journals, TIMELINE.json and the "
         "analysis outputs. <b>All lengths are nominal</b> (5 nm/V, never calibrated). Morphology is judged on the error trace (current).</p>")
H.append("<nav><a href=#summary>Summary</a><a href=#narrative>What and why</a><a href=#decisions>Decisions</a><a href=#recordings>Recordings</a>"
         "<a href=#assumptions>Assumptions</a><a href=#algorithms>Algorithms</a><a href=#learnings>Key learnings</a><a href=#open>Open issues</a><a href=#figures>Figures</a><a href=#glossary>Glossary</a><a href=#repro>Reproduce</a></nav>")

H.append("<h2 id=summary>Summary</h2><div class=k><ul>"
         "<li><b>Setup:</b> Mecca Pogo head, stainless piezo, preamp 1X; Au(111) ('good sample', operator). FW 5.9 flashed 18:57 (motor queue MOTQ).</li>"
         "<li><b>Loop-rate bug fixed first:</b> after the flash the control loop ran at 25 kHz (SETD default). At the same spot: in range 0.45 → 0.89, lost 0.39 → 0.04 after SETD 10.</li>"
         "<li><b>Calibration, relative:</b> the C8 zoom series (50 → 4 nm, same centre) scales as commanded to ±5–10 % on X and Y. Offset map: +X → right, +Y → down in the display, no swap; offsets move ~1.2× (not established).</li>"
         "<li><b>Loop:</b> the KI ladder (3.07–4.6) is flat: the gain is not the limit.</li>"
         "<li><b>Environment:</b> talking in the room puts acoustic pickup into fields below ~8 nm (the operator's 4 nm 'wave'); the quiet room gave vibration rows 0.00–0.02.</li>"
         "<li><b>Resolution:</b> repeatable structure down to 2–4 nm fields (features ~0.3 nm). Best stack: 8 nm at −7 mV/250 pA, leave-one-out r 0.84–0.94. Below 2 nm an X-locked 0.1 nm stripe dominates (likely X-DAC; hypothesis).</li>"
         "<li><b>Not established:</b> herringbone, atomic lattice (candidates 0.243/0.277/0.194 nm only), what the ordered pits are, any absolute length.</li></ul></div>")

# ---------------- narrative: one block per procedure (why first), its timed actions below
from execution_why import WHY, DECISIONS, GLOSSARY
H.append("<h2 id=narrative>What I did and why, step by step</h2><p class=lede>Each block is one procedure (a 'test domain', the same span as timeline row 4). "
         "It starts with what was being done and why, in plain words; then the trigger, the question, the decision rule and the outcome; "
         "then every timed action inside the span, taken from the journals. Terms are defined in the <a href=#glossary>Glossary</a>, methods in "
         "<a href=#algorithms>Algorithms</a>. RTRC/ENGA after 20:30 were sent by Claude through the copilot bridge although the journal tags them 'human'.</p>")
used = set()
for i, b in enumerate(DOMS):
    key = hms(b["t0"]); w = WHY.get(key, {})
    nxt = DOMS[i + 1]["t0"] if i + 1 < len(DOMS) else b["t1"] + 600
    lo_ = b["t0"] - 1 if i == 0 else b["t0"] - 1; hi_ = nxt - 1 if i + 1 < len(DOMS) else nxt
    acts = [(t, who, txt) for t, who, txt in seq2 if lo_ <= t < hi_]
    used.update(id(x) for x in acts)
    who = "Operator-driven (Claude watching)" if w.get("who") == "op" else "Claude in control"
    H.append(f"<div class=k id=d{i}><h3>{E(key)}–{E(hms(b['t1']))} · {E(w.get('intent', b['label']))}</h3>"
             f"<p><span class=tag>{E(who)}</span><span class=tag>timeline row 4</span> {E(b['label'])}</p>"
             f"<table><tr><th>why it was done (trigger)</th><td>{E(w.get('trigger', ''))}</td></tr>"
             f"<tr><th>question</th><td>{E(w.get('question', ''))}</td></tr>"
             f"<tr><th>decision rule</th><td>{E(w.get('rule', ''))}</td></tr>"
             f"<tr><th>outcome → next</th><td>{E(w.get('outcome', ''))}</td></tr>"
             f"<tr><th>settings (row 6)</th><td>{E(setting_of(b))}</td></tr>"
             f"<tr><th>detail</th><td>{E(detail_of(b))}</td></tr></table>"
             f"<details><summary>{len(acts)} timed actions in this span</summary>"
             + table(["time", "who", "what"], [[hms(t), who_, txt] for t, who_, txt in acts],
                     cls_of=lambda r: "Claude" if r[1] == "Claude" else ("Operator" if r[1].startswith("Operator") else "auto"))
             + "</details></div>")
pre = [(t, who, txt) for t, who, txt in seq2 if id((t, who, txt)) not in used and t < DOMS[0]["t0"]]
if pre:
    H.append("<h3>Before the first procedure</h3>" + table(["time", "who", "what"], [[hms(t), w_, x] for t, w_, x in pre]))

H.append("<h2 id=decisions>Decision log (judgement calls)</h2><p class=lede>The choices that were not dictated by a runbook, what was weighed, and the one call the operator corrected.</p>")
H.append(table(["time", "decision", "why / what was weighed"], [list(x) for x in DECISIONS]))
H.append("<h2 id=recordings>Recordings and sweep numbers</h2><p class=lede>Every recording of the day with its quick-look sweep numbers and medians over full sweeps "
         "(in range = 30 pA ≤ I < 94 nA and Z off the rails; vib = share of rows whose slow-axis second difference of ln I exceeds 0.539 e-folds). "
         "Bias and setpoint changes made mid-recording are not in the sweep metadata (see the sequence).</p>")
H.append(table(["scan_…", "start", "sweeps", "full", "nm", "px", "lines/s", "in range", "clip", "vib", "domain"], rec_rows))

H.append("<h2 id=assumptions>Assumptions</h2><ol>"
         "<li><b>Lengths are nominal:</b> 5 nm/V X/Y, 3 nm/V Z. The C8 series confirms the <i>ratios</i> between commanded sizes, not the absolute scale. Offsets appear to move ~1.2× the scan-size scale.</li>"
         "<li><b>Away is negative:</b> MTMV &lt; 0 moves the tip away from the sample (Dec 4 back-offs; today's approach counted +6636).</li>"
         "<li><b>Bias conversion:</b> V = −(DAC − 32768) × 91.55 µV, derived from the GUI's own readings (33587 → −75 mV, 32331 → +40 mV).</li>"
         "<li><b>Setpoint floor 200 pA</b> (D6) and <b>KI ≤ 4.6</b> (oscillation on the old head at 9): never crossed.</li>"
         "<li><b>Redlines:</b> R1 contact = &gt; 50 % of 400 status samples (2 s) at ≥ 30080 ADC counts → RTRC + HALT; Z near the retract rail = DAC &lt; 5000 (headroom ~0.15) → re-centre; R3 = Z peak-to-peak over 1 s &gt; 3× baseline → revert KI.</li>"
         "<li><b>A pattern is 'sample'</b> only if it keeps its spatial period (nm) when the line rate or the field size changes, appears in up and down sweeps, and survives registered averaging; pickup keeps its time frequency instead.</li>"
         "<li><b>Repeat</b> = registered correlation of band-passed ln I between sweeps (quick-look), or leave-one-out against the average of the others; a value is only meaningful against a control (unregistered, far offset or rotated template).</li>"
         "<li><b>Talking window</b> 19:20–~19:48 is from the operator's remark ('talking affects data below 8 nm', then leaving the room); the exact leave time is approximate.</li>"
         "<li><b>Quick-look shares</b> are image-based (per pixel), the live watcher used status samples (per 5 ms): they differ in level (e.g. 'lost' 0.47 vs 0.03) and are not interchangeable.</li></ol>")

H.append("<h2 id=algorithms>Key algorithms (pseudocode)</h2>")
ALG = [
    ("Rate fix (bridge routes SETD through the GUI calibration)",
     """# the GUI believed 100 kHz, the firmware ran 25 kHz -> a no-op SETD 10 would send nothing
HALT scan                           # SETD is refused while scanning (P8)
POST /command SETD 20   -> GUI: calibration 100->50 kHz, KI 4->8, sends SETD 20 + KIGA 8
POST /command SETD 10   -> GUI: 50->100 kHz, KI 8->4, sends KIGA 4 + SETD 10
verify DIAG dt_us == 10, overruns == 0
RAWD 8 (12.5 kHz raw tap); RUN cc; hands off 4 sweeps; quicklook A/B against the 25 kHz sweeps"""),
    ("Procedure stepper with redlines and auto re-centre (tests/_tmp/dec17/rig.ps1)",
     """for step in block:
    note(step.label); POST /scan/settings step.settings      # geometry change = new recording
    until step.secs elapsed:  every 2 s
        s = last 400 status samples (2 s at 200 Hz)
        if share(s.adc >= 30080) > 0.5:  RTRC; HALT; note(R1); stop          # contact
        if s.dac_z < 5000:                                                   # near the retract rail
            HALT; MTMV -900 (away); wait 25 s; APRH 90 1; wait trip; ENGA
            if |median(adc) - 160| > 120: note(no lock); stop
            re-apply step.settings; RUN cc; restart the step clock
note(block done)"""),
    ("Quick-look measures per sweep (analysis/quicklook.py)",
     """I = linearise(error trace, setpoint log)            # current in ADC counts
inr  = 9.6 <= I < 30000 and |Z| < Zmax ; lost = I < 9.6 ; clip = I >= 30000
lnI  = log(I) on inr pixels
vib  = share of rows with median|lnI[r] - (lnI[r-1]+lnI[r+1])/2| > 0.539
reg  = register(bandpass(lnI_prev_same_dir), bandpass(lnI))   # masked FFT cross-correlation
head = (Zmax + median Z) / Zmax ;  dZ/s from consecutive sweeps -> minutes to the rail"""),
    ("Zoom-series relative scale (analysis/dec17/compute.py, zoom block)",
     """for each C8 small field S, the nearest-in-time larger field L of the same direction:
    prep = ln I - box_mean_64px ; gaussian 1.5 px
    for sx in 0.7..1.4, sy in 0.7..1.4 (15 x 15):
        T = zoom(prep(S), (s/L*sy, s/L*sx)) ; c = NCC(prep(L), T)    # OpenCV TM_CCOEFF_NORMED
    best = argmax c ; control = NCC(prep(L), rot180(T_best))
    accept if best - control >= 0.10 ; report (sx, sy) = measured/commanded per axis"""),
    ("Offset map",
     """take a fresh 40 nm reference at (0,0); then 20 nm at (+8,0) and at (0,+8)   # within ~1 min, motion < 1 nm
for each: locate the 20 nm field in the 40 nm one by NCC (scale fixed at 0.5), control = rot180
image shift / commanded offset -> sign and gain per axis (x right, y down)"""),
    ("Periodicity hunt (analysis/dec17/periodicity.py)",
     """per sweep: lnI on in-range pixels; remove quadratic plane; Hann window; P = |FFT2|^2
group by (size, line rate); average P
ring = median of P over the same |k| (isotropic background)
peaks = maxima of P/ring inside the band, excluding |kx|<=1 or |ky|<=1 (row/column stripes, listed separately)
per peak: period = size/|k| nm, angle, share of single sweeps showing it (> 4x ring), up/down split
sample test: same period (nm) across line rates and field sizes; pickup keeps kx*rate (Hz) instead
six-fold check: pairs of peaks with equal |k| (+-12 %) at 60 or 120 deg (+-10)"""),
    ("Registered stack average (analysis/dec17/stack_average.py)",
     """for each direction: reference = first full sweep
    for each sweep: (dy,dx,r) = register(bandpass(ref), bandpass(sweep)); shift by (-dy,-dx)
    average where >= half the sweeps overlap
register the up average to the down average -> up/down r ; combine
leave-one-out: each sweep vs the average of the others (same direction) -> r
lattice: two strongest non-collinear spectral peaks of the combined average"""),
    ("Acoustic test of the 4 nm 'wave'",
     """talking-room 4 nm sweeps (#116-117, #167-168) vs quiet-room 4 nm at 10 and 21.7 Hz (#208-215)
crop, remove background (gaussian 12 px) and row medians; 2D FFT in cycles/nm
wave signature: vertical line at fixed kx (+-3.5-4 cycles/nm) smeared in ky = fringes along the line,
incoherent between rows -> kx*field*rate ~ 16 cycles/line * 10.3 Hz ~ 160 Hz
result: absent in every quiet sweep at both rates -> acoustic pickup (site moved: strong evidence, not proof)"""),
    ("Motor-queue (MOTQ) hardware check",
     """open air, Z retracted, 30 nm scan running
read /frames/status (lines, dropped) and /raw/status (samples, seq gaps, fw drops)
MTMV -100 (away); poll status steps every 0.5 s; re-read the counters after 15 s
pass: dropped lines 0, no new raw seq gaps, fw drops 0; lines flagged 0x20 match the move duration"""),
]
for ttl, code in ALG:
    H.append(f"<h3>{E(ttl)}</h3><pre>{E(code)}</pre>")

H.append("<h2 id=learnings>Key learnings</h2><ol>"
         "<li><b>Check the control rate after every flash.</b> FW boots at 40 µs (25 kHz); the GUI's port-open SETD did not take effect and nothing warned except a one-line auto-note. That alone halved the usable data (in range 0.45 vs 0.89).</li>"
         "<li><b>The room is part of the instrument below ~8 nm.</b> Voices produce ~160 Hz bursts that draw convincing 'waves' at 4 nm. Quiet-room data had vibration rows 0.00–0.02.</li>"
         "<li><b>Small fields can repeat on this head</b> when the loop runs at 100 kHz and the room is quiet: 8 nm r 0.8–0.9, 4 nm 0.6–0.7, 2.5 nm 0.4. On Dec 4 nothing under 15 nm repeated.</li>"
         "<li><b>A high repeat is not proof of surface.</b> Below 2 nm the repeat stayed high (0.5 nm r ~0.8) because an X-locked artefact repeats; registration shifts of exactly 0 columns gave it away. Always look at the shifts, the up/down agreement and the rate/size test.</li>"
         "<li><b>The spatial-vs-temporal test works:</b> change the line rate or field size; a sample keeps its nm period, pickup keeps its Hz.</li>"
         "<li><b>Lateral motion is slow but matters for targeting:</b> ~0.005–0.02 nm/s (nominal). A target 13 nm away after 12 min had to be re-found by NCC before zooming.</li>"
         "<li><b>After a back-off the gap closes by itself:</b> 1000 steps back, 12 minutes later the approach tripped after 18 steps with 0.86 s of saturation. Re-approach immediately after a re-centre, or expect the sample to come back.</li>"
         "<li><b>Do not end a delegated window by leaving the region</b> (operator): plan the re-centre (back-off + re-approach) before Z runs out, and ask for approach permission early.</li>"
         "<li><b>Lower bias + lower setpoint gave the cleanest stack</b> (−7 mV/250 pA, LOO r up to 0.94), but bias, setpoint and site changed together; the bias effect alone is not isolated.</li>"
         "<li><b>Measurement scripts need their own tests:</b> a PowerShell variable clash ($b/$B) silently sent nothing for 4 minutes; a background watcher died before its first command. Verify the first command reached the journal.</li></ol>")

H.append("<h2 id=open>Open issues and bugs found</h2><ul>"
         "<li>Port-open SETD not effective / not journaled after a reflash; the GUI shows the wrong line rate while the loop runs at 25 kHz.</li>"
         "<li>The raw-tap sidecar records 100 kHz when the ISR ran at 25 kHz.</li>"
         "<li>A KIGA change mid-scan truncates the running sweep.</li>"
         "<li>Sweep metadata keeps bias and setpoint from RUN; mid-recording changes are only in the journal.</li>"
         "<li>256 px per line also halves the image height (128 rows).</li>"
         "<li>Bridge /scan/retract and /scan/engage are journaled as 'human' (no src override).</li>"
         "<li>Status step counter took ~7 s for a 0.73 s, 100-step move (status lag or under-flagging of 0x20 lines).</li>"
         "<li>Offsets move ~1.2× the scan-size scale (not established; may include lateral motion).</li>"
         "<li>X-locked 0.1 nm stripe below 2 nm: check against X-DAC codes (~128-code period?).</li>"
         "<li>Not yet analysed: the 10 Hz rate test at 8 nm on the stripe band (#398-#409, cut short), the open-air references at 8/4 nm for subtraction.</li></ul>")

H.append("<h2 id=figures>Figures</h2>")
for rel, cap in FIG:
    u = img(rel)
    if u:
        H.append(f"<figure><img src='{u}' alt=''><figcaption>{E(cap)}</figcaption></figure>")

H.append("<h2 id=glossary>Glossary</h2>" + table(["term", "meaning"], [list(g) for g in GLOSSARY]))
H.append("<h2 id=repro>Reproduce</h2><pre>" + E(
    "cd software/pc/qtpanda\n"
    "python replay/sweep_index.py <DATA_ROOT>/2026-Dec-17\n"
    "python analysis/quicklook.py 2026-Dec-17                       # per-sweep table\n"
    "python analysis/dec17/periodicity.py 2026-Dec-17 --sweeps 251-262 --band 0.5 3 --tag patch\n"
    "python analysis/dec17/stack_average.py 2026-Dec-17 --sweeps 385-397 --tag m7mV_8nm\n"
    "python analysis/dec17/compute.py 74 && python analysis/dec17/build_report.py   # the Dec 17 report (QTPANDA_DATA = a snapshot)\n"
    "python tests/_tmp/wrap_1217/build_timeline.py && python replay/timeline_doc.py <DATA_ROOT>/2026-Dec-17 --check\n"
    "python analysis/dec17/build_execution_report.py                 # this page") + "</pre>")
H.append(f"<p class=lede>Generated {datetime.datetime.now():%Y-%m-%d %H:%M}. Domains: {len(DOMS)}; sequence entries: {len(seq2)}; recordings: {len(REC)}; sweeps: {len(SW)}.</p></main></body></html>")

out = os.path.join(DAY, "EXECUTION-REPORT-2026-12-17.html")
open(out, "w", encoding="utf-8").write("\n".join(H))
cp = os.path.join(REPO, "docs", "reviews", "2026-12-17-dec17-au111", "execution")
os.makedirs(cp, exist_ok=True)
open(os.path.join(cp, "EXECUTION-REPORT-2026-12-17.html"), "w", encoding="utf-8").write("\n".join(H))
print("wrote", out, os.path.getsize(out) // 1024, "KB;", len(DOMS), "domains,", len(seq2), "sequence rows,", len(REC), "recordings,", len(SW), "sweeps")
