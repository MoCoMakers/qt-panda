#ifndef SCAN_PATH_FW_H
#define SCAN_PATH_FW_H

// Scan paths (SPTH, FW 5.7): commanded tip position for tick n of a frame.
// FW 5.8 (cap XORD): the cross-hatch transpose comes BEFORE the rotation (sp_transform).
//
// Line-for-line port of software/pc/qtpanda/scan_paths.py (the reference;
// see docs/test-plans/scan-path-design.md).  Rules:
//   * integer arithmetic only (int64), so the PC reproduces every tick bit
//     for bit; `>>` on negative int64 is arithmetic (GCC/ARM), matching
//     numpy's floor shift; all divisions here have non-negative operands, so
//     C truncation == Python floor division;
//   * n is 1-based within the frame (the counters advance FIRST in
//     controlTick, as in scan_paths);
//   * the loops_centre tick allocation uses doubles exactly as numpy does
//     (no fused multiply-add: see sp_round_edge);
//   * PDMP dumps these values so the PC can check them on the bench.
// No Arduino dependencies: the file also compiles on a host for tests.

#include <stdint.h>
#include <math.h>
#include "sin_table.hpp"

#define SP_TURN   ((int64_t)1 << 32)
#define SP_MASK   (SP_TURN - 1)
#define SP_SIN_BITS 12

enum ScanPathId : uint8_t {
    SP_RASTER = 0, SP_SPIRAL_ARCH = 1, SP_SPIRAL_FERMAT = 2,
    SP_LOOPS_CENTRE = 3, SP_SPOKES = 4, SP_ROSE = 5, SP_N_PATHS = 6
};

static const int SP_MAX_LOOPS = 256;
// Audit A17: R * phi must fit int64 (R <= 2^20 with SCSZ clamped to 2^21, phi <= turns * 2^32).
static const int SP_MAX_TURNS = 1024;

struct ScanPathCfg {
    uint8_t  id = SP_RASTER;
    int32_t  p[4] = {0, 0, 0, 0};   // per-path parameters (SPTH id p1 p2 p3 p4)
    int32_t  cosQ = 32768, sinQ = 0; // rotation, Q15 (SROT); identity = (32768, 0)
    uint8_t  seq = 0;                // 0 none, 1 crosshatch (SSEQ)
    // derived at prepare()
    int64_t  N = 0;                  // ticks per frame
    int64_t  R = 0;                  // radius max = scanSize >> 1
    int64_t  xo = 0, yo = 0;
    int      nEdges = 0;
    int64_t  edges[3 * SP_MAX_LOOPS + 1] = {};
};

// Everything the ISR and PDMP evaluate per tick is constexpr, so the Arduino (Teensy) compiler
// itself can check it against scan_paths.py at compile time (software/firmware/tests/path_check).
static constexpr int64_t sp_sin(int64_t phase) {
    int64_t p = phase & SP_MASK;
    int64_t i = p >> (32 - SP_SIN_BITS);
    int64_t f = (p >> (32 - SP_SIN_BITS - 16)) & 0xFFFF;
    int64_t a = SIN_TABLE[i], b = SIN_TABLE[i + 1];
    return a + (((b - a) * f) >> 16);
}
static constexpr int64_t sp_cos(int64_t phase) { return sp_sin(phase + (SP_TURN >> 2)); }

// floor(sqrt(v)), exact: integer shift-and-subtract (no floating point, constexpr; at most
// 31 iterations of shifts and compares — arguments here are < 2^33).
static constexpr int64_t sp_isqrt(int64_t v) {
    if (v <= 0) return 0;
    uint64_t x = (uint64_t)v, r = 0, bit = (uint64_t)1 << 62;
    while (bit > x) bit >>= 2;
    while (bit) {
        if (x >= r + bit) { x -= r + bit; r = (r >> 1) + bit; }
        else r >>= 1;
        bit >>= 2;
    }
    return (int64_t)r;
}

static constexpr void sp_polar(const ScanPathCfg &c, int64_t r, int64_t th, int64_t sense,
                            int64_t &x, int64_t &y) {
    int64_t t = sense >= 0 ? th : -th;
    x = c.xo + ((r * sp_cos(t)) >> 15);
    y = c.yo + ((r * sp_sin(t)) >> 15);
}

// _half_index: dir 0 out, 1 in, 2 out-in
static constexpr void sp_half(int64_t n, int64_t N, int32_t dir, int64_t &m, int64_t &M) {
    if (dir == 0)      { m = n;     M = N; }
    else if (dir == 1) { m = N - n; M = N; }
    else { int64_t h = N / 2; m = (n <= h) ? n : N - n; M = h; }
}

// _phase: speed 0 cav, 1 clv
static constexpr void sp_phase(int64_t m, int64_t M, int64_t turns, int32_t speed,
                            int64_t &phi, int64_t &phimax) {
    phimax = turns * SP_TURN;
    if (m < 0) m = 0;
    if (m > M) m = M;
    if (speed == 0) { phi = (m * phimax) / M; return; }
    int64_t u = sp_isqrt((m << 32) / M);
    phi = (phimax * u) >> 16;
}

// np.floor(c / c[-1] * N + 0.5) without contraction into an FMA
static inline int64_t sp_round_edge(double c, double clast, int64_t N) {
    volatile double q = c / clast;
    volatile double s = q * (double)N;
    volatile double t = s + 0.5;
    return (int64_t)floor(t);
}

// Validity (overflow limits shared with the PC model).  Returns 0 if OK,
// else a short reason code (1 = N too large, 2 = turns, 3 = loops, 4 = id, 5 = spokes,
// 7 = single-direction spiral: it ends at the opposite end of where the next frame starts,
// so frames would join with a one-tick jump of up to the radius; use out-in (D53)).
static constexpr int sp_check(const ScanPathCfg &c, int64_t N) {
    if (c.id == SP_RASTER) return 0;
    if (c.id >= SP_N_PATHS) return 4;
    if (N <= 1 || N >= ((int64_t)1 << 31)) return 1;
    if (c.id == SP_SPIRAL_ARCH || c.id == SP_SPIRAL_FERMAT) {
        int64_t turns = c.p[0];
        if (turns < 1 || turns > SP_MAX_TURNS || N * turns >= ((int64_t)1 << 31)) return 2;
        int32_t dir = (c.id == SP_SPIRAL_ARCH) ? c.p[2] : c.p[1];
        if (dir != 2) return 7;
    }
    if (c.id == SP_LOOPS_CENTRE && (c.p[0] < 1 || c.p[0] > SP_MAX_LOOPS)) return 3;
    if (c.id == SP_SPOKES && (c.p[0] < 1 || c.p[1] < 1)) return 5;
    if (c.id == SP_ROSE && (c.p[0] < 1 || (int64_t)c.p[1] < 0 ||
                            N * (int64_t)c.p[1] >= ((int64_t)1 << 47))) return 2;
    return 0;
}

// Per-geometry preparation (frame length, radius, loops_centre allocation).
static inline void sp_prepare(ScanPathCfg &c, int64_t N, int64_t scanSize, int64_t xo, int64_t yo) {
    c.N = N; c.R = scanSize >> 1; c.xo = xo; c.yo = yo; c.nEdges = 0;
    if (c.id != SP_LOOPS_CENTRE) return;
    int K = c.p[0];
    if (K < 1 || K > SP_MAX_LOOPS) return;
    // lengths = [r, 2*pi*r, r] per loop; c = cumsum; edges = [0, round(c/c[-1]*N)]
    double cum[3 * SP_MAX_LOOPS];
    double acc = 0.0;
    for (int k = 0; k < K; k++) {
        int64_t r = (c.R * (k + 1)) / K;
        double lr = (double)r;
        double lc = 2.0 * 3.141592653589793 * lr;   // (2*math.pi)*r, evaluated left to right
        acc += lr; cum[3 * k]     = acc;
        acc += lc; cum[3 * k + 1] = acc;
        acc += lr; cum[3 * k + 2] = acc;
    }
    c.edges[0] = 0;
    for (int i = 0; i < 3 * K; i++) c.edges[i + 1] = sp_round_edge(cum[i], cum[3 * K - 1], N);
    c.nEdges = 3 * K + 1;
}

// Path position (before the swap / rotation transform) for tick n (1-based).
static constexpr void sp_path(const ScanPathCfg &c, int64_t n, int64_t &x, int64_t &y) {
    const int64_t N = c.N, R = c.R;
    switch (c.id) {
    case SP_SPIRAL_ARCH: {                     // p: turns, speed, direction, sense
        int64_t m = 0, M = 0, phi = 0, phimax = 0;
        sp_half(n, N, c.p[2], m, M);
        sp_phase(m, M, c.p[0], c.p[1], phi, phimax);
        int64_t r = (R * phi) / phimax;
        sp_polar(c, r, phi, c.p[3], x, y);
        break;
    }
    case SP_SPIRAL_FERMAT: {                   // p: turns, direction, sense
        int64_t m = 0, M = 0, phi = 0, phimax = 0;
        sp_half(n, N, c.p[1], m, M);
        sp_phase(m, M, c.p[0], 0, phi, phimax);
        int64_t u = phi / (phimax >> 24);
        int64_t r = (R * sp_isqrt(u)) >> 12;
        sp_polar(c, r, phi, c.p[2], x, y);
        break;
    }
    case SP_LOOPS_CENTRE: {                    // p: loops, rotate_per_loop, sense
        int K = c.p[0];
        int nseg = c.nEdges - 1;
        // seg = clip(searchsorted(edges, n, 'right') - 1, 0, nseg - 1)
        int lo = 0, hi = c.nEdges;             // first index with edges[i] > n
        while (lo < hi) { int mid = (lo + hi) / 2; if (c.edges[mid] <= n) lo = mid + 1; else hi = mid; }
        int seg = lo - 1;
        if (seg < 0) seg = 0;
        if (seg > nseg - 1) seg = nseg - 1;
        int64_t j = n - c.edges[seg];
        int64_t T = c.edges[seg + 1] - c.edges[seg];
        if (T < 1) T = 1;
        int64_t k = seg / 3, part = seg % 3;
        int64_t rk = (R * (k + 1)) / K;
        int64_t a0 = (k * (int64_t)c.p[1]) & SP_MASK;
        int64_t r  = part == 0 ? (rk * j) / T : (part == 1 ? rk : rk - (rk * j) / T);
        int64_t th = part == 1 ? a0 + (j * SP_TURN) / T : a0;
        sp_polar(c, r, th, c.p[2], x, y);
        break;
    }
    case SP_SPOKES: {                          // p: spokes, stride, sense
        int64_t M = c.p[0];
        int64_t m = (n * M) / N;
        if (m > M - 1) m = M - 1;
        int64_t j = n - (m * N) / M;
        int64_t T = ((m + 1) * N) / M - (m * N) / M;
        int64_t tri = (2 * j <= T) ? (2 * j * R) / T : (2 * (T - j) * R) / T;
        int64_t th = (((m * (int64_t)c.p[1]) % M) * SP_TURN) / M;
        sp_polar(c, tri, th, c.p[2], x, y);
        break;
    }
    case SP_ROSE: {                            // p: loops, precession_turns_q16
        int64_t L = c.p[0];
        int64_t r = (n * L) % N;
        int64_t t = (r * SP_TURN) / N;
        int64_t phi = (n * (int64_t)c.p[1] * (SP_TURN >> 16)) / N;
        int64_t A = (R * 10) / 13;
        int64_t xp = (A * sp_sin(t)) >> 15;
        int64_t yp = (A * sp_sin(2 * t)) >> 15;
        int64_t cc = sp_cos(phi), ss = sp_sin(phi);
        x = c.xo + ((xp * cc - yp * ss) >> 15);
        y = c.yo + ((xp * ss + yp * cc) >> 15);
        break;
    }
    default:
        x = c.xo; y = c.yo;
    }
}

// FW 5.8 (XORD): the transpose for crosshatch odd frames FIRST, then the rotation about
// the scan centre (Q15) — scan_paths.transform(swap_first=True), sequence version 2.
// An odd frame is then the even frame with its fast axis turned +90 degrees at any
// rotation, and frames join without a jump.  FW 5.7 rotated first: Swap.R(t) =
// R(-t).Swap put the odd fast axis at 90-t (the even frame's own axis at 45 degrees)
// and every frame boundary jumped; its recordings say sequence version 1.
static constexpr void sp_transform(const ScanPathCfg &c, int64_t &x, int64_t &y, uint32_t frame) {
    if (c.seq == 1 && (frame & 1)) {
        int64_t u = x - c.xo, v = y - c.yo;
        x = c.xo + v; y = c.yo + u;
    }
    if (!(c.cosQ == 32768 && c.sinQ == 0)) {
        int64_t u = x - c.xo, v = y - c.yo;
        x = c.xo + ((u * c.cosQ - v * c.sinQ) >> 15);
        y = c.yo + ((u * c.sinQ + v * c.cosQ) >> 15);
    }
}

static constexpr bool sp_transform_active(const ScanPathCfg &c, uint32_t frame) {
    return !(c.cosQ == 32768 && c.sinQ == 0) || (c.seq == 1 && (frame & 1));
}

#endif // SCAN_PATH_FW_H
