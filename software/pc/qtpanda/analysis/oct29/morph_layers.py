"""Per-pixel test: is the catch-up error prescribed by the surface slope, scan by scan, in space?

Settled constant-current sweeps of Oct 29 (19:41-19:50; rasters at SROT 0/15/90/180 and the
cross-hatch X- and Y-fast frames).  For every sweep, from the recorded lines:
  E(x, y)  catch-up error = trace current - retrace current at the same pixel           [nA]
  g(x, y)  the sweep's own height slope along its trace direction (h = -Z)               [nm/nm]
Local test: does E follow g pixel by pixel inside one sweep?  r(E, g) after 2-px smoothing, against
a null of E paired with g from another sweep of the same orientation.
Consensus surface ("best available truth"; there is no independent reference): the fitted plane
(catchup_uncertainty.json, all angles) plus the mean local relief of all sweeps, each turned into
sample axes by its real scan angle.  Its slope along each sweep's trace direction predicts that
sweep's error map; r(E, prediction) is the cross-scan test.
Everything is resampled onto one 64 x 64 grid in sample axes (+-24 nm) for the 3D page.
    python morph_layers.py
"""
import json
import math
import os
import sys

import numpy as np
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan_audit as SA                          # noqa: E402

R, SW = SA.R, SA.SP
sweep_index = SW.sweep_index
PA = 3.125
Z_NM = 0.000305175781 * 3.0
NM = 50.0
G, HALFW = 64, 24.0                               # sample grid: 64 x 64 over +-24 nm
T0 = 1793317290                                   # 19:41:30: settled sweeps only
U = json.load(open(os.path.join(SA.OUT, "catchup_uncertainty.json")))
PLANE = (U["settled"]["gx"], U["settled"]["gy"])  # surface slope nm/nm along +X, +Y

d = SW.DayData(SA.FOLDER)


def nan_smooth(a, s=2.0):
    m = np.isfinite(a)
    v = ndimage.gaussian_filter(np.where(m, a, 0.0), s)
    w = ndimage.gaussian_filter(m.astype(float), s)
    with np.errstate(all="ignore"):
        out = v / w
    out[w < 0.3] = np.nan
    return out


def corr(a, b):
    ok = np.isfinite(a) & np.isfinite(b)
    return float(np.corrcoef(a[ok], b[ok])[0, 1]) if ok.sum() > 200 else None


def to_sample(img, theta_deg, px):
    """Resample a scan-axes image (rows = +y_s, cols = +x_s) onto the sample grid: scan axes are
    the sample axes rotated by theta (SROT)."""
    H, W = img.shape
    xs = np.linspace(-HALFW, HALFW, G)
    X, Y = np.meshgrid(xs, xs)                     # sample axes, rows = +Y
    t = math.radians(theta_deg)
    x_s = X * math.cos(t) + Y * math.sin(t)        # R(-theta) (x, y)
    y_s = -X * math.sin(t) + Y * math.cos(t)
    col = x_s / px + (W - 1) / 2
    row = y_s / px + (H - 1) / 2
    m = np.isfinite(img)
    v = ndimage.map_coordinates(np.where(m, img, 0.0), [row, col], order=1, cval=0.0)
    w = ndimage.map_coordinates(m.astype(float), [row, col], order=1, cval=0.0)
    with np.errstate(all="ignore"):
        out = v / w
    out[w < 0.99] = np.nan
    return out


cur_cache = {}
layers = []
for i, (fp, idx, s) in enumerate(d.sweeps):
    fw = idx.get("fw_settings") or {}
    if (s["t_start"] < T0 or s["partial"] or s["dir"] not in ("up", "down") or not fw.get("cc")
            or fw.get("path_id")):
        continue
    if fp not in cur_cache:
        recs = []
        for r in SA.frame_logger.read_records(fp):
            n = np.asarray(r["n_valid"], float) + np.asarray(r["n_clip"], float) + np.asarray(r["n_lost"], float)
            cur = np.asarray(r["sum_adc"], float) / np.maximum(n, 1) * PA / 1000.0
            recs.append((r["t"], r["line"], cur, cur))
        cur_cache[fp] = recs
    lines, frames = d.lines(fp, idx)
    skip = frozenset(idx.get("crc_bad_records") or ())
    H = s.get("H", idx["image_height"])
    half = next(e["pixels_per_direction"] for e in idx["epochs"] if e["epoch"] == s["epoch"])
    tr = sweep_index.sweep_image(cur_cache[fp], s, H, half, "z_trace", lines, skip, frames)
    rt = sweep_index.sweep_image(cur_cache[fp], s, H, half, "z_retrace", lines, skip, frames)
    z, _, _ = d.image(i, "z_trace")
    px = NM / half
    rot = round(math.degrees(math.atan2(fw.get("rot_sin_q15", 0), fw.get("rot_cos_q15", 32768))))
    T = bool(s.get("transposed"))
    fast_axis = 0 if T else 1                      # image axis the trace runs along (+index)
    h = -np.asarray(z, float) * Z_NM
    E = np.asarray(tr, float) - np.asarray(rt, float)
    g = np.gradient(nan_smooth(h, 1.0), axis=fast_axis) / px
    Es, gs = nan_smooth(E), nan_smooth(g)
    # relief: remove each line's own straight fit along the fast axis (keeps only local shape)
    hl = h if fast_axis == 1 else h.T
    rel = np.full_like(hl, np.nan)
    xx = np.arange(hl.shape[1]) * px
    for k in range(hl.shape[0]):
        ok = np.isfinite(hl[k])
        if ok.sum() > 20:
            p = np.polyfit(xx[ok], hl[k][ok], 1)
            rel[k] = hl[k] - np.polyval(p, xx)
    rel = rel if fast_axis == 1 else rel.T
    phi = (rot + (90 if T else 0)) % 360           # trace direction in sample axes
    theta_img = rot                                # image axes vs sample axes (transposed are physical)
    layers.append({
        "n": d.number(i), "i": i, "t": SW._fmt(s["t_start"]) if hasattr(SW, "_fmt") else "",
        "file": os.path.basename(fp)[5:18], "rot": rot, "transposed": T, "dir": s["dir"], "phi": phi,
        "E_mean": float(np.nanmean(E)), "g_mean": float(np.nanmean(g)),
        "r_own": corr(Es, gs),
        "_Es": Es, "_gs": gs,
        "E_map": to_sample(Es, theta_img, px), "g_map": to_sample(gs, theta_img, px),
        "rel_map": to_sample(nan_smooth(rel, 1.5), theta_img, px),
    })
    print(f"{layers[-1]['n']:>5} rot {rot:4d} {'Y' if T else 'X'}-fast {s['dir']:4s} phi {phi:4d}  "
          f"E {layers[-1]['E_mean']:6.2f} nA  g {layers[-1]['g_mean']:+.3f}  r(E, own slope) {layers[-1]['r_own']}")

# null for the local test: E of one sweep against g of another sweep with the same trace direction
for L in layers:
    others = [M for M in layers if M is not L and M["phi"] == L["phi"] and M["_gs"].shape == L["_gs"].shape]
    vals = [corr(L["_Es"], M["_gs"]) for M in others]
    vals = [v for v in vals if v is not None]
    L["r_null"] = float(np.mean(np.abs(vals))) if vals else None

# per-sweep gain from the means (error per unit slope along the trace)
gm = np.array([L["g_mean"] for L in layers]); em = np.array([L["E_mean"] for L in layers])
k, b0 = np.polyfit(gm, em, 1)
r_means = float(np.corrcoef(gm, em)[0, 1])

# consensus surface on the sample grid: plane + mean relief
xs = np.linspace(-HALFW, HALFW, G)
X, Y = np.meshgrid(xs, xs)
relief = np.nanmean(np.stack([L["rel_map"] for L in layers]), axis=0)
relief = np.where(np.isfinite(relief), relief, 0.0)
relief_n = np.sum(np.stack([np.isfinite(L["rel_map"]) for L in layers]), axis=0)
plane = PLANE[0] * X + PLANE[1] * Y
morph = plane + relief
step = 2 * HALFW / (G - 1)
dmx, dmy = np.gradient(morph, step, axis=1), np.gradient(morph, step, axis=0)
for L in layers:
    p = math.radians(L["phi"])
    gpred = dmx * math.cos(p) + dmy * math.sin(p)
    L["pred_map"] = b0 + k * gpred
    L["r_cons"] = corr(L["E_map"], L["pred_map"])
    L["r_plane_relief_only"] = corr(L["E_map"], (np.gradient(relief, step, axis=1) * math.cos(p)
                                                + np.gradient(relief, step, axis=0) * math.sin(p)))
    # relief reproducibility: this sweep's relief vs the consensus built without it
    rest = [M["rel_map"] for M in layers if M is not L]
    L["r_relief_vs_rest"] = corr(L["rel_map"], np.nanmean(np.stack(rest), axis=0))
    q = np.nanpercentile(L["_gs"], np.linspace(0, 100, 11))
    bins = []
    for a, b in zip(q[:-1], q[1:]):
        m = (L["_gs"] >= a) & (L["_gs"] < b) & np.isfinite(L["_Es"])
        if m.sum() > 50:
            bins.append([round(float(np.mean(L["_gs"][m])), 4), round(float(np.mean(L["_Es"][m])), 2)])
    L["bins"] = bins

r1 = lambda a, n=2: None if a is None else round(a, n)
mp = lambda a, n: [[None if not np.isfinite(v) else round(float(v), n) for v in row] for row in a]
out = {"grid": {"n": G, "half_nm": HALFW}, "plane": PLANE, "k_nA_per_slope": float(k), "b0": float(b0),
       "r_means": r_means, "morph": mp(morph, 3), "plane_map": mp(plane, 3), "relief": mp(relief, 3),
       "relief_n": relief_n.tolist(),
       "layers": [{kk: (r1(v, 3) if isinstance(v, float) else v) for kk, v in L.items()
                   if not kk.startswith("_") and not kk.endswith("_map")}
                  | {"E_map": mp(L["E_map"], 1), "pred_map": mp(L["pred_map"], 1), "g_map": mp(L["g_map"], 3)}
                  for L in layers]}
json.dump(out, open(os.path.join(SA.OUT, "morph_layers.json"), "w"))
print(f"\nmeans: E vs own mean slope r = {r_means:.3f}, k = {k:.1f} nA per nm/nm, b0 = {b0:.2f}")
print("layer  phi  r(E,own local slope)  null  r(E,consensus prediction)  r(E,relief slope)  relief vs rest")
for L in layers:
    print(f"{L['n']:>5} {L['phi']:4d}   {L['r_own']:+.2f}   {L['r_null']:.2f}   {L['r_cons']}   {L['r_plane_relief_only']}   {L['r_relief_vs_rest']}")
