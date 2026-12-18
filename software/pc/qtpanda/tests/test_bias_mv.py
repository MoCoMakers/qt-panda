"""Left-panel bias mV box: DAC <-> mV conversion matches stm_control (2026-11-12)."""
import main
import stm_control


def test_zero_and_sign():
    assert main.bias_mv_to_dac(0.0) == 32768
    # bias volts are inverted vs DAC: negative mV -> DAC above mid-scale
    assert main.bias_mv_to_dac(-7.0) == 32844
    assert abs(main.bias_dac_to_mv(32844) - (-6.958)) < 0.01


def test_round_trip_every_count_near_zero():
    for dac in range(32768 - 1092, 32768 + 1093):
        assert main.bias_mv_to_dac(main.bias_dac_to_mv(dac)) == dac


def test_clamped_to_dac_range():
    assert main.bias_mv_to_dac(5000.0) == 0
    assert main.bias_mv_to_dac(-5000.0) == 65535


def test_matches_firmware_volts_helper():
    for dac in (0, 1000, 32768, 40000, 65535):
        v = stm_control.STM_Status.dac_to_bias_volts(dac)
        assert abs(main.bias_dac_to_mv(dac) - v * 1000.0) < 1e-9
