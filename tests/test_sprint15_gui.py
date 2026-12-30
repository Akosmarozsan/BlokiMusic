"""Sprint 15, GUI: filled in music fields and the real bitrate (US-48), a history that can be taken back (US-49),
small fixes of the queue, the history and the settings (US-50)."""
import io
import os
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PIL import Image  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRect, Qt  # noqa: E402
from PySide6.QtGui import QFont, QFontMetrics  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea  # noqa: E402

from conftest import FF  # noqa: E402
from test_sprint8_blokimusic import contrast  # noqa: E402
from blokimusic.core.info import parse_info  # noqa: E402
from blokimusic.core.models import AudioSource, DownloadRequest, Mode, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.core.tagger import read_tags  # noqa: E402
from blokimusic.gui import icons  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.theme import palette  # noqa: E402

URL = 'https://www.youtube.com/watch?v=K4DyBUG242c'
CHEVRON = '#7f8c99'                # assets/chevron-*.svg
SONG = {'title': 'Cartoon, Jéja - On & On (feat. Daniel Levi) | Electronic Pop | NCS - Copyright Free Music',
        'uploader': 'NoCopyrightSounds', 'upload_date': '20150709', 'duration': 208, 'extractor_key': 'Youtube',
        'webpage_url': URL,
        'formats': [{'vcodec': 'avc1', 'acodec': 'none', 'height': 1080},
                    {'vcodec': 'none', 'acodec': 'opus', 'abr': 133}]}
LIST_URL = 'https://minta.bandcamp.com/album/elso-album'
LIST = {'_type': 'playlist', 'title': 'Első Album', 'extractor_key': 'Bandcamp', 'webpage_url': LIST_URL,
        'entries': [{'id': str(i), 'title': f'{i}. dal'} for i in range(1, 6)]}


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def win(app, tmp_path):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, check_updates=False,
             clipboard_links=False, last_mode='audio').save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'))
    w.resize(1280, 800)
    w.show()
    yield w
    w.hide()
    w.deleteLater()                                                    # else each new window repaints all of them
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def wait_until(cond, seconds=30.0):
    end = time.time() + seconds
    while time.time() < end and not cond():
        QApplication.processEvents()
        time.sleep(0.01)
    return cond()


def picture(size=(640, 360)) -> bytes:
    out = io.BytesIO()
    Image.new('RGB', size, '#80A2BC').save(out, 'JPEG')
    return out.getvalue()


def analysed(p, info, thumb=None):
    """The page after "Elemzés" gave its result."""
    p.url.setText(info['webpage_url'])
    p._analyzed_url = info['webpage_url']
    p.set_info(parse_info(info, info['webpage_url']), thumb)
    QApplication.processEvents()


def fields(p):
    return {k: e.text() for k, e in p.tag_edits.items() if e.text()}


# ---- US-48: the fields hold what the file will get -------------------------------------------------------
FILLED = {'title': 'On & On (feat. Daniel Levi)', 'artist': 'Cartoon, Jéja', 'album_artist': 'Cartoon, Jéja',
          'year': '2015'}


def test_the_analysis_fills_the_fields(win):
    p = win.download_page
    assert {e.placeholderText() for e in p.tag_edits.values()} == {'automatikus'}      # nothing is known yet
    analysed(p, SONG)
    assert fields(p) == FILLED
    assert p.tag_edits['title'].cursorPosition() == 0                  # a long title shows its beginning
    assert p.tag_edits['genre'].placeholderText() == 'nincs adat'
    assert p.build_request().tag_overrides == {}                       # nobody changed anything


def test_only_what_was_changed_is_sent(win):
    p = win.download_page
    analysed(p, SONG)
    p.tag_edits['artist'].setText('Jéja')
    p.tag_edits['genre'].setText('Elektronikus')
    p.tag_edits['year'].clear()                                        # no year in the file, please
    assert p.build_request().tag_overrides == {'artist': 'Jéja', 'genre': 'Elektronikus', 'year': ''}
    p.tag_edits['artist'].setText('Cartoon, Jéja')                     # back to what it was
    assert p.build_request().tag_overrides == {'genre': 'Elektronikus', 'year': ''}


def test_splitting_the_title_refills_what_was_not_typed(win):
    p = win.download_page
    analysed(p, SONG)
    p.tag_edits['year'].setText('2014')
    p.split_chk.setChecked(False)
    assert (p.tag_edits['title'].text(), p.tag_edits['artist'].text(), p.tag_edits['year'].text()) == (
        'Cartoon, Jéja - On & On (feat. Daniel Levi)', 'NoCopyrightSounds', '2014')
    assert p.build_request().tag_overrides == {'year': '2014'}
    p.split_chk.setChecked(True)
    assert fields(p) == FILLED | {'year': '2014'}


def test_a_whole_playlist_has_only_the_fields_of_the_album(win):
    p = win.download_page
    analysed(p, LIST)
    assert fields(p) == {'album': 'Első Album'}
    off = [k for k, e in p.tag_edits.items() if not e.isEnabled()]
    assert off == ['title', 'artist', 'track']
    assert p.tag_edits['title'].placeholderText() == 'számonként kitöltve'
    assert p.build_request().tag_overrides == {}
    p.tag_edits['album'].setText('Másik név')
    assert p.build_request().tag_overrides == {'album': 'Másik név'}


def test_one_song_of_a_playlist_can_be_named(win):
    p = win.download_page
    analysed(p, LIST)
    p.playlist_chk.setChecked(False)                                   # which song it is, the analysis did not tell
    assert all(e.isEnabled() for e in p.tag_edits.values()) and fields(p) == {}
    assert p.tag_edits['title'].placeholderText() == 'automatikus'
    p.tag_edits['title'].setText('Dal')
    p.playlist_chk.setChecked(True)
    assert p.tag_edits['title'].text() == '' and p.build_request().tag_overrides == {}
    p.playlist_chk.setChecked(False)
    assert p.build_request().tag_overrides == {'title': 'Dal'}         # what was typed is not lost


def test_the_fields_do_not_apply_to_another_link(win):
    p = win.download_page
    analysed(p, SONG)
    p.tag_edits['artist'].setText('Jéja')
    p.url.setText('https://soundcloud.com/masik/dal')
    assert fields(p) == {} and p.quality_lbl.isHidden()
    assert p.build_request().tag_overrides == {}
    p.tag_edits['album'].setText('Kézzel')                             # typed for the new link
    assert p.build_request().tag_overrides == {'album': 'Kézzel'}


def test_what_is_typed_before_the_link_stays(win):
    p = win.download_page
    p.tag_edits['artist'].setText('Kézi Előadó')
    p.url.setText(URL)
    assert p.build_request().tag_overrides == {'artist': 'Kézi Előadó'}


def test_while_the_next_link_is_analysed_the_old_one_does_not_apply(win, monkeypatch):
    p, answers = win.download_page, {}
    analysed(p, SONG)
    p.tag_edits['artist'].setText('Jéja')

    class Pool:
        def start(self, job):
            answers[p.url.text()] = job
    monkeypatch.setattr(p, 'pool', Pool())
    monkeypatch.setattr('blokimusic.gui.pages.analyze', lambda _e, url, *_a: (
        parse_info({'title': f'Előadó - {url[-1]}', 'webpage_url': url}, url), None))
    for url in ('https://pelda.hu/1', 'https://pelda.hu/2'):
        p.url.setText(url)
        p.analyze()
    assert fields(p) == {} and p.build_request().tag_overrides == {}
    answers['https://pelda.hu/2'].run()
    answers['https://pelda.hu/1'].run()                                # the slower answer is out of date
    QApplication.processEvents()
    assert p.tag_edits['title'].text() == '2' and p.title_lbl.text() == 'Előadó - 2'


def test_a_failed_analysis_leaves_nothing_of_the_old_song(win, monkeypatch):
    p = win.download_page
    analysed(p, SONG, picture())
    assert p.cover_lbl.pixmap().width() and p.thumb.pixmap().width()

    def broken(*_a):
        raise RuntimeError('nem megy')
    monkeypatch.setattr('blokimusic.gui.pages.analyze', broken)
    p.url.setText('https://pelda.hu/hibas')
    p.analyze()
    assert wait_until(lambda: p.analyze_btn.isEnabled())
    assert p.info_card.isHidden() and fields(p) == {} and p.quality_lbl.isHidden()
    assert p.cover_lbl.text() == '♫' and p.cover_note.text() == 'Borító a forrásból' and p.thumb.text() == '▶'
    assert [p.quality.itemData(i) for i in range(p.quality.count())][:2] == [None, 2160]


def test_the_page_tells_what_the_source_allows(win):
    p = win.download_page
    assert p.quality_lbl.isHidden()
    p.aformat.setCurrentIndex(p.aformat.findData('mp3'))
    analysed(p, SONG)
    assert p.quality_lbl.text() == 'A forrás 133 kbps-os Opus: nagyobb bitrátától nem szól jobban.'
    assert p.quality_lbl.isVisible()
    p.aformat.setCurrentIndex(p.aformat.findData('flac'))
    assert 'FLAC ennél nem szól jobban' in p.quality_lbl.text()
    analysed(p, LIST)                                                  # its songs may differ
    assert p.quality_lbl.isHidden()


def test_the_hidden_music_fields_leave_no_gap_under_the_video_ones(win):
    p = win.download_page
    p.video_btn.setChecked(True)
    analysed(p, SONG)

    def bottom():
        """Where the download button ends, below the options."""
        for _ in range(5):                                             # each layout asks the next one in a later round
            QApplication.processEvents()
        return p.dl_btn.mapTo(win, QPoint(0, p.dl_btn.height())).y()

    video = bottom()
    p.audio_btn.setChecked(True)
    music = bottom()
    assert music > video                                               # the music page is the taller one
    p.video_btn.setChecked(True)
    assert bottom() == video
    p.audio_btn.setChecked(True)
    assert bottom() == music


@pytest.mark.skipif(not FF, reason='ffmpeg missing')
def test_from_the_link_to_the_file(win, server):
    p = win.download_page
    p.url.setText(f'{server}/song.m4a')
    p.analyze()
    assert wait_until(lambda: p.info is not None, 60), p.status.text()
    title = p.tag_edits['title'].text()
    assert title
    p.tag_edits['artist'].setText('Kézi Előadó')
    p.aformat.setCurrentIndex(p.aformat.findData('mp3'))
    p.bitrate.setCurrentIndex(p.bitrate.findData(128))
    p.dl_btn.click()
    task = win.queue.tasks[-1]
    assert wait_until(lambda: task.finished and win.history.items, 60) and task.status is Status.DONE, task.error
    tags, _cover = read_tags(task.files[0])
    assert (tags['title'], tags['artist']) == (title, 'Kézi Előadó')
    row = win.queue_page.widgets[task.id]
    assert row.format.text() == win.history.items[0]['format'] == 'MP3 · 128 kbps'


# ---- US-48: the queue and the history tell the real bitrate ----------------------------------------------
def music(fmt='mp3', status=Status.DOWNLOADING, title='Dal', **state) -> Task:
    t = Task(DownloadRequest(URL, 'ki', mode=Mode.AUDIO, audio_format=fmt, audio_bitrate=320), title, status=status)
    for k, v in state.items():
        setattr(t, k, v)
    return t


def test_the_queue_shows_the_real_bitrate(win):
    page = win.queue_page
    copied = music('m4a', source=AudioSource('aac', 160))
    encoded = music('mp3', source=AudioSource('opus', 133))
    waiting = music('mp3', Status.QUEUED)
    for t in (copied, encoded, waiting):
        page.update_task(t)
    shown = [(page.widgets[t.id].format.text(), page.widgets[t.id].source.text()) for t in (copied, encoded, waiting)]
    assert shown == [('M4A · 160 kbps', ''), ('MP3 · 320 kbps', 'forrás: 133 kbps'), ('MP3 · 320 kbps', '')]
    assert page.widgets[copied.id].source.isHidden() and not page.widgets[encoded.id].source.isHidden()
    assert 'forrás: 133 kbps' in page.widgets[encoded.id].title.toolTip()      # a narrow window has no such column


def test_a_copied_sound_shows_its_own_bitrate_from_the_start(win, monkeypatch):
    p = win.download_page
    monkeypatch.setattr(win.queue, '_pump', lambda: None)              # nothing is downloaded here

    def shown():
        p.dl_btn.click()
        QApplication.processEvents()
        return win.queue_page.widgets[win.queue.tasks[-1].id].format.text()
    analysed(p, SONG | {'formats': [{'vcodec': 'none', 'acodec': 'mp4a.40.2', 'abr': 160}]})
    p.aformat.setCurrentIndex(p.aformat.findData('m4a'))
    assert shown() == 'M4A · 160 kbps'
    p.url.setText('https://www.youtube.com/watch?v=masik')             # not analysed: nothing is known of its sound
    assert shown() == 'M4A · 320 kbps'


def test_the_format_column_is_wide_enough(win):
    page = win.queue_page
    t = music('opus', Status.DONE, kbps=[121, 160], source=AudioSource('opus', 133))
    page.update_task(t)
    weak = music('flac', source=AudioSource('opus', 133))
    page.update_task(weak)
    win.go(1)
    QApplication.processEvents()
    for lb in (page.widgets[t.id].format, page.widgets[weak.id].source):
        assert lb.sizeHint().width() <= lb.width(), lb.text()


def test_the_history_keeps_the_real_bitrate(win):
    t = music('m4a', Status.DONE, source=AudioSource('aac', 160), kbps=[129])
    win._task_updated(t)
    assert win.history.items[0]['format'] == 'M4A · 129 kbps'
    video = Task(DownloadRequest(URL, 'ki', max_height=720), 'Videó', status=Status.DONE)
    win._task_updated(video)
    assert win.history.items[0]['format'] == 'MP4 · 720p'


# ---- US-50: the queue ------------------------------------------------------------------------------------
def test_a_new_download_is_scrolled_into_view(win):
    page = win.queue_page
    win.go(1)
    for i in range(30):
        page.update_task(music(title=f'{i}. dal', status=Status.QUEUED))
    QApplication.processEvents()
    last = music(title='A legújabb', status=Status.QUEUED)
    page.table.verticalScrollBar().setValue(0)
    page.update_task(last)
    QApplication.processEvents()
    top = page.table.rowViewportPosition(page.rows[last.id])
    assert 0 <= top and top + page.table.rowHeight(page.rows[last.id]) <= page.table.viewport().height()
    page.table.verticalScrollBar().setValue(0)                         # looking at the first ones is not disturbed
    last.percent = 40
    page.update_task(last)
    QApplication.processEvents()
    assert page.table.verticalScrollBar().value() == 0


def test_a_new_download_is_in_view_when_the_page_opens(win):
    for i in range(30):
        win.queue_page.update_task(music(title=f'{i}. dal', status=Status.QUEUED))
    win.go(1)
    QApplication.processEvents()
    bar = win.queue_page.table.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == bar.maximum()


def test_clearing_the_finished_ones_does_not_jump(win):
    page = win.queue_page
    win.go(1)
    tasks = [music(title=f'{i}. dal', status=Status.QUEUED) for i in range(30)]
    for t in tasks:
        page.update_task(t)
    QApplication.processEvents()
    page.table.verticalScrollBar().setValue(300)
    page.rebuild(tasks[1:])
    QApplication.processEvents()
    assert page.table.verticalScrollBar().value() == 300


# ---- US-49: a cleared history can be taken back ----------------------------------------------------------
@pytest.fixture()
def history(win):
    for title in ('Jéja - Dal', 'Tobu - Candyland', 'Big Buck Bunny'):
        win.history.add(title, URL, 'YouTube', 'MP3 · 320 kbps', [])
    win.go(2)
    return win.history_page


def test_clearing_the_history_can_be_taken_back(win, history):
    assert history.undo_bar.isHidden() and history.clear_btn.isEnabled()
    history.clear_btn.click()
    assert history.table.rowCount() == 0 and win.history.items == [] and not history.clear_btn.isEnabled()
    assert history.undo_bar.isVisible()
    assert history.undo_bar.text.text() == ('<b>Az előzmények törölve (3 letöltés).</b> A letöltött fájlok '
                                            'megmaradtak.')
    history.undo_bar.undo_btn.click()
    assert [i['title'] for i in win.history.items] == ['Big Buck Bunny', 'Tobu - Candyland', 'Jéja - Dal']
    assert history.table.rowCount() == 3 and history.undo_bar.isHidden() and history.clear_btn.isEnabled()


def test_a_download_that_finished_meanwhile_stays_the_first(win, history):
    history.clear_btn.click()
    win._task_updated(music(status=Status.DONE, title='Közben kész lett'))
    assert history.table.rowCount() == 1                               # the open page shows it at once
    assert history.undo_bar.isVisible()
    history.undo_bar.undo_btn.click()
    assert [i['title'] for i in win.history.items][:2] == ['Közben kész lett', 'Big Buck Bunny']


def test_clearing_twice_can_be_taken_back_too(win, history):
    history.clear_btn.click()
    win._task_updated(music(status=Status.DONE, title='Közben kész lett'))
    history.clear_btn.click()
    assert '(4 letöltés)' in history.undo_bar.text.text()
    history.undo_bar.undo_btn.click()
    assert [i['title'] for i in win.history.items] == ['Közben kész lett', 'Big Buck Bunny', 'Tobu - Candyland',
                                                       'Jéja - Dal']


def test_a_finished_download_does_not_move_the_open_history(win, history):
    for i in range(40):
        win.history.add(f'{i}. dal', URL, 'YouTube', 'MP3 · 320 kbps', [])
    history.refresh()
    QApplication.processEvents()
    history.table.verticalScrollBar().setValue(12)
    win._task_updated(music(status=Status.DONE))
    QApplication.processEvents()
    assert history.table.verticalScrollBar().value() == 12


def test_the_offer_goes_when_the_page_is_left(win, history):
    history.clear_btn.click()
    win.go(0)
    win.go(2)
    assert history.undo_bar.isHidden()


# ---- US-50: the empty history says why it is empty -------------------------------------------------------
def test_no_match_is_not_an_empty_history(win, history):
    history.search.setText('jeja')                                     # without accents too
    assert history.table.rowCount() == 1 and history.empty.isHidden()
    history.search.setText('  <b>nincs</b> ')
    assert history.table.rowCount() == 0 and history.empty.isVisible()
    assert history.empty.text() == 'Nincs találat erre: „<b>nincs</b>”.'
    assert history.empty.textFormat() == Qt.PlainText
    assert history.clear_btn.isEnabled()                               # the list itself is not empty
    history.search.clear()
    history.clear_btn.click()
    assert history.empty.text() == 'Még nincs befejezett letöltés.'


def test_a_long_title_ends_with_dots_in_the_history(win):
    long = 'Cartoon, Jéja - On & On (feat. Daniel Levi) | Electronic Pop | NCS - Copyright Free Music'
    win.history.items = [{'title': long, 'site': 'HTML5MediaEmbed', 'format': 'MP3 · 320 kbps', 'time': 0},
                         {'title': 'Rövid', 'site': 'YouTube', 'format': 'FLAC', 'time': 0}]
    win.go(2)
    QApplication.processEvents()
    cell = win.history_page.table.cellWidget
    shown = [[QLabel.text(cell(r, c)) for c in (0, 1)] for r in (0, 1)]
    assert shown[0][0].endswith('…') and long.startswith(shown[0][0][:-1])
    assert shown[0][1] == 'HTML5MediaEmbed' and shown[1] == ['Rövid', 'YouTube']        # the column grew (US-61)
    assert cell(0, 0).text() == cell(0, 0).toolTip().split('\n')[0] == long


def test_a_long_history_opens_quickly(win):
    """Every key in the search field lists it again; row by row the time grew with the square of its length."""
    win.go(2)

    def seconds(rows):
        win.history.items = [{'title': f'{i}. dal', 'site': 'YouTube', 'time': 0, 'files': ['x']} for i in range(rows)]
        start = time.perf_counter()
        win.history_page.refresh()
        return time.perf_counter() - start
    seconds(100)
    short, long = min(seconds(100) for _ in range(3)), min(seconds(500) for _ in range(2))
    assert win.history_page.table.rowCount() == 500
    assert long < short * 10, (short, long)


def test_the_message_is_in_the_middle_of_the_table(win, history):
    history.search.setText('nincs ilyen')
    QApplication.processEvents()
    area, text = history.table.viewport(), history.empty
    middle = text.mapTo(area, text.rect().center())
    assert abs(middle.x() - area.width() / 2) < 3 and abs(middle.y() - area.height() / 2) < 3


# ---- US-50: the settings, and the controls of every page -------------------------------------------------
def wheel(win, area, control) -> int:
    """Turns the wheel over a control, the way the system tells the window; how far the page moved."""
    area.ensureWidgetVisible(control)
    QApplication.processEvents()
    bar = area.verticalScrollBar()
    before = bar.value()
    QTest.wheelEvent(win.windowHandle(), QPointF(control.mapTo(win, control.rect().center())),
                     QPoint(0, 120 if before == bar.maximum() else -120))
    QApplication.processEvents()
    return abs(bar.value() - before)


def test_the_wheel_scrolls_the_page_not_the_numbers(win):
    win.resize(1100, 560)
    s, p = win.settings_page, win.download_page
    for page, controls in ((3, (s.retries, s.retries.lineEdit(), s.fragments, s.parallel, s.list_parallel, s.theme,
                                s.cookies)),
                           (0, (p.aformat, p.bitrate))):
        win.go(page)
        QApplication.processEvents()
        area = win.stack.currentWidget().findChild(QScrollArea)
        for control in controls:
            control.setFocus()
            state = control.property('value'), control.property('currentIndex'), control.property('text')
            assert wheel(win, area, control) > 0, 'the page did not move'
            assert (control.property('value'), control.property('currentIndex'), control.property('text')) == state


def test_the_numbers_can_still_be_changed(win):
    s = win.settings_page
    s.retries.setValue(10)
    s.retries.stepUp()
    assert s.retries.value() == 11


def test_the_chosen_segment_fits(win):
    p = win.download_page
    p.video_btn.setChecked(True)
    win.go(0)
    for b in (*p.subs_btns.values(), p.video_btn, p.audio_btn):
        b.setChecked(True)
        QApplication.processEvents()
        bold = QFont(b.font())
        bold.setWeight(QFont.Bold)                                     # how the theme writes the chosen one
        room = b.width() - 2 * (14 if b.objectName() == 'segSmall' else 22)
        assert QFontMetrics(bold).horizontalAdvance(b.text()) <= room, b.text()


@pytest.mark.parametrize('theme', ['dark', 'light', 'oled'])
def test_arrows_and_scrollbars_have_the_colours_of_the_theme(win, theme):
    win.set_theme(theme)
    win.resize(1100, 560)
    win.go(3)
    QApplication.processEvents()
    s, c = win.settings_page, palette(theme)

    def colours(widget, rect=None):
        img = widget.grab(rect or widget.rect()).toImage()
        return {img.pixelColor(x, y).name() for x in range(img.width()) for y in range(img.height())}
    bar = s.findChild(QScrollArea).verticalScrollBar()
    assert bar.width() == 14 and c['field_border'].lower() in colours(bar)
    for control in (s.retries, s.theme):
        w, h = control.width(), control.height()
        halves = [QRect(w - 28, 4, 22, h // 2 - 4), QRect(w - 28, h // 2, 22, h // 2 - 4)]
        for part in halves if control is s.retries else [QRect(w - 30, 8, 24, h - 16)]:
            assert CHEVRON in colours(control, part), part              # an arrow is drawn there
    for ground in (c['field'], c['panel']):
        assert contrast(CHEVRON, ground) >= 3


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_the_scrollbar_of_a_table_has_the_ground_of_the_table(win, theme):
    win.set_theme(theme)
    for i in range(30):
        win.queue_page.update_task(music(title=f'{i}. dal', status=Status.QUEUED))
    win.go(1)
    QApplication.processEvents()
    table = win.queue_page.table
    bar, img = table.verticalScrollBar(), table.grab().toImage()
    at = bar.mapTo(table, QPoint(0, bar.height() - 30))
    assert img.pixelColor(at.x() + 1, at.y()).name() == palette(theme)['panel'].lower()       # beside the handle
    assert img.pixelColor(at.x() + 7, at.y()).name() == palette(theme)['field_border'].lower()


def test_the_build_check_looks_at_the_arrows(monkeypatch):
    assert icons.images_ok()
    monkeypatch.setattr('blokimusic.gui.icons.asset_path', lambda name: 'nincs/' + name)
    assert not icons.images_ok()
