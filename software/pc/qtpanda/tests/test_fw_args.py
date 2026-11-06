"""Audit F6: the firmware's argument parsers (ports in fw_args.py of Teensy core 1.60
Stream::parseInt/parseFloat for PROT 1 and main.ino strtol/strtod for PROT 2), the hazards they
have, and the PC formatter that keeps every float argument out of them."""
import numpy as np
import pytest

import fw_args as A


def test_signatures_come_from_main_ino():
    s = A.signatures()
    assert s["KIGA"] == ("f",) and s["PIDS"] == ("f", "f", "f") and s["SPTH"] == ("i",) * 5
    assert s["RUN "] == () and s["DACX"] == ("i",)


@pytest.mark.parametrize("cmd,p1,p2", [
    ("KPGA 1e-05", 1.0, 1e-05),                     # PROT 1 has no exponent
    ("KPGA 0.30000000000000004", None, 0.3),        # PROT 1 digit accumulator overflows (int32)
    ("KIGA 4.6", 4.6, 4.6),
    ("KIGA -.5", -0.5, -0.5),
])
def test_known_parser_hazards(cmd, p1, p2):
    sig = A.signatures()[cmd[:4]]
    g1, g2 = A.parse(cmd, 1, sig)[0], A.parse(cmd, 2, sig)[0]
    assert np.isclose(g2, p2, rtol=1e-6)
    if p1 is None:
        assert not np.isclose(g1, 0.3, rtol=1e-3)
    else:
        assert np.isclose(g1, p1, rtol=1e-6)


def test_a_bare_minus_reads_the_same_under_both_protocols():
    sig = ("i", "i")                                 # PROT 2 used to stall at '-' (0, 0)
    assert A.parse("XXXX -x 5", 1, sig) == A.parse("XXXX -x 5", 2, sig) == (0, 5)
    assert A.parse("XXXX - 7", 2, ("f", "i")) == (0.0, 7)


@pytest.mark.parametrize("v", [1e-5, 2.5e-7, 0.1 + 0.2, 4.6, 9.2, 15.18, 1234.5678, 123456.789,
                               -0.0004, 0.0, 1e9 / 7, 3.0])
def test_fw_float_reads_back_exactly_under_both_protocols(v):
    s = A.fw_float(v)
    assert "e" not in s.lower()
    digits = s.lstrip("-").replace(".", "").lstrip("0")
    assert len(digits) <= 9                          # inside the 32-bit accumulator
    for prot in (1, 2):
        got = A.parse("KIGA " + s, prot, ("f",))[0]
        assert np.isclose(got, np.float32(v), rtol=2e-6, atol=1e-8 if abs(v) < 1e-7 else 0), (v, s, prot)


def test_pc_sends_gains_through_fw_float():
    import inspect, scan_controller, stm_control, main
    for mod in (scan_controller, stm_control):
        src = inspect.getsource(mod)
        assert "fw_args.fw_float" in src
    assert 'f"KIGA {fw_args.fw_float(ki_new)}"' in inspect.getsource(main)
