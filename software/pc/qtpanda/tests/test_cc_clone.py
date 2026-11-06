"""The Continuous Scan tab's Constant Current box is a clone of the Scanning tab's box (operator
2026-10-30): one setting, one command per change, both boxes always show the same state."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


@pytest.fixture(scope="module")
def gui(qapp):
    import main
    w = main.Widget()
    sent = []
    w.stm.send_cmd = lambda c, src="human": sent.append(c)
    w._sent = sent
    yield w
    w.close()


def test_clone_starts_in_the_same_state(gui):
    assert gui._cs_chk_cc.isChecked() == gui.ui.chkConstCurrent.isChecked()
    assert gui._cs_chk_cc.text() == gui.ui.chkConstCurrent.text()


def test_ticking_the_clone_drives_the_original_once(gui):
    gui.ui.chkConstCurrent.setChecked(False); gui._sent.clear()
    gui._cs_chk_cc.setChecked(True)
    assert gui.ui.chkConstCurrent.isChecked()
    assert [c.split()[0] for c in gui._sent] == ["CCON"]           # one command, not two
    gui._sent.clear()
    gui._cs_chk_cc.setChecked(False)
    assert not gui.ui.chkConstCurrent.isChecked()
    assert gui._sent == ["CCOF"]


def test_ticking_the_original_updates_the_clone_without_a_second_command(gui):
    gui.ui.chkConstCurrent.setChecked(False); gui._sent.clear()
    gui.ui.chkConstCurrent.setChecked(True)
    assert gui._cs_chk_cc.isChecked()
    assert [c.split()[0] for c in gui._sent] == ["CCON"]
    gui.ui.chkConstCurrent.setChecked(False)


def test_firmware_status_sync_moves_the_clone_silently(gui):
    """The status mirror sets the original with signals blocked, then calls _sync_cs_cc."""
    gui.ui.chkConstCurrent.setChecked(False); gui._sent.clear()
    gui._sync_cs_cc(True)
    assert gui._cs_chk_cc.isChecked() and gui._sent == []
    gui._sync_cs_cc(False)
    assert not gui._cs_chk_cc.isChecked() and gui._sent == []
