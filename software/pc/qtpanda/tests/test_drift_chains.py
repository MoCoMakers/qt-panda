"""D64: drift from same-direction sweep chains, on synthetic sweeps with a known drift and a
known up/down offset, rendered row by row at each row's own scan time (strict raster timing)."""
import numpy as np
import pytest
from scipy import ndimage as ndi

import drift_chains as DC

H = 192
T = 10.0                                  # s per sweep
V = (0.45, -0.30)                         # true drift, rows / cols px per s
CAL = (3, -5)                             # true up/down offset (dx, dy): down raw = up + (dy, dx)


def _canvas(seed=7, n=900):
    rng = np.random.default_rng(seed)
    a = ndi.gaussian_filter(rng.normal(size=(n, n)), 3.0) + 0.6 * ndi.gaussian_filter(rng.normal(size=(n, n)), 9.0)
    return a, ndi.sobel(a, axis=1)        # Z-like and error-like channels of one surface


def _render(n_sweeps=6, v=V, cal=CAL, restart_at=None, jump=(0.0, 0.0)):
    Zc, Ec = _canvas()
    sweeps, imgs = [], {"e_trace": [], "z_trace": [], "z_retrace": []}
    r, c = np.mgrid[0:H, 0:H].astype(float)
    for k in range(n_sweeps):
        sw = dict(label=f"#{k}", dir="up" if k % 2 == 0 else "down", t_start=k * T,
                  t_end=(k + 1) * T, H=H, recording="r0" if restart_at is None or k < restart_at else "r1")
        t = DC.row_time(sw, r)                                      # each row at its own time
        j = np.array(jump) if (restart_at is not None and k >= restart_at) else np.zeros(2)
        dy, dx = (cal[1], cal[0]) if sw["dir"] == "down" else (0, 0)
        yy = 300 + r - dy - v[0] * t - j[0]                         # features move by +v, +jump
        xx = 300 + c - dx - v[1] * t - j[1]
        z = ndi.map_coordinates(Zc, [yy, xx], order=1)
        e = ndi.map_coordinates(Ec, [yy, xx], order=1)
        sweeps.append(sw)
        imgs["z_trace"].append(z); imgs["z_retrace"].append(z); imgs["e_trace"].append(e)
    return sweeps, imgs


@pytest.fixture(scope="module")
def scene():
    return _render()


def test_same_direction_recovers_drift_and_checks_the_calibration(scene):
    sweeps, imgs = scene
    r = DC.solve(sweeps, imgs, DC.DriftOptions(), updown_cal=CAL)
    f = r["fit"]
    assert f is not None and f["pairs_locked"] >= 4
    assert abs(f["v_rows_px_s"]["value"] - V[0]) < 0.03
    assert abs(f["v_cols_px_s"]["value"] - V[1]) < 0.03
    assert f["fitted_updown_rows_cols"] is None                    # same direction: no offset term
    # every fitted pair compares one direction with itself
    assert all(r["dirs"][p["a"]] == r["dirs"][p["b"]] for p in r["pairs"])
    chk = r["updown_check"]
    assert chk is not None and chk["agrees"]
    assert abs(chk["measured_rows_cols"][0] - CAL[1]) <= 1.0 and abs(chk["measured_rows_cols"][1] - CAL[0]) <= 1.0
    assert r["positions"]["down_placed_by"] == "recorded up/down calibration"
    assert r["options"]["pairing"] == "same_direction" and r["options"]["z_lines"] == "forward"


def test_a_wrong_recorded_calibration_is_reported(scene):
    sweeps, imgs = scene
    r = DC.solve(sweeps, imgs, DC.DriftOptions(lags=(2,)), updown_cal=(CAL[0] + 4, CAL[1]))
    assert r["updown_check"]["agrees"] is False
    assert abs(r["updown_check"]["difference_rows_cols"][1] + 4) <= 1.0


def test_mixed_pairing_with_strict_times_matches(scene):
    """The pre-D64 pairing, now with per-fiducial row times: drift and the fitted offset are right."""
    sweeps, imgs = scene
    r = DC.solve(sweeps, imgs, DC.DriftOptions(pairing="mixed", z_lines="both"), updown_cal=None)
    f = r["fit"]
    assert abs(f["v_rows_px_s"]["value"] - V[0]) < 0.05 and abs(f["v_cols_px_s"]["value"] - V[1]) < 0.05
    off = f["fitted_updown_rows_cols"]
    assert abs(off[0]["value"] - CAL[1]) <= 1.0 and abs(off[1]["value"] - CAL[0]) <= 1.0
    r2 = DC.solve(sweeps, imgs, DC.DriftOptions(pairing="mixed"), updown_cal=CAL)
    assert r2["fit"]["fitted_updown_rows_cols"] is None                 # calibration known
    assert abs(r2["fit"]["v_rows_px_s"]["value"] - V[0]) < 0.05


def test_restart_jump_is_separated_from_drift():
    sweeps, imgs = _render(n_sweeps=8, restart_at=4, jump=(6.0, -4.0))
    r = DC.solve(sweeps, imgs, DC.DriftOptions(lags=(2,)), updown_cal=CAL)
    f = r["fit"]
    assert abs(f["v_rows_px_s"]["value"] - V[0]) < 0.05
    j = f["restart_jump_rows_cols"]
    assert j is not None and abs(j[0]["value"] - 6.0) <= 1.0 and abs(j[1]["value"] + 4.0) <= 1.0


def test_row_time_is_strict_for_both_directions():
    up = dict(dir="up", t_start=0.0, t_end=1.0, H=4)
    dn = dict(dir="down", t_start=1.0, t_end=2.0, H=4)
    assert [DC.row_time(up, r) for r in range(4)] == [0.125, 0.375, 0.625, 0.875]
    assert [DC.row_time(dn, r) for r in range(4)] == [1.875, 1.625, 1.375, 1.125]


def test_scope_is_raster_for_now():
    sw = dict(dir="up")
    assert DC.direction_class(sw) == ("raster", "up")
    with pytest.raises(NotImplementedError, match="cross-hatch"):
        DC.direction_class(sw, {"id": "raster", "sequence": {"id": "crosshatch"}})
    with pytest.raises(NotImplementedError):
        DC.direction_class(sw, {"id": "spiral_fermat"})
    with pytest.raises(ValueError):
        DC.DriftOptions(pairing="up_only")


def test_skipped_sweeps_are_not_restarts():
    base = [dict(dir="up", t_start=0.0, t_end=10.0, recording="r", seq=0),
            dict(dir="down", t_start=20.0, t_end=30.0, recording="r", seq=2),     # seq 1 left out
            dict(dir="up", t_start=30.0, t_end=40.0, recording="r2", seq=0),      # new RUN
            dict(dir="down", t_start=55.0, t_end=65.0, recording="r2", seq=1)]    # real gap
    assert DC._restarts(base) == [0, 0, 1, 2]


def test_row_align_handles_calibration_edges_and_is_unchanged_on_full_rows():
    import reconstruct as R
    rng = np.random.default_rng(3)
    a = rng.normal(size=(12, 20)).astype(np.float32) + np.arange(12)[:, None]
    for m in R.ROW_ALIGN_METHODS:
        full = R.row_align(a, m)
        b = a.copy(); b[5:, :3] = np.nan                          # down rows shifted by dx = 3
        out = R.row_align(b, m)
        assert np.isfinite(out[~np.isnan(b)]).all() and np.isnan(out[np.isnan(b)]).all()
        np.testing.assert_allclose(R.row_align(a.astype(np.float64), m), full, atol=1e-5)
        if m == "Median":
            np.testing.assert_allclose(out[:5], full[:5], atol=1e-5)  # untouched rows identical
