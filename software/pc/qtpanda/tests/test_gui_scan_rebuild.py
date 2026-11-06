"""C1/C4/CR4/CR5 in the real GUI (offscreen, no serial port, scratch settings): Ki keeps its
per-second gain across ISR-rate changes, Apply restarts a running scan on a geometry change,
X/Y controls follow scan ownership, and RUN sends the scan path commands."""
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


def test_ki_keeps_its_per_second_gain(gui):
    gui._cal.control_rate_hz = 100000.0; gui._cal.changed.emit()
    gui._cs_ki.setValue(4.6)
    assert "460,000 /s" in gui._cs_ki_gain.text()
    gui._cal.control_rate_hz = 50000.0; gui._cal.changed.emit()
    assert gui._cs_ki.value() == pytest.approx(9.2)
    assert "460,000 /s at 50 kHz" in gui._cs_ki_gain.text()
    assert "rescaled" in gui._cs_status_lbl.text()
    gui._cal.control_rate_hz = 100000.0; gui._cal.changed.emit()
    assert gui._cs_ki.value() == pytest.approx(4.6)


def test_apply_restarts_a_running_scan_on_geometry_change(gui, monkeypatch):
    calls = []
    monkeypatch.setattr(gui._scan_ctrl, "is_running", lambda: True)
    monkeypatch.setattr(gui._scan_ctrl, "halt", lambda: calls.append("halt"))
    gui._on_cs_apply_settings()                      # first apply: nothing to compare
    gui._on_cs_apply_settings()                      # same geometry: no restart
    assert calls == []
    gui._cs_pixels.setValue(256)
    gui._on_cs_apply_settings()
    assert calls == ["halt"]
    gui._cs_pixels.setValue(512)


def test_run_sends_path_commands_with_spth(gui, monkeypatch):
    monkeypatch.setattr(gui._scan_ctrl, "is_running", lambda: False)
    monkeypatch.setattr(gui._scan_ctrl, "start_run", lambda: gui._sent.append("RUN "))
    gui.stm.is_opened = True
    gui._note_fw_version("QTPANDA-FW 5.7 CAPS:RUN,STRM,SPTH")
    gui._cs_path_panel.set_path("spokes", {"spokes": 64, "stride": 13, "sense": 1})
    gui._sent.clear()
    gui._cs_start_run()
    assert "SPTH 4 64 13 1 0" in gui._sent and gui._sent[-1] == "RUN "
    assert gui._sent.index("SPTH 4 64 13 1 0") < gui._sent.index("RUN ")
    assert gui._cs_livegrid is not None                          # live view grids by position
    gui._cs_path_panel.set_path("raster")
    gui._sent.clear()
    gui._cs_start_run()
    assert "SPTH 0 0 0 0 0" in gui._sent and gui._cs_livegrid is None


def test_live_quality_meter(gui):
    import numpy as np
    import reconstruct as R
    import main
    assert main.quality_meter_html(None).startswith("Data quality")
    sp = gui._scan_ctrl._pa_to_setpoint_lsb(gui._cs_setpoint.value())
    lost, clip = R.err_levels(sp)
    gui._cs_range_mon = None
    z = np.arange(512, dtype=np.int32)
    err = np.zeros(512, np.int32)
    err[:256] = int(lost); err[256:320] = int(clip)            # 50% no current, 12.5% clipped
    from serial_reader import LineRecord
    gui.stm.setpoint_lsb_sent = None                              # box value until a SETP is sent
    for k in range(64):
        gui._cs_quality_t = 0.0
        gui._cs_on_record(LineRecord(line=k, z=z, err=err))
    t = gui._cs_quality.text()
    assert "In range 38%" in t and "no current 50%" in t and "clipped 12%" in t
    assert "#b03a2e" in t                                         # red: below 40% in range


def test_isr_rate_change_sends_setd_and_kiga_lower_gain_first(gui, monkeypatch):
    """P8: the calibration ISR rate drives SETD; Ki is rescaled and sent with it, ordered so
    the loop only passes through the lower-gain state; refused (reverted) while scanning."""
    monkeypatch.setattr(gui.stm, "is_opened", True)
    monkeypatch.setattr(gui._scan_ctrl, "is_running", lambda: False)
    gui._cal.control_rate_hz = 100000.0; gui._cal.changed.emit()
    gui._cs_ki.setValue(4.6)
    gui._sent.clear()
    gui._cal.set_field("control_rate_hz", 50000.0)                # slower: SETD first
    assert gui._sent == ["SETD 20", "KIGA 9.2"]
    gui._sent.clear()
    gui._cal.set_field("control_rate_hz", 100000.0)               # faster: smaller Ki first
    assert gui._sent == ["KIGA 4.6", "SETD 10"]
    gui._sent.clear()
    gui._cal.set_field("control_rate_hz", 200000.0)               # beyond the 10 us floor:
    assert gui._cal.control_rate_hz == 100000.0 and gui._sent == []   # snapped back, nothing sent
    gui._cal.set_field("control_rate_hz", 30000.0)                # 33.3 us -> SETD 33
    assert gui._cal.control_rate_hz == 1e6 / 33 and gui._sent[-1] == "KIGA 15.18"
    gui._cal.set_field("control_rate_hz", 100000.0)
    gui._cs_ki.setValue(4.6)
    monkeypatch.setattr(gui._scan_ctrl, "is_running", lambda: True)
    gui._sent.clear()
    gui._cal.set_field("control_rate_hz", 50000.0)
    assert gui._sent == [] and gui._cal.control_rate_hz == 100000.0 and gui._cs_ki.value() == 4.6
    assert "refused while scanning" in gui._cs_status_lbl.text()


def test_copilot_setd_goes_through_the_calibration_path(gui, monkeypatch):
    import copilot_bridge, inspect
    assert "set_isr_from_setd" in inspect.getsource(copilot_bridge)  # /command SETD -> this path
    monkeypatch.setattr(gui.stm, "is_opened", True)
    monkeypatch.setattr(gui._scan_ctrl, "is_running", lambda: False)
    gui._cal.control_rate_hz = 100000.0; gui._cal.changed.emit()
    gui._cs_ki.setValue(4.6)
    gui._sent.clear()
    res = gui.set_isr_from_setd(20)
    assert res["ok"] and res["control_rate_hz"] == 50000.0 and res["ki"] == 9.2
    assert gui._sent == ["SETD 20", "KIGA 9.2"]                  # slower ISR: SETD first
    monkeypatch.setattr(gui._scan_ctrl, "is_running", lambda: True)
    assert not gui.set_isr_from_setd(10)["ok"]                    # refused while scanning
    monkeypatch.setattr(gui._scan_ctrl, "is_running", lambda: False)
    gui._cal.set_field("control_rate_hz", 100000.0)


def test_ramp_switch_and_updown_calibration_reach_the_firmware_and_sidecar(gui, monkeypatch):
    """D61/D62/D64 switches: 'Smooth X/Y moves' sends RAMP 1/0 at RUN on firmware with RAMP, and
    every recording's settings carry the up/down calibration and the RAMP state."""
    import reconstruct
    monkeypatch.setattr(gui._scan_ctrl, "is_running", lambda: False)
    monkeypatch.setattr(gui._scan_ctrl, "start_run", lambda: gui._sent.append("RUN "))
    gui.stm.is_opened = True
    gui._note_fw_version("QTPANDA-FW 5.7 CAPS:RUN,STRM,SPTH,RAMP,OSLW")
    gui._cs_path_panel.set_path("raster")
    for on, cmd in ((True, "RAMP 1"), (False, "RAMP 0")):
        gui._cs_smooth_xy.setChecked(on)
        gui._sent.clear()
        gui._cs_start_run()
        assert cmd in gui._sent and gui._sent.index(cmd) < gui._sent.index("RUN ")
        assert gui._scan_frame_settings()["smooth_xy"] is on
    gui._cs_smooth_xy.setChecked(True)
    lr = gui._cs_raster
    lr._sb_drift_x.setValue(2); lr._sb_drift_y.setValue(-3)
    cal = gui._scan_frame_settings()[reconstruct.UPDOWN_KEY]
    assert (cal["dx"], cal["dy"], cal["on"]) == (2, -3, True) and cal["set_at"]
    lr._chk_updown.setChecked(False)
    assert lr._updown_eff() == (0, 0)
    assert gui._scan_frame_settings()[reconstruct.UPDOWN_KEY]["on"] is False
    lr._chk_updown.setChecked(True)
    assert lr._updown_eff() == (2, -3)
    gui._note_fw_version("QTPANDA-FW 5.6 CAPS:RUN,STRM")              # no RAMP: nothing sent
    gui._sent.clear()
    gui._cs_start_run()
    assert not any(c.startswith("RAMP") for c in gui._sent)
    assert gui._scan_frame_settings()["smooth_xy"] is None
