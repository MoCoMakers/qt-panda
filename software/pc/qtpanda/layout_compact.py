"""layout_compact — narrow the legacy left sidebar without regenerating ui_form.

The sidebar (ui_form.wgtLeft, Qt Designer) lays most controls out as wide horizontal rows
(label | spin box | value label | button ...).  Rows that are wider than the target width are
re-flowed into a grid of at most `cols` units per line, top to bottom ("stack down", like a
responsive web grid); a label and the input that follows it stay together as one unit, so
"Kp [0.0001]" never splits.  Rows that already fit (e.g. the Scanning tab's Start / End /
Pixel Res table) are left exactly as designed.  Only layouts are rebuilt; every widget,
signal and object name stays the same.
"""
from PySide6 import QtCore, QtWidgets

_INPUTS = (QtWidgets.QAbstractSpinBox, QtWidgets.QLineEdit, QtWidgets.QComboBox)


def _row_min_width(lay, widgets):
    m = lay.contentsMargins()
    return (sum(max(w.minimumSizeHint().width(), w.minimumWidth()) for w in widgets)
            + lay.spacing() * max(len(widgets) - 1, 0) + m.left() + m.right())


def _units(widgets):
    """[[label, input], [button], ...]: a QLabel directly followed by an input is one unit."""
    out, k = [], 0
    while k < len(widgets):
        w = widgets[k]
        if (isinstance(w, QtWidgets.QLabel) and k + 1 < len(widgets)
                and isinstance(widgets[k + 1], _INPUTS)):
            out.append([w, widgets[k + 1]])
            k += 2
        else:
            out.append([w])
            k += 1
    return out


def _restack(widget, cols, width):
    lay = widget.layout()
    if not isinstance(lay, QtWidgets.QHBoxLayout) or lay.count() < 3:
        return False
    widgets = [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget()]
    if _row_min_width(lay, widgets) <= width:
        return False                                  # fits: keep the designed row
    while lay.count():
        lay.takeAt(0)                                 # spacers dropped; widgets re-placed below
    for w in widgets:                                 # let the grid set the widths
        if isinstance(w, _INPUTS + (QtWidgets.QPushButton,)):
            p = w.sizePolicy()
            p.setHorizontalPolicy(QtWidgets.QSizePolicy.Policy.Ignored)
            w.setSizePolicy(p)
    m = lay.contentsMargins()
    spacing = lay.spacing()
    QtWidgets.QWidget().setLayout(lay)                # detach the old layout (Qt idiom)
    grid = QtWidgets.QGridLayout(widget)
    grid.setContentsMargins(m)
    grid.setHorizontalSpacing(spacing)
    grid.setVerticalSpacing(max(1, spacing))
    for k, unit in enumerate(_units(widgets)):
        if len(unit) == 1:
            cell = unit[0]
        else:
            cell = QtWidgets.QWidget(widget)
            h = QtWidgets.QHBoxLayout(cell)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(spacing)
            h.addWidget(unit[0])
            h.addWidget(unit[1], 1)
        grid.addWidget(cell, k // cols, k % cols)
    for c in range(cols):
        grid.setColumnStretch(c, 1)
    return True


def _scroll_area(content, horizontal=True):
    sa = QtWidgets.QScrollArea()
    sa.setObjectName("scroll_" + (content.objectName() or "page"))
    sa.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    sa.setWidgetResizable(True)      # content fills the view when it fits, scrolls when not
    if not horizontal:
        sa.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    sa._scrolled_page = content      # page_of() unwraps through this
    return sa


def scroll_sidebar(ui):
    """Put the left sidebar in a vertical scroll area (2026-11-12).  On a screen too short for
    it, it scrolls instead of squashing rows (the Settle spin boxes were crushed to 7 px).
    Call after compact_sidebar: the sidebar's width limits move to the scroll area."""
    left = ui.wgtLeft
    lay = left.parentWidget().layout()
    sa = _scroll_area(left, horizontal=False)
    sa.setSizePolicy(left.sizePolicy())
    lay.replaceWidget(left, sa)
    sa.setWidget(left)
    extra = sa.verticalScrollBar().sizeHint().width()
    sa.setMinimumWidth(left.minimumWidth() + extra)
    sa.setMaximumWidth(left.maximumWidth() + extra)
    ui.scrollLeft = sa
    return sa


def scroll_tab_pages(tabs):
    """Wrap every page of a QTabWidget in a scroll area (2026-11-12): a page whose content is
    wider or taller than the window scrolls instead of overlapping or squashing its boxes.
    Index, title, tooltip and the current tab are kept; use page_of()/index_of_page() to
    compare pages."""
    cur = tabs.currentIndex()
    blocked = tabs.blockSignals(True)          # the re-insertions are not tab changes
    for i in range(tabs.count()):
        page = tabs.widget(i)
        if hasattr(page, "_scrolled_page"):
            continue
        text, tip, icon = tabs.tabText(i), tabs.tabToolTip(i), tabs.tabIcon(i)
        tabs.removeTab(i)
        sa = _scroll_area(page)
        sa.setWidget(page)
        page.show()
        tabs.insertTab(i, sa, icon, text)
        tabs.setTabToolTip(i, tip)
    tabs.setCurrentIndex(cur)
    tabs.blockSignals(blocked)


def page_of(tabs, index):
    """The page at index, looking through a scroll_tab_pages() wrapper."""
    w = tabs.widget(index)
    return getattr(w, "_scrolled_page", w)


def index_of_page(tabs, page):
    for i in range(tabs.count()):
        if page_of(tabs, i) is page:
            return i
    return -1


def compact_sidebar(ui, frac=0.15, cols=2, min_px=230, max_px=300):
    """Re-flow the sidebar's too-wide rows and give the tab area the remaining width
    (stretch ratio ~ frac).  Returns the number of rows re-flowed."""
    left = ui.wgtLeft
    for w in left.findChildren(QtWidgets.QAbstractSpinBox) + left.findChildren(QtWidgets.QLineEdit) \
            + left.findChildren(QtWidgets.QComboBox) + left.findChildren(QtWidgets.QPushButton):
        w.setMinimumWidth(0)                          # Designer minimums held the sidebar wide
    n = 0
    for w in left.findChildren(QtWidgets.QWidget):
        if _restack(w, cols, max_px - 40):            # 40 px: tab frame and group margins
            n += 1
    sp = left.sizePolicy()
    sp.setHorizontalStretch(1)
    left.setSizePolicy(sp)
    tp = ui.tabWidget.sizePolicy()
    tp.setHorizontalStretch(max(1, round((1 - frac) / frac)))
    ui.tabWidget.setSizePolicy(tp)
    left.setMinimumWidth(min_px)
    left.setMaximumWidth(max_px)
    return n
