"""Audit P1: in FW 5.7 mode the emulator's scan runs on fw_ref (the literal port of the firmware
ISR), so its 'V' line headers, RUN ramp, frame ends and flags are the firmware's, and its pixels
sample a fixed surface where the tip actually is."""
import struct
import time

import numpy as np

import plain_pytest
from plain_pytest import pytest

import fw_ref
import scan_paths as S
from emulator import firmware_emulator as E


def _drain(emu, wait=0.05):
    time.sleep(wait)
    out = b""
    while emu.in_waiting:
        out += emu.read(emu.in_waiting)
    return out


def _cmd(emu, text, wait=0.02):
    emu.write(text.encode())
    return _drain(emu, wait)


def _v_frames(raw, n):
    size = 17 + 22 * n + 4
    out = []
    while len(raw) >= size and raw[:1] == b"V":
        fr, raw = raw[:size], raw[size:]
        line, bins, tick, boot, seq, frame, pid, flags = struct.unpack(">HHIHHHBB", fr[1:17])
        z = np.frombuffer(fr[17:17 + 4 * n], ">i4")
        out.append({"line": line, "bins": bins, "tick": tick, "seq": seq, "frame": frame,
                    "pid": pid, "flags": flags, "z": z})
    return out


def _run(emu, n_lines, n, extra=(), timeout=20):
    for c in ("SETD 10", f"IPLN {n}", "LRAT 20000", "LFMT 2") + tuple(extra):
        _cmd(emu, c)
    emu.write(b"RUN ")
    raw, t_end = b"", time.time() + timeout
    while len(_v_frames(raw, n)) < n_lines and time.time() < t_end:
        raw += _drain(emu, 0.02)
    return raw


def _ref_headers(emu, n_lines):
    """An independent port run from the emulator's own RUN tick, start position and geometry."""
    ref = fw_ref.FirmwareRef57(emu._spec(), emu._path_block(), ramp=emu._ramp,
                               dac_x=emu._dac_x0, dac_y=emu._dac_y0, tick0=emu._run_tick)
    ref.run()
    while len(ref.lines) < n_lines:
        ref.tick()
    return ref.lines[:n_lines]


@pytest.mark.parametrize("extra,dac", [
    ((), (32768, 32768)),                                          # raster, centred
    (("DACX 60000", "DACY 2000"), (60000, 2000)),                  # raster, ramp from a corner
    (("SROT 28378 16384",), (32768, 32768)),                       # rotated 30 deg: flag 0x04
    (("SSEQ 1",), (32768, 32768)),                                 # cross-hatch: odd frames 0x01
    (("SPTH 2 4 2 1 0",), (32768, 32768)),                         # Fermat spiral, out-in
    (("SROT 28378 16384", "SSEQ 1"), (32768, 32768)),              # FW 5.8: rotated cross-hatch
    (("SCSZ 200000", "YOFS 470000"), (32768, 32768)),              # FW 5.8: Y clamps: flag 0x10
])
def test_v_headers_equal_the_firmware_port(extra, dac):
    n, n_lines = 8, 20                      # 2.5 frames: frame ends and cross-hatch swaps
    emu = E.EmulatedSerial(timeout=0.05)
    raw = _run(emu, n_lines, n, extra)
    emu.write(b"HALT")
    emu.close()
    got = _v_frames(raw, n)[:n_lines]
    assert len(got) == n_lines
    assert (emu._dac_x0, emu._dac_y0) == dac
    want = _ref_headers(emu, n_lines)
    for g, w in zip(got, want):
        assert (g["line"], g["tick"], g["seq"], g["frame"], g["flags"]) == \
               (w["line"], w["tick"], w["seq"], w["frame"], w["flags"]), (g, w)
    if dac != (32768, 32768):               # the ramp delays the first line (A6)
        assert want[0]["tick"] - emu._run_tick > 1000
    if "YOFS 470000" in extra:              # the case reaches the DAC limit on some lines only
        clamped = [bool(g["flags"] & 0x10) for g in got]
        assert any(clamped) and not all(clamped)


def test_pixels_sample_the_surface_where_the_tip_is():
    """XOFS by a full surface period leaves the image unchanged; half a period changes it."""
    n = 16
    imgs = []
    for xo in (0, 133000, 3500):           # 133000 = lcm of the surface's X periods
        emu = E.EmulatedSerial(timeout=0.05)
        raw = _run(emu, n, n, (f"XOFS {xo}", "SCSZ 20000"))
        emu.write(b"HALT"); emu.close()
        fr = _v_frames(raw, n)[:n]
        imgs.append(np.array([f["z"] for f in fr], float))
    assert imgs[0].std() > 1000
    np.testing.assert_allclose(imgs[1], imgs[0], atol=3000)     # integer positions round
    assert np.abs(imgs[2] - imgs[0]).mean() > 0.3 * imgs[0].std()


def test_offset_change_keeps_a_running_path_and_geometry_change_stops_it_in_place():
    """Audit A3: XOFS slews a running spiral (stream continuous); resending the same geometry
    changes nothing; a new geometry stops the path in place (no restart at tick 0: the jump)
    and is refused, tagged with the command that asked for it."""
    n = 8
    emu = E.EmulatedSerial(timeout=0.05)
    raw = _run(emu, 4, n, ("SPTH 2 8 2 1 0",))
    raw += _cmd(emu, "XOFS 2000", 0.2)           # valid change: lines keep coming, seq continuous
    raw += _cmd(emu, f"IPLN {n}", 0.2)           # same geometry resent (an Apply): no effect
    raw += _drain(emu, 0.2)
    fr = _v_frames(raw, n)
    assert len(fr) > 6 and [f["seq"] for f in fr] == list(range(len(fr)))
    assert emu._is_scanning and emu._refused == 0
    x_before = emu._dac_x
    _cmd(emu, "SPPX 4000", 0.2)
    assert not emu._is_scanning and emu._refused == 1 and emu._last_refused == "SPPX"
    assert emu._dac_x == x_before                # stopped where it was
    emu.close()


def test_halt_leaves_x_y_where_the_scan_was():
    """D62: HALT does not park at the offsets; X/Y stay where the last line left them."""
    emu = E.EmulatedSerial(timeout=0.05)
    _run(emu, 3, 8, ("XOFS 16000", "YOFS -16000"))
    emu.write(b"HALT")
    time.sleep(0.1)
    at_halt = (emu._dac_x, emu._dac_y)
    assert at_halt != (32768 + 1000, 32768 - 1000)                # not the offsets (scan centre)
    time.sleep(0.2)
    assert (emu._dac_x, emu._dac_y) == at_halt
    emu.close()


# ------------------------------------------------------------------ FW 5.8 vs 5.7 emulation
def _pdmp(emu, n, frame):
    text = _cmd(emu, f"PDMP {n} {frame}", 0.1).decode("ascii", "replace")
    rows = [l.split() for l in text.split("\n") if l.startswith("PDMP ") and l.split()[1].isdigit()]
    return np.array([[int(r[1]), int(r[2]), int(r[3])] for r in rows])


@pytest.mark.parametrize("fw", ["5.8", "5.7"])
def test_emulator_runs_the_transform_order_of_its_firmware(fw):
    """The default emulator is FW 5.8: VERS with a BUILD stamp before CAPS and XORD, blocks of
    sequence version 2, PDMP in the transpose-then-rotate order.  fw="5.7" keeps FW 5.7."""
    emu = E.EmulatedSerial(timeout=0.05, fw=fw)
    vers = _cmd(emu, "VERS").decode("ascii").strip()
    for c in ("SETD 10", "IPLN 16", "LRAT 10000", "SCSZ 50000", "SPTH 0 0 0 0 0",
              "SROT 28378 16384", "SSEQ 1"):
        _cmd(emu, c)
    got = _pdmp(emu, 600, 1)
    blk = emu._path_block()
    emu.close()
    sv = 2 if fw == "5.8" else 1
    caps = [c.strip() for c in vers.split("CAPS:", 1)[1].split(",")]
    assert vers.startswith(f"QTPANDA-FW {fw} ") and ("XORD" in caps) == (fw == "5.8")
    assert ("BUILD:" in vers.split("CAPS:")[0]) == (fw == "5.8")
    assert S.firmware_sequence_version(vers) == sv
    assert blk["sequence"] == {"id": "crosshatch", "version": sv}
    assert len(got) == 600
    x, y = S.ticks(blk, got[:, 0], 1)
    np.testing.assert_array_equal(got[:, 1], x)
    np.testing.assert_array_equal(got[:, 2], y)
    ox, _ = S.ticks(dict(blk, sequence={"id": "crosshatch", "version": 3 - sv}), got[:, 0], 1)
    assert not np.array_equal(got[:, 1], ox)                   # the orders really differ here


def test_fw57_emulator_never_flags_clamped_lines():
    n, n_lines = 8, 12
    emu = E.EmulatedSerial(timeout=0.05, fw="5.7")
    raw = _run(emu, n_lines, n, ("SCSZ 200000", "YOFS 470000"))
    emu.write(b"HALT")
    emu.close()
    got = _v_frames(raw, n)[:n_lines]
    assert len(got) == n_lines and not any(g["flags"] & 0x10 for g in got)


if __name__ == "__main__":
    plain_pytest.run(globals())
