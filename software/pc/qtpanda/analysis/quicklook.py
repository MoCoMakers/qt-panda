"""Quick-look: one line per sweep for a day (or one session), for bench hold points.

    python analysis/quicklook.py                    # today's folder (data_paths day name)
    python analysis/quicklook.py 2026-Dec-04        # a given day
    python analysis/quicklook.py 2026-Dec-04 --session 1796432173369
    python analysis/quicklook.py --last 6           # the last 6 sweeps only

Columns (definitions as in the Dec 4 report, docs/reviews/2026-12-08-dec04-approach2):
  inr   share of pixels 30 pA <= I < 94 nA and Z off the rails (image based)
  lost  share < 30 pA      clip  share >= 94 nA
  vib   share of scored rows whose slow-axis 2nd difference of ln I exceeds 0.539 e-folds
        (x1.71 in current; the Dec 4 10 Hz threshold, fixed so days compare)
  zmed  median Z of in-range pixels (20-bit z_pos units; the trend between sweeps is the creep)
  head  Z headroom to the retract rail (1 = mid-range, 0 = on the rail).  On Dec 4 creep
        took Z to ~0.07 within 7-10 min of each approach.
  dZ/s  Z creep since the previous sweep, 16-bit DAC counts/s (Dec 4: -137 -> -25)
  rail  minutes until Z reaches the retract rail at that creep rate
  dy dx reg r   registered shift (rows, cols of the folded image) from the previous
        same-direction sweep of the same recording, and the band-passed (2-20 px) ln I
        correlation at that shift.  r >= ~0.3 = the morphology repeats (Dec 4: 0.34-0.58 in
        #43-#48, registered against a composite).  The shift / dt is the lateral drift.
Partial sweeps are marked '~'.  Reads the recordings only; safe while the GUI records.
"""
import os, sys, argparse, datetime
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, ".."))
for p in (QT, os.path.join(QT, "replay")):
    if p not in sys.path:
        sys.path.insert(0, p)
import numpy as np
from scipy import ndimage as ndi
import sweep_player as sp
import data_paths
import reconstruct as rc

FLOOR_CT, CLIP_CT, VIB_THR = 9.6, 30000, 0.539


def d2_rows(lnI):
    r = np.full_like(lnI, np.nan)
    r[1:-1] = np.abs(lnI[1:-1] - 0.5 * (lnI[:-2] + lnI[2:]))
    cnt = np.isfinite(r).sum(1)
    with np.errstate(all="ignore"):
        return np.where(cnt >= max(10, lnI.shape[1] // 6), np.nanmedian(r, 1), np.nan)


def bandpass(lnI):
    a = np.where(np.isfinite(lnI), lnI, np.nanmedian(lnI) if np.isfinite(lnI).any() else 0.0)
    return ndi.gaussian_filter(a, 1.0) - ndi.gaussian_filter(a, 10.0)


def register(b0, m0, b1, m1, maxfrac=0.4):
    """Shift (rows, cols) of sweep 1 relative to sweep 0 by masked FFT cross-correlation of the
    band-passed ln I, then the Pearson r on the overlap at that shift.  Returns (dy, dx, r)."""
    a = np.where(m0, b0 - b0[m0].mean(), 0.0); b = np.where(m1, b1 - b1[m1].mean(), 0.0)
    H, W = a.shape
    xc = np.fft.irfft2(np.fft.rfft2(a, (2 * H, 2 * W)).conj() * np.fft.rfft2(b, (2 * H, 2 * W)), (2 * H, 2 * W))
    ov = np.fft.irfft2(np.fft.rfft2(m0.astype(float), (2 * H, 2 * W)).conj()
                       * np.fft.rfft2(m1.astype(float), (2 * H, 2 * W)), (2 * H, 2 * W))
    xc = np.where(ov > 0.25 * m0.sum(), xc / np.maximum(ov, 1), -np.inf)
    dys = np.r_[0:H, -H:0]; dxs = np.r_[0:W, -W:0]
    win = (np.abs(dys)[:, None] <= maxfrac * H) & (np.abs(dxs)[None, :] <= maxfrac * W)
    xc = np.where(win, xc, -np.inf)
    k = np.unravel_index(np.argmax(xc), xc.shape)
    dy, dx = int(dys[k[0]]), int(dxs[k[1]])
    s0 = (slice(max(0, -dy), H - max(0, dy)), slice(max(0, -dx), W - max(0, dx)))
    s1 = (slice(max(0, dy), H + min(0, dy)), slice(max(0, dx), W + min(0, dx)))
    m = m0[s0] & m1[s1]
    if m.sum() < 200:
        return dy, dx, float("nan")
    return dy, dx, float(np.corrcoef(b0[s0][m], b1[s1][m])[0, 1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("day", nargs="?", default=None)
    ap.add_argument("--session", default=None)
    ap.add_argument("--last", type=int, default=0)
    a = ap.parse_args()
    day = a.day or data_paths.day_name()
    if not os.path.isdir(os.path.join(data_paths.DATA_ROOT, day)):
        sys.exit(f"no day folder {day} under the data root yet (no recording today?)")
    D = sp.DayData(day)
    idx = [i for i, (fp, ix, s) in enumerate(D.sweeps)
           if a.session is None or str(ix.get("session", "")).endswith(a.session)
           or a.session in os.path.basename(fp)]
    if a.last:
        idx = idx[-a.last:]
    print(f"{day}: {len(idx)} sweeps")
    print(f"{'#':>4} {'time':8} {'nm':>5} {'px':>4} {'Hz':>5} {'SP pA':>5} {'KI':>4} {'KP':>4} "
          f"{'bias mV':>7} dir lines {'inr':>4} {'lost':>4} {'clip':>4} {'vib':>4} {'zmed':>7} {'head':>4} {'dZ/s':>5} {'rail':>4} "
          f"{'dy':>5} {'dx':>6} {'reg r':>5}  file")
    prev, last_z = {}, None
    for i in idx:
        fp, ix, s = D.sweeps[i]
        st = ix["settings"]
        try:
            e = np.asarray(D.image(i, "e_trace")[0], float)
            z = np.asarray(D.image(i, "z_trace")[0], float)
        except Exception as ex:                          # torn/growing file: skip the line, keep going
            print(f"{D.numbers[i]:>4} unreadable ({ex})"); continue
        setlog = rc.setlog_of(int(s.get("setpoint_lsb") or st.get("setpoint_lsb") or 160))
        I = rc.linearize_err(e, setlog)
        meas = np.isfinite(e)
        inr = meas & (I >= FLOOR_CT) & (I < CLIP_CT) & (np.abs(z) < rc.MAX_Z)
        nm = max(meas.sum(), 1)
        lnI = np.where(inr, np.log(np.maximum(I, 1.0)), np.nan)
        J = d2_rows(lnI); ok = np.isfinite(J)
        vib = float((J[ok] > VIB_THR).mean()) if ok.any() else float("nan")
        zmed = float(np.median(z[inr])) if inr.any() else float("nan")
        key = (s["dir"], st.get("scan_size_nm"), st.get("pixels_per_line"), fp)
        reg = "     -      -     -"
        b1 = bandpass(lnI)
        if key in prev and inr.mean() > 0.3 and prev[key][1].shape == inr.shape:
            b0, m0, t0 = prev[key]
            dy, dx, r = register(b0, m0, b1, inr)
            dt = s["t_start"] - t0
            reg = f"{dy:+5d} {dx:+6d} {r:5.2f}"
        prev[key] = (b1, inr, s["t_start"])
        head = (rc.MAX_Z + zmed) / rc.MAX_Z if np.isfinite(zmed) else float("nan")   # to the retract rail
        slope = float("nan")
        if np.isfinite(zmed) and last_z is not None and last_z[2] == fp:
            slope = (zmed - last_z[0]) / max(s["t_start"] - last_z[1], 1e-3) / 16.0  # 16-bit DAC counts/s
        if np.isfinite(zmed):
            last_z = (zmed, s["t_start"], fp)
        eta = (rc.MAX_Z + zmed) / 16.0 / -slope / 60.0 if np.isfinite(slope) and slope < -1 else float("nan")
        t = datetime.datetime.fromtimestamp(s["t_start"]).strftime("%H:%M:%S")
        bias = st.get("bias_V")
        print(f"{D.numbers[i]:>4} {t} {st.get('scan_size_nm', 0):5.2f} {st.get('pixels_per_line', 0):4d} "
              f"{st.get('realised_line_rate_hz', 0):5.1f} {st.get('setpoint_pa', 0):5.0f} {st.get('ki', 0):4.1f} "
              f"{st.get('kp', 0):4.1f} {(bias * 1000 if bias is not None else float('nan')):7.1f} "
              f"{'up' if s['dir'] == 'up' else 'dn'}{'~' if s.get('partial') else ' '} {s['lines']:5d} "
              f"{inr.sum() / nm:4.2f} {((I < FLOOR_CT) & meas).sum() / nm:4.2f} {((I >= CLIP_CT) & meas).sum() / nm:4.2f} "
              f"{vib:4.2f} {zmed:7.0f} {head:4.2f} {slope:5.0f} {eta:4.1f} {reg}  {os.path.basename(fp)[5:18]}")


if __name__ == "__main__":
    main()
