"""What is behind an error message: the raw text of the download engine, to copy or to look up in the log (US-46)."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from ..core.lang import tr
from ..core.log import clean, log_path
from .widgets import label

LOG_TIP = 'Az utolsó letöltések minden lépése és hibája. Jelszó és link-kulcs nem kerül bele.'
WIDTH = 580      # px


def open_log() -> None:
    """The log in the text editor of the computer; its folder while there is no log yet."""
    # in the Store's package %APPDATA% is a private folder: another program only finds the file by its real path
    path = os.path.realpath(log_path())
    QDesktopServices.openUrl(QUrl.fromLocalFile(path if os.path.isfile(path) else os.path.dirname(path)))


class ErrorDialog(QDialog):
    """`message`: what the window says, `detail`: the raw text, `source`: the title or link it is about."""

    def __init__(self, message: str, detail: str, source: str = '', parent=None):
        super().__init__(parent)
        self.message, self.source = message, source
        self.setObjectName('setupDialog')
        self.setWindowTitle(tr('BlokiMusic – a hiba részletei'))
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 24, 26, 20)
        v.setSpacing(12)
        for text, style in ((source, 'muted'), (message, 'h2')):
            if text:
                lb = label(text, style, True)
                lb.setFixedWidth(WIDTH)          # a wrapped label tells its height only for a known width
                v.addWidget(lb)
        v.addWidget(label(tr('Az eredeti hibaüzenet (általában angol):'), 'fieldLabel'))
        self.raw = QPlainTextEdit(clean(detail))         # it is there to be copied into a bug report
        self.raw.setObjectName('rawText')
        self.raw.setReadOnly(True)
        self.raw.setFixedHeight(112)
        self.raw.setAccessibleName(tr('Az eredeti hibaüzenet'))
        v.addWidget(self.raw)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.copy_btn = QPushButton(tr('Másolás'))
        self.copy_btn.clicked.connect(self._copy)
        self.log_btn = QPushButton(tr('Napló megnyitása'))
        self.log_btn.setToolTip(tr(LOG_TIP))
        self.log_btn.clicked.connect(open_log)
        self.close_btn = QPushButton(tr('Bezárás'))
        self.close_btn.setObjectName('primary')
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.copy_btn)
        row.addWidget(self.log_btn)
        row.addStretch(1)
        row.addWidget(self.close_btn)
        v.addLayout(row)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.raw.toPlainText())
        self.copy_btn.setText(tr('Másolva'))
