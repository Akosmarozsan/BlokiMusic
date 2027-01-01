"""The "Konverter" page: makes the music that is here already smaller (US-105, US-106)."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, QThreadPool, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QMessageBox, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from ..core.engine import Engine
from ..core.lang import tr
from ..core.models import LeftOut, PlaylistEntry
from ..core.settings import History, Settings, human_size
from ..core.shrink import Outcome, Song, Wish, note_in, shrink_all, songs_in
from .left_out_dialog import LeftOutDialog
from .pages import card, combo, field
from .track_picker import TrackPicker
from .widgets import Elided, StatusLabel, guard_from_wheel, label, restyle
from .workers import Job

QUALITIES = (('Nem változik', None), ('256 kbps', 256), ('192 kbps', 192), ('128 kbps', 128))


class _Told(QObject):
    """shrink_all() tells where it is from its own threads; the signal hands it to the GUI thread."""
    told = Signal(int, str)


class ConvertPage(QWidget):
    def __init__(self, settings: Settings, history: History, engine: Engine, pool: QThreadPool):
        super().__init__()
        self.settings, self.history, self.engine, self.pool = settings, history, engine, pool
        self.folder = ''                        # the one on the page; '' = the download folder has not been looked at yet
        self.songs: list[Song] = []
        self.shown: list[Song] = []             # those there is something to do with
        self._left: set[str] = set()            # unticked by hand
        self._stop = threading.Event()          # of the search, and of the conversion
        self._busy = False
        self._failed: list[LeftOut] = []
        self._job: Job | None = None
        self._result: tuple[str, str] | None = None
        self._told = _Told()
        self._told.told.connect(self._progress)
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(16)
        root.addWidget(label(tr('Konverter'), 'h1'))
        root.addWidget(label(tr('Kisebb fájlt készít a már letöltött zenékből.'), 'muted', True))

        box, inside = card()
        place = QHBoxLayout()
        place.setSpacing(12)
        place.addWidget(label(tr('Mappa:'), 'muted'))
        self.folder_lbl = Elided()
        self.folder_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        place.addWidget(self.folder_lbl, 1)
        self.browse_btn = QPushButton(tr('Tallózás…'))
        self.browse_btn.clicked.connect(self._browse)
        place.addWidget(self.browse_btn)
        inside.addLayout(place)
        what = QHBoxLayout()
        what.setSpacing(24)
        ticks = QVBoxLayout()
        ticks.setSpacing(10)
        self.cover_chk = QCheckBox(tr('Borítókép törlése'))
        self.tags_chk = QCheckBox(tr('Adatok törlése (cím, előadó, album, év…)'))
        for c in (self.cover_chk, self.tags_chk):
            c.setChecked(True)
            c.toggled.connect(self._show_songs)
            ticks.addWidget(c)
        what.addLayout(ticks, 1)
        self.quality = combo([(tr(text) if kbps is None else text, kbps) for text, kbps in QUALITIES])
        self.quality.currentIndexChanged.connect(self._show_songs)
        self.quality.setMinimumWidth(200)
        what.addWidget(field(tr('Hangminőség'), self.quality))
        inside.addLayout(what)
        self.note = StatusLabel()
        inside.addWidget(self.note)
        root.addWidget(box)

        self.picker = TrackPicker()
        self.picker.list.setMaximumHeight(16777215)
        self.picker.list.setMinimumHeight(120)
        self.picker.search.setPlaceholderText(tr('Keresés a zenék között…'))
        self.picker.search.setAccessibleName(tr('Keresés a zenék között'))
        self.picker.list.setAccessibleName(tr('Zenék'))
        self.picker.selection_changed.connect(self._picked)
        root.addWidget(self.picker, 1)

        foot = QHBoxLayout()
        foot.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        self.sum_lbl = Elided('h3')
        self.sum_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.sub_lbl = Elided('muted')
        self.sub_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        for w in (self.sum_lbl, self.bar, self.sub_lbl):
            texts.addWidget(w)
        foot.addLayout(texts, 1)
        self.failed_btn = QPushButton(tr('Ami kimaradt'))
        self.failed_btn.clicked.connect(self._show_failed)
        self.failed_btn.hide()
        foot.addWidget(self.failed_btn)
        self.go_btn = QPushButton(tr('Konvertálás'))
        self.go_btn.setObjectName('primary')
        self.go_btn.clicked.connect(self._start_or_stop)
        foot.addWidget(self.go_btn)
        root.addLayout(foot)
        guard_from_wheel(self)
        self._show_songs()

    # ---- the songs
    def refresh(self) -> None:
        """The page was opened: songs may have come since then."""
        if not self._busy:
            self.look(self.folder or self.settings.output_dir)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr('Zenék mappája'), self.folder)
        if folder:
            self._left.clear()
            self.look(folder)

    def look(self, folder: str) -> None:
        self._stop.set()                        # an earlier search is of no use any more
        stop = self._stop = threading.Event()
        self.folder = folder
        self.folder_lbl.setText(folder)
        self.folder_lbl.setToolTip(folder)
        job = self._job = Job(lambda: songs_in(folder, stop.is_set))
        job.signals.done.connect(lambda songs: stop.is_set() or self.set_songs(songs))
        self.pool.start(job)

    def set_songs(self, songs: list[Song]) -> None:
        self.songs = songs
        self._show_songs()
        if self._result:                        # of the conversion that has just ended; the next click shows the new sum
            self.sum_lbl.setText(self._result[0])
            self.sub_lbl.setText(self._result[1])
            self._result = None

    def wish(self) -> Wish:
        return Wish(self.cover_chk.isChecked(), self.tags_chk.isChecked(), self.quality.currentData())

    def _show_songs(self, *_) -> None:
        wish = self.wish()
        self.shown = [s for s in self.songs if wish.concerns(s)]
        entries = []
        for n, s in enumerate(self.shown, 1):
            name = os.path.relpath(s.path, self.folder).replace(os.sep, ' › ')
            parts = [human_size(s.size), tr('kép: {size}', size=human_size(s.cover)) if s.cover else tr('nincs kép'), f'{s.kbps} kbps']
            entries.append(PlaylistEntry(n, name, ' · '.join(parts)))
        self.picker.set_entries(entries, [n for n, s in enumerate(self.shown, 1) if s.path not in self._left], numbered=False)
        if wish.kbps:
            self.note.setText(tr('A kisebb hangminőség nem hozható vissza. A FLAC- és WAV-fájlokból MP3 lesz.'))
        elif wish.cover and not wish.tags:
            self.note.setText(tr('Az adatok megmaradnak: a lejátszó továbbra is mutatja a címet és az előadót.'))
        elif wish.tags:
            self.note.setText(tr('Az adatok nélkül a lejátszó csak a fájl nevét mutatja. A hang nem változik.'))
        else:
            self.note.setText('')
        restyle(self.note, 'warnText' if wish.kbps else 'muted')
        self._picked()

    def picked(self) -> list[Song]:
        return [self.shown[n - 1] for n in self.picker.selected_indices()]

    def _picked(self) -> None:
        if self._busy:
            return
        chosen = self.picked()
        self._left = (self._left - {s.path for s in self.shown}) | ({s.path for s in self.shown} - {s.path for s in chosen})
        before, after = sum(s.size for s in chosen), sum(map(self.wish().size, chosen))
        self.go_btn.setEnabled(bool(chosen))
        if chosen:
            self.sum_lbl.setText(tr('{n} zene: {before} helyett kb. {after}', n=len(chosen), before=human_size(before), after=human_size(after)))
            percent = 100 * (before - after) / before
            self.sub_lbl.setText(tr('Kb. {size} szabadul fel ({percent}%).', size=human_size(before - after),
                                    percent=f'{percent:.0f}' if percent >= 1 else '<1'))
        else:
            self.sum_lbl.setText('' if self.shown else tr('Itt nincs mit kisebbre venni.'))
            self.sub_lbl.setText('')

    # ---- the work
    def _start_or_stop(self) -> None:
        if self._busy:
            self._stop.set()
            self.go_btn.setEnabled(False)
            return
        songs, wish = self.picked(), self.wish()
        loses = [text for on, text in ((wish.cover, tr('a borítókép')), (wish.tags, tr('az adatok')),
                                       (wish.kbps, tr('az eredeti hangminőség'))) if on]
        if QMessageBox.question(self, tr('Konverter'), tr(
                '{n} zenéből végleg eltűnik: {what}. Ezt nem lehet visszavonni.\n\nMehet?', n=len(songs), what=', '.join(loses))) != QMessageBox.Yes:
            return
        self.start(songs, wish)

    def start(self, songs: list[Song], wish: Wish) -> None:
        self._set_busy(True)
        self._failed = []
        self._total = len(songs)
        self.bar.setRange(0, len(songs))
        self._progress(0, '')
        stop = self._stop = threading.Event()
        job = self._job = Job(lambda: shrink_all(songs, wish, self.engine.ffmpeg_dir, stop,
                                                 lambda done, song: self._told.told.emit(done, os.path.basename(song.path))))
        job.signals.done.connect(self._finished)
        self.pool.start(job)

    def _set_busy(self, on: bool) -> None:
        self._busy = on
        for w in (self.picker, self.cover_chk, self.tags_chk, self.quality, self.browse_btn):
            w.setEnabled(not on)
        self.bar.setVisible(on)
        self.failed_btn.hide()
        self.go_btn.setText(tr('Mégse') if on else tr('Konvertálás'))
        self.go_btn.setEnabled(True)
        restyle(self.go_btn, '' if on else 'primary')

    def _progress(self, done: int, name: str) -> None:
        if self._busy:
            self.bar.setValue(done)
            self.sum_lbl.setText(tr('{ready} / {count} kész', ready=done, count=self._total))
            self.sub_lbl.setText(name)

    def _finished(self, out: Outcome) -> None:
        note_in(self.history, out.changed)
        self._failed = out.failed
        self._set_busy(False)
        self._result = tr('Kész: {n} zene kisebb lett', n=len(out.changed)), tr('{size} szabadult fel.', size=human_size(out.freed))
        self.failed_btn.setVisible(bool(out.failed))
        self.look(self.folder)

    def _show_failed(self) -> None:
        LeftOutDialog(tr('{n} fájl nem lett kisebb', n=len(self._failed)), self._failed, self.folder, parent=self).exec()
