"""Audit P5: the live out-of-range monitor and the replay quality labels agree on the same
lines: one setpoint parser (SETP/CCON as sent = as journaled), the setpoint actually sent (not
the box), and FW 5.7 'V' lines judged by their tick counts on both sides."""
import numpy as np

import reconstruct as R
import stm_control


def _err_line(sp, n_lost, n_clip, n=64):
    lost, clip = R.err_levels(sp)
    e = np.zeros(n, np.int32)
    e[:n_lost] = int(lost); e[n_lost:n_lost + n_clip] = int(clip)
    return e


def test_one_setpoint_parser():
    assert R.setpoint_lsb_of_cmd("SETP 1600") == 1600
    assert R.setpoint_lsb_of_cmd("CCON -320") == 320
    assert R.setpoint_lsb_of_cmd("SETP 0") is None and R.setpoint_lsb_of_cmd("KIGA 4.6") is None
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replay"))
    import sweep_index as SI
    SI_cmds = [(1.0, "SETP 1600"), (2.0, "KIGA 4.6"), (3.0, "CCON 320"), (4.0, "SETP x")]
    orig = SI._journal_commands
    SI._journal_commands = lambda fp, side: SI_cmds
    try:
        assert SI._setpoint_timeline("x.frames", {}) == [(1.0, 1600), (3.0, 320)]
    finally:
        SI._journal_commands = orig


def test_stm_tracks_the_setpoint_it_sends():
    class _Port:
        def write(self, b): pass
    s = stm_control.STM()
    s.is_opened, s.stm_serial = True, _Port()
    assert s.setpoint_lsb_sent is None
    s.send_cmd("SETP 1600"); s.send_cmd("KIGA 4.6")
    assert s.setpoint_lsb_sent == 1600


def test_live_monitor_equals_replay_labels_v1_and_v2():
    rng = np.random.default_rng(3)
    sp = 1600
    recs, v2 = [], []
    for k in range(40):
        nl, nc = int(rng.integers(0, 40)), int(rng.integers(0, 20))
        z = rng.integers(-1000, 1000, 64).astype(np.int32)
        recs.append((k * 0.1, k, z, _err_line(sp, nl, nc)))
        cl = rng.integers(0, 50, (3, 64))                          # per-bin valid / clip / lost ticks
        cl[:, :] = cl + 1; tot = 120
        n_clip = cl[1] % 30; n_lost = cl[2] % 30; n_valid = tot - n_clip - n_lost
        v2.append({"n_valid": n_valid, "n_clip": n_clip, "n_lost": n_lost})
    sweep = {"first_record": 0, "last_record": len(recs) - 1}
    for use_v2 in (False, True):
        mon = R.OutOfRangeMonitor(n=len(recs))
        for r, c in zip(recs, v2):
            counts = (c["n_valid"], c["n_clip"], c["n_lost"]) if use_v2 else None
            mon.update(r[2], r[3], sp, counts)
        _, lost, clip, _, _ = mon.shares()
        q = R.sweep_quality(recs, sweep, sp, v2 if use_v2 else None)
        assert abs(lost - q["no_current"]) < 1e-12 and abs(clip - q["clipped"]) < 1e-12, use_v2


def test_gui_uses_the_setpoint_sent_not_the_box(qapp):
    import os
    import main
    from serial_reader import LineRecord
    w = main.Widget()
    try:
        box = w._scan_ctrl._pa_to_setpoint_lsb(w._cs_setpoint.value())
        sent = box * 5                                             # e.g. SETP sent at 5X
        w.stm.setpoint_lsb_sent = sent
        w._cs_range_mon = None
        e = np.zeros(64, np.int32)                                 # near the no-current threshold:
        e[:16] = int(0.45 * R.err_levels(sent)[0])                 # in range at the sent setpoint,
        assert R.current_shares(e, box)[0] > 0                     # lost at the box value
        z = np.arange(64, dtype=np.int32)
        for k in range(20):
            w._cs_on_record(LineRecord(line=k, z=z, err=e))
        _, lost, clip, _, _ = w._cs_range_mon.shares()
        assert (lost, clip) == R.current_shares(e, sent)
        assert (lost, clip) != R.current_shares(e, box)
    finally:
        w.close()
