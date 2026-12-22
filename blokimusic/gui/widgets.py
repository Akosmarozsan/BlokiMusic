"""Small pieces shared by the pages."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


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
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.width()))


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
