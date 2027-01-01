"""Checkable list of a playlist's items, so the user can pick which ones to download."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QStyledItemDelegate, QVBoxLayout, QWidget)

from ..core.lang import tr
from ..core.models import PlaylistEntry

INDEX_ROLE = Qt.UserRole + 1


class _Row(QStyledItemDelegate):
    """A row is as wide as the list: a long one is shortened, there is nothing to scroll sideways to."""

    def sizeHint(self, option, index) -> QSize:
        return QSize(0, super().sizeHint(option, index).height())


class TrackPicker(QWidget):
    """Search box, 'all' / 'none' buttons, a counter and one checkbox per playlist item.
    Everything is ticked after set_entries(), unless it says otherwise; the buttons act on the items the search shows."""

    selection_changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr('Keresés a listában…'))
        self.search.setAccessibleName(tr('Keresés a lejátszási listában'))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.all_btn = QPushButton(tr('Mind'))
        self.none_btn = QPushButton(tr('Egyik sem'))
        for b in (self.all_btn, self.none_btn):
            b.setObjectName('small')
        self.all_btn.setToolTip(tr('A látható (keresésnek megfelelő) elemek kijelölése'))
        self.none_btn.setToolTip(tr('A látható (keresésnek megfelelő) elemek kijelölésének törlése'))
        self.all_btn.clicked.connect(lambda: self._set_visible(True))
        self.none_btn.clicked.connect(lambda: self._set_visible(False))
        self.new_btn = QPushButton(tr('Csak az újak'))
        self.new_btn.setObjectName('small')
        self.new_btn.setToolTip(tr('Csak az marad kijelölve, ami a legutóbbi letöltés óta került a listába'))
        self.new_btn.clicked.connect(lambda: self.tick(self._new))
        self._new: list[int] = []
        self.count_lbl = QLabel('')
        self.count_lbl.setObjectName('muted')
        top.addWidget(self.search, 1)
        top.addWidget(self.new_btn)
        top.addWidget(self.all_btn)
        top.addWidget(self.none_btn)
        top.addWidget(self.count_lbl)
        lay.addLayout(top)

        self.list = QListWidget()
        self.list.setObjectName('trackList')
        self.list.setAccessibleName(tr('Lejátszási lista elemei'))
        self.list.setSelectionMode(QAbstractItemView.NoSelection)
        self.list.setUniformItemSizes(True)
        self.list.setItemDelegate(_Row(self.list))
        self.list.setTextElideMode(Qt.ElideMiddle)      # the end of a long row says „már megvan”
        self.list.setMinimumHeight(180)
        self.list.setMaximumHeight(280)
        self.list.itemChanged.connect(self._changed)
        # a click anywhere on the row toggles it, not only on the small box
        self._press: tuple[QListWidgetItem, object] | None = None
        self.list.viewport().installEventFilter(self)
        self.list.itemClicked.connect(self._toggle)
        lay.addWidget(self.list)
        self._update_count()

    # ---- data
    def set_entries(self, entries: list[PlaylistEntry], ticked: list[int] | None = None, have: list[int] = (),
                    new: list[int] = (), numbered: bool = True) -> None:
        """Positions: `ticked` at first (None: all); `have`: downloaded earlier; `new`: put into the list since (US-71)."""
        self._new = list(new)
        self.new_btn.setVisible(bool(new))
        self.list.blockSignals(True)
        self.list.clear()
        self.list.scrollToTop()             # not where the list before this one stood
        width = len(str(len(entries))) if entries else 1
        had = set(have)
        for e in entries:
            parts = [f'{e.index:0{width}d}.', e.title] if numbered else [e.title]
            extra = ' · '.join(p for p in (e.uploader, e.duration_text, tr('már megvan') if e.index in had else '') if p)
            text = '  '.join(parts) + (f'   —  {extra}' if extra else '')
            it = QListWidgetItem(text)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            it.setData(INDEX_ROLE, e.index)
            it.setToolTip(e.title)
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        if ticked is None:
            self._changed()
        else:
            self.tick(ticked)

    def tick(self, positions: list[int]) -> None:
        """Only these stay ticked, and the first one of them is shown."""
        wanted = set(positions)
        self.list.blockSignals(True)
        for it in self._items():
            it.setCheckState(Qt.Checked if it.data(INDEX_ROLE) in wanted else Qt.Unchecked)
        self.list.blockSignals(False)
        QTimer.singleShot(0, self, self._show_first)        # a list that has just appeared has no size yet
        self._changed()

    def _show_first(self) -> None:
        first = next((it for it in self._items() if it.checkState() == Qt.Checked), None)
        if first is not None:
            self.list.scrollToItem(first, QAbstractItemView.PositionAtCenter)

    def total(self) -> int:
        return self.list.count()

    def _items(self) -> list[QListWidgetItem]:
        return [self.list.item(i) for i in range(self.list.count())]

    def selected_indices(self) -> list[int]:
        return [it.data(INDEX_ROLE) for it in self._items() if it.checkState() == Qt.Checked]

    def all_selected(self) -> bool:
        return len(self.selected_indices()) == self.total()

    def set_checked(self, index: int, checked: bool) -> None:
        """Tick or untick the item at this 1-based list position."""
        for it in self._items():
            if it.data(INDEX_ROLE) == index:
                it.setCheckState(Qt.Checked if checked else Qt.Unchecked)

    # ---- behaviour
    def _filter(self, text: str) -> None:
        needle = text.strip().casefold()
        for it in self._items():
            it.setHidden(bool(needle) and needle not in it.text().casefold())

    def _set_visible(self, checked: bool) -> None:
        self.list.blockSignals(True)
        for it in self._items():
            if not it.isHidden():
                it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.list.blockSignals(False)
        self._changed()

    def eventFilter(self, obj: QObject, ev: QEvent) -> bool:
        if ev.type() == QEvent.MouseButtonPress:
            it = self.list.itemAt(ev.position().toPoint())
            self._press = (it, it.checkState()) if it else None
        return False

    def _toggle(self, it: QListWidgetItem) -> None:
        # a click on the box itself has already flipped it; a click on the text has not
        if self._press and self._press[0] is it and self._press[1] == it.checkState():
            it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)
        self._press = None

    def _changed(self, *_):
        self._update_count()
        self.selection_changed.emit()

    def _update_count(self) -> None:
        self.count_lbl.setText(tr('{picked} / {total} kiválasztva', picked=len(self.selected_indices()), total=self.total()))
