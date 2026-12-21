"""The four pages of the main window, laid out after the approved designs."""
from __future__ import annotations

import datetime as dt
import os

from PySide6.QtCore import QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QProgressBar,
                               QPushButton, QScrollArea, QSizePolicy, QSpinBox, QStackedWidget,
                               QTableWidget, QVBoxLayout, QWidget)

from ..core.engine import Engine
from ..core.links import ClipboardOffer
from ..core.models import DownloadRequest, MediaInfo, Mode, Status
from ..core.presets import AUDIO_BITRATES, AUDIO_FORMATS, VIDEO_FORMATS, qualities_for
from ..core.queue import Task
from ..core.settings import SUBTITLE_LANGS, History, Settings, human_size
from ..core.subtitles import SubtitleLang, default_choice
from ..core.tagger import prepare_cover
from .flow_layout import FlowLayout
from .notices import ClipboardBar
from .theme import THEMES
from .track_picker import TrackPicker
from .workers import Job, analyze

SITE_NAMES = {'Youtube': 'YouTube', 'YoutubeTab': 'YouTube', 'Soundcloud': 'SoundCloud', 'Vimeo': 'Vimeo',
              'TikTok': 'TikTok', 'Bandcamp': 'Bandcamp', 'Twitter': 'X / Twitter', 'Facebook': 'Facebook',
              'Instagram': 'Instagram', 'TwitchVod': 'Twitch', 'Generic': 'Weboldal', 'Dailymotion': 'Dailymotion'}


def site_name(key: str) -> str:
    return SITE_NAMES.get(key, key or 'Weboldal')


# subtitle choice on the video panel: (button text, key); key -> (embed into the video, separate file)
SUB_MODES = (('Nincs', 'off'), ('A videóba', 'embed'), ('Külön .srt fájl', 'file'), ('Mindkettő', 'both'))
SUB_FLAGS = {'off': (False, False), 'embed': (True, False), 'file': (False, True), 'both': (True, True)}
VISIBLE_LANGS = 4      # language chips shown at once; the rest are in the '+N további' menu


def sub_mode_key(embed: bool, file: bool) -> str:
    return next(k for k, flags in SUB_FLAGS.items() if flags == (bool(embed), bool(file)))


def subtitle_summary(langs: list[SubtitleLang], shown: int = 4) -> str:
    """Info card chip: 'Felirat: magyar, angol, német, francia +3'."""
    names = ', '.join(lang.label for lang in langs[:shown])
    more = f' +{len(langs) - shown}' if len(langs) > shown else ''
    return f'Felirat: {names}{more}'


def label(text: str, name: str = '', wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


class StatusLabel(QLabel):
    """The short status line under the link field; takes no room while it is empty."""

    def __init__(self):
        super().__init__('')
        self.setObjectName('muted')
        self.setWordWrap(True)
        self.hide()

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setVisible(bool(text))


def card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName('card')
    lay = QVBoxLayout(f)
    lay.setContentsMargins(24, 22, 24, 22)
    lay.setSpacing(16)
    return f, lay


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


def combo(items: list[tuple[str, object]]) -> QComboBox:
    c = QComboBox()
    for text, data in items:
        c.addItem(text, data)
    return c


def select_data(c: QComboBox, data) -> None:
    i = c.findData(data)
    if i >= 0:
        c.setCurrentIndex(i)


def page_scroll(inner: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(inner)
    return sa


def open_folder(path: str) -> None:
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


# ===================================================================== Letöltés
class DownloadPage(QWidget):
    download_requested = Signal(object, str)   # DownloadRequest, title

    def __init__(self, settings: Settings, engine: Engine, pool: QThreadPool):
        super().__init__()
        self.settings, self.engine, self.pool = settings, engine, pool
        self.info: MediaInfo | None = None
        self._analyzed_url = ''
        self._cover: bytes | None = None
        self._jobs: list[Job] = []

        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(40, 32, 40, 24)
        root.setSpacing(20)
        root.addWidget(label('Letöltés', 'h1'))
        root.addWidget(label('Illessz be egy linket YouTube-ról, SoundCloudról, Vimeóról vagy bármely más '
                             'támogatott oldalról – egyedi videót vagy teljes lejátszási listát.', 'muted', True))

        # --- URL row
        row = QHBoxLayout()
        row.setSpacing(10)
        self.url = QLineEdit()
        self.url.setObjectName('urlEdit')
        self.url.setPlaceholderText('https://…')
        self.url.setAccessibleName('Link')
        self.url.returnPressed.connect(self.analyze)
        self.paste_btn = QPushButton('Beillesztés')
        self.paste_btn.clicked.connect(self.paste)
        self.analyze_btn = QPushButton('Elemzés')
        self.analyze_btn.setObjectName('secondary')
        self.analyze_btn.clicked.connect(self.analyze)
        row.addWidget(self.url, 1)
        row.addWidget(self.paste_btn)
        row.addWidget(self.analyze_btn)
        root.addLayout(row)
        # US-30: a link found on the clipboard is offered here, never pasted or analysed by itself
        self.clipboard = ClipboardOffer()
        self.clip_bar = ClipboardBar()
        self.clip_bar.accepted.connect(self._use_clipboard_link)
        self.url.textChanged.connect(self._hide_clip_bar_if_used)
        root.addWidget(self.clip_bar)
        self.status = StatusLabel()
        root.addWidget(self.status)

        # --- info card
        self.info_card, ic = card()
        ih = QHBoxLayout()
        ih.setSpacing(20)
        self.thumb = QLabel('▶')
        self.thumb.setObjectName('thumb')
        self.thumb.setFixedSize(240, 135)
        self.thumb.setAlignment(Qt.AlignCenter)
        ih.addWidget(self.thumb, 0, Qt.AlignTop)
        meta = QVBoxLayout()
        meta.setSpacing(8)
        chips = QHBoxLayout()
        self.site_chip = label('', 'siteChip')
        self.best_chip = label('', 'chip')
        self.subs_chip = label('', 'chip')
        self.subs_chip.hide()
        chips.addWidget(self.site_chip)
        chips.addWidget(self.best_chip)
        chips.addWidget(self.subs_chip)
        chips.addStretch(1)
        meta.addLayout(chips)
        self.title_lbl = label('', 'h2', True)
        self.sub_lbl = label('', 'muted', True)
        meta.addWidget(self.title_lbl)
        meta.addWidget(self.sub_lbl)
        meta.addStretch(1)
        ih.addLayout(meta, 1)
        ic.addLayout(ih)
        # song list of a playlist: pick which items to download (filled in set_info)
        self.track_picker = TrackPicker()
        self.track_picker.hide()
        ic.addWidget(self.track_picker)
        self.info_card.hide()
        root.addWidget(self.info_card)

        # --- options card
        opt_card, oc = card()
        seg = QFrame()
        seg.setObjectName('segment')
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(4, 4, 4, 4)
        sl.setSpacing(4)
        self.video_btn = QPushButton('Videó')
        self.audio_btn = QPushButton('Csak hang (zene)')
        self.mode_group = QButtonGroup(self)
        for b in (self.video_btn, self.audio_btn):
            b.setObjectName('seg')
            b.setCheckable(True)
            self.mode_group.addButton(b)
            sl.addWidget(b)
        self.video_btn.toggled.connect(self._mode_changed)
        top = QHBoxLayout()
        top.addWidget(seg)
        top.addStretch(1)
        oc.addLayout(top)

        self.panels = QStackedWidget()
        self.panels.addWidget(self._video_panel())
        self.panels.addWidget(self._audio_panel())
        oc.addWidget(self.panels)

        # playlist choice, shared by both modes
        self.playlist_chk = QCheckBox('Teljes lejátszási lista')
        self.playlist_chk.setToolTip('Bekapcsolva a lista összes eleme letöltődik, saját mappába, sorszámozva.\n'
                                     'Kikapcsolva csak a linkben szereplő egy videó / szám.')
        oc.addWidget(self.playlist_chk)
        self.track_picker.selection_changed.connect(self._update_dl_btn)
        self.playlist_chk.toggled.connect(self._update_picker)
        self.url.textChanged.connect(self._update_dl_btn)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet('color: transparent; border-top: 1px solid rgba(128,128,128,0.25);')
        oc.addWidget(line)
        dest = QHBoxLayout()
        dest.setSpacing(12)
        dest.addWidget(label('Mentés ide:', 'muted'))
        self.dest_lbl = QLabel(settings.output_dir)
        self.dest_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        dest.addWidget(self.dest_lbl, 1)
        browse = QPushButton('Tallózás…')
        browse.clicked.connect(self.browse)
        dest.addWidget(browse)
        self.dl_btn = QPushButton('Letöltés')
        self.dl_btn.setObjectName('primary')
        self.dl_btn.clicked.connect(self.start_download)
        dest.addWidget(self.dl_btn)
        oc.addLayout(dest)
        root.addWidget(opt_card)
        root.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page_scroll(inner))
        (self.audio_btn if settings.last_mode == 'audio' else self.video_btn).setChecked(True)
        self._mode_changed()

    # ---- panels
    def _video_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        self.vformat = combo([(f.label, k) for k, f in VIDEO_FORMATS.items()])
        select_data(self.vformat, self.settings.video_format)
        self.quality = QComboBox()
        self._fill_qualities([])
        self.fps = combo([('Legjobb', None), ('Max. 30 fps', 30)])
        grid.addWidget(field('Formátum', self.vformat), 0, 0)
        grid.addWidget(field('Minőség', self.quality), 0, 1)
        grid.addWidget(field('Képkocka', self.fps), 0, 2)
        lay.addLayout(grid)
        lay.addWidget(self._subtitle_row())
        chk = QHBoxLayout()
        chk.setSpacing(20)
        self.vthumb_chk = QCheckBox('Borítókép beágyazása')
        self.vthumb_chk.setChecked(self.settings.embed_thumbnail)
        chk.addWidget(self.vthumb_chk)
        chk.addStretch(1)
        lay.addLayout(chk)
        lay.addStretch(1)
        self.vformat.currentIndexChanged.connect(self._vformat_changed)
        self._vformat_changed()
        return w

    def _subtitle_row(self) -> QWidget:
        """US-31: how to save the subtitles (segment control) and which languages (chips), in one flowing row."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addWidget(label('Feliratok', 'fieldLabel'))
        self.subs_flow = FlowLayout(hspacing=10, vspacing=8)
        seg = QFrame()
        seg.setObjectName('segment')
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(4, 4, 4, 4)
        sl.setSpacing(4)
        self.subs_group = QButtonGroup(self)
        self.subs_btns: dict[str, QPushButton] = {}
        for text, key in SUB_MODES:
            b = QPushButton(text)
            b.setObjectName('segSmall')
            b.setCheckable(True)
            b.setProperty('subMode', key)
            self.subs_group.addButton(b)
            self.subs_btns[key] = b
            sl.addWidget(b)
        self.subs_seg = seg
        self.subs_flow.addWidget(seg)
        self.subs_hint = label('', 'muted')
        self.subs_flow.addWidget(self.subs_hint)
        v.addLayout(self.subs_flow)
        self.lang_chips: list[QPushButton] = []
        self.more_btn: QPushButton | None = None
        self._sub_langs: list[SubtitleLang] = []
        self._extra_actions = []
        self.subs_btns[sub_mode_key(self.settings.embed_subtitles, self.settings.subtitle_file)].setChecked(True)
        self.subs_group.buttonToggled.connect(self._subs_mode_changed)
        self._set_sub_langs(None)
        return w

    def _audio_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        self.aformat = combo([(f.label, k) for k, f in AUDIO_FORMATS.items()])
        select_data(self.aformat, self.settings.audio_format)
        self.bitrate = combo([(f'{b} kbps', b) for b in AUDIO_BITRATES])
        select_data(self.bitrate, self.settings.audio_bitrate)
        grid.addWidget(field('Hangformátum', self.aformat), 0, 0)
        grid.addWidget(field('Bitráta', self.bitrate), 0, 1)
        lay.addLayout(grid)
        self.aformat.currentIndexChanged.connect(self._aformat_changed)
        self._aformat_changed()

        meta_row = QHBoxLayout()
        meta_row.setSpacing(24)
        cover_col = QVBoxLayout()
        self.cover_lbl = QLabel('♫')
        self.cover_lbl.setObjectName('thumb')
        self.cover_lbl.setFixedSize(200, 200)
        self.cover_lbl.setAlignment(Qt.AlignCenter)
        cover_col.addWidget(self.cover_lbl)
        self.cover_note = label('Borító a forrásból', 'muted')
        cover_col.addWidget(self.cover_note)
        cover_col.addStretch(1)
        meta_row.addLayout(cover_col)
        right = QVBoxLayout()
        right.setSpacing(12)
        h = QHBoxLayout()
        h.addWidget(label('Metaadatok', 'h3'))
        h.addWidget(label('– automatikusan kitöltve, átírhatók', 'muted'))
        h.addStretch(1)
        right.addLayout(h)
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        self.tag_edits: dict[str, QLineEdit] = {}
        names = [('title', 'Cím'), ('artist', 'Előadó'), ('album', 'Album'), ('album_artist', 'Albumelőadó'),
                 ('year', 'Év'), ('genre', 'Műfaj'), ('track', 'Sorszám')]
        for i, (key, cap) in enumerate(names):
            e = QLineEdit()
            e.setPlaceholderText('automatikus')
            self.tag_edits[key] = e
            g.addWidget(field(cap, e), i // 2, i % 2)
        right.addLayout(g)
        meta_row.addLayout(right, 1)
        lay.addLayout(meta_row)

        chk = QGridLayout()
        self.acover_chk = QCheckBox('Borító beágyazása')
        self.acover_chk.setChecked(self.settings.embed_thumbnail)
        self.square_chk = QCheckBox('Négyzetes borító')
        self.square_chk.setChecked(self.settings.square_cover)
        self.savejpg_chk = QCheckBox('Borító külön JPG-ként')
        self.savejpg_chk.setChecked(self.settings.save_cover_jpg)
        self.split_chk = QCheckBox('„Előadó – Cím” szétválasztása')
        self.split_chk.setChecked(self.settings.split_artist_title)
        for i, c in enumerate((self.acover_chk, self.square_chk, self.savejpg_chk, self.split_chk)):
            chk.addWidget(c, 0, i)
        self.square_chk.toggled.connect(self._show_cover)
        lay.addLayout(chk)
        return w

    # ---- behaviour
    def mode(self) -> Mode:
        return Mode.AUDIO if self.audio_btn.isChecked() else Mode.VIDEO

    def _mode_changed(self, *_):
        idx = 1 if self.mode() is Mode.AUDIO else 0
        self.panels.setCurrentIndex(idx)
        # a QStackedWidget is as tall as its tallest page; let only the visible page count
        for i in range(self.panels.count()):
            pol = QSizePolicy.Preferred if i == idx else QSizePolicy.Ignored
            self.panels.widget(i).setSizePolicy(QSizePolicy.Preferred, pol)
        self.panels.adjustSize()

    def _vformat_changed(self, *_):
        vf = VIDEO_FORMATS[self.vformat.currentData()]
        for key in ('embed', 'both'):
            b = self.subs_btns[key]
            b.setEnabled(vf.embeds_subtitles)
            b.setToolTip('' if vf.embeds_subtitles else
                         'Ebbe a formátumba nem lehet feliratot ágyazni; a külön .srt fájl működik.')
        if not vf.embeds_subtitles and self.sub_mode() in ('embed', 'both'):
            self.subs_btns['file'].setChecked(True)
        self.vthumb_chk.setEnabled(vf.embeds_thumbnail)

    # ---- subtitles (US-31)
    def sub_mode(self) -> str:
        b = self.subs_group.checkedButton()
        return b.property('subMode') if b is not None else 'off'

    def _subs_mode_changed(self, *_):
        on = self.sub_mode() != 'off'
        for chip in self.lang_chips:
            chip.setEnabled(on)
        if self.more_btn is not None:
            self.more_btn.setEnabled(on)

    def _set_sub_langs(self, info: MediaInfo | None):
        """Language chips for the analysed video: the user's languages ticked, at most VISIBLE_LANGS shown."""
        for chip in self.lang_chips + ([self.more_btn] if self.more_btn is not None else []):
            self.subs_flow.removeWidget(chip)
            chip.deleteLater()
        self.lang_chips, self.more_btn, self._extra_actions = [], None, []
        langs = info.subtitles if info is not None and not info.is_playlist else []
        self._sub_langs = langs
        if info is None:
            hint = 'A nyelvet az elemzés után választhatod; addig a magyar és az angol, ha van.'
        elif info.is_playlist:
            hint = 'Lejátszási listánál a magyar és az angol felirat, ha van.'
        elif not langs:
            hint = 'Ehhez a videóhoz nincs felirat.'
        else:
            hint = ''
        self.subs_hint.setText(hint)
        self.subs_hint.setVisible(bool(hint))
        self.subs_seg.setEnabled(info is None or info.is_playlist or bool(langs))
        if not langs:
            return
        chosen = (default_choice(langs, self.settings.subtitle_langs) or default_choice(langs, SUBTITLE_LANGS)
                  or [langs[0].code])
        first = chosen + [lang.code for lang in langs if lang.code not in chosen]
        shown = set(first[:VISIBLE_LANGS])
        on = self.sub_mode() != 'off'
        extra = []
        for lang in langs:
            if lang.code not in shown:
                extra.append(lang)
                continue
            chip = QPushButton()
            chip.setObjectName('langChip')
            chip.setCheckable(True)
            chip.setProperty('lang', lang.code)
            chip.setProperty('caption', lang.label)
            chip.setToolTip(lang.code)
            chip.toggled.connect(lambda checked, c=chip: self._chip_text(c))
            chip.setChecked(lang.code in chosen)
            self._chip_text(chip)
            chip.setEnabled(on)
            self.lang_chips.append(chip)
            self.subs_flow.addWidget(chip)
        if extra:
            self.more_btn = QPushButton()
            self.more_btn.setObjectName('langMore')
            menu = QMenu(self.more_btn)
            for lang in extra:
                act = menu.addAction(lang.label)
                act.setCheckable(True)
                act.setData(lang.code)
                act.toggled.connect(self._more_text)
                self._extra_actions.append(act)
            self.more_btn.setMenu(menu)
            self.more_btn.setEnabled(on)
            self._more_text()
            self.subs_flow.addWidget(self.more_btn)

    @staticmethod
    def _chip_text(chip: QPushButton) -> None:
        chip.setText(('✓ ' if chip.isChecked() else '') + chip.property('caption'))

    def _more_text(self, *_):
        if self.more_btn is None:
            return
        n = len(self._extra_actions)
        picked = sum(a.isChecked() for a in self._extra_actions)
        self.more_btn.setText(f'+{n} további' + (f' ({picked} kijelölve)' if picked else ''))

    def chosen_langs(self) -> list[str]:
        """Ticked languages in the order the site lists them (hu and en first)."""
        ticked = {c.property('lang') for c in self.lang_chips if c.isChecked()}
        ticked |= {a.data() for a in self._extra_actions if a.isChecked()}
        return [lang.code for lang in self._sub_langs if lang.code in ticked]

    def _info_applies(self) -> bool:
        return self.info is not None and self.url.text().strip() in (self._analyzed_url, self.info.url)

    def subtitle_choice(self) -> tuple[bool, bool, list[str]]:
        """(embed, separate file, languages) for the request. An analysed video without subtitles, or with
        every language unticked, gets none; before analysis or for a playlist: hu + en if there are any."""
        embed, file = SUB_FLAGS[self.sub_mode()]
        embed = embed and VIDEO_FORMATS[self.vformat.currentData()].embeds_subtitles
        if not (embed or file):
            return False, False, []
        if not self._info_applies() or self.info.is_playlist:
            return embed, file, []
        langs = self.chosen_langs()
        if not langs:
            return False, False, []
        return embed, file, langs

    # ---- clipboard (US-30)
    def check_clipboard(self, text: str | None = None) -> None:
        """Offer the link on the clipboard (called when the window becomes active)."""
        if not self.settings.clipboard_links:
            self.clip_bar.hide()
            return
        if text is None:
            text = QGuiApplication.clipboard().text()
        url = self.clipboard.check(text, self.url.text())
        if url:
            self.clip_bar.offer(url)

    def _use_clipboard_link(self, url: str):
        self.clip_bar.hide()
        self.url.setText(url)
        self.analyze()

    def _hide_clip_bar_if_used(self, text: str):
        if self.clip_bar.isVisible() and text.strip() == self.clip_bar.url:
            self.clip_bar.hide()

    def _aformat_changed(self, *_):
        self.bitrate.setEnabled(not AUDIO_FORMATS[self.aformat.currentData()].lossless)

    def _fill_qualities(self, heights: list[int]):
        keep = self.quality.currentData() if self.quality.count() else self.settings.max_height
        self.quality.clear()
        for text, h in qualities_for(heights):
            self.quality.addItem(text, h)
        select_data(self.quality, keep)

    def paste(self):
        text = QGuiApplication.clipboard().text().strip()
        if text:
            self.url.setText(text)
            self.analyze()

    def browse(self):
        d = QFileDialog.getExistingDirectory(self, 'Mentési mappa', self.dest_lbl.text())
        if d:
            self.dest_lbl.setText(d)
            self.settings.output_dir = d

    def analyze(self):
        url = self.url.text().strip()
        if not url:
            self.status.setText('Adj meg egy linket.')
            return
        self.status.setText('Elemzés…')
        self.analyze_btn.setEnabled(False)
        self._analyzed_url = url
        job = Job(lambda: analyze(self.engine, url, True, self.settings.cookies_browser))
        job.signals.done.connect(self._analyzed)
        job.signals.failed.connect(self._analyze_failed)
        self._jobs.append(job)
        self.pool.start(job)

    def _analyze_failed(self, msg: str):
        self.analyze_btn.setEnabled(True)
        self.status.setText(msg)
        self.info = None
        self.info_card.hide()
        self._update_picker()

    def _analyzed(self, result):
        self.analyze_btn.setEnabled(True)
        self.status.setText('')
        self.set_info(*result)

    def set_info(self, info: MediaInfo, thumb: bytes | None = None):
        """Fill the info card, quality list, playlist choice and the tag fields."""
        self.info = info
        self._cover = thumb
        self.site_chip.setText(site_name(info.site))
        if info.is_playlist:
            self.best_chip.setText(f'Lejátszási lista · {info.entry_count} elem')
        elif info.heights:
            fps = f' · {int(info.max_fps)} fps' if info.max_fps else ''
            self.best_chip.setText(f'Legjobb elérhető: {info.heights[0]}p{fps}')
        else:
            self.best_chip.setText('Csak hang' if not info.has_video else 'Felbontás ismeretlen')
        self.title_lbl.setText(info.title)
        parts = [p for p in (info.artist or info.uploader, self._date(info.upload_date), info.duration_text) if p]
        self.sub_lbl.setText(' · '.join(parts))
        self.track_picker.set_entries(info.entries if info.is_playlist else [])
        self.playlist_chk.setChecked(info.is_playlist)
        self.playlist_chk.setText(f'Teljes lejátszási lista ({info.entry_count} elem)' if info.is_playlist
                                  else 'Teljes lejátszási lista')
        self._update_picker()
        self._fill_qualities(info.heights)
        self._set_sub_langs(info)
        self.subs_chip.setText(subtitle_summary(info.subtitles))
        self.subs_chip.setToolTip(', '.join(lang.label for lang in info.subtitles))
        self.subs_chip.setVisible(bool(info.subtitles))
        if not info.has_video:
            self.audio_btn.setChecked(True)
        for e in self.tag_edits.values():
            e.clear()
        self._show_thumb()
        self._show_cover()
        self.info_card.show()

    @staticmethod
    def _date(d: str) -> str:
        return f'{d[:4]}. {d[4:6]}. {d[6:8]}.' if len(d) == 8 and d.isdigit() else ''

    def _show_thumb(self):
        if self._cover:
            img = QImage.fromData(self._cover)
            if not img.isNull():
                self.thumb.setPixmap(QPixmap.fromImage(img).scaled(
                    QSize(240, 135), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
                return
        self.thumb.setPixmap(QPixmap())
        self.thumb.setText('▶')

    def _show_cover(self, *_):
        if self._cover:
            try:
                data = prepare_cover(self._cover, square=self.square_chk.isChecked(), max_size=400)
                img = QImage.fromData(data)
                self.cover_lbl.setPixmap(QPixmap.fromImage(img).scaled(
                    QSize(200, 200), Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.cover_note.setText('Borító a forrásból' + (' · 1:1 vágva' if self.square_chk.isChecked() else ''))
                return
            except Exception:
                pass
        self.cover_lbl.setPixmap(QPixmap())
        self.cover_lbl.setText('♫')
        self.cover_note.setText('Nincs borító')

    def _picker_active(self) -> bool:
        """The song list is shown and applies: an analysed playlist, list download on, same link."""
        return (self.info is not None and self.info.is_playlist and self.playlist_chk.isChecked()
                and self.track_picker.total() > 0
                and self.url.text().strip() in (self._analyzed_url, self.info.url))

    def _update_picker(self, *_):
        self.track_picker.setVisible(self.info is not None and self.info.is_playlist
                                     and self.playlist_chk.isChecked() and self.track_picker.total() > 0)
        self._update_dl_btn()

    def _update_dl_btn(self, *_):
        none_picked = self._picker_active() and not self.track_picker.selected_indices()
        self.dl_btn.setEnabled(not none_picked)
        self.dl_btn.setToolTip('Jelölj ki legalább egy elemet a listából.' if none_picked else '')

    def build_request(self) -> DownloadRequest:
        s = self.settings
        mode = self.mode()
        req = DownloadRequest(
            url=self.url.text().strip(), output_dir=self.dest_lbl.text(), mode=mode,
            video_format=self.vformat.currentData(), max_height=self.quality.currentData(),
            max_fps=self.fps.currentData(), audio_format=self.aformat.currentData(),
            audio_bitrate=self.bitrate.currentData(), filename_template=s.filename_template,
            playlist=self.playlist_chk.isChecked(),
            embed_thumbnail=(self.acover_chk if mode is Mode.AUDIO else self.vthumb_chk).isChecked(),
            square_cover=self.square_chk.isChecked(), save_cover_jpg=self.savejpg_chk.isChecked(),
            split_artist_title=self.split_chk.isChecked(),
            retries=s.retries, concurrent_fragments=s.concurrent_fragments,
            cookies_browser=s.cookies_browser or None,
        )
        if mode is Mode.VIDEO:
            req.embed_subtitles, req.subtitle_file, req.subtitle_langs = self.subtitle_choice()
        if req.playlist and self._picker_active() and not self.track_picker.all_selected():
            req.playlist_items = self.track_picker.selected_indices()
        if mode is Mode.AUDIO and not req.playlist:
            req.tag_overrides = {k: e.text() for k, e in self.tag_edits.items() if e.text().strip()}
        elif mode is Mode.AUDIO:
            # with a whole playlist only album-wide fields make sense
            req.tag_overrides = {k: self.tag_edits[k].text() for k in ('album', 'album_artist', 'year', 'genre')
                                 if self.tag_edits[k].text().strip()}
        return req

    def start_download(self):
        req = self.build_request()
        if not req.url:
            self.status.setText('Adj meg egy linket.')
            return
        s = self.settings
        s.last_mode = req.mode.value
        s.video_format, s.max_height = req.video_format, req.max_height
        s.audio_format, s.audio_bitrate = req.audio_format, req.audio_bitrate
        s.output_dir = req.output_dir
        if req.mode is Mode.VIDEO:
            # the subtitle choice is remembered: the way of saving, and the languages if some were ticked
            s.embed_subtitles, s.subtitle_file = SUB_FLAGS[self.sub_mode()]
            if req.subtitle_langs:
                s.subtitle_langs = list(req.subtitle_langs)
        same = self.info is not None and req.url in (self._analyzed_url, self.info.url)
        title = self.info.title if same else req.url
        if req.playlist_items:
            title = f'{title} ({len(req.playlist_items)} / {self.track_picker.total()} elem)'
        self.download_requested.emit(req, title)
        self.status.setText('Hozzáadva a sorhoz.')


# ===================================================================== Sor
def describe_format(req: DownloadRequest) -> str:
    if req.mode is Mode.AUDIO:
        af = AUDIO_FORMATS[req.audio_format]
        return af.key.upper() if af.lossless else f'{af.key.upper()} · {req.audio_bitrate} kbps'
    q = f'{req.max_height}p' if req.max_height else 'Legjobb'
    subs = ' · felirat' if req.embed_subtitles or req.subtitle_file else ''
    return f'{req.video_format.upper()} · {q}{subs}'


def fmt_speed(b: float | None) -> str:
    return f'{b / 1048576:.1f} MB/s'.replace('.', ',') if b else ''


def fmt_eta(s: int | None) -> str:
    if s is None:
        return ''
    m, sec = divmod(int(s), 60)
    return f'{m}:{sec:02d}'


class QueuePage(QWidget):
    cancel_requested = Signal(int)
    retry_requested = Signal(int)     # US-43: "Újra" on a failed or cancelled row
    clear_requested = Signal()

    COLS = ['Cím', 'Formátum', 'Haladás', 'Sebesség', 'Hátra', 'Művelet']

    def __init__(self):
        super().__init__()
        self.rows: dict[int, int] = {}
        self.tasks: dict[int, Task] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(20)
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label('Letöltési sor', 'h1'))
        self.summary = label('A sor üres.', 'muted')
        col.addWidget(self.summary)
        head.addLayout(col, 1)
        self.clear_btn = QPushButton('Befejezettek törlése')
        self.clear_btn.clicked.connect(self.clear_requested)
        head.addWidget(self.clear_btn, 0, Qt.AlignBottom)
        root.addLayout(head)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for i, w in ((1, 150), (2, 200), (3, 100), (4, 70), (5, 110)):
            hh.setSectionResizeMode(i, QHeaderView.Fixed)
            self.table.setColumnWidth(i, w)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        root.addWidget(self.table, 1)

    def update_task(self, task: Task) -> None:
        self.tasks[task.id] = task
        row = self.rows.get(task.id)
        if row is None:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setRowHeight(row, 58)
            self.rows[task.id] = row
            title = QWidget()
            tl = QVBoxLayout(title)
            tl.setContentsMargins(10, 4, 6, 4)
            tl.setSpacing(2)
            t = label('', 'h3')
            t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            sub = label('', 'muted')
            sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            tl.addWidget(t)
            tl.addWidget(sub)
            self.table.setCellWidget(row, 0, title)
            for c in (1, 3, 4):
                w = label('')
                w.setContentsMargins(8, 0, 4, 0)
                self.table.setCellWidget(row, c, w)
            pw = QWidget()
            pl = QHBoxLayout(pw)
            pl.setContentsMargins(8, 0, 8, 0)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            pct = label('')
            pct.setFixedWidth(44)
            pl.addWidget(bar, 1)
            pl.addWidget(pct)
            self.table.setCellWidget(row, 2, pw)
            bw = QWidget()
            bl = QHBoxLayout(bw)
            bl.setContentsMargins(6, 0, 6, 0)
            btn = QPushButton('Mégse')
            btn.setObjectName('danger')
            btn.clicked.connect(lambda _=False, tid=task.id: self._action(tid))
            bl.addWidget(btn)
            self.table.setCellWidget(row, 5, bw)
        self._render(task, row)
        self._summary()

    def _render(self, task: Task, row: int) -> None:
        title_w = self.table.cellWidget(row, 0)
        t, sub = title_w.findChildren(QLabel)
        name = task.title
        if task.request.playlist and task.playlist_count:
            name = f'{task.title} · {task.playlist_index or 0}/{task.playlist_count}'
        t.setText(name)
        t.setToolTip(task.title)
        if task.status is Status.ERROR:
            sub.setText(f'Hiba: {task.error}')      # the reason matters more than the URL here
        else:
            # status first, so it shows even when the row is narrow (US-43: the automatic retry too)
            state = 'Újrapróbálás…' if task.retry and not task.finished else task.status.value
            sub.setText(f'{state} · {task.request.url[:60]}')
        sub.setObjectName('errorText' if task.status is Status.ERROR else 'muted')
        sub.setToolTip(task.error or '')
        sub.style().unpolish(sub)
        sub.style().polish(sub)
        self.table.cellWidget(row, 1).setText(describe_format(task.request))
        pw = self.table.cellWidget(row, 2)
        bar = pw.findChild(QProgressBar)
        pct = pw.findChild(QLabel)
        bar.setValue(int(task.percent * 10))
        state = {Status.DONE: 'done', Status.PROCESSING: 'proc', Status.ERROR: 'err'}.get(task.status, '')
        if bar.property('state') != state:
            bar.setProperty('state', state)
            bar.style().unpolish(bar)
            bar.style().polish(bar)
        pct.setText(f'{task.percent:.0f}%')
        active = task.status is Status.DOWNLOADING
        self.table.cellWidget(row, 3).setText(fmt_speed(task.speed) if active else '')
        self.table.cellWidget(row, 4).setText(fmt_eta(task.eta) if active else '')
        btn = self.table.cellWidget(row, 5).findChild(QPushButton)
        text, kind, tip = {
            Status.DONE: ('Mappa', 'small', 'A letöltött fájl mappájának megnyitása'),
            Status.ERROR: ('Újra', 'small', 'Újraindítás ugyanazokkal a beállításokkal'),
            Status.CANCELLED: ('Újra', 'small', 'Újraindítás ugyanazokkal a beállításokkal'),
        }.get(task.status, ('Mégse', 'danger', 'A letöltés megszakítása'))
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setObjectName(kind)
        btn.setEnabled(True)
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _action(self, tid: int) -> None:
        task = self.tasks.get(tid)
        if not task:
            return
        if task.status is Status.DONE:
            open_folder(task.files[0] if task.files else task.request.output_dir)
        elif task.status in (Status.ERROR, Status.CANCELLED):
            self.retry_requested.emit(tid)
        else:
            self.cancel_requested.emit(tid)

    def _summary(self) -> None:
        ts = list(self.tasks.values())
        active = sum(1 for t in ts if not t.finished)
        done = sum(1 for t in ts if t.status is Status.DONE)
        err = sum(1 for t in ts if t.status is Status.ERROR)
        self.summary.setText(f'{active} aktív · {done} kész' + (f' · {err} hibás' if err else '')
                             if ts else 'A sor üres.')

    def active_count(self) -> int:
        return sum(1 for t in self.tasks.values() if not t.finished)

    def rebuild(self, tasks: list[Task]) -> None:
        self.table.setRowCount(0)
        self.rows.clear()
        self.tasks.clear()
        for t in tasks:
            self.update_task(t)
        self._summary()


# ===================================================================== Előzmények
class HistoryPage(QWidget):
    COLS = ['Cím', 'Forrás', 'Formátum', 'Méret', 'Dátum', 'Művelet']

    def __init__(self, history: History):
        super().__init__()
        self.history = history
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(20)
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label('Előzmények', 'h1'))
        col.addWidget(label('A befejezett letöltések listája, a legújabb elöl.', 'muted'))
        head.addLayout(col, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Keresés cím vagy forrás szerint')
        self.search.setAccessibleName('Keresés')
        self.search.setFixedWidth(300)
        self.search.textChanged.connect(self.refresh)
        head.addWidget(self.search, 0, Qt.AlignBottom)
        clear = QPushButton('Lista törlése')
        clear.clicked.connect(self._clear)
        head.addWidget(clear, 0, Qt.AlignBottom)
        root.addLayout(head)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for i, w in ((1, 120), (2, 140), (3, 90), (4, 150), (5, 110)):
            hh.setSectionResizeMode(i, QHeaderView.Fixed)
            self.table.setColumnWidth(i, w)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        root.addWidget(self.table, 1)
        self.empty = label('Még nincs befejezett letöltés.', 'muted')
        root.addWidget(self.empty)
        self.refresh()

    def refresh(self, *_):
        items = self.history.search(self.search.text())
        self.table.setRowCount(0)
        for it in items:
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setRowHeight(r, 50)
            when = dt.datetime.fromtimestamp(it.get('time', 0)).strftime('%Y.%m.%d. %H:%M')
            for c, text in enumerate((it.get('title', ''), it.get('site', ''), it.get('format', ''),
                                      human_size(it.get('size', 0)), when)):
                lb = label(text, 'h3' if c == 0 else '')
                lb.setContentsMargins(10 if c == 0 else 8, 0, 4, 0)
                lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                lb.setToolTip(text)
                self.table.setCellWidget(r, c, lb)
            bw = QWidget()
            bl = QHBoxLayout(bw)
            bl.setContentsMargins(6, 0, 6, 0)
            btn = QPushButton('Mappa')
            btn.setObjectName('small')
            files = it.get('files') or []
            btn.setEnabled(bool(files))
            btn.clicked.connect(lambda _=False, f=files: open_folder(f[0]))
            bl.addWidget(btn)
            self.table.setCellWidget(r, 5, bw)
        self.empty.setVisible(not items)

    def _clear(self):
        self.history.clear()
        self.refresh()


# ===================================================================== Beállítások
class SettingsPage(QWidget):
    saved = Signal()
    update_requested = Signal()
    check_requested = Signal()
    theme_changed = Signal(str)   # chosen in the Téma list, applied at once

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(20)
        root.addWidget(label('Beállítások', 'h1'))

        c1, l1 = card()
        l1.addWidget(label('Általános', 'h3'))
        g = QGridLayout()
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(12)
        self.out_dir = QLineEdit(settings.output_dir)
        self.template = QLineEdit(settings.filename_template)
        self.template.setToolTip('yt-dlp sablon, pl. %(artist,uploader)s - %(title)s')
        self.parallel = combo([(str(i), i) for i in range(1, 6)])
        select_data(self.parallel, settings.max_parallel)
        self.theme = combo(list(THEMES))
        select_data(self.theme, settings.theme)
        self.theme.setToolTip('Az OLED fekete téma valódi fekete hátteret használ: OLED-kijelzőn kíméli az '
                              'akkumulátort, sötét szobában pedig kevésbé világít.')
        self.theme.currentIndexChanged.connect(lambda _=0: self.theme_changed.emit(self.theme.currentData()))
        g.addWidget(field('Alapértelmezett mappa', self.out_dir), 0, 0)
        g.addWidget(field('Fájlnév-sablon', self.template), 0, 1)
        g.addWidget(field('Egyszerre futó letöltések', self.parallel), 1, 0)
        g.addWidget(field('Téma', self.theme), 1, 1)
        l1.addLayout(g)
        root.addWidget(c1)

        cn, ln = card()
        ln.addWidget(label('Értesítések és vágólap', 'h3'))
        self.updates_chk = QCheckBox('Új BlokiMusic-verzió keresése induláskor (naponta egyszer, a GitHubról)')
        self.updates_chk.setChecked(settings.check_updates)
        self.clipboard_chk = QCheckBox('A vágólapon lévő link felajánlása, amikor az ablakra váltasz')
        self.clipboard_chk.setChecked(settings.clipboard_links)
        ln.addWidget(self.updates_chk)
        ln.addWidget(self.clipboard_chk)
        privacy = label('A vágólap tartalmát csak a BlokiMusic nézi meg, semmi nem megy belőle tovább.', 'muted', True)
        privacy.setContentsMargins(28, 0, 0, 0)
        ln.addWidget(privacy)
        root.addWidget(cn)

        c2, l2 = card()
        l2.addWidget(label('Stabilitás', 'h3'))
        g2 = QGridLayout()
        g2.setHorizontalSpacing(16)
        self.retries = QSpinBox()
        self.retries.setRange(0, 50)
        self.retries.setValue(settings.retries)
        self.fragments = QSpinBox()
        self.fragments.setRange(1, 16)
        self.fragments.setValue(settings.concurrent_fragments)
        self.cookies = combo([('Nincs', ''), ('Chrome', 'chrome'), ('Edge', 'edge'), ('Firefox', 'firefox'),
                              ('Brave', 'brave'), ('Opera', 'opera')])
        select_data(self.cookies, settings.cookies_browser)
        self.cookies.setToolTip('Korhatáros vagy bejelentkezéshez kötött tartalomhoz: a böngésződ sütijeit használja.')
        g2.addWidget(field('Újrapróbálkozások', self.retries), 0, 0)
        g2.addWidget(field('Párhuzamos darabok', self.fragments), 0, 1)
        g2.addWidget(field('Sütik böngészőből', self.cookies), 0, 2)
        l2.addLayout(g2)
        root.addWidget(c2)

        c3, l3 = card()
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label('Letöltőmotor', 'h3'))
        self.engine_lbl = label('', 'muted', True)
        col.addWidget(self.engine_lbl)
        row.addLayout(col, 1)
        self.check_btn = QPushButton('Rendszerellenőrzés')
        self.check_btn.setToolTip('Megnyitja a beállító varázslót: ellenőrzés és FFmpeg-letöltés.')
        self.check_btn.clicked.connect(self.check_requested)
        row.addWidget(self.check_btn)
        self.update_btn = QPushButton('Motor frissítése')
        self.update_btn.clicked.connect(self.update_requested)
        row.addWidget(self.update_btn)
        self.save_btn = QPushButton('Mentés')
        self.save_btn.setObjectName('primary')
        self.save_btn.clicked.connect(self.save)
        row.addWidget(self.save_btn)
        l3.addLayout(row)
        root.addWidget(c3)
        self.note = label('', 'muted')
        root.addWidget(self.note)
        root.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page_scroll(inner))

    def set_engine_text(self, text: str) -> None:
        self.engine_lbl.setText(text)

    def save(self):
        s = self.settings
        s.output_dir = self.out_dir.text().strip() or s.output_dir
        s.filename_template = self.template.text().strip() or '%(title)s'
        s.max_parallel = self.parallel.currentData()
        s.theme = self.theme.currentData()
        s.retries = self.retries.value()
        s.concurrent_fragments = self.fragments.value()
        s.cookies_browser = self.cookies.currentData()
        s.check_updates = self.updates_chk.isChecked()
        s.clipboard_links = self.clipboard_chk.isChecked()
        self.note.setText('Beállítások mentve.')
        self.saved.emit()
