"""Every song that could not be downloaded: its place in the list, its name and why (US-103)."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..core.lang import tr
from ..core.models import LeftOut
from .widgets import label

WIDTH = 680             # px
MOST = 380              # px: the height of the list; a longer one is scrolled


class LeftOutDialog(QDialog):
    """`source`: the list they are missing from. `again`: downloads them once more; None: that is not possible here."""

    def __init__(self, heading: str, left_out: list[LeftOut], source: str = '', again: Callable[[], object] | None = None, parent=None):
        super().__init__(parent)
        self.left_out = left_out
        self.setObjectName('setupDialog')
        self.setWindowTitle('BlokiMusic – ' + tr('Ami kimaradt'))
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 24, 26, 20)
        v.setSpacing(12)
        for text, style in ((source, 'muted'), (heading, 'h2')):
            if text:
                lb = label(text, style, True)
                lb.setTextFormat(Qt.PlainText)
                lb.setFixedWidth(WIDTH)          # a wrapped label tells its height only for a known width
                v.addWidget(lb)
        rows = QWidget()
        rl = QVBoxLayout(rows)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        texts = []
        for x in left_out:
            line = QVBoxLayout()
            line.setContentsMargins(16, 10, 16, 12)
            line.setSpacing(2)
            for text, style in ((f'{x.index}. {x.title}' if x.index else x.title, 'h3'), (x.why, 'muted')):
                lb = label(text, style, True)
                lb.setTextFormat(Qt.PlainText)
                lb.setFixedWidth(WIDTH - 50)
                lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
                line.addWidget(lb)
                texts.append(lb)
            rl.addLayout(line)
        self.list = QScrollArea()
        self.list.setObjectName('leftOutList')
        self.list.setWidgetResizable(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setWidget(rows)
        v.addWidget(self.list)
        for lb in texts:                         # a wrapped label knows how tall it is only with its final letters and width
            lb.ensurePolished()
            lb.setFixedHeight(lb.heightForWidth(lb.width()))
        self.list.setFixedSize(WIDTH, min(MOST, rows.sizeHint().height() + 2))
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.copy_btn = QPushButton(tr('Másolás'))
        self.copy_btn.setToolTip(tr('Az egész lista a vágólapra kerül, a linkekkel együtt'))
        self.copy_btn.clicked.connect(self._copy)
        buttons.addWidget(self.copy_btn)
        buttons.addStretch(1)
        self.again_btn = QPushButton(tr('Ezek újra'))
        self.again_btn.setToolTip(tr('Csak ezeket próbálja meg letölteni még egyszer'))
        self.again_btn.setVisible(again is not None)
        self.again_btn.clicked.connect(lambda: (self.accept(), again()))
        buttons.addWidget(self.again_btn)
        self.close_btn = QPushButton(tr('Bezárás'))
        self.close_btn.setObjectName('primary')
        self.close_btn.clicked.connect(self.accept)
        buttons.addWidget(self.close_btn)
        v.addLayout(buttons)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText('\n'.join(map(str, self.left_out)))
        self.copy_btn.setText(tr('Másolva'))
