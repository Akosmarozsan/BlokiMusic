"""Sprint 21, GUI (US-59): the window in English, and the choice of the language in Beállítások."""
import os
import re
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtCore import QCoreApplication, QEvent, QTranslator  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit, QPlainTextEdit,  # noqa: E402
                               QTableWidget, QWidget)

from blokimusic.core import lang  # noqa: E402
from blokimusic.core.checks import Check, Level, run_checks  # noqa: E402
from blokimusic.core.english import EN  # noqa: E402
from blokimusic.core.info import parse_info  # noqa: E402
from blokimusic.core.models import AudioSource, DownloadRequest, ListSeen, MediaInfo, Mode, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.core.subtitles import SubtitleLang  # noqa: E402
from blokimusic.gui.error_dialog import ErrorDialog  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.setup_dialog import SetupDialog  # noqa: E402
from blokimusic.gui.tip_dialog import TaskbarTipDialog  # noqa: E402

DOWNLOAD, QUEUE, HISTORY, SETTINGS, LISTS = range(5)
SONG = 'https://soundcloud.com/minta/song'
# the same in every language: names, numbers, formats, addresses, what the test itself put in
SAME = re.compile(r'BlokiMusic|yt-dlp|FFmpeg|FFprobe|YouTube|SoundCloud|Spotify|Magyar|English|Firefox|Chrome|Edge|Brave|Opera|'
                  r'MP4|MKV|MOV|WEBM|WebM|AVI|MP3|M4A|FLAC|WAV|OPUS|Opus|OGG|Vorbis|AAC|ALAC|H\.26\d|VP9|AV1|Xvid|ProRes|'
                  r'kbps|fps|[KMG]B(/s)?|4K|\d+p|https?://\S+|/\S+|%\(\S+|TEST|^Link$|^[a-z]{2}$|\d+ (Oct) \d+|ffmpeg-master\S+|\W|\d|_')


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def _window(tmp_path, **settings):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'out'), setup_done=True, taskbar_tip_shown=True, check_updates=False,
             clipboard_links=False, **settings).save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'))
    w.resize(1280, 860)
    w.show()
    return w


def _close(*widgets):
    for w in widgets:
        w.hide()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture()
def marked(monkeypatch):
    """English in which every translated text stands between ⟦ ⟧: what is outside them was never translated."""
    for key, pair in list(EN.items()):
        monkeypatch.setitem(EN, key, f'⟦{pair}⟧' if isinstance(pair, str) else tuple(f'⟦{p}⟧' for p in pair))
    lang.use('en')
    yield
    lang.use('hu')


def _outside(text: str) -> str:
    """What is left of a text without its translated parts (a translated one may hold another) and without names."""
    text = re.sub('<[^>]+>', '', text)
    while '⟦' in text and (shorter := re.sub('⟦[^⟦⟧]*⟧', '', text)) != text:
        text = shorter
    return SAME.sub('', text)


def _texts(top: QWidget):
    for w in [top, *top.findChildren(QWidget)]:
        yield w, 'tooltip', w.toolTip()
        yield w, 'accessible name', w.accessibleName()
        if w.isWindow():
            yield w, 'title', w.windowTitle()
        if isinstance(w, (QLabel, QAbstractButton)):
            yield w, 'text', w.text()
        if isinstance(w, QLineEdit):
            yield w, 'placeholder', w.placeholderText()
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                yield w, 'choice', w.itemText(i)
        if isinstance(w, QTableWidget):
            for c in range(w.columnCount()):
                yield w, 'header', w.horizontalHeaderItem(c).text() if w.horizontalHeaderItem(c) else ''


def _untranslated(top: QWidget) -> set[tuple[str, str]]:
    return {(kind, text) for w, kind, text in _texts(top) if text and _outside(text)}


def _task(title, mode=Mode.VIDEO, **values):
    fields = DownloadRequest.__dataclass_fields__
    task = Task(DownloadRequest(url='https://test.invalid/' + title, output_dir='/out', mode=mode,
                                **{k: v for k, v in values.items() if k in fields}), title)
    for key, value in values.items():
        if key in Task.__dataclass_fields__:
            setattr(task, key, value)
    return task


# -------------------------------------------------------------- nothing is left in Hungarian

def test_the_check_finds_a_text_that_was_not_translated(app, marked):
    from blokimusic.core.lang import tr
    box = QWidget()
    QLabel(tr('Mentés'), box)
    QLabel('Mentés ide', box)
    assert _untranslated(box) == {('text', 'Mentés ide')}


def test_every_page_is_translated(app, marked, tmp_path):
    win = _window(tmp_path)
    try:
        page = win.download_page
        assert _untranslated(win) == set()                                   # empty pages, settings
        page.url.setText('https://www.youtube.com/watch?v=aB3xY9kLm2Q')
        page.set_info(MediaInfo(url=page.url.text(), title='TEST', uploader='TEST', upload_date='20251014', duration=252,
                                site='Youtube', heights=[2160, 1080, 720], max_fps=60,
                                subtitles=[SubtitleLang(c) for c in ('hu', 'en', 'de', 'fr', 'es', 'it')]), None)
        for button in page.subs_btns.values():
            button.setChecked(True)
            assert _untranslated(win) == set()
        page.set_info(parse_info({'title': 'TEST - TEST', 'uploader': 'TEST', 'duration': 214, 'extractor_key': 'Soundcloud',
                                  'webpage_url': SONG, 'formats': [{'vcodec': 'none', 'acodec': 'opus', 'abr': 96}]}, SONG), None)
        assert _untranslated(win) == set()
        page.set_info(parse_info({'_type': 'playlist', 'title': 'TEST', 'extractor_key': 'YoutubeTab', 'webpage_url': SONG,
                                  'entries': [{'id': str(n), 'title': 'TEST', 'url': SONG + str(n)} for n in range(3)]}, SONG), None)
        assert _untranslated(win) == set()
        for task in (_task('TEST1', status=Status.DOWNLOADING, percent=62, speed=8e6, eta=41, subtitle_file=True),
                     _task('TEST2', Mode.AUDIO, playlist=True, status=Status.DOWNLOADING, percent=35, playlist_index=12,
                           playlist_count=12, playlist_done=4, playlist_active=6),
                     _task('TEST3', status=Status.PAUSED, percent=27), _task('TEST4', Mode.AUDIO, source=AudioSource('opus', 133)),
                     _task('TEST5', status=Status.PROCESSING, percent=100), _task('TEST6', status=Status.CANCELLED),
                     _task('TEST7', Mode.AUDIO, status=Status.DONE, percent=100, source=AudioSource('opus', 133), kbps=[320]),
                     _task('TEST8', status=Status.ERROR, error=lang.tr('Érvénytelen link.'), detail='x')):
            win.queue_page.update_task(task)
        win.lists.remember(ListSeen('a', 'TEST', ['1'], []), DownloadRequest(url='x', output_dir='/out', mode=Mode.AUDIO), 'YouTube', '/out')
        for number in (QUEUE, HISTORY, SETTINGS, LISTS, DOWNLOAD):
            win.go(number)
            assert _untranslated(win) == set()
    finally:
        _close(win)


def test_the_dialogs_are_translated(app, marked, tmp_path):
    setup = SetupDialog(str(tmp_path), checker=lambda folder: run_checks(folder))
    error = ErrorDialog(lang.tr('Érvénytelen link.'), 'TEST')
    tip = TaskbarTipDialog()
    try:
        for dialog in (setup, error, tip):
            assert _untranslated(dialog) == set(), dialog
    finally:
        _close(setup, error, tip)


# -------------------------------------------------------------- English texts have room

@pytest.mark.parametrize('language', ['hu', 'en'])
def test_the_first_window_shows_a_long_folder_whole(app, tmp_path, language):
    """Found on the owner's computer: FFmpeg's folder takes two lines, and both were cut in half."""
    lang.use(language)
    tool = r'ffmpeg version N-130332-g6dcf0b21bd-20261219 · C:\Users\Valaki\AppData\Roaming\BlokiMusic\ffmpeg\ffmpeg-master-latest-win64-gpl\bin'
    checks = [Check('engine', 'x', Level.OK, 'yt-dlp'), Check('ffmpeg', 'FFmpeg', Level.OK, tool), Check('ffprobe', 'FFprobe', Level.OK, tool),
              Check('folder', 'x', Level.OK, r'C:\Users\Valaki\Downloads\BlokiMusic'), Check('network', 'x', Level.OK, 'GitHub')]
    win = _window(tmp_path)                                  # its style sheet decides the size of the letters
    setup = SetupDialog(str(tmp_path), win, checker=lambda _folder: checks)
    try:
        setup.show()
        labels = lambda: [lb for lb in setup.findChildren(QLabel) if lb.wordWrap() and lb.isVisible()]
        end = time.time() + 10
        while time.time() < end and not (len(labels()) > 5 and all(lb.height() >= lb.heightForWidth(lb.width()) for lb in labels())):
            app.processEvents()
        assert len(labels()) > 5 and [lb.text() for lb in labels() if lb.height() < lb.heightForWidth(lb.width())] == []
    finally:
        _close(setup, win)
        lang.use('hu')


def _squeezed(win) -> set[str]:
    """Buttons and lists that are narrower than what is written on them."""
    return {w.text() if isinstance(w, QAbstractButton) else w.currentText()
            for w in win.findChildren(QWidget)
            if isinstance(w, (QAbstractButton, QComboBox)) and w.isVisible() and w.width() < w.sizeHint().width()}


@pytest.mark.parametrize('width', [980, 1280])
def test_no_button_is_cut_in_english(app, tmp_path, width):
    lang.use('en')
    win = _window(tmp_path)
    try:
        win.resize(width, 700)
        for task in (_task('Playing', status=Status.DOWNLOADING, percent=62), _task('Paused', status=Status.PAUSED),
                     _task('Done', status=Status.DONE), _task('Error', status=Status.ERROR, detail='x')):
            win.queue_page.update_task(task)
        for n, mode in enumerate((Mode.AUDIO, Mode.VIDEO)):
            win.lists.remember(ListSeen(str(n), 'List', ['1'], []), DownloadRequest(url='x', output_dir='/out', mode=mode), 'YouTube', '/out')
        for number in (DOWNLOAD, QUEUE, HISTORY, SETTINGS, LISTS):
            win.go(number)
            for _ in range(3):
                app.processEvents()
            assert _squeezed(win) == set(), number
    finally:
        _close(win)
        lang.use('hu')


# -------------------------------------------------------------- choosing the language

def test_the_choice_is_saved_at_once_and_needs_a_restart(app, tmp_path):
    win = _window(tmp_path, language='hu')
    path = str(tmp_path / 's.json')
    try:
        win.go(SETTINGS)
        page = win.settings_page
        assert [page.language.itemText(i) for i in range(page.language.count())] == ['Magyar', 'English']
        assert page.language.currentData() == 'hu' and page.language_bar.isHidden()
        page.language.setCurrentIndex(page.language.findData('en'))
        assert Settings.load(path).language == 'en'                       # no Mentés needed
        assert page.language_note.text().startswith('BlokiMusic switches to English') and page.language_bar.isVisible()
        assert page.language_btn.text() == 'Restart now'
        assert win.nav_buttons[DOWNLOAD].text().strip() == 'Letöltés'     # this window stays as it is
        page.language.setCurrentIndex(page.language.findData('hu'))
        assert Settings.load(path).language == 'hu' and page.language_bar.isHidden()
    finally:
        _close(win)


def test_restart_now_closes_the_window_for_a_new_start(app, tmp_path):
    win = _window(tmp_path, language='hu')
    page = win.settings_page
    page.language.setCurrentIndex(page.language.findData('en'))
    page.language_btn.click()
    assert win.restart_wanted and win.isHidden()
    _close(win)


def test_history_made_in_hungarian_is_shown_in_english(app, tmp_path):
    """history.json keeps what it always kept; the search knows the word that is on the screen."""
    lang.use('en')
    win = _window(tmp_path)
    try:
        clip = tmp_path / 'clip.mp4'
        clip.write_bytes(b'x' * 1536)
        win.history.add('Some list (2 / 5 elem)', 'x', 'YouTube', 'MP4 · Legjobb · felirat', [str(clip)])
        win.history.add('Clip', 'x', 'Weboldal', 'MP4 · Legjobb · felirat', [str(clip)])
        win.go(HISTORY)
        shown = ' '.join(w.text() for w in win.history_page.findChildren(QLabel))
        table = win.history_page.table
        shown += ' '.join(table.item(0, c).text() for c in range(table.columnCount()) if table.item(0, c))
        assert 'Some list (2 of 5 items)' in shown and 'elem' not in shown
        assert 'Website' in shown and 'MP4 · Best · subtitles' in shown and '1.5 KB' in shown
        assert [i['title'] for i in win.history.search('website')] == ['Clip']
    finally:
        _close(win)
        lang.use('hu')


def test_qt_speaks_the_language_of_the_program_too(app):
    """Yes and No in a question, Copy in the menu of a text field."""
    from blokimusic.__main__ import qt_language

    def said(language):
        lang.use(language)
        assert qt_language(app)
        words = app.findChildren(QTranslator)[-1]
        try:
            return [QCoreApplication.translate(*text) for text in (('QPlatformTheme', '&Yes'), ('QWidgetTextControl', '&Copy'))]
        finally:
            app.removeTranslator(words)
            words.deleteLater()
            lang.use('hu')
    assert said('hu') == ['&Igen', '&Másolás']
    assert said('en') == ['&Yes', '&Copy']
