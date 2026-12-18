"""Pipeline v2 step 3 (B1-B3): 'V' decoding, LineRecord, frame_logger 'G' records, timebase,
and the tick line index — against golden bytes and the FW 5.7 emulator."""
import json
import os
import time

import numpy as np
import pytest

import frame_logger
import reconstruct as R
import timebase
from emulator import firmware_emulator as E
from conftest import FakeSerial, build_L_frame


def _v_frame(line, n=8, tick=1000, boot=0xBEEF, seq=0, torn=False, seed=0):
    rng = np.random.default_rng(seed)
    z = rng.integers(-9999, 9999, n); e = rng.integers(-999, 999, n)
    return E._build_V_frame(line, z, e, tick, boot, seq, 3, 0, 0x02,
                            rng.integers(-5000, 5000, n), rng.integers(0, 10 ** 6, n),
                            [5] * n, [1] * n, [2] * n, torn), z, e


def _run(qapp, data, expect, timeout_s=3.0):
    from PySide6.QtCore import Qt
    from serial_reader import SerialReaderThread
    rd = SerialReaderThread(FakeSerial(data))
    got = {"rec": [], "line": [], "status": [], "ascii": []}
    rd.lineRecord.connect(lambda r: got["rec"].append(r), Qt.DirectConnection)
    rd.lineFrame.connect(lambda *a: got["line"].append(a), Qt.DirectConnection)
    rd.statusFrame.connect(lambda *a: got["status"].append(a), Qt.DirectConnection)
    rd.asciiLine.connect(lambda s: got["ascii"].append(s), Qt.DirectConnection)
    rd.start()
    t_end = time.time() + timeout_s
    while time.time() < t_end and len(got["rec"]) + len(got["status"]) + len(got["ascii"]) < expect:
        time.sleep(0.01)
    time.sleep(0.05); rd.stop(); rd.wait(2000)
    return got


# ------------------------------------------------------------------ B1 reader
def test_v_frame_decodes_and_feeds_v1_consumers(qapp):
    raw, z, e = _v_frame(5, tick=0xFFFFFFF0, torn=True)
    got = _run(qapp, raw, 1)
    r = got["rec"][0]
    assert (r.fmt, r.line, r.tick, r.boot, r.seq, r.frame, r.flags, r.torn) == \
        (2, 5, 0xFFFFFFF0, 0xBEEF, 0, 3, 0x02, True)
    np.testing.assert_array_equal(r.z, z); np.testing.assert_array_equal(r.err, e)
    assert list(r.n_valid) == [5] * 8 and list(r.n_lost) == [2] * 8
    ln, z2, e2 = got["line"][0]                     # v1 consumers see the same line
    assert ln == 5 and np.array_equal(z2, z) and np.array_equal(e2, e)


def test_mixed_stream_order(qapp):
    v, _, _ = _v_frame(1)
    data = (build_L_frame(0, [1, 2], [3, 4]) + v + E._build_S_frame(7, -3, 100, 200, 9, 4)
            + b"QTPANDA-FW 5.7 CAPS:RUN\n" + build_L_frame(2, [5, 6], [7, 8]))
    got = _run(qapp, data, 5)
    assert [r.fmt for r in got["rec"]] == [1, 2, 1]
    assert [r.line for r in got["rec"]] == [0, 1, 2]
    assert got["status"][0][:2] == (7, -3) and got["ascii"] == ["QTPANDA-FW 5.7 CAPS:RUN"]


# ------------------------------------------------------------------ B2 logger
def _recs(n_lines=40, bins=8, v2=True, drop=()):
    from serial_reader import LineRecord
    rng = np.random.default_rng(1)
    ext = np.random.default_rng(9)              # separate stream: z/err identical in v1 and v2
    out = []
    for k in range(n_lines):
        if k in drop:
            continue
        z = rng.integers(-9999, 9999, bins).astype(np.int32); e = rng.integers(-999, 999, bins).astype(np.int32)
        if not v2:
            out.append(LineRecord(k % bins, z, e)); continue
        out.append(LineRecord(k % bins, z, e, 2, tick=500 + 1 + k * 3 * bins, boot=77, seq=k & 0xFFFF,
                              frame=k // bins, path_id=0, flags=0,
                              sum_adc=ext.integers(-99, 99, bins), sum_log=ext.integers(0, 99, bins),
                              n_valid=np.full(bins, 3), n_clip=np.zeros(bins), n_lost=np.zeros(bins),
                              torn=False))
    return out


def _log(tmp_path, recs, name):
    fl = frame_logger.FrameLogger(log_dir=str(tmp_path / name))
    fl.start({"pixels_per_line": 8}, firmware="QTPANDA-FW 5.7 CAPS:RUN")
    for r in recs:
        fl.on_record(r)
    return fl.stop(), fl


def test_v1_and_v2_logs_read_identically(tmp_path):
    p1, _ = _log(tmp_path, _recs(v2=False), "a")
    p2, fl2 = _log(tmp_path, _recs(v2=True), "b")
    f1, f2 = list(frame_logger.read_frames(p1)), list(frame_logger.read_frames(p2))
    assert len(f1) == len(f2) == 40
    for (_, l1, z1, e1), (_, l2, z2, e2) in zip(f1, f2):
        assert l1 == l2 and np.array_equal(z1, z2) and np.array_equal(e1, e2)
    side = json.load(open(p2.replace(".frames", ".json")))
    assert side["format_version"] == 2 and side["boot_ids"] == [77]
    assert side["firmware"].startswith("QTPANDA-FW 5.7") and side["n_dropped_lines"] == 0
    g = list(frame_logger.read_records(p2))
    assert g[3]["tick"] == 500 + 1 + 3 * 24 and g[3]["seq"] == 3 and list(g[3]["n_valid"]) == [3] * 8


def test_on_record_v1_is_byte_identical_to_on_line(tmp_path):
    recs = _recs(v2=False)
    p1, _ = _log(tmp_path, recs, "a")
    fl = frame_logger.FrameLogger(log_dir=str(tmp_path / "b"))
    fl.start({"pixels_per_line": 8})
    for r in recs:
        fl.on_line(r.line, r.z, r.err)
    p2 = fl.stop()
    size = 13 + 64                                  # 'F' header (magic, f64, u16, u16) + 8 * 8 px
    strip = lambda b: [b[i:i + 1] + b[i + 9:i + size] for i in range(0, len(b), size)]  # drop pc_time
    assert strip(open(p1, "rb").read()) == strip(open(p2, "rb").read())   # all but pc_time


def test_seq_counts_drops_and_truncated_tail(tmp_path):
    p, fl = _log(tmp_path, _recs(drop=(10, 11, 30)), "a")
    assert fl.n_dropped == 3
    with open(p, "ab") as f:
        f.write(b"G" + b"\x00" * 10)                  # crash mid-record
    assert len(list(frame_logger.read_records(p))) == 37


def test_damaged_region_mid_file_is_skipped(tmp_path):
    """A hard crash tore records in the middle of a file (2026-11-12, 2 x 6170 bytes):
    reading resyncs on the next valid record and keeps both sides."""
    p, _ = _log(tmp_path, _recs(), "a")
    whole = list(frame_logger.read_records(p))
    size = len(open(p, "rb").read()) // len(whole)
    data = open(p, "rb").read()
    torn = bytes([0, 0, 0xff, 0x7f]) * 9 + data[5 * size: 5 * size + size // 2]   # junk + half a record
    with open(p, "wb") as f:
        f.write(data[:5 * size] + torn + data[5 * size:])
    skipped = []
    got = list(frame_logger.read_records(p, skipped))
    assert len(skipped) == 1 and skipped[0] == (5 * size, len(torn))
    assert [r["line"] for r in got] == [r["line"] for r in whole]


# ------------------------------------------------------------------ B3 timebase
def test_timebase_epochs_wrap_and_lower_envelope():
    rng = np.random.default_rng(2)
    dt = 10e-6
    recs, truth = [], []
    t0 = 1000.0
    for boot, start_tick, n in ((11, (1 << 32) - 300_000, 400), (12, 0, 300)):   # wrap, then reset
        for k in range(n):
            tick = start_tick + k * 9728                      # one 512-bin line at spp 19
            true_t = t0 + k * 9728 * dt
            pc = true_t + 0.002 + rng.exponential(0.004)      # USB/OS: late, never early
            recs.append({"t": pc, "tick": tick & 0xFFFFFFFF, "boot": boot}); truth.append(true_t)
        t0 = true_t + 5.0
    tb = timebase.TimeBase(recs, tick_s=dt)
    t, src = tb.times()
    assert set(src) == {"tick"} and len(tb.fits) == 2
    err = t - np.array(truth)
    for e in (0, 1):                                       # constant offset (latency floor) only
        sel = tb.epoch == e
        assert np.ptp(err[sel]) < 2e-4
        assert abs(tb.fits[e][2]["rate_error_ppm"]) < 50


def test_timebase_v1_falls_back_to_pc():
    tb = timebase.TimeBase([{"t": 1.0}, {"t": 2.0}])
    t, src = tb.times()
    assert list(t) == [1.0, 2.0] and list(src) == ["pc", "pc"]


# ------------------------------------------------------------------ tick line index
def test_tick_line_index_exact_with_drops_and_restart():
    recs = _recs(n_lines=60, drop=(7, 8, 25))
    more = _recs(n_lines=20)                                  # a second RUN: seq restarts at 0
    for r in more:
        r.tick += 10 ** 6
    allr = recs + more
    tuples = [(0.0, r.line, r.z, r.err) for r in allr]
    v2 = [{"tick": r.tick, "seq": r.seq, "boot": r.boot} for r in allr]
    lines, info = R.line_indices(tuples, 4, "tick", v2=v2)
    assert lines == [r.line for r in allr] and len(info["runs"]) == 2
    assert info["runs"][0]["ticks_per_line"] == 24


def test_emulator_v2_end_to_end(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from serial_reader import SerialReaderThread
    emu = E.EmulatedSerial(timeout=0.05)
    for c in (b"SETD 10", b"IPLN 16", b"LRAT 20000", b"LFMT 2"):
        emu.write(c)
    fl = frame_logger.FrameLogger(log_dir=str(tmp_path))
    fl.start({"pixels_per_line": 16}, firmware="QTPANDA-FW 5.7 CAPS:RUN")
    rd = SerialReaderThread(emu)
    rd.lineRecord.connect(fl.on_record, Qt.DirectConnection)
    rd.start()
    emu.write(b"RUN ")
    t_end = time.time() + 10                       # wait for lines, not a fixed time (load-safe)
    while fl.n_frames < 40 and time.time() < t_end:
        time.sleep(0.02)
    emu.write(b"HALT"); time.sleep(0.05)
    rd.stop(); rd.wait(2000); emu.close()
    path = fl.stop()
    g = list(frame_logger.read_records(path))
    assert len(g) > 30 and all(r["fmt"] == 2 for r in g)
    tuples = [(r["t"], r["line"], r["z"], r["err"]) for r in g]
    lines, info = R.line_indices(tuples, 8, "tick", v2=g)
    assert lines == [r["line"] for r in g] == [k % 16 for k in range(len(g))]   # R19-fixed stamps
    # slip correction is skipped for FW 5.7 (stamps are already true)
    sl, sinfo = R.line_indices(tuples, 8, "slip_corrected", firmware="QTPANDA-FW 5.7 CAPS:RUN")
    assert sl == lines and "skipped" in sinfo


def test_v_frame_crc_detects_corruption(qapp, tmp_path):
    """D51: a flipped payload bit is reported (crc_ok False) and counted by the logger;
    an intact frame passes."""
    good, _, _ = _v_frame(3)
    bad = bytearray(good); bad[40] ^= 0x10
    got = _run(qapp, good + bytes(bad), 2)
    assert [r.crc_ok for r in got["rec"]] == [True, False]
    fl = frame_logger.FrameLogger(log_dir=str(tmp_path))
    fl.start({"pixels_per_line": 8})
    for r in got["rec"]:
        fl.on_record(r)
    path = fl.stop()
    assert fl.n_crc_bad == 1
    assert [r["crc_bad"] for r in frame_logger.read_records(path)] == [False, True]
    assert json.load(open(path.replace(".frames", ".json")))["n_crc_bad_lines"] == 1
