"""Quality labels (discovery study -> deterministic code, D40): Z state per line/sweep, current
shares from the error channel, and the live out-of-range monitor."""
import numpy as np

import reconstruct as R

SP = 160                                         # 500 pA at 3.125 pA/count


def test_z_state_classes():
    assert R.z_state(np.full(8, R.MAX_Z)) == "rail"
    assert R.z_state(np.full(8, -R.MAX_Z)) == "retracted"
    assert R.z_state(np.full(8, 1234)) == "frozen"
    assert R.z_state(np.arange(8)) == "tracking"


def test_current_shares_thresholds():
    lost, clip = R.err_levels(SP)
    assert lost > 0 > clip                        # no current = positive error, clip = negative
    e = np.array([0, 0, lost, lost, clip, 0, 0, 0], float)
    assert R.current_shares(e, SP) == (0.25, 0.125)
    # the error of a current exactly at setpoint is 0: in range
    assert R.current_shares(np.zeros(10), SP) == (0.0, 0.0)


def test_sweep_quality_majority_and_no_signal():
    z_rail = np.full(16, R.MAX_Z, np.int32)
    lost, _ = R.err_levels(SP)
    recs = [(0.0, k, z_rail, np.full(16, lost, np.int32)) for k in range(6)]
    recs[2] = (0.0, 2, np.arange(16, dtype=np.int32), np.zeros(16, np.int32))
    q = R.sweep_quality(recs, {"first_record": 0, "last_record": 5}, SP)
    assert q["z_state"] == "rail" and abs(q["z_state_share"] - 5 / 6) < 1e-9
    assert abs(q["no_current"] - 5 / 6) < 1e-9 and not q["no_signal"]


def test_monitor_warns_and_clears():
    mon = R.OutOfRangeMonitor(n=20)
    lost, _ = R.err_levels(SP)
    z = np.arange(32)
    out = [mon.update(z, np.full(32, lost), SP) for _ in range(20)]
    assert out[-1] and "no current 100%" in out[-1] and mon.active
    for _ in range(20):
        msg = mon.update(z, np.zeros(32), SP)
    assert msg is None and not mon.active
    for _ in range(20):
        msg = mon.update(np.full(32, R.MAX_Z), np.zeros(32), SP)
    assert msg and msg.startswith("Z at the rail")


def test_setpoint_lsb_from_sidecar():
    assert R.setpoint_lsb_of({"setpoint_lsb": 321}) == 321
    assert R.setpoint_lsb_of({"setpoint_pa": 500.0}) == 160
