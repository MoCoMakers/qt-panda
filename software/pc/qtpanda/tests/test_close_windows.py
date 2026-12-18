"""Closing the main window closes parentless helper windows too (2026-11-12: a Compare Sweeps
window left open kept the process running after the main window was closed).  Offscreen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_main_close_closes_compare_sweeps(qapp):
    import main
    w = main.Widget()
    w.stm.send_cmd = lambda c, src="human": None
    w.show()
    w._cs_raster._show_snap_window()
    snap = w._cs_raster._snap_win
    assert snap is not None and snap.isVisible()
    w.close()
    qapp.processEvents()
    assert not snap.isVisible()
