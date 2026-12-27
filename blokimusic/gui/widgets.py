"""Small pieces shared by the pages."""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QFontMetrics
from PySide6.QtWidgets import QComboBox, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget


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
    """One line of text that ends in "…" where its place ends; text() is still the whole text."""

    def __init__(self, name: str = ''):
        super().__init__()
        self._full = ''
        if name:
            self.setObjectName(name)

    def text(self) -> str:
        return self._full

    def setText(self, text: str) -> None:
        self._full = text
        self._fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.contentsRect().width()))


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
