"""Left-panel bias in the real GUI (offscreen, no serial port, scratch settings), 2026-11-12:
an unsent bias edit is held past the 3 s grace instead of snapping back to the firmware
value; a firmware-side change still wins; the fine bar re-centres on the bias."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


@pytest.fixture(scope="module")
def gui(qapp):
    import main
    import stm_control
    w = main.Widget()
    w.stm.send_cmd = lambda c, src="human": None
    st = stm_control.STM_Status()
    st.bias, st.dac_z, st.dac_x, st.dac_y = 32768, 32768, 32768, 32768
    w.stm.get_status = lambda: st
    w.stm.status = st
    w._fake_status = st
    yield w
    w.close()


def _tick(w, after_grace=True):
    if after_grace:
        w._dac_edit_t = 0.0          # the 3 s composing grace has passed
    w.update_real_time()


def test_unsent_edit_is_held_after_grace(gui):
    _tick(gui)
    assert gui.ui.spnBias.value() == 32768
    gui.ui.scr_Bias.setValue(50000)              # operator drags the coarse bar
    assert gui.ui.spnBias.value() == 50000
    _tick(gui)                                   # firmware still reports 32768
    assert gui.ui.spnBias.value() == 50000       # was: snapped back to 0 mV
    assert "•" in gui.ui.cmdSendBias.text()      # shown as edited, not sent


def test_firmware_change_wins_and_clears_pending(gui):
    gui._fake_status.bias = 40000                # e.g. Set Bias landed / IV sweep
    _tick(gui)
    assert gui.ui.spnBias.value() == 40000
    assert gui.ui.cmdSendBias.text() == "Set Bias"
    gui._fake_status.bias = 40010
    _tick(gui)
    assert gui.ui.spnBias.value() == 40010       # plain mirroring resumes


def test_fine_bar_recentres_on_bias(gui):
    import main
    gui.ui.scr_Bias.setValue(20000)
    f = gui._bias_fine
    assert f.value() == 20000
    assert f.minimum() == 20000 - main.BIAS_FINE_HALF_DAC
    assert f.maximum() == 20000 + main.BIAS_FINE_HALF_DAC
    f.setValue(20100)                            # arrow / wheel nudge
    assert gui.ui.spnBias.value() == 20100
    assert (f.minimum() + f.maximum()) // 2 == 20100


def test_fine_window_stays_inside_dac_range():
    import main
    h = main.BIAS_FINE_HALF_DAC
    assert main.fine_window(10) == (0, 2 * h)
    assert main.fine_window(65530) == (65535 - 2 * h, 65535)
    assert main.fine_window(32768) == (32768 - h, 32768 + h)
