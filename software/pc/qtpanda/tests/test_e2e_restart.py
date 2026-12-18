"""Audit P3 gate: the CR5 restart in the real GUI on the FW 5.7 emulator
(tests/e2e_restart_emulator.py, own process, data and settings in a temporary folder).
A HALT inside the restart or ENGA-then-run window (button, copilot, clip guard) must win."""
import json
import os
import subprocess
import sys

import pytest

from emulator import firmware_host

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.mark.parametrize("device", [
    "EMU",
    pytest.param("EMUFW", marks=pytest.mark.skipif(          # the real FW 5.7 C++ on this PC
        firmware_host.exe_path() is None, reason="firmware host not built (QTPANDA_HOST_CXX)")),
])
def test_restart_and_halt_inside_the_window(tmp_path, device):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTPANDA_DATA=str(tmp_path / "data"),
               QTPANDA_SETTINGS=str(tmp_path / "settings.ini"), E2E_DEVICE=device)
    p = subprocess.run([sys.executable, os.path.join(HERE, "e2e_restart_emulator.py")],
                       env=env, capture_output=True, text=True, timeout=180)
    line = next((l for l in p.stdout.splitlines() if l.startswith("E2E ")), None)
    assert line, p.stdout[-2000:] + p.stderr[-2000:]
    r = json.loads(line[4:])
    assert r["opened"] and r["A_started"]
    assert r["A_running_after"] and r["A_new_recording"]          # restart: new recording
    assert r["C_running"] and r["C_line_lengths"] == [256]       # double Apply: last geometry
    assert not r["B_running_after_halt"]                         # HALT button wins
    assert not r["D_running_after_halt"]                         # copilot / clip guard HALT wins
    assert not r["E_running_after_halt"]                         # HALT during ENGA-then-run wins
