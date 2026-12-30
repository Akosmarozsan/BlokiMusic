"""Small pieces shared by the pages."""
from __future__ import annotations

import datetime as dt
import os

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QFontMetrics
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHeaderView, QLabel, QPushButton, QSizePolicy, QSpinBox,
                               QTableWidget, QVBoxLayout, QWidget)

CELL = 12                 # px: what the theme keeps free beside the contents of a table cell
WIDEST = 240              # px: a longer text of a column that is not the title is cut off


def label(text: str, name: str = '', wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def field(caption: str, widget: QWidget) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    lb = label(caption, 'fieldLabel')
    lb.setBuddy(widget)
    lay.addWidget(lb)
    lay.addWidget(widget)
    return w


class Elided(QLabel):
    """One line of text that ends in "…" where its place ends; text() is still the whole text. `short`: what is shown
    instead when the whole text does not fit."""

    def __init__(self, name: str = ''):
        super().__init__()
        self._full = self._short = ''
        if name:
            self.setObjectName(name)

    def text(self) -> str:
        return self._full

    def setText(self, text: str, short: str = '') -> None:
        self._full, self._short = text, short
        self._fit()

    def sizeHint(self) -> QSize:
        """The room of the whole text, also while it is cut off."""
        m = self.contentsMargins()
        return QSize(self.fontMetrics().horizontalAdvance(self._full) + m.left() + m.right() + 1, super().sizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        fm, room = self.fontMetrics(), self.contentsRect().width()
        text = self._short if self._short and fm.horizontalAdvance(self._full) > room else self._full
        super().setText(fm.elidedText(text, Qt.ElideRight, room))


class StatusLabel(QLabel):
    """A line that says what has just happened; takes no room while it is empty."""

    def __init__(self):
        super().__init__('')
        self.setObjectName('muted')
        self.setWordWrap(True)
        self.hide()

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setVisible(bool(text))


def plain_table(columns: list[str], widths: dict[int, int]) -> QTableWidget:
    """A table to look at, without selection or editing; the first column gets the room the `widths` leave."""
    t = QTableWidget(0, len(columns))
    t.setHorizontalHeaderLabels(columns)
    t.verticalHeader().hide()
    t.setShowGrid(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionMode(QAbstractItemView.NoSelection)
    t.setFocusPolicy(Qt.NoFocus)
    hh = t.horizontalHeader()
    hh.setSectionResizeMode(0, QHeaderView.Stretch)
    for i, w in widths.items():
        hh.setSectionResizeMode(i, QHeaderView.Fixed)
        t.setColumnWidth(i, w)
    hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    return t


def fill_row(table: QTableWidget, row: int, texts: tuple[str, ...]) -> None:
    """The first text is the title of the row."""
    table.setRowHeight(row, 50)
    for c, text in enumerate(texts):
        lb = Elided('h3' if c == 0 else '')
        lb.setContentsMargins(8, 0, 4, 0)
        lb.setText(text)
        lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lb.setToolTip(text)
        table.setCellWidget(row, c, lb)


def fit_columns(table: QTableWidget, least: dict[int, int]) -> None:
    """No text of these columns is cut off, also with larger letters or in another language; `least`: their usual width."""
    for i, width in least.items():
        cells = [table.cellWidget(row, i) for row in range(table.rowCount())]
        table.setColumnWidth(i, max([width, table.horizontalHeader().sectionSizeHint(i),
                                     *(min(c.sizeHint().width() + CELL, WIDEST) for c in cells)]))


def empty_note(table: QTableWidget) -> QLabel:
    """What an empty table says in its middle."""
    note = label('', 'muted', True)
    note.setTextFormat(Qt.PlainText)
    note.setAlignment(Qt.AlignCenter)
    QVBoxLayout(table.viewport()).addWidget(note)
    return note


class Panels(QWidget):
    """One panel out of several, and only the shown one counts for the height. A QStackedWidget asks the hidden ones too
    as soon as one of them has text that wraps, and leaves an empty place under the shorter panel."""

    def __init__(self, *panels: QWidget):
        super().__init__()
        self._panels = panels
        self._index = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        for p in panels:
            lay.addWidget(p)
        self.setCurrentIndex(0)

    def currentIndex(self) -> int:
        return self._index

    def setCurrentIndex(self, index: int) -> None:
        self._index = index
        for i, p in enumerate(self._panels):                           # first hide, so that the two never show together
            if i != index:
                p.hide()
        self._panels[index].show()


class SegmentButton(QPushButton):
    """One choice of a segment control: wide enough for the bold letters it gets when it is chosen."""

    def __init__(self, text: str, name: str):
        super().__init__(text)
        self.setObjectName(name)
        self.setCheckable(True)

    def sizeHint(self) -> QSize:
        bold = QFont(self.font())
        bold.setWeight(QFont.Bold)
        more = QFontMetrics(bold).horizontalAdvance(self.text()) - self.fontMetrics().horizontalAdvance(self.text())
        return super().sizeHint() + QSize(max(0, more), 0)

    minimumSizeHint = sizeHint


class _WheelGuard(QObject):
    """The wheel over a list or a number moves the page; it does not change the value on the way."""

    def eventFilter(self, _control, event) -> bool:
        if event.type() != QEvent.Wheel:
            return False
        event.ignore()                       # goes on to the page behind
        return True


def guard_from_wheel(page: QWidget) -> None:
    guard = _WheelGuard(page)
    for control in page.findChildren(QComboBox) + page.findChildren(QSpinBox):
        control.installEventFilter(guard)


def when_text(seconds: float) -> str:
    return dt.datetime.fromtimestamp(seconds).strftime('%Y.%m.%d. %H:%M')


def open_folder(path: str) -> None:
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


def restyle(w: QWidget, name: str | None = None, **props) -> None:
    """Sets the style name and properties of a widget, and redraws it only when something changed."""
    changed = False
    if name is not None and w.objectName() != name:
        w.setObjectName(name)
        changed = True
    for key, value in props.items():
        if w.property(key) != value:
            w.setProperty(key, value)
            changed = True
    if changed:
        w.style().unpolish(w)
        w.style().polish(w)
