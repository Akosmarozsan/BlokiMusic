"""Small pieces shared by the pages."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QWidget


def label(text: str, name: str = '', wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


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
