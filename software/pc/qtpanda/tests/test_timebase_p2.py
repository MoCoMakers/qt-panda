"""Audit P2: the timebase on a long recording: USB batching and stalls, the u32 tick wrap
(11.9 h at 100 kHz), a crystal rate error, a reboot, a PC wall-clock step (time sync) and a
gap without records longer than half the wrap period.  Times must stay on the journal's clock
(the same stepped wall clock) within the latency floor; elapsed() stays tick-exact."""
import numpy as np
import pytest

import timebase as TB

TICK = 1e-5


def _recording(hours=12.5, rate_ppm=30.0, step_s=0.0, gap_h=0.0, boot_change=False, seed=1):
    rng = np.random.default_rng(seed)
    true_t = np.arange(int(hours * 3600)) * 1.0                 # one line per second
    tick = np.round(true_t / (TICK * (1 + rate_ppm * 1e-6))).astype(np.int64) + 12345
    if gap_h:
        keep = (true_t < hours * 1800) | (true_t > hours * 1800 + gap_h * 3600)
        true_t, tick = true_t[keep], tick[keep]
    boot = np.full(len(tick), 7)
    if boot_change:
        k = int(len(tick) * 2 / 3)
        boot[k:] = 8
        tick[k:] = tick[k:] - tick[k] + 50
    pc = 1.79e9 + true_t + 0.001 + rng.exponential(0.002, len(tick))
    pc = np.ceil(pc / 0.016) * 0.016                            # 16 ms USB/OS batching
    for s in rng.choice(len(pc) - 10, 30, replace=False):       # stalls: a late burst after
        end = np.searchsorted(true_t, true_t[s] + rng.uniform(0.2, 3.0))
        pc[s:end] = np.maximum(pc[s:end], pc[s] + rng.uniform(0.2, 3.0))
    clock = 1.79e9 + true_t
    if step_s:
        pc[len(pc) // 2:] += step_s
        clock[len(pc) // 2:] += step_s
    recs = [{"t": float(p), "tick": int(t) & 0xFFFFFFFF, "boot": int(b)}
            for p, t, b in zip(pc, tick, boot)]
    return recs, clock, true_t


@pytest.mark.parametrize("kw,steps", [
    ({}, 0),                                   # the wrap falls inside (11.9 h)
    ({"step_s": 1.0}, 1),
    ({"step_s": -1.0}, 1),
    ({"step_s": 0.2}, 1),
    ({"boot_change": True}, 0),
    ({"gap_h": 6.5, "hours": 14.0}, 0),        # > 2^31 ticks without a record
])
def test_long_recording_stays_on_the_journal_clock(kw, steps):
    recs, clock, true_t = _recording(**kw)
    tb = TB.TimeBase(recs, tick_s=TICK)
    t, src = tb.times()
    assert set(src) == {"tick"}
    err = t - clock
    assert np.abs(err).max() < 0.010                           # within the latency floor
    assert sum(i.get("clock_steps", 0) for _, _, i in tb.fits.values()) == steps
    for _, b, _ in tb.fits.values():
        assert abs((b / TICK - 1) * 1e6 - 30.0) < 1.0           # crystal rate recovered
    el = tb.elapsed()
    s0 = tb.epoch == 0
    assert np.abs(el[s0] - (true_t[s0] - true_t[s0][0])).max() < 0.005


def test_unwrap_uses_pc_times_across_long_gaps():
    ticks = np.array([10, 20, (10 + 3 * (1 << 32) // 2) % (1 << 32)])   # 1.5 wraps in the gap
    pc = np.array([0.0, 20e-5 - 10e-5, (3 * (1 << 32) // 2) * 1e-5])
    assert TB.unwrap(ticks, pc, 1e-5)[-1] == 10 + 3 * (1 << 32) // 2
    assert TB.unwrap(ticks)[-1] != 10 + 3 * (1 << 32) // 2      # the PC-less rule cannot know
