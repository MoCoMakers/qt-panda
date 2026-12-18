"""Pipeline v2 step 8 gate: a non-raster scan end to end through the real GUI, the copilot bridge
and FW 5.7 (tests/e2e_spiral_emulator.py), in its own process with data and settings isolated in
a temporary folder: once on the Python emulator, once on the real firmware C++ built for this PC
(firmware-in-the-loop, device EMUFW)."""
import json
import os
import subprocess
import sys

import pytest

from emulator import firmware_host

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.mark.parametrize("device", [
    "EMU",                                                  # the Python emulator (fw_ref inside)
    pytest.param("EMUFW", marks=pytest.mark.skipif(          # the real FW 5.7 C++ on this PC
        firmware_host.exe_path() is None, reason="firmware host not built (QTPANDA_HOST_CXX)")),
])
def test_spiral_scan_end_to_end(tmp_path, device):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTPANDA_DATA=str(tmp_path / "data"),
               QTPANDA_SETTINGS=str(tmp_path / "settings.ini"), E2E_DEVICE=device)
    p = subprocess.run([sys.executable, os.path.join(HERE, "e2e_spiral_emulator.py")],
                       env=env, capture_output=True, text=True, timeout=180)
    line = next((l for l in p.stdout.splitlines() if l.startswith("E2E ")), None)
    assert line, p.stdout[-2000:] + p.stderr[-2000:]
    r = json.loads(line[4:])
    assert r["error"] is None
    assert "SPTH" in r["caps"] and r["path_ok"] and r["run_ok"]
    # raster + LRPT 1 first, geometry, then the path checked against the new geometry (A8)
    assert r["journal_cmds"][:6] == ["SPTH 0 0 0 0 0", "SPTH 2 8 2 1 0", "SROT 32768 0",
                                     "SSEQ 0", "RUN ", "HALT"]
    # A5 + D65: v2 line frames and the firmware's own settings report as the reference
    assert r["lfmt_cfgr_sent"][:2] == ["LFMT 2", "CFGR 1"]
    assert r["boot_ids"]                                    # 'G' records were written
    fw = r["fw_settings"]
    assert fw and fw["cmd"].strip() == "RUN" and fw["path"] == 2 and fw["p"][:3] == [8, 2, 1]
    assert fw["lfmt"] == 2 and r["settings_check"] == []    # firmware == GUI intent
    assert r["sidecar_path"] == "spiral_fermat" and r["firmware"].startswith("QTPANDA-FW 5.9")
    assert r["n_records"] >= 64 and r["replay_path"] == "spiral_fermat"
    assert r["replay_frame_shape"] == [32, 32] and 0.4 < r["replay_coverage"] <= 0.79
