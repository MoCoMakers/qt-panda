"""Does a rotated raster render in the same orientation as an unrotated one of the same spot?
(2026-11-12: operator sees the same "mirroring" at 90 deg.)  Read-only on the recordings.

For each recording: render every sweep exactly like the GUI/replay (reconstruct.Run.sweep, the
observer frame), fit the sample tilt per sweep (z = a*col + b*row + c) and average the images.
Then test the 8 square symmetries (rotations, mirrors) of the rotated recording's mean image
against the reference's: the best one is the error still left in the display (identity = right).

    python analysis/orientation_1112/check_rot.py <reference.frames> <rotated.frames> [...]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
QT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, QT)

import numpy as np
import reconstruct

SYMS = {
    "identity": lambda a: a,
    "rot90 ccw": lambda a: np.rot90(a, 1),
    "rot180": lambda a: np.rot90(a, 2),
    "rot90 cw": lambda a: np.rot90(a, 3),
    "mirror L-R": lambda a: a[:, ::-1],
    "mirror U-D": lambda a: a[::-1, :],
    "transpose": lambda a: a.T,
    "anti-transpose": lambda a: np.rot90(a, 2).T,
}


def plane(img):
    r, c = np.indices(img.shape)
    m = np.isfinite(img)
    A = np.c_[c[m], r[m], np.ones(m.sum())]
    coef, *_ = np.linalg.lstsq(A, img[m].astype(float), rcond=None)
    return coef            # d/dcol, d/drow, offset


def summarize(path, max_sweeps=60):
    run = reconstruct.Run(path)
    rot = (run.sidecar.get("scan_path") or {}).get("transform", {}).get("rotation_deg")
    imgs, grads, dirs = [], [], []
    n = len(run.sweeps)
    for i in range(max(0, n - max_sweeps), n):
        s = run.sweeps[i]
        if not s.get("complete", True):
            continue
        img, prov = run.sweep(i)
        img = np.asarray(img, dtype=float)
        if img.ndim != 2 or np.isfinite(img).mean() < 0.8:
            continue
        g = plane(img)
        grads.append(g[:2])
        imgs.append(img)
        dirs.append(s.get("dir"))
    shapes = {im.shape for im in imgs}
    shape = max(shapes, key=lambda sh: sum(im.shape == sh for im in imgs))
    imgs = [im for im in imgs if im.shape == shape]
    mean = np.nanmean(np.stack(imgs), axis=0)
    gr = np.array(grads)
    print(f"{os.path.basename(path)}: rotation {rot}, {len(imgs)} sweeps used of {n}, image {shape}")
    print(f"   observer orientation: {prov.get('observer')}")
    print(f"   tilt per sweep (d/dcol, d/drow): median ({np.median(gr[:, 0]):+.1f}, "
          f"{np.median(gr[:, 1]):+.1f})  sign agreement col {np.mean(np.sign(gr[:, 0]) == np.sign(np.median(gr[:, 0]))):.0%}"
          f" row {np.mean(np.sign(gr[:, 1]) == np.sign(np.median(gr[:, 1]))):.0%}")
    return mean, np.median(gr, axis=0), rot


def corr(a, b):
    m = np.isfinite(a) & np.isfinite(b)
    a, b = a[m] - a[m].mean(), b[m] - b[m].mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()))


def detrend(img):
    g = plane(img)
    r, c = np.indices(img.shape)
    return img - (g[0] * c + g[1] * r + g[2])


def main(paths):
    ref_mean, ref_g, ref_rot = summarize(paths[0])
    for p in paths[1:]:
        mean, g, rot = summarize(p)
        if mean.shape != ref_mean.shape:
            print("   (different image shape; symmetry test skipped)")
            continue
        ang = np.degrees(np.arctan2(g[1], g[0]) - np.arctan2(ref_g[1], ref_g[0]))
        ang = (ang + 180) % 360 - 180
        print(f"   tilt direction vs reference: {ang:+.0f} deg  (0 = same orientation; "
              f"+-180 = rotated the wrong way; a mirror shows as a reflected angle)")
        for label, a, b in (("with tilt", ref_mean, mean),
                            ("tilt removed", detrend(ref_mean), detrend(mean))):
            scores = sorted(((corr(a, f(b)), k) for k, f in SYMS.items()), reverse=True)
            print(f"   best match to reference ({label}): " +
                  ", ".join(f"{k} {v:+.2f}" for v, k in scores[:4]))


if __name__ == "__main__":
    main(sys.argv[1:])
