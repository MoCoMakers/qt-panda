"""FW 5.7 (pipeline v2 step 2): the emulator mirror, checked against the literal firmware port
(scan_paths.FirmwareRasterRef), scan_paths itself, and the firmware source files.  The C++ is
compile-checked separately; the bench check is PDMP on the Teensy vs scan_paths."""
import hashlib
import os
import re
import struct
import time

import numpy as np
import pytest

import scan_paths as S
from emulator import firmware_emulator as E

FW = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "firmware",
                                  "arduinosrc", "main"))


def _drain(emu, wait=0.05):
    time.sleep(wait)
    out = b""
    while emu.in_waiting:
        out += emu.read(emu.in_waiting)
    return out


def _cmd(emu, text, wait=0.02):
    emu.write(text.encode())
    return _drain(emu, wait)


def _ascii(raw):
    return [ln for ln in raw.decode("ascii", "replace").split("\n") if ln]


# ------------------------------------------------------------------ line numbering vs the port
@pytest.mark.parametrize("fw", ["5.6", "5.7"])
@pytest.mark.parametrize("spp,bins", [(2, 8), (3, 16), (1, 64)])
def test_emulator_line_stamps_match_firmware_port(fw, spp, bins):
    spec = S.Spec(spp=spp, bins=bins)
    ref = S.FirmwareRasterRef(spec, fw=fw)
    stamps = []
    for _ in range(spec.ticks_per_frame * 3):
        _, _, line, _ = ref.tick()
        if ref.sampleCounter == 0 and ref.pixelCounter == 0:
            stamps.append(line)
    assert stamps == [E.stamped_line(k, bins, fw) for k in range(len(stamps))]
    if fw == "5.7":
        assert stamps == [k % bins for k in range(len(stamps))]      # R19 fixed


def test_fw57_port_positions_identical_to_fw56():
    """A3 only moves the resync; the commanded positions are untouched (default = today)."""
    spec = S.Spec(spp=3, bins=16)
    a, b = S.FirmwareRasterRef(spec, "5.6"), S.FirmwareRasterRef(spec, "5.7")
    for _ in range(spec.ticks_per_frame * 2):
        assert a.tick()[:2] == b.tick()[:2]


# ------------------------------------------------------------------ protocol
def test_vers_and_defaults():
    emu = E.EmulatedSerial(timeout=0.05)                            # default: FW 5.9
    v = _ascii(_cmd(emu, "VERS"))[0]
    assert v.startswith("QTPANDA-FW 5.9 BUILD:") and v.endswith(",XORD,MOTQ")
    fw57 = E.EmulatedSerial(timeout=0.05, fw="5.7")
    assert _ascii(_cmd(fw57, "VERS"))[0].startswith("QTPANDA-FW 5.7 CAPS:")
    old = E.EmulatedSerial(timeout=0.05, fw="5.6")
    assert _ascii(_cmd(old, "VERS"))[0].startswith("QTPANDA-FW 5.6 ")
    emu.close(); fw57.close(); old.close()


def test_busy_refusals_silent_in_prot1_and_counted():
    emu = E.EmulatedSerial(timeout=0.05)
    _cmd(emu, "SETP 1000"); _cmd(emu, "ENGA")
    _cmd(emu, "IPLN 16"); _cmd(emu, "LRAT 5000")
    _cmd(emu, "RUN ", 0.05)
    out = _cmd(emu, "DACX 100") + _cmd(emu, "DACZ 100")
    assert b"ERR" not in out                       # no unsolicited line in PROT 1
    _cmd(emu, "HALT")
    diag = [l for l in _ascii(_cmd(emu, "DIAG")) if l.startswith("DIAG")][0]
    assert "refused=2" in diag and "last_refused=DACZ" in diag
    emu.close()


def test_prot2_ok_err_and_back():
    emu = E.EmulatedSerial(timeout=0.05)
    _cmd(emu, "PROT 2")
    assert _ascii(_cmd(emu, "SCSZ 40000\n")) == ["OK SCSZ"]
    assert _ascii(_cmd(emu, "LFMT 7\n")) == ["ERR range LFMT"]
    assert _ascii(_cmd(emu, "ZZZZ\n")) == ["ERR unknown ZZZZ"]
    assert b"OK RUN \n" in _cmd(emu, "RUN\n")                         # short names padded
    assert b"ERR busy DACX\n" in _cmd(emu, "DACX 5\n")                # (line frames interleave)
    _cmd(emu, "HALT\n", 0.05)
    assert _cmd(emu, "PROT 1\n") == b""                               # switching back: no reply
    assert _cmd(emu, "SCSZ 30000") == b""
    emu.close()


def test_rate_query_matches_firmware_derivation():
    emu = E.EmulatedSerial(timeout=0.05)
    _cmd(emu, "SETD 10"); _cmd(emu, "IPLN 512"); _cmd(emu, "LRAT 1000")
    line = _ascii(_cmd(emu, "RATE"))[0]
    spp = int(re.search(r"spp=(\d+)", line).group(1))
    assert spp == int(1e6 / (10.0 * 10 * 512)) == 19                 # the Oct 22 value (CR7)
    hz = float(re.search(r"hz=([\d.]+)", line).group(1))
    assert abs(hz - 1e6 / (10 * 19 * 512)) < 1e-3
    emu.close()


# ------------------------------------------------------------------ frames
def test_v_frame_layout():
    emu = E.EmulatedSerial(timeout=0.05)
    _cmd(emu, "IPLN 8"); _cmd(emu, "LRAT 20000"); _cmd(emu, "LFMT 2")
    emu.write(b"RUN ")
    n = 8
    size = 17 + 22 * n + 4                         # + status, CRC-16, 0x0A (D51)
    raw = b""
    t_end = time.time() + 10                       # wait for two frames, not a fixed time
    while len(raw) < 2 * size and time.time() < t_end:
        raw += _drain(emu, 0.02)
    emu.write(b"HALT")
    raw += _drain(emu, 0.05)
    emu.close()
    assert raw[0:1] == b"V" and len(raw) >= 2 * size
    for k in range(2):
        fr = raw[k * size:(k + 1) * size]
        line, bins, tick, boot, seq, frame, pid, flags = struct.unpack(">HHIHHHBB", fr[1:17])
        assert (line, bins, seq, pid) == (k, n, k, 0)
        n_valid = np.frombuffer(fr[17 + 16 * n:17 + 18 * n], ">u2")
        assert (n_valid > 0).all() and fr[-4] == 0 and fr[-1] == 0x0A
        import frame_crc
        assert frame_crc.crc16(fr[:-3]) == int.from_bytes(fr[-3:-1], "big")


def test_s_frames_stream():
    emu = E.EmulatedSerial(timeout=0.05)
    emu.write(b"STRM 200")
    raw = _drain(emu, 0.1)
    emu.write(b"STRM 0")
    emu.close()
    assert raw[:1] == b"S" and len(raw) >= 17 * 3 and raw[16] == 0x0A


# ------------------------------------------------------------------ scan paths
def _pdmp(emu, n, frame=0):
    lines = _ascii(_cmd(emu, f"PDMP {n} {frame}", 0.1))
    rows = [l.split() for l in lines if l.startswith("PDMP ") and l.split()[1].isdigit()]
    return np.array([[int(r[1]), int(r[2]), int(r[3])] for r in rows])


@pytest.mark.parametrize("spth,rot,seq,frame", [
    ("SPTH 0 0 0 0 0", (32768, 0), 0, 0),          # raster = FW 5.6 path
    ("SPTH 0 0 0 0 0", (28378, 16384), 1, 1),      # rotated 30 deg, crosshatch odd frame
    ("SPTH 2 4 2 1 0", (32768, 0), 0, 0),          # fermat spiral out-in
    ("SPTH 5 8 32768 0 0", (32768, 0), 0, 0),      # rose
])
def test_pdmp_equals_scan_paths_and_raster_port(spth, rot, seq, frame):
    emu = E.EmulatedSerial(timeout=0.05)
    for c in ("SETD 10", "IPLN 16", "LRAT 10000", "SCSZ 50000", spth,
              f"SROT {rot[0]} {rot[1]}", f"SSEQ {seq}"):
        _cmd(emu, c)
    got = _pdmp(emu, 600, frame)
    blk = emu._path_block()
    x, y = S.ticks(blk, got[:, 0], frame)
    np.testing.assert_array_equal(got[:, 1], x); np.testing.assert_array_equal(got[:, 2], y)
    if spth.startswith("SPTH 0") and rot == (32768, 0):
        ref = S.FirmwareRasterRef(S.Spec.from_dict(blk["spec"]))
        xy = np.array([ref.tick()[:2] for _ in range(len(got))])
        np.testing.assert_array_equal(got[:, 1:], xy)
    emu.close()


def test_fw_commands_round_trip_and_limits():
    spec = S.Spec(spp=2, bins=16, scan_size=50000)
    blk = S.make_block("spiral_arch", {"turns": 8, "speed": "cav", "direction": "out-in", "sense": -1},
                       spec, rotation_deg=15, sequence="crosshatch")
    emu = E.EmulatedSerial(timeout=0.05)
    for c in ("SETD 10", "IPLN 16", "LRAT 15625", "SCSZ 50000"):
        _cmd(emu, c)
    for c in S.fw_commands(blk):
        _cmd(emu, c)
    back = emu._path_block()
    assert S.fw_params(back) == S.fw_params(blk) and back["sequence"]["id"] == "crosshatch"
    assert (back["transform"]["cos_q15"], back["transform"]["sin_q15"]) == S.rot_q15(15)
    # a geometry that would overflow the integer path maths is refused, never run
    _cmd(emu, "SPTH 1 10000000 0 2 1")                                # N * turns >= 2^31
    assert emu._path["p"][0] == 8 and emu._refused == 1
    emu.close()


# ------------------------------------------------------------------ firmware source consistency
def test_firmware_sources_match_their_mirrors():
    src = open(os.path.join(FW, "sin_table.hpp")).read()
    vals = [int(v) for v in re.findall(r"-?\d+", src.split("{", 1)[1].split("}", 1)[0])]
    assert vals == [int(v) for v in S.SIN_TABLE]                     # generated, not hand-typed
    ino = open(os.path.join(FW, "main.ino")).read()
    # FW 5.8: the reply is printed in pieces (the BUILD stamp is computed): every string literal
    # of the VERS handler, in order, with the stamp left empty
    body = ino.split('else if (command == "VERS")', 1)[1].split("}", 1)[0]
    caps = "".join(re.findall(r'"([^"]*)"', body))
    emu = E.EmulatedSerial(timeout=0.05)
    assert re.sub(r"BUILD:\S*", "BUILD:", _ascii(_cmd(emu, "VERS"))[0]) == caps
    emu.close()
    assert caps.startswith("QTPANDA-FW 5.9 BUILD: CAPS:") and caps.endswith(",XORD,MOTQ")
    hpp = open(os.path.join(FW, "scan_path_fw.hpp")).read()
    for name, pid in S.FW_PATH_IDS.items():                          # same id numbering
        assert re.search(rf"SP_{name.upper()}\s*=\s*{pid}\b", hpp), name
