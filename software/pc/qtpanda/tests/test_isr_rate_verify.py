"""Port-open control-loop rate check (2026-12-17).

On 2026-12-17 the firmware stayed at its 40 us (25 kHz) boot default after a reflash although the
GUI sends SETD at port open; the session ran at 25 kHz until it was fixed by hand.  The GUI now
journals the SETD, reads the rate back with DIAG, resends SETD once on a mismatch and warns if it
still does not take.  Exercised on the Python emulator (EMU), which answers SETD and DIAG like
the firmware.  The cause on hardware is not established (no hardware reproduction yet).
"""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _run(qapp, secs):
    t = time.monotonic() + secs
    while time.monotonic() < t:
        qapp.processEvents()
        time.sleep(0.01)


@pytest.fixture
def opened(qapp, monkeypatch):
    import main, session_journal
    notes = []
    real_note = session_journal.note
    monkeypatch.setattr(session_journal, "note", lambda text, src="human", **k: (notes.append(text), real_note(text, src=src, **k))[1])
    w = main.Widget()
    yield w, notes
    w.close()
    _run(qapp, 0.2)


def _open_emu(w):
    w.ui.lePort.setEditText("EMU")
    w.on_cmdOpen_clicked()


def test_rate_verified_on_a_normal_open(qapp, opened):
    w, notes = opened
    _open_emu(w)
    _run(qapp, 4.5)
    assert any(n.startswith("port open: SETD 10 sent") for n in notes)
    assert any(n.startswith("control rate verified: dt_us 10") for n in notes)
    assert w.stm.stm_serial._control_dt_us == 10


def test_lost_port_open_setd_is_resent(qapp, opened):
    """This morning's case: the firmware is still at its 40 us boot default after the open."""
    w, notes = opened
    _open_emu(w)
    w.stm.stm_serial._control_dt_us = 40          # the port-open SETD did not take
    _run(qapp, 7.0)
    assert any("control rate MISMATCH: firmware dt_us 40" in n for n in notes)
    assert any(n.startswith("control rate verified: dt_us 10") for n in notes)
    assert w.stm.stm_serial._control_dt_us == 10


def test_setd_never_applied_warns_loudly(qapp, opened):
    w, notes = opened
    _open_emu(w)
    ser = w.stm.stm_serial
    ser._control_dt_us = 40
    real_write = ser.write
    ser.write = lambda b: 0 if bytes(b).startswith(b"SETD") else real_write(b)   # SETD swallowed
    _run(qapp, 8.0)
    assert any(n.startswith("WARNING: control loop runs at 25 kHz") for n in notes)
    assert "25 kHz" in w._cs_status_lbl.text()
    assert ser._control_dt_us == 40
