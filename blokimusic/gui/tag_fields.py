"""The fields of the music tags: filled in with what the file will get, free to change (US-48)."""
from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QLineEdit, QWidget

from ..core.lang import tr
from .widgets import field

NAMES = (('title', 'Cím'), ('artist', 'Előadó'), ('album', 'Album'), ('album_artist', 'Albumelőadó'),
         ('year', 'Év'), ('genre', 'Műfaj'), ('track', 'Sorszám'))
PER_SONG = ('title', 'artist', 'track')      # a whole playlist cannot share these


class TagFields(QWidget):
    def __init__(self):
        super().__init__()
        self._known: dict[str, str] = {}     # what the file gets if nobody changes it
        self._typed: dict[str, str] = {}     # what the user changed
        self._whole_list = False
        self._filling = False
        self.edits: dict[str, QLineEdit] = {}
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        for i, (key, caption) in enumerate(NAMES):
            e = self.edits[key] = QLineEdit()
            e.textChanged.connect(lambda text, k=key: self._changed(k, text))
            g.addWidget(field(tr(caption), e), i // 2, i % 2)
        self.fill({}, tr('automatikus'))

    def _changed(self, key: str, text: str) -> None:
        if self._filling:
            return
        if text.strip() == self._known.get(key, ''):
            self._typed.pop(key, None)
        else:
            self._typed[key] = text

    def fill(self, known: dict[str, str], empty: str, whole_list: bool = False) -> None:
        """Shows the `known` tags, and what the user typed instead of them; `empty`: the hint of an empty field."""
        self._known, self._whole_list, self._filling = known, whole_list, True
        for key, e in self.edits.items():
            off = whole_list and key in PER_SONG
            text = '' if off else self._typed.get(key, known.get(key, ''))
            if e.text() != text:
                e.setText(text)
                e.setCursorPosition(0)       # the beginning of a long title
            e.setPlaceholderText(empty)
            e.setEnabled(not off)
        self._filling = False

    def forget(self) -> None:
        self._typed.clear()

    def changes(self) -> dict[str, str]:
        """Only what the user changed; an emptied field is '' and stays empty in the file too."""
        return {k: v.strip() for k, v in self._typed.items()
                if not (self._whole_list and k in PER_SONG) and v.strip() != self._known.get(k, '')}
