"""layout_compact — narrow the legacy left sidebar without regenerating ui_form.

The sidebar (ui_form.wgtLeft, Qt Designer) lays most controls out as wide horizontal rows
(label | spin box | value label | button ...).  Rows that are wider than the target width are
re-flowed into a grid of at most `cols` units per line, top to bottom ("stack down", like a
responsive web grid); a label and the input that follows it stay together as one unit, so
"Kp [0.0001]" never splits.  Rows that already fit (e.g. the Scanning tab's Start / End /
Pixel Res table) are left exactly as designed.  Only layouts are rebuilt; every widget,
signal and object name stays the same.
"""
from PySide6 import QtWidgets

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
