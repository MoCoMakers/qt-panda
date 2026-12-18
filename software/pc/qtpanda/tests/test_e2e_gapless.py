"""The recording rule end to end (tests/e2e_gapless_emulator.py): the real GUI on the real
firmware, a scan with a motor move in the middle.  Raw tap, scan lines and the 200 Hz status
stream must all run from RUN to HALT without a gap."""
import json
import os
import subprocess
import sys

import pytest

from emulator import firmware_host

HERE = os.path.dirname(os.path.abspath(__file__))

pytestmark = pytest.mark.skipif(firmware_host.exe_path() is None,
                                reason="firmware host not built (QTPANDA_HOST_CXX)")


def test_scan_with_a_motor_move_records_without_gaps(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTPANDA_DATA=str(tmp_path / "data"),
               QTPANDA_SETTINGS=str(tmp_path / "settings.ini"), E2E_DEVICE="EMUFW")
    p = subprocess.run([sys.executable, os.path.join(HERE, "e2e_gapless_emulator.py")],
                       env=env, capture_output=True, text=True, timeout=180)
    line = next((l for l in p.stdout.splitlines() if l.startswith("E2E ")), None)
    assert line, p.stdout[-2000:] + p.stderr[-2000:]
    r = json.loads(line[4:])
    assert r["error"] is None, r
    assert "MOTQ" in r["caps"] and r["run_ok"] and r["firmware"].startswith("QTPANDA-FW 5.9")
    # raw tap: recorded while scanning (I-9: it recorded nothing here before), no holes
    # (the count is against wall time; the emulator's clock may run a little slow under load,
    # so continuity is judged on block numbers, the firmware's drop counter and its own clock)
    assert r["raw_samples_in_scan"] >= 0.6 * r["raw_expected_in_scan"], r
    assert r["raw_max_block_gap_ms"] <= 60, r             # 41 ms per block at 12.5 kHz
    assert r["raw_blocks_in_move"] >= 8 and r["raw_seq_gaps_in_scan"] == 0, r
    assert r["raw_fw_dropped_in_scan"] == 0, r
    # scan lines: none lost through the move; the lines the motor stepped in are flagged
    assert r["n_lines"] >= 50 and r["lines_lost"] == 0, r
    assert 3 <= r["motor_flag_lines"] <= 12, r             # 0.29 s of stepping at 20 lines/s
    # status: rows all through the scan, step count seen changing during the move
    assert r["status_rows_scanning"] >= 400 and r["status_max_gap_s"] < 0.1, r
    assert r["status_mid_move_step_values"] >= 15, r
