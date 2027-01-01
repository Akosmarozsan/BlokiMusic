"""The four pages of the main window, laid out after the approved designs."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPushButton, QScrollArea, QSizePolicy, QSpinBox,
                               QVBoxLayout, QWidget)

from ..core.engine import Engine
from ..core.formats import video_note
from ..core.info import suggested_tags
from ..core.lang import LANGUAGES, current, day, subtitle_preference, tr, tr_parts, tr_title
from ..core.links import ClipboardOffer, all_links, short_link
from ..core.lists import KnownLists
from ..core.models import AudioSource, DownloadRequest, LeftOut, MediaInfo, Mode, PlaylistEntry
from ..core.pace import TOP, YOUTUBE
from ..core.presets import AUDIO_BITRATES, AUDIO_FORMATS, VIDEO_FORMATS, nearest_quality, qualities_for
from ..core.quality import quality_note
from ..core.queue import MAX_PARALLEL
from ..core.settings import History, Settings, human_size
from ..core.sites import site_name
from ..core.spotify import is_spotify
from ..core.subtitles import SubtitleLang, default_choice
from ..core.system import store_app
from ..core.tagger import prepare_cover
from .error_dialog import LOG_TIP, ErrorDialog, open_log
from .flow_layout import FlowLayout
from .left_out_dialog import LeftOutDialog
from .notices import ClipboardBar, SpotifyBar, UndoBar
from .queue_page import QueuePage  # noqa: F401  (the main window takes it from here)
from .tag_fields import TagFields
from .theme import THEMES
from .track_picker import TrackPicker
from .widgets import (Panels, SegmentButton, StatusLabel, empty_note, field, fill_row, fit_columns, guard_from_wheel, label, open_folder,
                      plain_table, restyle, when_text)
from .workers import Job, analyze

# subtitle choice on the video panel: (button text, key); key -> (embed into the video, separate file)
SUB_MODES = (('Nincs', 'off'), ('A videóba', 'embed'), ('Külön .srt fájl', 'file'), ('Mindkettő', 'both'))
SUB_FLAGS = {'off': (False, False), 'embed': (True, False), 'file': (False, True), 'both': (True, True)}
THUMB = QSize(240, 135)
COVER = QSize(200, 200)
VISIBLE_LANGS = 4      # language chips shown at once; the rest are in the '+N további' menu


def sub_mode_key(embed: bool, file: bool) -> str:
    return next(k for k, flags in SUB_FLAGS.items() if flags == (bool(embed), bool(file)))


def subtitle_summary(langs: list[SubtitleLang], shown: int = 4) -> str:
    """Info card chip: 'Felirat: magyar, angol, német, francia +3'."""
    names = ', '.join(lang.label for lang in langs[:shown])
    more = f' +{len(langs) - shown}' if len(langs) > shown else ''
    return tr('Felirat: {languages}', languages=names + more)


def card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName('card')
    lay = QVBoxLayout(f)
    lay.setContentsMargins(24, 22, 24, 22)
    lay.setSpacing(16)
    return f, lay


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
    guard_from_wheel(inner)
    return sa


def source_note(info: MediaInfo) -> str:
    """What was found for a link that has no sound of its own; '' for all other links."""
    if info.sound_from and not info.is_playlist:
        return tr('Megegyező felvétel a {site}-ról.', site=info.sound_from)
    if info.missing:
        return tr('A {site} ebből a listából csak {n} dalt mutat meg, a többi {missing} kimarad.',
                  site=info.site, n=info.entry_count, missing=info.missing)
    if info.preview:
        return tr('Csak előzetes: a {site} ebből a dalból kb. 30 másodpercet ad ki, a teljes dal előfizetéshez kötött.',
                  site=site_name(info.site))
    return ''


# ===================================================================== Letöltés
class DownloadPage(QWidget):
    download_requested = Signal(object, str)   # DownloadRequest, title

    def __init__(self, settings: Settings, engine: Engine, pool: QThreadPool, lists: KnownLists):
        super().__init__()
        self.settings, self.engine, self.pool, self.lists = settings, engine, pool, lists
        self.info: MediaInfo | None = None
        self.links: list[str] = []          # US-70: what the field holds, when it is more than one link
        self._offered: list[int] = []       # US-71: the items of the list that the program ticked
        self._analyzed_url = ''             # the link `info` belongs to
        self._asked_url = ''                # the link of the newest analysis
        self._link = ''
        self._detail = ''                   # the raw text behind the error in the status line
        self._cover: bytes | None = None
        self._jobs: list[Job] = []

        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(40, 32, 40, 24)
        root.setSpacing(20)
        root.addWidget(label(tr('Letöltés'), 'h1'))
        root.addWidget(label(tr('Illessz be egy linket YouTube-ról, Spotifyról, SoundCloudról vagy bármely más '
                                'támogatott oldalról: videót, zenét, teljes lejátszási listát, vagy egyszerre több linket is.'), 'muted', True))

        # --- URL row
        row = QHBoxLayout()
        row.setSpacing(10)
        self.url = QLineEdit()
        self.url.setObjectName('urlEdit')
        self.url.setMaxLength(1_000_000)    # Qt would cut a long list of links in two
        self.url.setPlaceholderText('https://…')
        self.url.setAccessibleName('Link')
        self.url.returnPressed.connect(self.analyze)
        self.paste_btn = QPushButton(tr('Beillesztés'))
        self.paste_btn.clicked.connect(self.paste)
        self.analyze_btn = QPushButton(tr('Elemzés'))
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
        self.spotify_bar = SpotifyBar()
        root.addWidget(self.spotify_bar)
        self.status = StatusLabel()
        self.detail_btn = QPushButton(tr('Részletek'))
        self.detail_btn.setObjectName('small')
        self.detail_btn.setToolTip(tr('Az eredeti hibaüzenet és a napló'))
        self.detail_btn.clicked.connect(self.show_details)
        self.detail_btn.hide()
        sr = QHBoxLayout()
        sr.setSpacing(16)
        sr.addWidget(self.status, 1)
        sr.addWidget(self.detail_btn, 0, Qt.AlignTop)
        root.addLayout(sr)

        # --- info card
        self.info_card, ic = card()
        ih = QHBoxLayout()
        ih.setSpacing(20)
        self.thumb = QLabel('▶')
        self.thumb.setObjectName('thumb')
        self.thumb.setFixedSize(THUMB)
        self.thumb.setAlignment(Qt.AlignCenter)
        ih.addWidget(self.thumb, 0, Qt.AlignTop)
        meta = QVBoxLayout()
        meta.setSpacing(8)
        chips = FlowLayout(hspacing=6, vspacing=6)      # two lines in a narrow window
        self.site_chip = label('', 'siteChip')
        self.best_chip = label('', 'chip')
        self.subs_chip = label('', 'chip')
        self.subs_chip.hide()
        chips.addWidget(self.site_chip)
        chips.addWidget(self.best_chip)
        chips.addWidget(self.subs_chip)
        meta.addLayout(chips)
        self.title_lbl = label('', 'h2', True)
        self.sub_lbl = label('', 'muted', True)
        meta.addWidget(self.title_lbl)
        meta.addWidget(self.sub_lbl)
        # US-66: where the sound of a Spotify link comes from, and what Spotify does not show of a list
        self.source_lbl = label('', 'muted', True)
        self.source_lbl.hide()
        self.source_btn = QPushButton(tr('A megtalált felvétel megnyitása'))
        self.source_btn.setObjectName('link')
        self.source_btn.setCursor(Qt.PointingHandCursor)
        self.source_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.info.url)))
        self.source_btn.hide()
        self.new_lbl = label('', 'h3', True)     # US-71: what is new in a list that was downloaded earlier
        self.new_lbl.hide()
        meta.addWidget(self.new_lbl)
        meta.addWidget(self.source_lbl)
        meta.addWidget(self.source_btn, 0, Qt.AlignLeft)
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
        self.video_btn = SegmentButton(tr('Videó'), 'seg')
        self.audio_btn = SegmentButton(tr('Csak hang (zene)'), 'seg')
        self.mode_group = QButtonGroup(self)
        for b in (self.video_btn, self.audio_btn):
            self.mode_group.addButton(b)
            sl.addWidget(b)
        self.video_btn.toggled.connect(self._mode_changed)
        top = QHBoxLayout()
        top.addWidget(seg)
        top.addStretch(1)
        oc.addLayout(top)

        self.panels = Panels(self._video_panel(), self._audio_panel())
        oc.addWidget(self.panels)

        # playlist choice, shared by both modes
        self.playlist_chk = QCheckBox(tr('Teljes lejátszási lista'))
        self.playlist_chk.setToolTip(tr('Bekapcsolva a lista összes eleme letöltődik, saját mappába, sorszámozva.\n'
                                        'Kikapcsolva csak a linkben szereplő egy videó / szám.'))
        oc.addWidget(self.playlist_chk)
        self.track_picker.selection_changed.connect(self._update_dl_btn)
        self.playlist_chk.toggled.connect(self._update_picker)
        self.playlist_chk.toggled.connect(self._fill_tags)
        self.url.textChanged.connect(self._update_dl_btn)
        self.url.textChanged.connect(self._link_changed)
        self.url.textChanged.connect(self._update_note)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet('color: transparent; border-top: 1px solid rgba(128,128,128,0.25);')
        oc.addWidget(line)
        dest = QHBoxLayout()
        dest.setSpacing(12)
        dest.addWidget(label(tr('Mentés ide:'), 'muted'))
        self.dest_lbl = QLabel(settings.output_dir)
        self.dest_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        dest.addWidget(self.dest_lbl, 1)
        browse = QPushButton(tr('Tallózás…'))
        browse.clicked.connect(self.browse)
        dest.addWidget(browse)
        self.dl_btn = QPushButton(tr('Letöltés'))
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
        self.vformat = combo([(tr(f.label), k) for k, f in VIDEO_FORMATS.items()])
        select_data(self.vformat, self.settings.video_format)
        self.quality = QComboBox()
        self._wanted_height = self.settings.max_height      # what the user chose; a smaller video does not change it
        self._fill_qualities([])
        self.quality.currentIndexChanged.connect(self._quality_chosen)
        self.fps = combo([(tr('Legjobb'), None), (tr('Max. 30 fps'), 30)])
        grid.addWidget(field(tr('Formátum'), self.vformat), 0, 0)
        grid.addWidget(field(tr('Minőség'), self.quality), 0, 1)
        grid.addWidget(field(tr('Képkocka'), self.fps), 0, 2)
        lay.addLayout(grid)
        self.video_note = QFrame()
        self.video_note.setObjectName('videoNote')
        nl = QVBoxLayout(self.video_note)
        nl.setContentsMargins(16, 12, 16, 12)
        nl.setSpacing(8)
        self.note_lbl = label('', 'bannerText', True)
        self.h264_chk = QCheckBox(tr('Átkódolás H.264-re: mindenhol lejátszható lesz, de hosszú videónál sokáig tart'))
        nl.addWidget(self.note_lbl)
        nl.addWidget(self.h264_chk)
        self.video_note.hide()
        lay.addWidget(self.video_note)
        for c in (self.vformat, self.quality, self.fps):
            c.currentIndexChanged.connect(self._update_note)
        lay.addWidget(self._subtitle_row())
        chk = QHBoxLayout()
        chk.setSpacing(20)
        self.vthumb_chk = QCheckBox(tr('Borítókép beágyazása'))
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
        v.addWidget(label(tr('Feliratok'), 'fieldLabel'))
        self.subs_flow = FlowLayout(hspacing=10, vspacing=8)
        seg = QFrame()
        seg.setObjectName('segment')
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(4, 4, 4, 4)
        sl.setSpacing(4)
        self.subs_group = QButtonGroup(self)
        self.subs_btns: dict[str, QPushButton] = {}
        for text, key in SUB_MODES:
            b = SegmentButton(tr(text), 'segSmall')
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
        self.aformat = combo([(tr(f.label), k) for k, f in AUDIO_FORMATS.items()])
        select_data(self.aformat, self.settings.audio_format)
        self.bitrate = combo([(f'{b} kbps', b) for b in AUDIO_BITRATES])
        select_data(self.bitrate, self.settings.audio_bitrate)
        grid.addWidget(field(tr('Hangformátum'), self.aformat), 0, 0)
        grid.addWidget(field(tr('Bitráta'), self.bitrate), 0, 1)
        self.quality_lbl = label('', 'muted', True)
        self.quality_lbl.hide()
        choice = QVBoxLayout()
        choice.setSpacing(8)
        choice.addLayout(grid)
        choice.addWidget(self.quality_lbl)
        lay.addLayout(choice)
        self.aformat.currentIndexChanged.connect(self._aformat_changed)
        self._aformat_changed()

        meta_row = QHBoxLayout()
        meta_row.setSpacing(24)
        cover_col = QVBoxLayout()
        self.cover_lbl = QLabel('♫')
        self.cover_lbl.setObjectName('thumb')
        self.cover_lbl.setFixedSize(COVER)
        self.cover_lbl.setAlignment(Qt.AlignCenter)
        cover_col.addWidget(self.cover_lbl)
        self.cover_note = label(tr('Borító a forrásból'), 'muted')
        cover_col.addWidget(self.cover_note)
        cover_col.addStretch(1)
        meta_row.addLayout(cover_col)
        right = QVBoxLayout()
        right.setSpacing(12)
        h = QHBoxLayout()
        h.addWidget(label(tr('Metaadatok'), 'h3'))
        h.addWidget(label(tr('– automatikusan kitöltve, átírhatók'), 'muted'))
        h.addStretch(1)
        right.addLayout(h)
        self.tags = TagFields()
        self.tag_edits = self.tags.edits
        right.addWidget(self.tags)
        meta_row.addLayout(right, 1)
        lay.addLayout(meta_row)

        chk = FlowLayout(hspacing=24, vspacing=8)       # one row, or two when the window is narrow
        self.acover_chk = QCheckBox(tr('Borító beágyazása'))
        self.acover_chk.setChecked(self.settings.embed_thumbnail)
        self.square_chk = QCheckBox(tr('Négyzetes borító'))
        self.square_chk.setChecked(self.settings.square_cover)
        self.savejpg_chk = QCheckBox(tr('Borító külön JPG-ként'))
        self.savejpg_chk.setChecked(self.settings.save_cover_jpg)
        self.split_chk = QCheckBox(tr('„Előadó – Cím” szétválasztása'))
        self.split_chk.setChecked(self.settings.split_artist_title)
        for c in (self.acover_chk, self.square_chk, self.savejpg_chk, self.split_chk):
            chk.addWidget(c)
        self.square_chk.toggled.connect(self._show_cover)
        self.split_chk.toggled.connect(self._fill_tags)
        lay.addLayout(chk)
        return w

    # ---- behaviour
    def mode(self) -> Mode:
        return Mode.AUDIO if self.audio_btn.isChecked() else Mode.VIDEO

    def _mode_changed(self, *_):
        self.panels.setCurrentIndex(1 if self.mode() is Mode.AUDIO else 0)
        self._update_note()
        if self.info is not None and self.info.is_playlist:
            self._show_items(self.track_picker.selected_indices())      # music and video are remembered apart

    def _vformat_changed(self, *_):
        vf = VIDEO_FORMATS[self.vformat.currentData()]
        for key in ('embed', 'both'):
            b = self.subs_btns[key]
            b.setEnabled(vf.embeds_subtitles)
            b.setToolTip('' if vf.embeds_subtitles else
                         tr('Ebbe a formátumba nem lehet feliratot ágyazni; a külön .srt fájl működik.'))
        if not vf.embeds_subtitles and self.sub_mode() in ('embed', 'both'):
            self.subs_btns['file'].setChecked(True)
        self.vthumb_chk.setEnabled(vf.embeds_thumbnail)

    # ---- subtitles (US-31)
    def sub_mode(self) -> str:
        b = self.subs_group.checkedButton()
        return b.property('subMode') if b is not None else 'off'

    def _update_note(self, *_):
        """US-47: says before the download when the file will not be the plain H.264 the list promises."""
        note, asks = '', False
        if self._info_applies() and not self.info.is_playlist and self.mode() is Mode.VIDEO:
            req = self.build_request()
            p = self.engine.preview(req)
            note = video_note(p, req)
            asks = bool(note) and p.h264 is False and req.video_format == 'mp4'
        self.note_lbl.setText(note)
        self.h264_chk.setVisible(asks)
        self.video_note.setVisible(bool(note))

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
        if self.links:
            hint = tr('Több linknél a magyar és az angol felirat, ha van.')
        elif info is None:
            hint = tr('A nyelvet az elemzés után választhatod; addig a magyar és az angol, ha van.')
        elif info.is_playlist:
            hint = tr('Lejátszási listánál a magyar és az angol felirat, ha van.')
        elif not langs:
            hint = tr('Ehhez a videóhoz nincs felirat.')
        else:
            hint = ''
        self.subs_hint.setText(hint)
        self.subs_hint.setVisible(bool(hint))
        self.subs_seg.setEnabled(info is None or info.is_playlist or bool(langs))
        if not langs:
            return
        chosen = (default_choice(langs, self.settings.subtitle_langs) or default_choice(langs, subtitle_preference())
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
        self.more_btn.setText(tr('+{count} további ({picked} kijelölve)', count=n, picked=picked) if picked
                              else tr('+{count} további', count=n))

    def chosen_langs(self) -> list[str]:
        """Ticked languages in the order the site lists them (hu and en first)."""
        ticked = {c.property('lang') for c in self.lang_chips if c.isChecked()}
        ticked |= {a.data() for a in self._extra_actions if a.isChecked()}
        return [lang.code for lang in self._sub_langs if lang.code in ticked]

    def _info_applies(self) -> bool:
        return self.info is not None and self.url.text().strip() in (self._analyzed_url, self.info.url)

    def known_site(self) -> str:
        return site_name(self.info.site) if self._info_applies() else ''

    def known_sound(self) -> AudioSource | None:
        return self.info.audio if self._info_applies() else None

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
        self._put(url)

    def _hide_clip_bar_if_used(self, text: str):
        if self.clip_bar.isVisible() and text.strip() == self.clip_bar.url:
            self.clip_bar.hide()

    def _aformat_changed(self, *_):
        self.bitrate.setEnabled(not AUDIO_FORMATS[self.aformat.currentData()].lossless)
        note = quality_note(self.aformat.currentData(), self.known_sound())
        self.quality_lbl.setText(note)
        self.quality_lbl.setVisible(bool(note))

    def _fill_qualities(self, heights: list[int]):
        offered = qualities_for(heights)
        self.quality.blockSignals(True)
        self.quality.clear()
        for text, h in offered:
            self.quality.addItem(text, h)
        select_data(self.quality, nearest_quality([h for _, h in offered], self._wanted_height))
        self.quality.blockSignals(False)

    def _quality_chosen(self, *_):
        self._wanted_height = self.quality.currentData()

    def paste(self):
        text = QGuiApplication.clipboard().text().strip()
        if text:
            links = all_links(text)
            self._put(' '.join(links) if len(links) > 1 else text)

    def _put(self, text: str):
        self.url.setText(text)
        if self.links:
            self.url.setCursorPosition(0)
        self.analyze()

    def browse(self):
        d = QFileDialog.getExistingDirectory(self, tr('Mentési mappa'), self.dest_lbl.text())
        if d:
            self.dest_lbl.setText(d)
            self.settings.output_dir = d

    def analyze(self):
        url = self.url.text().strip()
        if not url:
            self._tell(tr('Adj meg egy linket.'))
            return
        if self.links:
            return                           # each is looked at when its download starts
        self._tell(tr('Elemzés…'))
        self.analyze_btn.setEnabled(False)
        self._asked_url = url
        job = Job(lambda: analyze(self.engine, url, True, self.settings.cookies_browser))
        job.signals.done.connect(lambda result: self._analyzed(url, result))
        job.signals.failed.connect(lambda msg, detail: self._analyze_failed(url, msg, detail))
        self._jobs.append(job)
        self.pool.start(job)

    def _analyze_failed(self, url: str, msg: str, detail: str = ''):
        if url != self._asked_url:
            return                           # another link is being analysed already
        self.analyze_btn.setEnabled(True)
        self._tell(msg, detail, failed=True)
        self._forget_info()
        self.info_card.hide()
        self._update_picker()
        self._fill_qualities([])
        self._set_sub_langs(None)
        self._show_thumb()
        self._show_music()
        self._update_note()

    def _forget_info(self) -> None:
        """The link on the card is gone, and with it the tick that the program gave to its list (US-61)."""
        if self.info is not None and self.info.is_playlist:
            self.playlist_chk.setChecked(False)
        self.playlist_chk.setText(tr('Teljes lejátszási lista'))
        self.info = self._cover = None

    def _tell(self, text: str, detail: str = '', failed: bool = False):
        """The status line; `detail`: the raw text of an error, behind the „Részletek” button."""
        restyle(self.status, 'errorText' if failed else 'muted')
        self.status.setText(text)
        self._detail = detail
        self.detail_btn.setVisible(bool(detail))

    def show_details(self):
        ErrorDialog(self.status.text(), self._detail, self._asked_url, self).exec()

    def _analyzed(self, url: str, result):
        if url != self._asked_url:
            return
        self.analyze_btn.setEnabled(True)
        self._tell('')
        self._analyzed_url = url
        self.set_info(*result)

    def set_info(self, info: MediaInfo, thumb: bytes | None = None):
        """Fill the info card, quality list, playlist choice and the tag fields."""
        self.info = info
        self._cover = thumb
        self._single_link_card(True)
        self.site_chip.setText(tr(site_name(info.site)))
        if info.is_playlist:
            self.best_chip.setText(tr('Lejátszási lista · {n} elem', n=info.entry_count))
        elif info.heights:
            fps = f' · {int(info.max_fps)} fps' if info.max_fps else ''
            self.best_chip.setText(tr('Legjobb elérhető: {quality}', quality=f'{info.heights[0]}p{fps}'))
        else:
            self.best_chip.setText(tr('Csak hang') if not info.has_video else tr('Felbontás ismeretlen'))
        self.title_lbl.setText(info.title)
        parts = [p for p in (info.artist or info.uploader, self._date(info.upload_date), info.duration_text) if p]
        self.sub_lbl.setText(' · '.join(parts))
        self.source_lbl.setText(source_note(info))
        self.source_lbl.setVisible(bool(self.source_lbl.text()))
        restyle(self.source_lbl, 'warnText' if info.preview else 'muted')
        self.source_btn.setVisible(bool(info.sound_from) and not info.is_playlist)
        self._show_items()
        self.playlist_chk.setChecked(info.is_playlist)
        self.playlist_chk.setText(tr('Teljes lejátszási lista ({n} elem)', n=info.entry_count) if info.is_playlist
                                  else tr('Teljes lejátszási lista'))
        self._update_picker()
        self._fill_qualities(info.heights)
        self._set_sub_langs(info)
        self.subs_chip.setText(subtitle_summary(info.subtitles))
        self.subs_chip.setToolTip(', '.join(lang.label for lang in info.subtitles))
        self.subs_chip.setVisible(bool(info.subtitles))
        if not info.has_video:
            self.audio_btn.setChecked(True)
        self._show_thumb()
        self._show_music()
        self.h264_chk.setChecked(False)
        self._update_note()
        self.info_card.show()

    def _link_changed(self, text: str):
        """What the music panel shows belongs to one link, and so does what was typed there."""
        old, self._link = self._link, text.strip()
        links = all_links(text)
        self._show_links(links if len(links) > 1 else [])
        spotify = [is_spotify(u) for u in self.links or [text]]
        self.spotify_bar.setVisible(any(spotify))
        if all(spotify):
            self.audio_btn.setChecked(True)         # there is no picture to choose
        if old and old != self._link:
            self.tags.forget()
        self._show_music()

    # ---- several links at once (US-70)
    def _show_links(self, links: list[str]) -> None:
        """The card lists them at once: nothing is asked from their sites until their downloads start."""
        if links == self.links:
            return
        self.links = links
        self._forget_info()
        self._asked_url = ''                        # an analysis on its way is of no use any more
        self._tell('')
        self._single_link_card(not links)
        self.info_card.setVisible(bool(links))
        self.title_lbl.setText(tr('{n} link', n=len(links)))
        self.sub_lbl.setText(tr('Mindegyik külön kerül a sorba, az itt választott beállításokkal. A címük a letöltés '
                                'elején jelenik meg. Ha valamelyik egy lejátszási lista, az egész lista letöltődik.'))
        self.track_picker.set_entries([PlaylistEntry(i, short_link(u, 90)) for i, u in enumerate(links, 1)])
        self._update_picker()
        self._fill_qualities([])
        self._set_sub_langs(None)

    def _single_link_card(self, on: bool) -> None:
        """What the card and the page show of one link only; set_info() fills these in."""
        for w in (self.thumb, self.site_chip, self.best_chip, self.playlist_chk):
            w.setVisible(on)
        for w in (self.subs_chip, self.source_lbl, self.source_btn, self.new_lbl):
            w.hide()
        self.analyze_btn.setEnabled(on)
        self.analyze_btn.setToolTip('' if on else tr('Több linket nem kell elemezni, a „Letöltés” mindet a sorba teszi.'))

    # ---- the new songs of a list (US-71)
    def _show_items(self, ticked: list[int] | None = None) -> None:
        """Fills the list of items. In a list that was downloaded earlier only the new ones are ticked; `ticked`: the
        ones that are ticked now, they stay so when the user has changed them."""
        info, mode = self.info, self.mode()
        if not info.is_playlist:
            self.track_picker.set_entries([])
            return
        new, have = self.lists.new(info, mode), self.lists.have(info, mode)
        if ticked is not None and new is None and self.new_lbl.isHidden():
            return                                  # downloaded in neither way, so there is nothing to change
        offered = [e.index for e in info.entries] if new is None else new
        changed = ticked is not None and ticked != self._offered
        self._offered = offered
        self.track_picker.set_entries(info.entries, ticked if changed else offered if new is not None else None, have, new or [])
        songs = mode is Mode.AUDIO
        if new:
            text = tr('{n} új dal a legutóbbi letöltés óta, {have} már megvan.' if songs
                      else '{n} új videó a legutóbbi letöltés óta, {have} már megvan.', n=len(new), have=len(have))
        else:
            text = tr('Nincs új dal a listában, {have} már megvan.' if songs
                      else 'Nincs új videó a listában, {have} már megvan.', have=len(have))
        self.new_lbl.setText('' if new is None else text)
        self.new_lbl.setVisible(new is not None)

    def _show_music(self):
        self._fill_tags()
        self._aformat_changed()
        self._show_cover()

    def _fill_tags(self, *_):
        """US-48: the fields hold the tags the file will get."""
        whole = self.playlist_chk.isChecked() or bool(self.links)
        info = self.info if self._info_applies() else None
        if info is not None and info.is_playlist == whole:
            known = suggested_tags(info, self.split_chk.isChecked())
        else:
            known = {}                       # not analysed, or one song of a list: which one is not known
        self.tags.fill(known, tr('számonként kitöltve') if whole else tr('nincs adat') if known else tr('automatikus'), whole)

    @staticmethod
    def _date(d: str) -> str:
        return day(int(d[:4]), int(d[4:6]), int(d[6:8])) if len(d) == 8 and d.isdigit() else ''

    def _picture(self, square: bool, room: QSize) -> QPixmap:
        """The whole picture of the link without black bars, as large as the room; empty when there is none."""
        try:
            img = QImage.fromData(prepare_cover(self._cover, square=square, max_size=2 * room.width()))
        except Exception:
            return QPixmap()
        dpr = self.devicePixelRatioF()
        pm = QPixmap.fromImage(img).scaled(room * dpr, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        return pm

    def _show_thumb(self):
        pm = self._picture(False, THUMB) if self._cover else QPixmap()
        self.thumb.setFixedSize(THUMB if pm.isNull() else pm.deviceIndependentSize().toSize())
        self.thumb.setPixmap(pm)
        if pm.isNull():
            self.thumb.setText('▶')

    def _show_cover(self, *_):
        pm = self._picture(self.square_chk.isChecked(), COVER) if self._cover and self._info_applies() else QPixmap()
        self.cover_lbl.setPixmap(pm)
        if not pm.isNull():
            self.cover_note.setText(tr('Borító a forrásból · 1:1 vágva' if self.square_chk.isChecked()
                                       else 'Borító a forrásból'))
            return
        self.cover_lbl.setText('♫')
        self.cover_note.setText(tr('Nincs borító') if self._info_applies() else tr('Borító a forrásból'))

    def _picker_active(self) -> bool:
        """The song list is shown and applies: an analysed playlist, list download on, same link."""
        return (self.info is not None and self.info.is_playlist and self.playlist_chk.isChecked()
                and self.track_picker.total() > 0
                and self.url.text().strip() in (self._analyzed_url, self.info.url))

    def _update_picker(self, *_):
        self.track_picker.setVisible(bool(self.links) or (self.info is not None and self.info.is_playlist
                                     and self.playlist_chk.isChecked() and self.track_picker.total() > 0))
        self._update_dl_btn()

    def _update_dl_btn(self, *_):
        picked = self.track_picker.selected_indices()
        none_picked = (bool(self.links) or self._picker_active()) and not picked
        self.dl_btn.setText(tr('Letöltés ({n})', n=len(picked)) if self.links and picked else tr('Letöltés'))
        self.dl_btn.setEnabled(not none_picked)
        self.dl_btn.setToolTip(tr('Jelölj ki legalább egy elemet a listából.') if none_picked else '')

    def build_request(self) -> DownloadRequest:
        s = self.settings
        mode = self.mode()
        req = DownloadRequest(
            url=self.url.text().strip(), output_dir=self.dest_lbl.text(), mode=mode,
            video_format=self.vformat.currentData(), max_height=self.quality.currentData(),
            max_fps=self.fps.currentData(), audio_format=self.aformat.currentData(),
            audio_bitrate=self.bitrate.currentData(), filename_template=s.filename_template,
            playlist=None if self.links else self.playlist_chk.isChecked(),
            embed_thumbnail=(self.acover_chk if mode is Mode.AUDIO else self.vthumb_chk).isChecked(),
            square_cover=self.square_chk.isChecked(), save_cover_jpg=self.savejpg_chk.isChecked(),
            split_artist_title=self.split_chk.isChecked(),
            retries=s.retries, concurrent_fragments=s.concurrent_fragments,
            cookies_browser=s.cookies_browser or None,
        )
        if mode is Mode.VIDEO:
            # a tick that is not shown (another size or video was chosen since) converts nothing
            req.to_h264 = self.h264_chk.isChecked() and not self.h264_chk.isHidden()
            req.embed_subtitles, req.subtitle_file, req.subtitle_langs = self.subtitle_choice()
        if req.playlist and self._picker_active() and not self.track_picker.all_selected():
            req.playlist_items = self.track_picker.selected_indices()
        if mode is Mode.AUDIO:
            req.tag_overrides = self.tags.changes()
        return req

    def chosen_count(self, req: DownloadRequest) -> int | None:
        """How many items a playlist request downloads, when the list was analysed."""
        if not req.playlist or not self._picker_active():
            return None
        return len(req.playlist_items or []) or self.track_picker.total()

    def start_download(self):
        req = self.build_request()
        if not req.url:
            self._tell(tr('Adj meg egy linket.'))
            return
        self.remember_choices(req)
        if self.links:
            chosen = [self.links[i - 1] for i in self.track_picker.selected_indices()]
            for url in chosen:
                self.download_requested.emit(replace(req, url=url), url)
            self._tell(tr('{n} link hozzáadva a sorhoz.', n=len(chosen)))
            return
        same = self.info is not None and req.url in (self._analyzed_url, self.info.url)
        title = self.info.title if same else req.url
        if req.playlist_items:
            title = tr('{title} ({picked} / {n} elem)', title=title, picked=len(req.playlist_items), n=self.track_picker.total())
        self.download_requested.emit(req, title)
        self._tell(tr('Hozzáadva a sorhoz.'))

    def remember_choices(self, req: DownloadRequest) -> None:
        s = self.settings
        s.last_mode = req.mode.value
        s.video_format, s.max_height = req.video_format, self._wanted_height
        s.audio_format, s.audio_bitrate = req.audio_format, req.audio_bitrate
        s.output_dir = req.output_dir
        if req.mode is Mode.VIDEO:
            # the subtitle choice is remembered: the way of saving, and the languages if some were ticked
            s.embed_subtitles, s.subtitle_file = SUB_FLAGS[self.sub_mode()]
            if req.subtitle_langs:
                s.subtitle_langs = list(req.subtitle_langs)


# ===================================================================== Előzmények
class HistoryPage(QWidget):
    COLS = ['Cím', 'Forrás', 'Formátum', 'Méret', 'Dátum', 'Művelet']
    WIDTHS = {1: 120, 2: 140, 3: 90, 4: 150, 5: 110}
    NARROW = 900           # px: below this the format and the size give their place to the titles

    def __init__(self, history: History):
        super().__init__()
        self.history = history
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(20)
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label(tr('Előzmények'), 'h1'))
        col.addWidget(label(tr('A befejezett letöltések listája, a legújabb elöl.'), 'muted', True))
        head.addLayout(col, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr('Keresés cím vagy forrás szerint'))
        self.search.setAccessibleName(tr('Keresés'))
        self.search.setFixedWidth(300)
        self.search.textChanged.connect(self.refresh)
        head.addWidget(self.search, 0, Qt.AlignBottom)
        self.clear_btn = QPushButton(tr('Lista törlése'))
        self.clear_btn.clicked.connect(self._clear)
        head.addWidget(self.clear_btn, 0, Qt.AlignBottom)
        root.addLayout(head)
        self._removed: list[dict] = []       # what "Visszavonás" brings back
        self.undo_bar = UndoBar()
        self.undo_bar.undone.connect(self._undo)
        root.addWidget(self.undo_bar)
        self.table = plain_table(self.COLS, self.WIDTHS)
        root.addWidget(self.table, 1)
        self.empty = empty_note(self.table)
        self.refresh()

    def refresh(self, *_):
        items = self.history.search(self.search.text())
        self.table.setRowCount(0)
        self.table.setRowCount(len(items))   # all at once: adding them one by one is slow in a long list
        for r, it in enumerate(items):
            form, size = tr_parts(it.get('format', '')), human_size(it.get('size', 0))
            title = tr_title(it.get('title', ''))
            fill_row(self.table, r, (title, tr(it.get('site', '')), form, size, when_text(it.get('time', 0))))
            self.table.cellWidget(r, 0).setToolTip('\n'.join((title, ' · '.join(t for t in (form, size) if t))))
            bw = QWidget()
            bl = QHBoxLayout(bw)
            bl.setContentsMargins(8, 0, 10, 0)
            btn = QPushButton(tr('Mappa'))
            btn.setObjectName('small')
            files = it.get('files') or []
            btn.setEnabled(bool(files))
            btn.clicked.connect(lambda _=False, f=files: open_folder(f[0]))
            bl.addWidget(btn)
            if left_out := [LeftOut(**x) for x in it.get('left_out') or []]:
                lost = QPushButton(tr('{count} kimaradt', count=len(left_out)))
                lost.setObjectName('small')
                lost.setToolTip(tr('Mely elemek nem jöttek le, és miért'))
                lost.clicked.connect(lambda _=False, x=left_out, t=title: LeftOutDialog(
                    tr('{n} elem nem jött le', n=len(x)), x, t, parent=self).exec())
                bl.addWidget(lost)
            bl.addStretch(1)
            self.table.setCellWidget(r, 5, bw)
        fit_columns(self.table, self.WIDTHS)
        self.empty.setText(tr('Nincs találat erre: „{words}”.', words=self.search.text().strip()) if self.history.items
                           else tr('Még nincs befejezett letöltés.'))
        self.empty.setVisible(not items)
        self.clear_btn.setEnabled(bool(self.history.items))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        for i in (2, 3):
            self.table.setColumnHidden(i, self.table.width() < self.NARROW)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        fit_columns(self.table, self.WIDTHS)       # the letters have their real size only now

    def item_added(self) -> None:
        """A download finished while the page is open."""
        bar = self.table.verticalScrollBar()
        at = bar.value()
        self.refresh()
        self.table.doItemsLayout()
        bar.setValue(at)

    # ---- US-49: clearing can be taken back until the page is left
    def _clear(self):
        self._removed = self.history.clear() + self._removed
        self.undo_bar.offer(tr('<b>Az előzmények törölve ({n} letöltés).</b> A letöltött fájlok megmaradtak.',
                               n=len(self._removed)))
        self.refresh()

    def _undo(self):
        self.history.restore(self._removed)
        self._forget_removed()
        self.refresh()

    def _forget_removed(self):
        self._removed = []
        self.undo_bar.hide()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if not event.spontaneous():          # another page was opened; a minimised window comes back
            self._forget_removed()


# ===================================================================== Beállítások
class SettingsPage(QWidget):
    saved = Signal()
    update_requested = Signal()
    restart_requested = Signal()
    check_requested = Signal()
    theme_changed = Signal(str)   # chosen in the Téma list, applied at once
    language_changed = Signal(str)   # chosen in the Nyelv list, from the next start

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(20)
        root.addWidget(label(tr('Beállítások'), 'h1'))

        c1, l1 = card()
        l1.addWidget(label(tr('Általános'), 'h3'))
        g = QGridLayout()
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(12)
        self.out_dir = QLineEdit(settings.output_dir)
        self.template = QLineEdit(settings.filename_template)
        self.template.setToolTip(tr('yt-dlp sablon, pl. %(artist,uploader)s - %(title)s'))
        self.parallel = combo([(str(i), i) for i in range(1, MAX_PARALLEL + 1)])
        self.parallel.setToolTip(tr('A sorból ennyi letöltés indul egyszerre.'))
        select_data(self.parallel, settings.max_parallel)
        self.list_parallel = combo([(str(i), i) for i in range(1, MAX_PARALLEL + 1)])
        self.list_parallel.setToolTip(tr('Egy lejátszási lista ennyi elemét tölti egymás mellett. Ha a sorban más is fut, '
                                         'a lista kevesebbet kap.'))
        select_data(self.list_parallel, settings.list_parallel)
        self.auto_chk = QCheckBox(tr('Több is futhat egyszerre, ha attól gyorsabb (legfeljebb {top})', top=TOP))
        self.auto_chk.setChecked(settings.auto_parallel)
        self.theme = combo([(tr(text), key) for text, key in THEMES])
        select_data(self.theme, settings.theme)
        self.theme.setToolTip(tr('Az OLED fekete téma valódi fekete hátteret használ: OLED-kijelzőn kíméli az '
                                 'akkumulátort, sötét szobában pedig kevésbé világít.'))
        self.theme.currentIndexChanged.connect(lambda _=0: self.theme_changed.emit(self.theme.currentData()))
        g.addWidget(field(tr('Alapértelmezett mappa'), self.out_dir), 0, 0)
        g.addWidget(field(tr('Fájlnév-sablon'), self.template), 0, 1)
        g.addWidget(field(tr('Egyszerre futó letöltések'), self.parallel), 1, 0)
        g.addWidget(field(tr('Egy listából egyszerre'), self.list_parallel), 1, 1)
        g.addWidget(self.auto_chk, 2, 0, 1, 2)
        auto = label(tr('A fenti két számról indul. Ha egy oldal nem bírja, magától visszavesz. '
                        'A YouTube-ról legfeljebb {most} megy egyszerre.', most=YOUTUBE), 'muted', True)
        auto.setContentsMargins(28, 0, 0, 8)
        g.addWidget(auto, 3, 0, 1, 2)
        g.addWidget(field(tr('Téma'), self.theme), 4, 0)
        self.language = combo([(name, key) for key, name in LANGUAGES.items()])
        select_data(self.language, settings.language)
        self.language.currentIndexChanged.connect(lambda _=0: self._language_chosen(self.language.currentData()))
        # both words: who picked the wrong one, or got it from Windows, has to find the way back
        g.addWidget(field(tr('Nyelv (Language)'), self.language), 4, 1)
        self.language_bar = QFrame()
        self.language_bar.setObjectName('updateBar')
        bar = QHBoxLayout(self.language_bar)
        bar.setContentsMargins(16, 10, 12, 10)
        bar.setSpacing(12)
        self.language_note = label('', '', True)
        self.language_btn = QPushButton()
        self.language_btn.setObjectName('primarySmall')
        self.language_btn.clicked.connect(self.restart_requested)
        bar.addWidget(self.language_note, 1)
        bar.addWidget(self.language_btn)
        self.language_bar.hide()
        g.addWidget(self.language_bar, 5, 0, 1, 2)
        l1.addLayout(g)
        root.addWidget(c1)

        cn, ln = card()
        ln.addWidget(label(tr('Értesítések és vágólap'), 'h3'))
        self.updates_chk = QCheckBox(tr('Új BlokiMusic-verzió keresése induláskor (naponta egyszer, a GitHubról)'))
        self.updates_chk.setChecked(settings.check_updates)
        self.clipboard_chk = QCheckBox(tr('A vágólapon lévő link felajánlása, amikor az ablakra váltasz'))
        self.clipboard_chk.setChecked(settings.clipboard_links)
        ln.addWidget(self.updates_chk)
        if store_app():
            self.updates_chk.hide()             # the Store updates it (US-36)
        ln.addWidget(self.clipboard_chk)
        privacy = label(tr('A vágólap tartalmát csak a BlokiMusic nézi meg, semmi nem megy belőle tovább.'), 'muted', True)
        privacy.setContentsMargins(28, 0, 0, 0)
        ln.addWidget(privacy)
        root.addWidget(cn)

        c2, l2 = card()
        l2.addWidget(label(tr('Stabilitás'), 'h3'))
        g2 = QGridLayout()
        g2.setHorizontalSpacing(16)
        self.retries = QSpinBox()
        self.retries.setRange(0, 50)
        self.retries.setValue(settings.retries)
        self.fragments = QSpinBox()
        self.fragments.setRange(1, 16)
        self.fragments.setValue(settings.concurrent_fragments)
        self.fragments.setToolTip(tr('Ennyi kapcsolaton jön egy-egy fájl (YouTube, HLS, DASH). '
                                     'Ha egy oldal emiatt hibát ad, állítsd 1-re.'))
        self.cookies = combo([(tr('Nincs'), ''), ('Chrome', 'chrome'), ('Edge', 'edge'), ('Firefox', 'firefox'),
                              ('Brave', 'brave'), ('Opera', 'opera')])
        select_data(self.cookies, settings.cookies_browser)
        self.cookies.setToolTip(tr('Korhatáros vagy bejelentkezéshez kötött tartalomhoz: a böngésződ sütijeit használja.'))
        g2.addWidget(field(tr('Újrapróbálkozások'), self.retries), 0, 0)
        g2.addWidget(field(tr('Párhuzamos darabok'), self.fragments), 0, 1)
        g2.addWidget(field(tr('Sütik böngészőből'), self.cookies), 0, 2)
        l2.addLayout(g2)
        root.addWidget(c2)

        c3, l3 = card()
        l3.addWidget(label(tr('Letöltőmotor'), 'h3'))
        self.engine_lbl = label('', 'muted', True)
        self.engine_note = label('', 'muted', True)       # the result of an update, or why the new engine is not used
        self.engine_note.hide()
        texts = QVBoxLayout()
        texts.setSpacing(6)
        texts.addWidget(self.engine_lbl)
        texts.addWidget(self.engine_note)
        l3.addLayout(texts)
        buttons = FlowLayout(hspacing=8, vspacing=8)        # two lines in a narrow window
        self.update_btn = QPushButton(tr('Motor frissítése'))
        self.update_btn.setToolTip(tr('Letölti a legújabb yt-dlp-t a PyPI-ról. Akkor segít, ha egy oldal hirtelen nem működik.'))
        self.update_btn.clicked.connect(self.update_requested)
        self.restart_btn = QPushButton(tr('Újraindítás most'))
        self.restart_btn.setObjectName('filled')
        self.restart_btn.clicked.connect(self.restart_requested)
        self.restart_btn.hide()
        self.check_btn = QPushButton(tr('Rendszerellenőrzés'))
        self.check_btn.setToolTip(tr('Megnyitja a beállító varázslót: ellenőrzés és FFmpeg-letöltés.'))
        self.check_btn.clicked.connect(self.check_requested)
        self.log_btn = QPushButton(tr('Napló megnyitása'))
        self.log_btn.setToolTip(tr(LOG_TIP))
        self.log_btn.clicked.connect(open_log)
        for b in (self.update_btn, self.restart_btn, self.check_btn, self.log_btn):
            buttons.addWidget(b)
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addLayout(buttons, 1)
        self.save_btn = QPushButton(tr('Mentés'))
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

    def _language_chosen(self, language: str) -> None:
        """Says in the chosen language what is left to do: its reader may not know the other one."""
        self.language_note.setText(tr('A BlokiMusic a következő indításkor vált magyarra. A letöltések megmaradnak.'
                                      if language == 'hu' else
                                      'A BlokiMusic a következő indításkor vált angolra. A letöltések megmaradnak.',
                                      language=language))
        self.language_btn.setText(tr('Újraindítás most', language=language))
        self.language_bar.setVisible(language != current())
        self.language_changed.emit(language)

    def set_engine_text(self, text: str) -> None:
        self.engine_lbl.setText(text)

    def engine_told(self, text: str, kind: str = 'muted', restart: bool = False) -> None:
        """The second line of the engine card. `restart`: the new engine is there, only a restart is missing."""
        self.engine_note.setText(text)
        self.engine_note.setVisible(bool(text))
        restyle(self.engine_note, kind)
        self.restart_btn.setVisible(restart)
        self.update_btn.setVisible(not restart)

    def save(self):
        s = self.settings
        s.output_dir = self.out_dir.text().strip() or s.output_dir
        s.filename_template = self.template.text().strip() or '%(title)s'
        s.max_parallel, s.list_parallel = self.parallel.currentData(), self.list_parallel.currentData()
        s.auto_parallel = self.auto_chk.isChecked()
        s.theme = self.theme.currentData()
        s.retries = self.retries.value()
        s.concurrent_fragments = self.fragments.value()
        s.cookies_browser = self.cookies.currentData()
        s.check_updates = self.updates_chk.isChecked()
        s.clipboard_links = self.clipboard_chk.isChecked()
        self.note.setText(tr('Beállítások mentve.'))
        self.saved.emit()
