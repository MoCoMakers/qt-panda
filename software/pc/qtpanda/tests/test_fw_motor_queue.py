"""FW 5.9 motor queue on the REAL firmware (firmware host, device EMUFW).

Rule under test (operator, 2026-12-11): from the moment a continuous scan is running until
HALT, recording has no gaps, including during motor moves.  Before FW 5.9 an MTMV kept loop()
busy for the whole move (7.3 ms per step): no status, no scan lines, no raw blocks went out.

The host stepper takes the same time per step as the real one (60 s / 4096 steps / 2 rpm =
7,324 us), so a move here lasts as long as on the bench.  Skipped when the host exe is not
built and no host compiler is configured (QTPANDA_HOST_CXX)."""
import struct
import time

import pytest

import frame_crc
from emulator import firmware_host as H

pytestmark = pytest.mark.skipif(H.exe_path() is None,
                                reason="firmware host not built (set QTPANDA_HOST_CXX)")

STEP_S = 60.0 / 4096 / 2            # one motor step, seconds
SCAN = ("SETD 10", "IPLN 8", "LRAT 20000", "SCSZ 100000", "LFMT 2", "CFGR 1")   # 200 lines/s
FLAG_MOTOR = 0x20


@pytest.fixture
def fw():
    s = H.FirmwareHostSerial(timeout=0.05, seed=4711)
    yield s
    s.close()


def _drain(s, wait=0.05):
    time.sleep(wait)
    out = b""
    while s.in_waiting:
        out += s.read(s.in_waiting)
    return out


def _cmd(s, text, wait=0.03):
    s.write(text.encode())
    return _drain(s, wait)


def _parse(raw):
    """Byte stream -> ('V', header) line frames, ('R', header) raw blocks, ('A', text) lines."""
    out, i = [], 0
    while i < len(raw):
        c = raw[i:i + 1]
        if c == b"V" and i + 17 <= len(raw):
            bins = struct.unpack(">H", raw[i + 3:i + 5])[0]
            size = 17 + 22 * bins + 4
            if 0 < bins <= 2048 and i + size <= len(raw):
                fr = raw[i:i + size]
                line, bins, tick, boot, seq, frame, pid, flags = struct.unpack(">HHIHHHBB", fr[1:17])
                if frame_crc.crc16(fr[:-3]) == (fr[-3] << 8 | fr[-2]):
                    out.append(("V", {"tick": tick, "seq": seq, "flags": flags}))
                    i += size
                    continue
        if c == b"R" and i + 13 <= len(raw):
            seq, count, t0, dropped = struct.unpack(">HHII", raw[i + 1:i + 13])
            size = 13 + count * 10 + 1
            if 0 < count <= 512 and i + size <= len(raw) and raw[i + size - 1:i + size] == b"\n":
                out.append(("R", {"seq": seq, "count": count, "t0": t0, "dropped": dropped}))
                i += size
                continue
        j = raw.find(b"\n", i)
        if j < 0:
            break
        out.append(("A", raw[i:j].decode("ascii", "replace").strip()))
        i = j + 1
    return out


def _steps(s):
    return s.control("state")["steps"]


def _wait_steps(s, target, timeout):
    t_end = time.time() + timeout
    while time.time() < t_end:
        if _steps(s) == target:
            return True
        time.sleep(0.02)
    return False


# ------------------------------------------------------------------ the move itself
def test_mtmv_returns_at_once_and_the_firmware_keeps_answering(fw):
    n = 150                                              # 1.1 s of stepping
    t0 = time.time()
    _cmd(fw, f"MTMV -{n}", wait=0.0)
    seen = []
    while time.time() - t0 < 0.6:                        # GSTS is answered DURING the move
        reply = _cmd(fw, "GSTS", wait=0.05).decode("ascii", "replace").strip().splitlines()
        if reply and reply[-1].count(",") == 9:
            seen.append(int(reply[-1].split(",")[5]))
    assert len(seen) >= 5, "no status answers during the move"
    assert seen == sorted(seen, reverse=True) and seen[0] > seen[-1], seen     # counting down
    assert -n < seen[-1] < 0                             # still moving at 0.6 s
    assert _wait_steps(fw, -n, timeout=n * STEP_S + 1.0)
    time.sleep(0.2)
    assert _steps(fw) == -n                              # and it stops exactly there


def test_step_rate_is_the_stepper_librarys(fw):
    n = 120
    _cmd(fw, f"MTMV {n}", wait=0.0)
    a = fw.control("state")
    assert _wait_steps(fw, n, timeout=n * STEP_S + 1.0)
    b = fw.control("state")
    took = (b["sim_us"] - a["sim_us"]) / 1e6 / (n - a["steps"])
    assert took == pytest.approx(STEP_S, rel=0.08)       # 7.3 ms per step, as on the bench


def test_further_mtmv_add_to_the_queue(fw):
    for _ in range(5):                                   # the GUI's key-repeat bursts
        _cmd(fw, "MTMV -20", wait=0.01)
    _cmd(fw, "MTMV 30", wait=0.01)
    assert _wait_steps(fw, -70, timeout=2.5)
    time.sleep(0.2)
    assert _steps(fw) == -70


def test_mtof_during_a_move_waits_for_the_end(fw):
    _cmd(fw, "MTMV 80", wait=0.0)
    time.sleep(0.15)
    _cmd(fw, "MTOF", wait=0.02)                          # the GUI's auto-MTOF, arriving early
    mid = fw.control("state")
    assert 0 < mid["steps"] < 80 and mid["motor_en"] == 1          # still on, still moving
    assert _wait_steps(fw, 80, timeout=1.5)              # no steps lost
    time.sleep(0.05)
    assert fw.control("state")["motor_en"] == 0          # coils off once the move is done
    _cmd(fw, "MTMV 5", wait=0.0)                         # a later move switches them on again
    assert _wait_steps(fw, 85, timeout=1.0)
    assert fw.control("state")["motor_en"] == 1
    _cmd(fw, "MTOF", wait=0.05)                          # idle: immediate, as before
    assert fw.control("state")["motor_en"] == 0


def test_rset_drops_the_queue(fw):
    _cmd(fw, "MTMV 300", wait=0.0)
    time.sleep(0.2)
    _cmd(fw, "RSET", wait=0.3)
    a = _steps(fw)                                       # the host model's own count of steps taken
    time.sleep(0.3)
    assert 0 < a < 300 and _steps(fw) == a               # nothing more is stepped after RSET
    assert _cmd(fw, "GSTS", wait=0.05).decode().strip().splitlines()[-1].split(",")[5] == "0"


def test_approach_waits_for_the_queue(fw):
    _cmd(fw, "MTMV -60", wait=0.0)
    _cmd(fw, "APRH 30000 1", wait=0.0)                   # threshold too high to trip here
    seen, t_end = [], time.time() + 60 * STEP_S + 1.5
    while time.time() < t_end:
        seen.append(_steps(fw))
        time.sleep(0.005)
    _cmd(fw, "STOP", wait=0.3)
    k = seen.index(min(seen))
    # The whole back-off runs first, uninterrupted (the 5 ms poll can miss the last count
    # before the approach's first step toward the sample), and only then the approach steps.
    assert min(seen) in (-60, -59) and seen[:k + 1] == sorted(seen[:k + 1], reverse=True)
    assert seen[-1] > min(seen)                          # the approach did start afterwards


# ------------------------------------------------------------------ recording has no gaps
def _run_scan_with_move(fw, extra=()):
    for c in SCAN + tuple(extra):
        _cmd(fw, c)
    _cmd(fw, "RUN ", wait=0.0)
    raw = _drain(fw, 0.5)                                # ramp + lines before the move
    n_before = len(raw)
    # Terminated with a newline: an unterminated number makes the firmware's parser wait its
    # 20 ms timeout for more digits (as for every command with an argument, before and after
    # FW 5.9), which at 200 lines/s loses 3 lines.  See test_unterminated_command_... below.
    fw.write(b"MTMV 40\n")                               # 0.29 s of stepping
    t_end = time.time() + 40 * STEP_S + 0.6
    while time.time() < t_end:
        raw += _drain(fw, 0.02)
    assert _steps(fw) == 40
    raw += _cmd(fw, "HALT", wait=0.3)
    return _parse(raw), _parse(raw[:n_before])


def test_scan_lines_keep_coming_during_a_move_and_are_flagged(fw):
    items, before = _run_scan_with_move(fw)
    lines = [h for k, h in items if k == "V"]
    assert len(lines) > 200                              # ~200 lines/s for ~1.4 s
    seqs = [h["seq"] for h in lines]
    assert all((b - a) & 0xFFFF == 1 for a, b in zip(seqs, seqs[1:])), "a line was lost"
    flagged = [h for h in lines if h["flags"] & FLAG_MOTOR]
    assert 30 <= len(flagged) <= 40                      # one line per step (40 steps, 5 ms lines)
    span_s = (flagged[-1]["tick"] - flagged[0]["tick"]) * 10e-6
    assert span_s == pytest.approx(39 * STEP_S, rel=0.15)          # they bracket the move
    assert not any(h["flags"] & FLAG_MOTOR for k, h in before if k == "V")
    assert not lines[-1]["flags"] & FLAG_MOTOR           # the flag clears after the move
    cfg = [t for k, t in items if k == "A" and t.startswith("CFG cmd=MTMV")]
    assert len(cfg) == 1 and " ok=1 " in cfg[0]          # the firmware stamps the command's tick


def test_raw_tap_is_continuous_through_scan_and_move(fw):
    items, _ = _run_scan_with_move(fw, extra=("RAWD 8",))            # 12.5 kHz at SETD 10
    blocks = [h for k, h in items if k == "R"]
    lines = [h for k, h in items if k == "V"]
    assert len(lines) > 200
    seqs = [h["seq"] for h in lines]
    assert all((b - a) & 0xFFFF == 1 for a, b in zip(seqs, seqs[1:])), "a line was lost"
    assert len(blocks) >= 25                             # ~1.4 s * 12,500 / 512
    rs = [b["seq"] for b in blocks]
    assert all((b - a) & 0xFFFF == 1 for a, b in zip(rs, rs[1:])), "a raw block was lost"
    assert blocks[-1]["dropped"] == blocks[0]["dropped"], "the firmware dropped raw samples"
    gaps = [b["t0"] - a["t0"] for a, b in zip(blocks, blocks[1:])]
    assert max(gaps) <= 60                               # ms between blocks (41 ms nominal)


def test_unterminated_command_stalls_20_ms_known_limit(fw):
    """Not a motor effect: the PC sends commands without a terminator (stm_control.send_cmd), so
    the firmware waits 20 ms for more digits.  At the bench's 10 lines/s nothing is lost; at
    200 lines/s a few lines are.  This test documents the limit so a fix shows up as a change."""
    for c in SCAN:
        _cmd(fw, c)
    _cmd(fw, "RUN ", wait=0.0)
    raw = _drain(fw, 0.4)
    fw.write(b"KIGA 4")                                  # no terminator, no motor
    raw += _drain(fw, 0.4)
    raw += _cmd(fw, "HALT", wait=0.2)
    seqs = [h["seq"] for k, h in _parse(raw) if k == "V"]
    lost = sum(((b - a) & 0xFFFF) - 1 for a, b in zip(seqs, seqs[1:]))
    assert 1 <= lost <= 5
