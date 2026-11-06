"""surface_profile (D69): recovers a known tilt, bow and catch-up direction from synthetic scan lines."""
import math
from types import SimpleNamespace

import numpy as np
import pytest

import surface_profile as SP

HALF, PX, ZNM, PA = 128, 50.0 / 128, 0.001, 3.125      # 128 px per direction over 50 nm


def line(theta_deg, offset_nm, gx, gy, bow=0.0, k_err=20.0, base_lsb=200, noise=0.0, rng=None, lost=0):
    """One record: trace then retrace (time order) along direction theta through a point offset
    sideways by offset_nm.  Height = gx x + gy y + bow s^2 (s along the line); Z = -height / ZNM.
    Current: base + k_err * slope along the trace while tracing, minus it on the way back."""
    t = math.radians(theta_deg)
    s = (np.arange(HALF) - (HALF - 1) / 2) * PX
    x = s * math.cos(t) - offset_nm * math.sin(t)
    y = s * math.sin(t) + offset_nm * math.cos(t)
    h = gx * x + gy * y + bow * s ** 2
    if noise and rng is not None:
        h = h + rng.normal(0, noise, HALF)
    z_tr = -h / ZNM
    slope = gx * math.cos(t) + gy * math.sin(t)
    cur_tr = np.full(HALF, base_lsb + k_err * slope / (PA / 1000.0) / 1000.0 * 1000.0)
    cur_rt = np.full(HALF, base_lsb - k_err * slope / (PA / 1000.0) / 1000.0 * 1000.0)
    z = np.r_[z_tr, z_tr[::-1]]
    spp = 19
    cur = np.r_[cur_tr, cur_rt[::-1]]
    nl = np.zeros(2 * HALF, int); nl[:lost] = 1
    return SimpleNamespace(z=z, sum_adc=cur * spp, n_valid=np.full(2 * HALF, spp) - nl, n_clip=np.zeros(2 * HALF, int),
                           n_lost=nl, flags=0)


def block(theta, gx, gy, **kw):
    b = SP.AngleBlock(theta, PX)
    rng = np.random.default_rng(int(theta))
    for k in range(48):
        b.add(SP.line_stats(line(theta, -20 + k * 40 / 47, gx, gy, rng=rng, **kw), PX, ZNM, PA))
    return b


def test_plane_and_error_directions_are_recovered():
    gx, gy = 0.05, 0.45                                         # uphill toward ~84 deg
    blocks = [block(a, gx, gy, noise=0.02) for a in range(0, 360, 45)]
    fit = SP.fit_angles(blocks)
    true = math.degrees(math.atan2(gy, gx))
    assert fit["ok"]
    assert abs((fit["uphill"] - true + 180) % 360 - 180) < 2
    assert fit["tilt"] == pytest.approx(math.hypot(gx, gy), rel=0.05)
    assert abs((fit["error_fit"]["uphill"] - true + 180) % 360 - 180) < 3
    lo, hi = fit["uphill_ci"]
    assert 0 < hi - lo < 10                                      # a real, tight interval
    assert (fit["uphill"] - lo) % 360 <= (hi - lo)               # that contains the estimate
    assert abs(fit["level"] - (true + 90) % 180) < 2


def test_line_stats_values():
    s = SP.line_stats(line(90, 0, 0.0, 0.3), PX, ZNM, PA)
    assert s["slope"] == pytest.approx(0.3, rel=1e-6)            # climbing along +Y
    assert s["error"] > 0                                        # trace current above retrace uphill
    assert s["fwdrev"] == pytest.approx(1.0)                     # same heights out and back
    assert s["tracked"] == 1.0
    s2 = SP.line_stats(line(270, 0, 0.0, 0.3), PX, ZNM, PA)      # the same slope scanned downhill
    assert s2["slope"] == pytest.approx(-0.3, rel=1e-6) and s2["error"] < 0
    s3 = SP.line_stats(line(0, 0, 0.0, 0.3, lost=64), PX, ZNM, PA)
    assert s3["tracked"] == pytest.approx(1 - 64 / 256)


def test_bow_is_measured_with_its_sign():
    dome = block(0, 0.0, 0.0, bow=-0.004).summary()["bow"]       # height = -0.004 s^2: centre high
    dish = block(0, 0.0, 0.0, bow=+0.004).summary()["bow"]
    assert dome["kind"] == "dome" and dish["kind"] == "dish"
    expected_pp = 0.004 * (((HALF - 1) / 2) * PX) ** 2
    assert dome["pp_nm"] == pytest.approx(expected_pp, rel=0.02)
    assert dome["parabola_share"] > 0.99


def test_bow_does_not_bias_the_tilt():
    gx, gy = 0.0, 0.4
    fit = SP.fit_angles([block(a, gx, gy, bow=-0.003) for a in (0, 90, 180, 270)])
    assert abs((fit["uphill"] - 90 + 180) % 360 - 180) < 2


def test_parallel_directions_cannot_fit():
    assert not SP.fit_angles([block(0, 0, .3), block(180, 0, .3)])["ok"]


def test_settler_settles_and_needs_tracking():
    th = SP.Thresholds()
    st = SP.Settler(th)
    seq = [0.9, 0.5, 0.42, 0.40]                                 # slope settling toward 0.4
    got = [st.feed({"lines": 16, "slope": {"mean": m}, "tracked": {"mean": 0.9}}) for m in seq]
    assert got == [False, False, False, True]
    st2 = SP.Settler(th)
    got2 = [st2.feed({"lines": 16, "slope": {"mean": m}, "tracked": {"mean": 0.3}}) for m in seq]
    assert not any(got2)                                         # stable but not tracking


def test_verdict_flags_tilt_bow_and_tracking():
    blocks = [block(a, 0.0, 0.4, bow=-0.003, lost=128) for a in (0, 90, 180, 270)]
    fit = SP.fit_angles(blocks)
    v = SP.verdict(fit, [b.summary() for b in blocks], SP.Thresholds())
    by_word = {k: lvl for lvl, t in v for k in ("rises", "dome", "tracked") if k in t}
    assert by_word == {"rises": "warn", "dome": "warn", "tracked": "warn"}   # 0.4 nm/nm, ~1.8 nm dome
    assert any("Current tracked in 50" in t for _, t in v)                    # half the pixels lost
