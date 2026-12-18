"""Adaptive layout (2026-11-12, operator: work on any screen, scaling and OS, not numbers tuned
to one monitor).  For several UI font sizes (~Windows 9 pt, Linux 11 pt, macOS 13 pt) and
window sizes from the window floor to 1920 px, on every tab: no container is squashed below its
layout minimum (that clipped the Settle spin boxes to 7 px) and no two sibling widgets overlap
(the fixed-width Scan box drew over Scan geometry).  Content that does not fit must scroll.

Offscreen, so the font metrics are Qt's, not the OS's; the font sweep stands in for that.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

FONT_PT = (9, 11, 13)
SIZES = ((800, 560), (1280, 690), (1366, 728), (1707, 912), (1920, 1040))


@pytest.fixture(scope="module")
def gui(qapp):
    import main
    main.apply_app_style(qapp)
    w = main.Widget()
    w.stm.send_cmd = lambda c, src="human": None
    from PySide6 import QtCore
    for tm in w.findChildren(QtCore.QTimer):
        if tm.isSingleShot() and tm.interval() == 0:
            continue
        tm.stop()
    w.show()
    w._finish_layout()
    font0 = qapp.font()
    yield w
    qapp.setFont(font0)
    w.close()


def _settle(app):
    for _ in range(4):
        app.processEvents()


def _layout_widgets(lay):
    """Widgets managed by lay, including those in nested sub-layouts (the Continuous Scan
    boxes sit in a row layout inside the page layout)."""
    out = []
    for i in range(lay.count()):
        it = lay.itemAt(i)
        if it.widget() is not None:
            out.append(it.widget())
        elif it.layout() is not None:
            out += _layout_widgets(it.layout())
    return out


def _problems(w):
    from PySide6 import QtWidgets
    out = []
    for c in [w] + w.findChildren(QtWidgets.QWidget):
        if not c.isVisible():
            continue
        lay = QtWidgets.QWidget.layout(c)     # some widgets shadow .layout with an attribute
        if lay is None or isinstance(c, (QtWidgets.QScrollArea, QtWidgets.QAbstractScrollArea)):
            continue
        if isinstance(c.parentWidget(), (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)):
            continue
        # Height: below the layout minimum the rows are crushed (the Settle bug).  Width is not
        # compared to the minimum: the sidebar and the Continuous Scan boxes are width-capped on
        # purpose and squeeze their rows; what harms there is overlap or a child cut off at the
        # edge, both checked below.
        m = lay.minimumSize()
        if c.height() < m.height() - 1:
            out.append(f"squashed {c.objectName() or type(c).__name__}: "
                       f"h {c.height()} < min {m.height()}")
        kids = [k for k in _layout_widgets(lay) if k.isVisible()]
        for k in kids:
            g = k.geometry()
            if g.left() < -1 or g.top() < -1 or g.right() > c.width() + 1 \
                    or g.bottom() > c.height() + 1:
                out.append(f"cut off in {c.objectName() or type(c).__name__}: "
                           f"{k.objectName() or type(k).__name__} {g.getRect()} "
                           f"outside {c.width()}x{c.height()}")
        for i, a in enumerate(kids):
            for b in kids[i + 1:]:
                r = a.geometry().intersected(b.geometry())
                if r.width() > 1 and r.height() > 1:
                    out.append(f"overlap in {c.objectName() or type(c).__name__}: "
                               f"{a.objectName() or type(a).__name__} / "
                               f"{b.objectName() or type(b).__name__} {r.width()}x{r.height()}")
    return out


@pytest.mark.parametrize("pt", FONT_PT)
def test_no_squash_or_overlap(gui, qapp, pt):
    f = qapp.font()
    f.setPointSize(pt)
    qapp.setFont(f)
    tabs = gui.ui.tabWidget
    bad = []
    for (ww, hh) in SIZES:
        gui.resize(ww, hh)
        for k in range(tabs.count()):
            tabs.setCurrentIndex(k)
            _settle(qapp)
            bad += [f"{pt}pt {gui.width()}x{gui.height()} [{tabs.tabText(k)}] {p}"
                    for p in _problems(gui)]
    assert not bad, "\n".join(sorted(set(bad))[:40])


def test_window_minimum_is_small(gui):
    import main
    # pages scroll, so the window minimum is the floor (or close to it), not the content size
    assert gui.minimumWidth() <= 1100 and gui.minimumHeight() <= 700, \
        (gui.minimumWidth(), gui.minimumHeight(), main.WINDOW_MIN_FLOOR)


def test_cs_page_lookup_through_scroll_wrapper(gui):
    import layout_compact
    tabs = gui.ui.tabWidget
    k = layout_compact.index_of_page(tabs, gui._cs_tab)
    assert k >= 0 and tabs.tabText(k) == "Continuous Scan"
    assert layout_compact.page_of(tabs, k) is gui._cs_tab
