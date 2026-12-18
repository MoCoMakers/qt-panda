"""Compile-time check of the FW 5.7 / 5.8 scan-path maths against scan_paths.py, with the Arduino
(Teensy) compiler itself: nothing is executed on this PC and nothing is flashed.

Writes a sketch (path_check/sketch/) holding copies of the firmware's scan_path_fw.hpp and
sin_table.hpp plus vectors.hpp: for each case, the firmware configuration, a set of ticks and
the positions scan_paths.ticks() gives.  vectors.hpp evaluates the firmware functions on every
tick as constexpr and static_asserts equality, so `arduino-cli compile` FAILS, naming the case,
if the C++ disagrees with the Python reference anywhere.  The sp_check (overflow limits)
results are asserted against scan_paths.fw_check the same way, and so are the 'V' frame CRC
(frame_crc.py) and the offset slew (offset_slew_fw.hpp os_step / os_set vs fw_ref.py, F5).

Cross-hatch (SSEQ) cases use the order the firmware build implements: FW 5.8 transposes before
rotating, scan_paths sequence version 2.  Rotated odd frames are also generated with version 1
(FW 5.7, rotate first) and asserted to DIFFER, so a build that still rotates first fails; even
frames and unrotated odd frames are the same in both versions and asserted equal.  The raster's
own transform (sp_transform on raster positions, as controlTick applies it) is checked the
same way.

    python gen_path_check.py            # generate + compile (prints PASS / the compiler error)
    python gen_path_check.py --no-compile
"""
import hashlib
import os
import shutil
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.abspath(os.path.join(HERE, "..", "..", "arduinosrc", "main"))
QT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "pc", "qtpanda"))
sys.path.insert(0, QT)
import scan_paths as S  # noqa: E402

# The Arduino toolchain lives outside the repo: its location is the operator's setting, never
# a path in version control.  Compiling (and the pytest gate) runs only when it is set.
CLI = os.environ.get("QTPANDA_ARDUINO_CLI")          # arduino-cli executable
LIBS = os.environ.get("QTPANDA_ARDUINO_LIBS")        # Arduino libraries folder
BUILD = os.path.join(HERE, "build")                  # inside the repo (gitignored)
SKETCH = os.path.join(HERE, "sketch")


def loops_edges(block):
    """The loops_centre tick allocation exactly as scan_paths._loops_centre_v1 builds it."""
    spec = S.Spec.from_dict(block["spec"])
    p = block["params"]
    K, R = int(p.get("loops", 32)), S._radius_max(spec)
    lengths = []
    for r in [(R * (k + 1)) // K for k in range(K)]:
        lengths += [r, 2 * np.pi * r, r]
    return [int(v) for v in S._alloc(lengths, spec.ticks_per_frame)]


FW_SEQ_VERSION = 2       # the transform order this firmware build runs (FW 5.8 XORD: swap first)


def cases():
    """(name, block, frame, match): match = the firmware must reproduce scan_paths' positions
    (True) or must NOT (False: the FW 5.7 order, which this build replaced)."""
    small = S.Spec(spp=3, bins=16, scan_size=40000, xo=1234, yo=-567)
    mid = S.Spec(spp=4, bins=64, scan_size=100000)
    real = S.Spec(spp=19, bins=512, scan_size=100000, xo=-2000, yo=3000)
    out = []
    for spec in (small, real):
        for speed in ("cav", "clv"):
            for d in ("out", "in", "out-in"):
                for sense in (1, -1):
                    turns = 64 if spec is small else 8
                    out.append((f"arch {speed} {d} {sense} N{spec.ticks_per_frame}",
                                S.make_block("spiral_arch", {"turns": turns, "speed": speed,
                                                             "direction": d, "sense": sense}, spec), 0, True))
        for d in ("out", "in", "out-in"):
            out.append((f"fermat {d} N{spec.ticks_per_frame}",
                        S.make_block("spiral_fermat", {"turns": 16 if spec is small else 8,
                                                       "direction": d, "sense": -1}, spec), 0, True))
    for spec in (small, mid):
        out.append((f"loops 8 N{spec.ticks_per_frame}",
                    S.make_block("loops_centre", {"loops": 8, "sense": 1}, spec), 0, True))
        out.append((f"loops 5 rot N{spec.ticks_per_frame}",
                    S.make_block("loops_centre", {"loops": 5, "rotate_per_loop": S.TURN // 3,
                                                  "sense": -1}, spec), 0, True))
        out.append((f"spokes 7/3 N{spec.ticks_per_frame}",
                    S.make_block("spokes", {"spokes": 7, "stride": 3, "sense": 1}, spec), 0, True))
        out.append((f"spokes 64/13 N{spec.ticks_per_frame}",
                    S.make_block("spokes", {"spokes": 64, "stride": 13, "sense": -1}, spec), 0, True))
        out.append((f"rose 4 N{spec.ticks_per_frame}",
                    S.make_block("rose", {"loops": 4}, spec), 0, True))
        out.append((f"rose 9 prec N{spec.ticks_per_frame}",
                    S.make_block("rose", {"loops": 9, "precession_turns_q16": 3 << 15}, spec), 0, True))
    for deg in (15.0, 45.0, -30.0):                      # transforms
        out.append((f"fermat rot {deg}", S.make_block("spiral_fermat", {"turns": 16}, small,
                                                       rotation_deg=deg), 0, True))
    v = FW_SEQ_VERSION
    out.append(("rose crosshatch frame 1", S.make_block("rose", {"loops": 4}, mid,
                                                        sequence="crosshatch", sequence_version=v), 1, True))
    out.append(("arch rot 45 crosshatch frame 3", S.make_block(
        "spiral_arch", {"turns": 8, "speed": "clv"}, small, rotation_deg=45.0,
        sequence="crosshatch", sequence_version=v), 3, True))
    # FW 5.8 (XORD): rotation + cross-hatch, both sequence versions
    for deg in (15.0, 30.0, -30.0, 45.0, 120.0):
        for name, params in (("fermat", ("spiral_fermat", {"turns": 16})),
                             ("rose", ("rose", {"loops": 4}))):
            for sv in (1, 2):
                for frame in (0, 1):
                    blk = S.make_block(*params, small if name == "fermat" else mid, rotation_deg=deg,
                                       sequence="crosshatch", sequence_version=sv)
                    # even frames are the same in both orders; odd rotated ones only in v2
                    match = sv == FW_SEQ_VERSION or frame % 2 == 0
                    out.append((f"{name} rot {deg} crosshatch v{sv} frame {frame}", blk, frame, match))
    out.append(("rose crosshatch v1 unrotated frame 1", S.make_block(
        "rose", {"loops": 4}, mid, sequence="crosshatch", sequence_version=1), 1, True))
    return out


def raster_transform_cases():
    """(name, block, frame, match) for sp_transform on raster positions (controlTick step 1):
    rotated raster scans with and without cross-hatch, both sequence versions."""
    spec = S.Spec(spp=3, bins=16, scan_size=40000, xo=1234, yo=-567)
    out = []
    for deg in (0.0, 15.0, 30.0, 45.0, -60.0):
        for seq in ("none", "crosshatch"):
            for sv in ((1, 2) if seq == "crosshatch" else (FW_SEQ_VERSION,)):
                for frame in (0, 1):
                    blk = S.make_block("raster", {}, spec, rotation_deg=deg, sequence=seq,
                                       sequence_version=sv)
                    odd_rot = seq == "crosshatch" and frame == 1 and deg != 0.0
                    out.append((f"raster rot {deg} {seq} v{sv} frame {frame}", blk, frame,
                                sv == FW_SEQ_VERSION or not odd_rot))
    return out


def repo_build_env(build):
    """arduino-cli's build cache and the compiler's temp files default to the system temp
    folder; keep both inside the (gitignored) build folder instead (CLAUDE.md)."""
    tmp = os.path.join(build, "tmp")
    cache = os.path.join(build, "cache")
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(cache, exist_ok=True)
    env = dict(os.environ, ARDUINO_BUILD_CACHE_PATH=cache, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    return env


def tick_set(N, seed):
    rng = np.random.default_rng(seed)
    t = list(range(1, 41)) + list(range(max(1, N - 19), N + 1)) + [N // 2, N // 2 + 1]
    t += [int(v) for v in rng.integers(1, N + 1, 90)]
    return sorted(set(t))


def arr(name, vals, ctype="int64_t"):
    body = ", ".join(str(int(v)) for v in vals) or "0"
    return f"constexpr {ctype} {name}[] = {{{body}}};"


def offset_slew_checks():
    """static_asserts: the firmware's os_step / os_set equal fw_ref's on edge and random cases."""
    import fw_ref
    rng = np.random.default_rng(61)
    L = ['', '#include "offset_slew_fw.hpp"',
         "constexpr bool os_eq(OffsetState a, int32_t xo, int32_t yo, int32_t xc, int32_t yc,",
         "                     int32_t tx, int32_t ty) {",
         "  return a.xo == xo && a.yo == yo && a.xoCmd == xc && a.yoCmd == yc &&",
         "         a.rampTx == tx && a.rampTy == ty;", "}"]
    steps = [(0, 10000, 125), (0, -10000, 125), (5, 5, 1), (0, 1, 1), (0, 2, 1), (100, 225, 125),
             (100, 226, 125), (100, -25, 125), (100, -26, 125), (-524287, 524287, 65536),
             (524287, -524287, 65536), (-2147483647, 2147483647, 65536)]
    steps += [tuple(int(v) for v in t) for t in
              zip(rng.integers(-600000, 600000, 40), rng.integers(-600000, 600000, 40),
                  rng.integers(1, 70000, 40))]
    for a, c, v in steps:
        L.append(f'static_assert(os_step({a}, {c}, {v}) == {fw_ref.os_step(a, c, v)}, '
                 f'"os_step {a} {c} {v}");')
    n = 0
    for flags in range(16):
        scanning, ramp_en, ramp_act, then_scan = [(flags >> b) & 1 == 1 for b in range(4)]
        for axis in (0, 1):
            for _ in range(3):
                st = tuple(int(v) for v in rng.integers(-500000, 500000, 6))
                val = int(rng.integers(-500000, 500000))
                want = fw_ref.os_set(st, axis, val, scanning, ramp_en, ramp_act, then_scan)
                b = lambda f: "true" if f else "false"
                L.append(f"static_assert(os_eq(os_set(OffsetState{{{', '.join(map(str, st))}}}, {axis}, {val}, "
                         f"{b(scanning)}, {b(ramp_en)}, {b(ramp_act)}, {b(then_scan)}), "
                         f"{', '.join(map(str, want))}), \"os_set case {n}\");")
                n += 1
    return L


def main(compile_=True):
    os.makedirs(SKETCH, exist_ok=True)
    files = ("scan_path_fw.hpp", "sin_table.hpp", "binary_frame.hpp", "offset_slew_fw.hpp")
    for f in files:
        shutil.copyfile(os.path.join(FW, f), os.path.join(SKETCH, f))
    src = {f: hashlib.sha256(open(os.path.join(FW, f), "rb").read()).hexdigest()[:16] for f in files}
    L = ["// GENERATED by gen_path_check.py from scan_paths.py -- do not edit.",
         f"// firmware sources: {src}", "#pragma once", '#include "scan_path_fw.hpp"', "",
         "struct PathCase { uint8_t id; int32_t p0, p1, p2, p3, cosQ, sinQ; uint8_t seq;",
         "  int64_t N, R, xo, yo; uint32_t frame; int nEdges; const int64_t* edges;",
         "  int nTicks; const int64_t* ticks; const int64_t* xs; const int64_t* ys; };", "",
         "constexpr long first_mismatch(const PathCase& k) {",
         "  ScanPathCfg c{};",
         "  c.id = k.id; c.p[0] = k.p0; c.p[1] = k.p1; c.p[2] = k.p2; c.p[3] = k.p3;",
         "  c.cosQ = k.cosQ; c.sinQ = k.sinQ; c.seq = k.seq;",
         "  c.N = k.N; c.R = k.R; c.xo = k.xo; c.yo = k.yo; c.nEdges = k.nEdges;",
         "  for (int i = 0; i < k.nEdges; i++) c.edges[i] = k.edges[i];",
         "  for (int i = 0; i < k.nTicks; i++) {",
         "    int64_t x = 0, y = 0;",
         "    sp_path(c, k.ticks[i], x, y);",
         "    sp_transform(c, x, y, k.frame);",
         "    if (x != k.xs[i] || y != k.ys[i]) return i;",
         "  }",
         "  return -1;",
         "}", "",
         "constexpr int check_code(uint8_t id, int32_t p0, int32_t p1, int32_t p2, int64_t N) {",
         "  ScanPathCfg c{}; c.id = id; c.p[0] = p0; c.p[1] = p1; c.p[2] = p2; return sp_check(c, N);",
         "}", "",
         "// the raster: controlTick step 1 applies sp_transform to its positions when active",
         "struct XfCase { int32_t cosQ, sinQ; uint8_t seq; int64_t xo, yo; uint32_t frame;",
         "  int n; const int64_t* x0; const int64_t* y0; const int64_t* xs; const int64_t* ys; };", "",
         "constexpr long first_xf_mismatch(const XfCase& k) {",
         "  ScanPathCfg c{};",
         "  c.cosQ = k.cosQ; c.sinQ = k.sinQ; c.seq = k.seq; c.xo = k.xo; c.yo = k.yo;",
         "  for (int i = 0; i < k.n; i++) {",
         "    int64_t x = k.x0[i], y = k.y0[i];",
         "    if (sp_transform_active(c, k.frame)) sp_transform(c, x, y, k.frame);",
         "    if (x != k.xs[i] || y != k.ys[i]) return i;",
         "  }",
         "  return -1;",
         "}", ""]

    def fw_order(blk):                                   # the same block as this build runs it
        return dict(blk, sequence=dict(blk["sequence"], version=FW_SEQ_VERSION))

    def expect(name, k, fn, match, x, y, xf, yf):
        """static_assert line; checks first that the expectation is meaningful in Python."""
        same = np.array_equal(x, xf) and np.array_equal(y, yf)
        assert same == match, f"{name}: scan_paths says {'same' if same else 'different'}"
        op, why = ("==", "mismatch") if match else ("!=", "FW 5.7 order reproduced (must differ)")
        return f'static_assert({fn}({k}) {op} -1, "{why}: {name}");'

    n_ticks = 0
    for k, (name, blk, frame, match) in enumerate(cases()):
        spec = S.Spec.from_dict(blk["spec"])
        assert S.fw_check(blk) in (0, 7), name        # 7: one-way spiral, maths still checked
        N = spec.ticks_per_frame
        t = tick_set(N, k)
        x, y = S.ticks(blk, np.array(t, np.int64), frame)
        xf, yf = S.ticks(fw_order(blk), np.array(t, np.int64), frame)
        p = S.fw_params(blk)
        tr = blk["transform"]
        seq = 1 if blk["sequence"]["id"] == "crosshatch" else 0
        edges = loops_edges(blk) if blk["id"] == "loops_centre" else []
        L += [arr(f"E{k}", edges), arr(f"T{k}", t), arr(f"X{k}", x), arr(f"Y{k}", y),
              f"constexpr PathCase C{k} = {{{S.FW_PATH_IDS[blk['id']]}, {p[0]}, {p[1]}, {p[2]}, {p[3]}, "
              f"{tr['cos_q15']}, {tr['sin_q15']}, {seq}, {N}, {spec.scan_size >> 1}, {spec.xo}, {spec.yo}, "
              f"{frame}, {len(edges)}, E{k}, {len(t)}, T{k}, X{k}, Y{k}}};",
              expect(name, f"C{k}", "first_mismatch", match, x, y, xf, yf), ""]
        n_ticks += len(t)
    for k, (name, blk, frame, match) in enumerate(raster_transform_cases()):
        spec = S.Spec.from_dict(blk["spec"])
        t = np.array(tick_set(spec.ticks_per_frame, 1000 + k), np.int64)
        x0, y0 = S.ticks(S.make_block("raster", {}, spec), t, 0)        # untransformed raster
        x, y = S.ticks(blk, t, frame)
        xf, yf = S.ticks(fw_order(blk), t, frame)
        tr = blk["transform"]
        seq = 1 if blk["sequence"]["id"] == "crosshatch" else 0
        L += [arr(f"RX{k}", x0), arr(f"RY{k}", y0), arr(f"RXS{k}", x), arr(f"RYS{k}", y),
              f"constexpr XfCase R{k} = {{{tr['cos_q15']}, {tr['sin_q15']}, {seq}, {spec.xo}, {spec.yo}, "
              f"{frame}, {len(t)}, RX{k}, RY{k}, RXS{k}, RYS{k}}};",
              expect(name, f"R{k}", "first_xf_mismatch", match, x, y, xf, yf), ""]
        n_ticks += len(t)
    # overflow limits: firmware sp_check vs scan_paths.fw_check
    big = S.Spec(spp=19, bins=512, scan_size=100000)
    small = S.Spec(spp=1, bins=16, scan_size=100000)    # N*turns fits: only the turns cap bites
    limits = (("spiral_arch", {"turns": 4096}, big), ("spiral_arch", {"turns": 300}, big),
              ("spiral_fermat", {"turns": 600}, big), ("loops_centre", {"loops": 300}, big),
              ("spokes", {"spokes": 0}, big), ("rose", {"loops": 4, "precession_turns_q16": 1 << 30}, big),
              ("spiral_fermat", {"turns": 8, "direction": "in"}, big),
              # audit A17: SP_MAX_TURNS = 1024 keeps R * phi inside int64
              ("spiral_arch", {"turns": 1024}, small), ("spiral_arch", {"turns": 1025}, small),
              ("spiral_fermat", {"turns": 1500}, small))
    for name, params, spec in limits:
        blk = S.make_block(name, params, spec)
        p = S.fw_params(blk)
        L.append(f'static_assert(check_code({S.FW_PATH_IDS[name]}, {p[0]}, {p[1]}, {p[2]}, {spec.ticks_per_frame}) '
                 f'== {S.fw_check(blk)}, "sp_check vs fw_check: {name} {params}");')
    # 'V' frame CRC (D51): the firmware's crc16_update vs frame_crc.crc16
    import frame_crc
    rng = np.random.default_rng(51)
    blob = bytes(rng.integers(0, 256, 4096, dtype=np.uint8))
    L += ['#include "binary_frame.hpp"',
          "constexpr uint8_t CRC_CHECK[] = {" + ", ".join(str(b) for b in b"123456789") + "};",
          "constexpr uint8_t CRC_BLOB[] = {" + ", ".join(str(b) for b in blob) + "};",
          'static_assert(crc16_update(0xFFFF, CRC_CHECK, 9) == 0x29B1, "crc16 check value");',
          f'static_assert(crc16_update(0xFFFF, CRC_BLOB, {len(blob)}) == {frame_crc.crc16(blob)}, '
          '"crc16 vs frame_crc.py");']
    L += offset_slew_checks()
    open(os.path.join(SKETCH, "vectors.hpp"), "w", newline="\n").write("\n".join(L) + "\n")
    open(os.path.join(SKETCH, "sketch.ino"), "w", newline="\n").write(
        "// Compile-time check only (see gen_path_check.py); never flashed.\n"
        '#include "vectors.hpp"\nvoid setup() {}\nvoid loop() {}\n')
    print(f"{len(cases())} path cases + {len(raster_transform_cases())} raster transform cases, "
          f"{n_ticks} ticks, {len(limits)} limit checks -> {SKETCH}")
    if not compile_:
        return 0
    if not CLI or not LIBS:
        print("not compiled: set QTPANDA_ARDUINO_CLI and QTPANDA_ARDUINO_LIBS")
        return 2
    r = subprocess.run([CLI, "compile", "--fqbn", "teensy:avr:teensy41", "--libraries", LIBS,
                        "--build-path", BUILD, SKETCH], capture_output=True, text=True,
                       env=repo_build_env(BUILD))
    errs = [l for l in (r.stdout + r.stderr).splitlines() if "error" in l.lower()]
    print("PASS: the Teensy compiler agrees with scan_paths.py" if r.returncode == 0
          else "FAIL:\n" + "\n".join(errs[:20]))
    return r.returncode


if __name__ == "__main__":
    sys.exit(main("--no-compile" not in sys.argv))
