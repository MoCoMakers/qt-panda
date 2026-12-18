"""Audit P4 gate (tests/e2e_caps_emulator.py in its own process): a port opened on FW 5.6 after
a FW 5.7 connection never keeps the SPTH capability."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def test_caps_reset_on_open(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTPANDA_DATA=str(tmp_path / "data"),
               QTPANDA_SETTINGS=str(tmp_path / "settings.ini"))
    p = subprocess.run([sys.executable, os.path.join(HERE, "e2e_caps_emulator.py")],
                       env=env, capture_output=True, text=True, timeout=120)
    line = next((l for l in p.stdout.splitlines() if l.startswith("E2E ")), None)
    assert line, p.stdout[-2000:] + p.stderr[-2000:]
    r = json.loads(line[4:])
    assert r["stale_spth"] and r["opened"]
    assert not r["spth_right_after_open"]
    assert r["fw"].startswith("QTPANDA-FW 5.6") and not r["spth_after_vers"]
    assert r["run_refused"]
