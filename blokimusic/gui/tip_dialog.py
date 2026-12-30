"""One-time tip after the first start on Windows: how to pin BlokiMusic to the taskbar (US-23).

Windows 11 lets an app pin itself only with the user's approval, and installers may not do it,
so the honest, simplest path is to show the user the one right-click it takes.
"""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..core.lang import tr


class TaskbarTipDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('setupDialog')
        self.setWindowTitle(tr('BlokiMusic – tipp'))
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 24, 26, 20)
        v.setSpacing(14)
        t = QLabel(tr('Tűzd ki a tálcára'))
        t.setObjectName('h2')
        v.addWidget(t)
        steps = QLabel(tr('1.  Kattints jobb gombbal a BlokiMusic ikonjára lent a tálcán.\n'
                          '2.  Válaszd: „Rögzítés a tálcán”.'))
        steps.setWordWrap(True)
        v.addWidget(steps)
        why = QLabel(tr('A Windows nem engedi, hogy a programok maguktól a tálcára kerüljenek, '
                        'ezért ezt egy kattintással neked kell megtenned.'))
        why.setObjectName('muted')
        why.setWordWrap(True)
        v.addWidget(why)
        row = QHBoxLayout()
        row.addStretch(1)
        self.ok_btn = QPushButton(tr('Rendben'))
        self.ok_btn.setObjectName('primary')
        self.ok_btn.clicked.connect(self.accept)
        row.addWidget(self.ok_btn)
        v.addLayout(row)
