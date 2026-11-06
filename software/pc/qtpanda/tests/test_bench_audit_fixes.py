"""Pre-bench code audit 2026-10-26 (pre-bench-audit.md §7): RUN while scanning ramps instead of
jumping (A2), a running non-raster path is never restarted at tick 0 (A3), the firmware's own
settings report as the recording's reference with the intent check (D65, A8), and lines that
fail their CRC are recorded but never drawn or counted (A7).  Checked on fw_ref (the literal
port of the firmware), the FW 5.7 emulator, fw_config, the reader and the logger."""
import time

import numpy as np

import frame_logger
import fw_config
import fw_ref
import scan_paths as S
from emulator import firmware_emulator as E
from serial_reader import LineRecord

SPEC = S.Spec(spp=4, bins=16, scan_size=40000)


def _steps(fr, n):
    pos = [fr.tick()[:2] for _ in range(n)]
    p = np.array(pos, np.int64)
    return p, np.abs(np.diff(p, axis=0)).max(axis=0)


# ------------------------------------------------------------------ A2: RUN while scanning
def test_run_while_scanning_ramps_from_where_the_tip_is():
    fr = fw_ref.FirmwareRef57(SPEC, ramp=True)
    fr.run()
    _steps(fr, 3000)                                   # mid-scan, far from the start corner
    here = fr.tick()[:2]
    fr.run()                                           # RUN again, scan still on
    assert not fr.scanning and fr.rampActive
    p, step = _steps(fr, 4000)
    v = fr.ramp_speed()
    assert abs(p[0][0] - here[0]) <= v + 16            # starts from the DAC readback
    assert step.max() <= v + 16                        # never the one-tick jump to the corner
    assert fr.scanning                                 # and the scan started after the ramp


# ------------------------------------------------------------------ A3: running path geometry
def test_running_path_keeps_going_on_same_geometry_and_stops_in_place_on_a_new_one():
    blk = S.make_block("spiral_arch", {"turns": 4}, SPEC)
    fr = fw_ref.FirmwareRef57(SPEC, blk, ramp=False)
    fr.run()
    for _ in range(500):
        fr.tick()
    k = fr.pathTick
    assert fr.update_geometry(SPEC, blk)               # an Apply resending the same values
    assert fr.scanning and fr.pathTick == k            # not restarted at tick 0
    x = fr.tick()[0]
    bigger = S.Spec(spp=4, bins=16, scan_size=60000)
    assert not fr.update_geometry(bigger, S.make_block("spiral_arch", {"turns": 4}, bigger))
    assert not fr.scanning
    assert all(fr.tick()[0] == x for _ in range(50))   # stopped where it was: no jump


# ------------------------------------------------------------------ D65: fw_config
CFG = ("CFG cmd=RUN  ok=1 t=4294967295 boot=4711 scan=0 ramping=1 cc=1 size=200000 ppl=512 "
       "spp=19 lrpt=1 lrat_c=1000 sppx=0 sppr=0 dt_us=10 xo=-5 yo=7 xoc=-5 yoc=7 path=2 "
       "p=8,0,2,1 cos=32768 sin=0 seq=1 ramp=1 lfmt=2 setp=1600 kp=0.000000000 "
       "ki=4.599999905 invz=0 vthr=64,32000 vofs=0 dacx=32768 dacy=32768 dacz=1000 "
       "bias=40000 prot=1")


def test_cfg_parses_every_field():
    c = fw_config.parse_cfg(CFG)
    assert c["cmd"].strip() == "RUN" and c["ok"] is True and c["t"] == 4294967295
    assert c["p"] == [8, 0, 2, 1] and c["vthr"] == [64, 32000] and c["ki"] == 4.599999905
    assert fw_config.parse_cfg("DIAG dt_us=10") is None


def test_intent_check_flags_clamps_refusals_and_tolerates_float_printing():
    c = fw_config.parse_cfg(CFG)
    sent = {"SCSZ": "200000", "IPLN": "512", "LRAT": "1000", "XOFS": "-5", "YOFS": "7",
            "SETP": "1600", "KIGA": "4.6", "KPGA": "0", "SETD": "10", "LRPT": "1",
            "SPTH": "2 8 0 2 1", "SROT": "32768 0", "SSEQ": "1", "RAMP": "1", "LFMT": "2",
            "VTHR": "64 32000"}
    assert fw_config.mismatches(c, fw_config.intent_from_sent(sent)) == []
    sent.update(LRPT="4", SETD="3")                    # refused / clamped by the firmware
    mm = fw_config.mismatches(c, fw_config.intent_from_sent(sent))
    assert sorted(m[0] for m in mm) == ["dt_us", "lrpt"]
    assert "lrpt 4->1" in fw_config.summary(mm)


# ------------------------------------------------------------------ D65 on the emulator
def _drain(emu, wait=0.05):
    time.sleep(wait)
    out = b""
    while emu.in_waiting:
        out += emu.read(emu.in_waiting)
    return out


def _cfgs(raw):
    out = []
    for ln in raw.split(b"\n"):
        i = ln.find(b"CFG ")
        if i >= 0:
            out.append(fw_config.parse_cfg(ln[i:].decode("ascii", "replace").strip()))
    return out


def test_emulator_reports_config_only_while_busy_with_ticks():
    emu = E.EmulatedSerial(timeout=0.05)
    for c in ("SETD 10", "IPLN 8", "LRAT 2000", "LFMT 2", "CFGR 1", "SETP 1500"):
        emu.write(c.encode())
    assert _cfgs(_drain(emu)) == []                    # idle: silent (GSTS poll safe)
    emu.write(b"RUN ")
    run = _cfgs(_drain(emu, 0.1))
    assert [c["cmd"].strip() for c in run] == ["RUN"] and run[0]["setp"] == 1500
    emu.write(b"SETP 1600")
    ch = _cfgs(_drain(emu, 0.1))
    assert ch[0]["cmd"] == "SETP" and ch[0]["setp"] == 1600 and ch[0]["t"] >= run[0]["t"]
    emu.write(b"HALT")
    assert _cfgs(_drain(emu, 0.1)) == []
    emu.close()


def test_emulator_report_exposes_a_refused_line_repeat():
    """A8 as it happened: LRPT n sent while a spiral is still selected is refused silently in
    PROT 1; the RUN report shows lrpt 1, so the intent check names it."""
    emu = E.EmulatedSerial(timeout=0.05)
    sent = {}
    for c in ("SETD 10", "IPLN 8", "LRAT 2000", "SPTH 2 8 2 1 0", "LRPT 4", "SPTH 0 0 0 0 0",
              "CFGR 1"):
        emu.write(c.encode())
        sent[c[:4]] = c[4:].strip()
    emu.write(b"RUN ")
    run = _cfgs(_drain(emu, 0.1))[0]
    mm = fw_config.mismatches(run, fw_config.intent_from_sent(sent))
    assert ("lrpt", 4, 1) in mm
    emu.write(b"HALT")
    emu.close()


# ------------------------------------------------------------------ A7: CRC-bad lines
def _rec(seq, crc_ok=True, boot=0xBEEF, n=4):
    z = np.arange(n, dtype=np.int32)
    return LineRecord(seq % n, z, z, 2, 1000 + seq, boot, seq, 0, 0, 0,
                      z, z, [1] * n, [0] * n, [0] * n, False, crc_ok)


def test_logger_records_crc_bad_lines_but_not_their_headers(tmp_path):
    lg = frame_logger.FrameLogger(str(tmp_path))
    lg.start({}, None, "QTPANDA-FW 5.7")
    lg.on_record(_rec(0))
    lg.on_record(_rec(900, crc_ok=False, boot=0x1234))   # garbage seq/boot
    lg.on_record(_rec(1))
    lg.on_fw_config(fw_config.parse_cfg(CFG), [])
    lg.on_fw_config(fw_config.parse_cfg(CFG.replace("cmd=RUN ", "cmd=SETP")))
    path = lg.stop()
    side = frame_logger.read_sidecar(path)
    assert side["n_frames"] == 3 and side["n_crc_bad_lines"] == 1
    assert side["n_dropped_lines"] == 0 and side["boot_ids"] == [0xBEEF]
    assert side["fw_settings"]["cmd"].strip() == "RUN" and side["settings_check"] == []
    assert [c["cmd"].strip() for c in side["fw_changes"]] == ["RUN", "SETP"]
    assert len(list(frame_logger.read_records(path))) == 3


def test_reader_never_draws_a_crc_bad_line(qapp):
    from test_frame_v2 import _run, _v_frame
    good, _, _ = _v_frame(1)
    bad = bytearray(_v_frame(2)[0])
    bad[30] ^= 0x40                                    # a payload byte damaged in transit
    got = _run(qapp, good + bytes(bad), 2)
    assert [r.crc_ok for r in got["rec"]] == [True, False]
    assert [ln[0] for ln in got["line"]] == [1]
