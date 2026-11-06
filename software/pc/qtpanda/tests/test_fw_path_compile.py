"""FW 5.7 scan-path maths checked by the Teensy (Arduino) compiler itself: the firmware
functions are evaluated as constexpr against scan_paths.py vectors and static_asserted
(software/firmware/tests/path_check).  Nothing runs on the PC; nothing is flashed."""
import importlib.util
import os

import pytest

GEN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "firmware",
                                   "tests", "path_check", "gen_path_check.py"))


def _gen():
    spec = importlib.util.spec_from_file_location("gen_path_check", GEN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# Opt-in: compiling runs the Arduino toolchain, which lives outside the repo (CLAUDE.md).
@pytest.mark.skipif(not (_gen().CLI and os.path.exists(_gen().CLI)),
                    reason="set QTPANDA_ARDUINO_CLI / QTPANDA_ARDUINO_LIBS to run the compile check")
def test_firmware_path_maths_match_scan_paths():
    assert _gen().main(compile_=True) == 0
