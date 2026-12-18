"""Widgets for hardware_setup: one dropdown per category (Rig, Piezo) with an
"Edit list..." entry that opens an add / rename / notes / delete dialog.

Informational only (nothing is sent to the firmware); main.py logs every
change to the session journal and stamps the selection into each recording.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QGridLayout, QHBoxLayout, QInputDialog,
                               QLabel, QListWidget, QMessageBox, QPlainTextEdit,
                               QPushButton, QVBoxLayout, QWidget)

import hardware_setup

_EDIT = "__edit__"
_NONE = "(not set)"


class SetupCombo(QComboBox):
    """The dropdown for one category.  Emits changed(key, old, new) on every
    operator selection (names, None = not set)."""
    changed = Signal(str, object, object)

    def __init__(self, store, key, label, parent=None):
        super().__init__(parent)
        self.store, self.key, self.label = store, key, label
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self._last = store.current(key)
        self.reload()
        self.activated.connect(self._on_activated)

    def reload(self):
        self.blockSignals(True)
        self.clear()
        cur = self.store.current(self.key)
        if cur is None:
            self.addItem(_NONE, None)
        for name in self.store.names(self.key):
            self.addItem(name, name)
            notes = self.store.notes(self.key, name)
            if notes:
                self.setItemData(self.count() - 1, notes, Qt.ToolTipRole)
        self.insertSeparator(self.count())
        self.addItem("Edit list…", _EDIT)
        i = self.findData(cur)
        self.setCurrentIndex(max(i, 0))
        self.blockSignals(False)
        self.setToolTip(
            f"{self.label} installed now (informational).  Recorded in every scan "
            "sidecar, raw capture and the session journal for replay.\n"
            "Choose 'Edit list…' to add, rename, describe or delete entries.\n"
            f"List file: {self.store.path}")

    def _on_activated(self, idx):
        data = self.itemData(idx)
        if data == _EDIT:
            SetupEditor(self.store, self.key, self.label, self).exec()
        else:
            self.store.set_current(self.key, data)
        self.reload()
        new = self.store.current(self.key)
        if new != self._last:
            old, self._last = self._last, new
            self.changed.emit(self.key, old, new)


class SetupSelector(QWidget):
    """All categories side by side.  changed(key, old, new) from any combo."""
    changed = Signal(str, object, object)

    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.store = store or hardware_setup.HardwareSetup()
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setHorizontalSpacing(4)
        lay.setVerticalSpacing(2)
        self.combos = {}
        for row, (key, label) in enumerate(hardware_setup.CATEGORIES):
            c = SetupCombo(self.store, key, label, self)
            c.changed.connect(self.changed)
            lay.addWidget(QLabel(label), row, 0)
            lay.addWidget(c, row, 1)
            self.combos[key] = c
        lay.setColumnStretch(1, 1)

    def snapshot(self):
        return self.store.snapshot()


class SetupEditor(QDialog):
    """Add / rename / notes / delete for one category."""

    def __init__(self, store, key, label, parent=None):
        super().__init__(parent)
        self.store, self.key, self.label = store, key, label
        self.setWindowTitle(f"{label} list")
        self.resize(460, 340)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(f"Known {label.lower()}s.  Informational: recorded with "
                           "every scan and in the session journal."))
        row = QHBoxLayout()
        self.list = QListWidget()
        row.addWidget(self.list, 1)
        btns = QVBoxLayout()
        for text, fn in (("Add…", self._add), ("Rename…", self._rename),
                         ("Delete", self._delete), ("Use this", self._use)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            btns.addWidget(b)
        btns.addStretch(1)
        row.addLayout(btns)
        v.addLayout(row, 1)
        v.addWidget(QLabel("Notes (saved as you type):"))
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Construction, materials, date installed, quirks…")
        self.notes.setMaximumHeight(90)
        v.addWidget(self.notes)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        v.addWidget(close, 0, Qt.AlignRight)
        self.list.currentTextChanged.connect(self._show_notes)
        self.notes.textChanged.connect(self._save_notes)
        self._refresh(store.current(key))

    def _name(self):
        it = self.list.currentItem()
        return it.text().removesuffix("  (current)") if it else None

    def _refresh(self, select=None):
        self.list.blockSignals(True)
        self.list.clear()
        cur = self.store.current(self.key)
        for n in self.store.names(self.key):
            self.list.addItem(n + ("  (current)" if n == cur else ""))
            if n == select:
                self.list.setCurrentRow(self.list.count() - 1)
        self.list.blockSignals(False)
        self._show_notes()

    def _show_notes(self, *_):
        n = self._name()
        self.notes.blockSignals(True)
        self.notes.setPlainText(self.store.notes(self.key, n) or "" if n else "")
        self.notes.setEnabled(n is not None)
        self.notes.blockSignals(False)

    def _save_notes(self):
        n = self._name()
        if n is not None:
            self.store.set_notes(self.key, n, self.notes.toPlainText())

    def _ask(self, title, text=""):
        name, ok = QInputDialog.getText(self, title, f"{self.label} name:", text=text)
        return name.strip() if ok and name.strip() else None

    def _err(self, e):
        QMessageBox.warning(self, f"{self.label} list", str(e))

    def _add(self):
        name = self._ask(f"Add {self.label.lower()}")
        if name:
            try:
                self.store.add(self.key, name)
            except ValueError as e:
                return self._err(e)
            self._refresh(name)

    def _rename(self):
        old = self._name()
        if old is None:
            return
        new = self._ask(f"Rename {self.label.lower()}", old)
        if new and new != old:
            try:
                self.store.rename(self.key, old, new)
            except ValueError as e:
                return self._err(e)
            self._refresh(new)

    def _delete(self):
        n = self._name()
        if n is None:
            return
        if QMessageBox.question(
                self, f"Delete {self.label.lower()}",
                f"Remove {n!r} from the list?\n(Recordings that already name it keep "
                "their copy.)") == QMessageBox.Yes:
            self.store.delete(self.key, n)
            self._refresh()

    def _use(self):
        n = self._name()
        if n is not None:
            self.store.set_current(self.key, n)
            self._refresh(n)
