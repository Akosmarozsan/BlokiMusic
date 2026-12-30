"""The "Listák" page: the playlists that were downloaded, and their new songs with one click (US-71)."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..core.engine import Engine
from ..core.lang import tr
from ..core.lists import KnownList, KnownLists
from ..core.models import DownloadRequest, MediaInfo, Mode
from ..core.settings import Settings
from .widgets import StatusLabel, empty_note, fill_row, fit_columns, label, open_folder, plain_table, restyle, when_text
from .workers import Job

WHEN, ACTIONS = 3, 4        # columns
WIDTHS = {1: 130, 2: 100, WHEN: 150, ACTIONS: 230}
NARROW = 800                # px: below this the date gives its place to the titles


def pick(mode: Mode, song: str, video: str) -> str:
    """The sentence about songs, or the same about videos."""
    return song if mode is Mode.AUDIO else video


class ListsPage(QWidget):
    found = Signal(object, str, int, str)       # the download of the new songs: request, title, how many, site
    queue_wanted = Signal()

    COLS = ['Lista', 'Forrás', 'Megvan', 'Legutóbb', 'Művelet']

    def __init__(self, lists: KnownLists, settings: Settings, engine: Engine, pool: QThreadPool,
                 in_queue: Callable[[KnownList], bool]):
        super().__init__()
        self.lists, self.settings, self.engine, self.pool = lists, settings, engine, pool
        self._in_queue = in_queue
        self._waiting: list[KnownList] = []       # the first one is being looked at
        self._looked: list[tuple[str, int | None]] = []   # since the click: what to say of a single list, and how
                                                  # many new songs it has (None: it is in the queue already)
        self._failed: list[tuple[str, str]] = []  # the lists that could not be looked at, and why
        self._job: Job | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(20)
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label(tr('Listák'), 'h1'))
        col.addWidget(label(tr('A letöltött lejátszási listák. Egy gombbal csak az jön le, ami azóta került beléjük.'), 'muted', True))
        head.addLayout(col, 1)
        self.all_btn = QPushButton(tr('Mindegyik megnézése'))
        self.all_btn.setToolTip(tr('Végignézi a listákat, és ami új bennük, azt a sorba teszi'))
        self.all_btn.clicked.connect(lambda: self.look(self.lists.all()))
        head.addWidget(self.all_btn, 0, Qt.AlignBottom)
        root.addLayout(head)
        self.told = StatusLabel()
        root.addWidget(self.told)
        self.table = plain_table(self.COLS, WIDTHS)
        root.addWidget(self.table, 1)
        self.empty = empty_note(self.table)
        self.empty.setText(tr('Itt jelennek meg a letöltött lejátszási listák.\n'
                              'Amit a 2.9.0-s verzió előtt töltöttél le, azt a program még nem ismeri.'))
        self.refresh()

    # ---- rows
    def refresh(self) -> None:
        bar = self.table.verticalScrollBar()
        at = bar.value()
        known = self.lists.all()
        self.table.setRowCount(0)
        self.table.setRowCount(len(known))
        for r, k in enumerate(known):
            fill_row(self.table, r, (k.title, tr(k.site), tr(pick(k.request.mode, '{n} dal', '{n} videó'), n=k.count),
                                     when_text(k.time)))
            self.table.setCellWidget(r, ACTIONS, self._buttons(k))
        fit_columns(self.table, WIDTHS)
        self.empty.setVisible(not known)
        self.all_btn.setEnabled(bool(known) and not self._waiting)
        self.table.doItemsLayout()
        bar.setValue(at)

    def _buttons(self, k: KnownList) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 0, 10, 0)
        lay.setSpacing(8)
        name = tr(pick(k.request.mode, 'Új dalok', 'Új videók'))
        new = QPushButton(name)
        new.setObjectName('small')
        new.setMinimumWidth(110)      # wider letters or a longer word: the button grows
        new.setAccessibleName(f'{name}: {k.title}')
        new.setToolTip(tr('Megnézi a listát, és csak azt tölti le, ami a legutóbbi letöltés óta került bele,\n'
                          'ugyanabba a mappába és ugyanazokkal a beállításokkal.'))
        if self._is_waiting(k):
            new.setText(tr('Keresés…'))
            new.setEnabled(False)
        new.clicked.connect(lambda: self.look([k]))
        folder = QPushButton(tr('Mappa'))
        folder.setObjectName('small')
        folder.setFixedWidth(82)
        folder.setAccessibleName(tr('Mappa') + f': {k.title}')
        folder.setEnabled(bool(k.folder))
        folder.clicked.connect(lambda: open_folder(k.folder))
        lay.addStretch(1)
        lay.addWidget(new)
        lay.addWidget(folder)
        return w

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.table.setColumnHidden(WHEN, self.width() < NARROW)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        fit_columns(self.table, WIDTHS)           # the letters have their real size only now

    # ---- looking for new songs, one list after the other
    def _is_waiting(self, k: KnownList) -> bool:
        return any((w.key, w.request.mode) == (k.key, k.request.mode) for w in self._waiting)

    def look(self, wanted: list[KnownList]) -> None:
        idle = not self._waiting
        if idle:
            self._looked, self._failed = [], []
        self._waiting += [k for k in wanted if not self._is_waiting(k)]
        self.refresh()
        if idle:
            self._next()

    def _next(self) -> None:
        if not self._waiting:
            self.refresh()
            self._tell()
            return
        k, done = self._waiting[0], len(self._looked) + len(self._failed)
        if self._in_queue(k):                     # its songs are known only when they are here
            self._ready(tr('Ez a lista már a sorban van: {title}.', title=k.title), None)
            return
        restyle(self.told, 'muted')
        some = done + len(self._waiting)
        self.told.setText(tr('{place} / {count} lista: {title}…', place=done + 1, count=some, title=k.title) if some > 1
                          else tr(pick(k.request.mode, 'Új dalok keresése: {title}…', 'Új videók keresése: {title}…'), title=k.title))
        job = self._job = Job(lambda: self.lists.look(k, self.engine.fetch_info, self.settings))
        job.signals.done.connect(lambda result: self._looked_at(k, *result))
        job.signals.failed.connect(lambda why, _detail: self._ready('', why=why))
        self.pool.start(job)

    def _looked_at(self, k: KnownList, info: MediaInfo, req: DownloadRequest | None) -> None:
        mode = k.request.mode
        if req is None:
            text = tr(pick(mode, 'Nincs új dal ebben a listában: {title}.', 'Nincs új videó ebben a listában: {title}.'), title=k.title)
            if len(self.lists.have(info, mode)) == info.entry_count:
                text += ' ' + tr('Mind megvan ({count}).', count=info.entry_count)
            self._ready(text)
            return
        n = len(req.playlist_items)
        self.found.emit(req, tr(pick(mode, '{title} ({n} új dal)', '{title} ({n} új videó)'), title=info.title, n=n), n, k.site)
        self._ready(tr(pick(mode, '{n} új dal a sorba került: {title}.', '{n} új videó a sorba került: {title}.'),
                       n=n, title=k.title), n)

    def _ready(self, text: str, new: int | None = 0, why: str = '') -> None:
        k = self._waiting.pop(0)
        if why:
            self._failed.append((k.title, why))
        else:
            self._looked.append((text, new))
        self._next()

    def _tell(self) -> None:
        """The outcome, when all of them were looked at."""
        new = [n for _, n in self._looked if n]
        single = len(self._looked) + len(self._failed) == 1
        queued = sum(n is None for _, n in self._looked)
        if single:
            texts = [t for t, _ in self._looked]
        else:
            texts = [tr('{n} új elem került a sorba {lists} listából.', n=sum(new), lists=len(new)) if new
                     else tr('Nem találtam újat a listákban.')]
            if queued:
                texts.append(tr('{n} lista már a sorban van.', n=queued))
        if self._failed:
            names = ', '.join(title for title, _ in self._failed)
            texts.append(tr('Nem sikerült megnézni: {titles}.', titles=names) + ' ' + self._failed[0][1])
        restyle(self.told, 'errorText' if self._failed else 'muted')
        self.told.setText(' '.join(texts))
        if single and new and self.isVisible():
            self.queue_wanted.emit()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if not event.spontaneous() and not self._waiting:      # another page was opened: the outcome was read
            self.told.setText('')
