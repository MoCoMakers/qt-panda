"""Fresh-clone / first-run settings behaviour (2026-12-17).

qtpanda.ini and hardware_setup.json are gitignored, so a fresh clone starts without them.  Until
2026-12-17 a missing ini was filled automatically from the old Windows-registry store, which on
this bench still held preamp/gain = 5 (July): a fresh clone or a deleted ini silently started at
5X, i.e. 5x the setpoint counts for the same pA.  Operator: the default is 1X.  Rule tested here:
settings that set how close the tip runs (preamp gain, setpoint, bias) start conservative on a
fresh clone and change only by an explicit operator action.  The old store is simulated with
QTPANDA_LEGACY_SETTINGS; the real registry is never read.
"""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _write_ini(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


@pytest.fixture
def fresh(monkeypatch, tmp_path):
    """No qtpanda.ini; an empty stand-in for the old native store; gain restored afterwards."""
    import stm_control
    monkeypatch.setenv("QTPANDA_SETTINGS", str(tmp_path / "qtpanda.ini"))
    monkeypatch.setenv("QTPANDA_LEGACY_SETTINGS", str(tmp_path / "legacy_native.ini"))
    monkeypatch.setattr(stm_control.STM_Status, "preamp_gain", stm_control.STM_Status.preamp_gain)
    return tmp_path


def _gui(qapp):
    import main
    w = main.Widget()
    w.stm.send_cmd = lambda c, src="human": None
    return w


def test_fresh_clone_clean_machine_starts_conservative(qapp, fresh):
    import stm_control
    assert not (fresh / "qtpanda.ini").exists()
    w = _gui(qapp)
    try:
        ini = (fresh / "qtpanda.ini").read_text(encoding="utf-8")          # created automatically
        assert "qtpanda.ini.example" in ini and "gain=1" in ini            # ...from the shipped example
        assert stm_control.STM_Status.preamp_gain == 1.0
        assert w._preamp_gain.currentData() == 1.0
        assert w._scan_ctrl._pa_to_setpoint_lsb(500.0) == 160          # 500 pA at 1X
        assert 200.0 <= w._cs_setpoint.value() <= 500.0                 # D6 floor .. day setpoint
        mv = -(w.ui.spnBias.value() - 32768) * 91.55e-3
        assert abs(mv) <= 100.0                                         # small bias by default
    finally:
        w.close()


def test_fresh_clone_ignores_old_store_with_5x(qapp, fresh):
    """The regression: an old store holding preamp/gain=5 must NOT leak into a fresh ini."""
    import stm_control
    _write_ini(fresh / "legacy_native.ini", "[preamp]\ngain=5\n[serial]\nport=COM5\n")
    w = _gui(qapp)
    try:
        assert stm_control.STM_Status.preamp_gain == 1.0
        assert w._scan_ctrl._pa_to_setpoint_lsb(500.0) == 160
    finally:
        w.close()


def test_seeded_port_line_is_os_appropriate(fresh, monkeypatch):
    import settings_store
    monkeypatch.setattr(settings_store.sys, "platform", "linux")
    settings_store._seed_from_example(str(fresh / "linux.ini"))
    assert "\n; port=COM5" in (fresh / "linux.ini").read_text(encoding="utf-8")
    monkeypatch.setattr(settings_store.sys, "platform", "win32")
    settings_store._seed_from_example(str(fresh / "win.ini"))
    assert "\nport=COM5" in (fresh / "win.ini").read_text(encoding="utf-8")


def test_existing_ini_with_5x_is_respected(qapp, fresh):
    """An operator's explicit 5X choice (in the ini) wins."""
    import stm_control
    _write_ini(fresh / "qtpanda.ini", "[preamp]\ngain=5\n")
    w = _gui(qapp)
    try:
        assert stm_control.STM_Status.preamp_gain == 5.0
        assert w._scan_ctrl._pa_to_setpoint_lsb(500.0) == 800
    finally:
        w.close()


def test_manual_migrate_keeps_safe_gain_unless_forced(fresh):
    """--migrate fills only keys the ini lacks: the seeded 1X is kept; --force imports the old 5X."""
    import settings_store
    _write_ini(fresh / "legacy_native.ini", "[preamp]\ngain=5\n[dac]\nx=47939\n")
    copied, skipped = settings_store.migrate_from_native(verbose=False)
    s = settings_store.settings()
    assert "preamp/gain" in skipped and float(s.value("preamp/gain")) == 1.0
    assert "dac/x" in copied and int(s.value("dac/x")) == 47939                  # missing keys still filled
    copied, skipped = settings_store.migrate_from_native(force=True, verbose=False)
    assert float(settings_store.settings().value("preamp/gain")) == 5.0
