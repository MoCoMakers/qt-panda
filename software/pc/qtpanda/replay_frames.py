"""replay_frames — offline rebuild of a continuous-scan recording's live buffers.

To REPLAY a run, use the sweep player (every sweep, recorded up/down calibration, cross-hatch,
rotation and scan paths, exports in the observer frame):

    python replay/sweep_player.py path/to/scan_x.frames

What this tool still does: fold the whole recording through the live fold (reconstruct.LiveFold)
and write the four buffers as the live view held them at the end, as a .npz (scan frame, the
fold's own axes) and PNGs (observer frame, D69).

Audit 2026-11-05 (docs/reviews/2026-11-05-orientation-audit/AUDIT.md) found the old version
painted cross-hatch odd frames untransposed (it read the frames without their header flags),
mis-folded every recording that was not 512 px (fixed --height 256 default), drew CRC-bad lines
and used no up/down calibration offline and TODAY's ini value in --live.  Now: the line header
flags go to the fold, CRC-bad lines are skipped, the fold height and the up/down calibration
come from the recording, and --live is retired (replaying through the live widget would write
the recorded calibration into the operator's live settings).

Usage:
    python replay_frames.py scans/scan_170.....frames [--no-png] [--height H]
"""
import argparse
import json
import os

import numpy as np

import frame_logger
import observer
import reconstruct


def rebuild_images(frames_path, image_height=None, updown=None):
    """Fold every usable line of a recording through reconstruct.LiveFold, as the live view did.
    image_height: fold height (default: from the recording, reconstruct.derive_height).
    updown: (dx, dy) up/down calibration (default: the one recorded with the run, D64; none if
    it predates D64 or was off).  Returns the four float32 buffers (scan frame), stats and the
    observer.Orientation of the last frame painted."""
    recs = list(frame_logger.read_records(frames_path))
    sidecar = frame_logger.read_sidecar(frames_path) or {}
    settings = sidecar.get("settings") or {}
    plain = [(r["t"], r["line"], r["z"], r["err"]) for r in recs]
    H = reconstruct.derive_height(settings, plain, image_height)
    if updown is None:
        rec = reconstruct.recorded_updown(settings)
        updown = (rec[0], rec[1]) if rec and rec[2] else (0, 0)
    fold = None
    half = None
    n = n_crc = 0
    t0 = t1 = None
    for r in recs:
        if r.get("crc_bad"):
            n_crc += 1                         # A7: never drawn (line number untrusted)
            continue
        z, e = r["z"], r["err"]
        if fold is None:
            half = len(z) // 2
            fold = reconstruct.LiveFold(H, half, *updown)
        if len(z) < 2 * half:
            continue                           # same skip rule as LiveRaster
        fold.add_line(r["line"], z, e, flags=r.get("flags", 0) or 0)
        t0 = r["t"] if t0 is None else t0
        t1 = r["t"]
        n += 1
    if n == 0:
        raise SystemExit(f"no usable frames in {frames_path}")
    return {"z_trace": fold.z_trace, "z_retrace": fold.z_retrace,
            "e_trace": fold.e_trace, "e_retrace": fold.e_retrace,
            "n_frames": n, "n_crc_bad": n_crc, "duration_s": (t1 - t0) if n > 1 else 0.0,
            "half": half, "image_height": H, "updown": tuple(updown),
            "orientation": observer.raster_from_sidecar(sidecar, fold.transposed)}


def _to_png(arr, path):
    """1–99 percentile normalized grayscale PNG (data-faithful)."""
    from PIL import Image
    a = np.asarray(arr, np.float32)
    lo, hi = np.nanpercentile(a, [1, 99])
    span = (hi - lo) or 1.0
    img = np.clip((np.nan_to_num(a, nan=lo) - lo) / span * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(img).save(path)
    return path


def replay_offline(frames_path, image_height=None, write_png=True):
    out = rebuild_images(frames_path, image_height)
    base = frames_path.replace(".frames", "")
    npz = base + "_replay.npz"
    np.savez_compressed(npz, **{k: v for k, v in out.items() if isinstance(v, np.ndarray)})
    made = [npz]
    orient = out["orientation"]
    if write_png:
        for key in ("z_trace", "z_retrace", "e_trace", "e_retrace"):
            made.append(_to_png(observer.to_observer(out[key], orient), f"{base}_{key}.png"))
    rate = out["n_frames"] / out["duration_s"] if out["duration_s"] else 0.0
    print(f"{out['n_frames']} lines ({out['n_crc_bad']} CRC-bad skipped), "
          f"{out['duration_s']:.1f} s ({rate:.2f} lines/s), {out['half']} px/direction, "
          f"fold height {out['image_height']}, up/down calibration {out['updown']}")
    print("PNG orientation:", observer.describe(orient), "(.npz: scan frame)")
    sidecar = frame_logger.read_sidecar(frames_path)
    if sidecar:
        print("settings:", json.dumps(sidecar.get("settings", {})))
        print(f"logged drops: {sidecar.get('n_dropped_lines', '?')}")
    for p in made:
        print("wrote", p)
    return made


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("frames", help="path to a .frames file")
    ap.add_argument("--live", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--speed", type=float, default=1.0, help=argparse.SUPPRESS)
    ap.add_argument("--height", type=int, default=None,
                    help="fold height in lines (default: from the recording)")
    ap.add_argument("--no-png", action="store_true")
    args = ap.parse_args()
    if args.live:
        raise SystemExit("--live is retired (audit 2026-11-05).  Replay with the sweep "
                         f"player:\n    python {os.path.join('replay', 'sweep_player.py')} "
                         f"{args.frames}")
    replay_offline(args.frames, args.height, write_png=not args.no_png)


if __name__ == "__main__":
    main()
