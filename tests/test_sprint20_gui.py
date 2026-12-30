"""Sprint 20, GUI: a tick in the checked boxes (US-72) and the old flaws of the look (US-61)."""
import io
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRect  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QScrollArea  # noqa: E402

from test_sprint8_blokimusic import contrast  # noqa: E402
from blokimusic.core.info import parse_info  # noqa: E402
from blokimusic.core.models import DownloadRequest, ListSeen, Mode, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.theme import THEMES, palette  # noqa: E402
from blokimusic.gui.widgets import Elided  # noqa: E402

DOWNLOAD, QUEUE, HISTORY, SETTINGS, LISTS = range(5)
MB = 1048576
VIDEO = {'title': 'Egy videó', 'extractor_key': 'Youtube', 'webpage_url': 'https://www.youtube.com/watch?v=aB3xY9kLm2Q',
         'uploader': 'Csatorna', 'formats': [{'vcodec': 'avc1', 'acodec': 'mp4a', 'height': 2160, 'fps': 60}]}
LIST = {'_type': 'playlist', 'title': 'Első Album', 'extractor_key': 'Bandcamp', 'webpage_url': 'https://minta.bandcamp.com/album/elso',
        'entries': [{'id': str(i), 'title': f'{i}. dal'} for i in range(1, 6)]}
LONGEST = 'MP4 · Legjobb · felirat'
all_themes = pytest.mark.parametrize('theme', [key for _, key in THEMES])


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def win(app, tmp_path):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, check_updates=False,
             clipboard_links=False, last_mode='video').save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'))
    w.banner.hide()
    w.resize(1280, 800)
    w.show()
    yield w
    w.hide()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def settle():
    for _ in range(5):
        QApplication.processEvents()


def analysed(page, info, thumb=None):
    page.url.setText(info['webpage_url'])
    page.set_info(parse_info(info, info['webpage_url']), thumb)
    settle()


def png(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, 'PNG')
    return out.getvalue()


def fill_tables(win):
    """One row in each of the three tables."""
    win.history.items = [{'title': 'Egy egészen hosszú című koncertfelvétel, az elejétől a végéig', 'site': 'SoundCloud', 'format': LONGEST,
                          'files': ['x'], 'size': 1023 * MB, 'time': 1.79e9, 'url': 'https://pelda.hu'}]
    win.history.reload = lambda: None
    win.history_page.refresh()
    req = DownloadRequest(url='https://pelda.hu/lista', output_dir='D:', mode=Mode.AUDIO, playlist=True)
    win.lists.remember(ListSeen('k', 'Reggeli futás', ['a'], []), req, 'YouTube', 'D:')
    win.lists_page.refresh()
    win.queue_page.update_task(Task(req, 'Reggeli futás', status=Status.DOWNLOADING, percent=62, speed=18.4 * MB, eta=3725,
                                    playlist_count=112, playlist_done=48, playlist_active=16))


def tables(win):
    return ((QUEUE, win.queue_page.table), (HISTORY, win.history_page.table), (LISTS, win.lists_page.table))


def colours(img, box: QRect) -> set[str]:
    return {img.pixelColor(x, y).name() for x in range(box.left(), box.right() + 1) for y in range(box.top(), box.bottom() + 1)}


# ---------------------------------------------------------------- the tick (US-72)
@all_themes
def test_a_checked_box_has_a_tick(win, theme):
    win.set_theme(theme)
    line = palette(theme)['accent_line'].lower()
    box = QCheckBox('Pipa', win)
    box.setChecked(True)
    box.show()
    settle()
    inside = QRect(4, box.height() // 2 - 6, 12, 12)
    seen = colours(box.grab().toImage(), inside)
    assert line in seen and max(contrast(c, line) for c in seen) >= 4.5
    box.setChecked(False)
    assert line not in colours(box.grab().toImage(), inside)
    box.setEnabled(False)
    box.setChecked(True)                                               # ticked, but it does nothing now
    seen = colours(box.grab().toImage(), inside)
    assert line not in seen and max(contrast(c, palette(theme)['muted']) for c in seen) >= 4.5


@all_themes
def test_the_ticked_songs_of_a_list_have_a_tick(win, theme):
    win.set_theme(theme)
    analysed(win.download_page, LIST)
    picker = win.download_page.track_picker
    line = palette(theme)['accent_line'].lower()

    def box():
        row = picker.list.visualItemRect(picker.list.item(0))
        return colours(picker.list.viewport().grab().toImage(), QRect(row.left(), row.top(), 34, row.height()))
    seen = box()
    assert line in seen and max(contrast(c, line) for c in seen) >= 4.5
    picker.set_checked(1, False)
    assert line not in box()


# ---------------------------------------------------------------- tables
@all_themes
def test_the_upper_corners_of_the_tables_are_round(win, theme):
    win.set_theme(theme)
    fill_tables(win)
    ground = palette(theme)['bg'].lower()
    for page, table in tables(win):
        win.go(page)
        settle()
        img, at = win.grab().toImage(), table.mapTo(win, QPoint(0, 0))
        for x in (0, 1, table.width() - 2, table.width() - 1):
            assert img.pixelColor(at.x() + x, at.y() + 1).name() == ground, (page, x)
        assert img.pixelColor(at.x() + 30, at.y() + 5).name() == palette(theme)['side'].lower()


@pytest.mark.parametrize('width', [1280, 980])
def test_the_captions_stand_above_their_columns(win, width):
    fill_tables(win)
    win.resize(width, 700)
    for page, table in tables(win):
        win.go(page)
        settle()
        img, ratio = table.grab().toImage(), table.devicePixelRatioF()
        side, panel = QColor(palette('dark')['side']), QColor(palette('dark')['panel'])
        head = table.horizontalHeader()

        def first(ground, x, width, y, height):
            """Where the first dot is that is not the ground."""
            return next(c for c in range(x, x + width) if any(img.pixelColor(int(c * ratio), int(r * ratio)) != ground
                                                              for r in range(y, y + height)))
        for i in range(table.columnCount()):
            if table.isColumnHidden(i):
                continue
            x, w = head.sectionViewportPosition(i) + 1, head.sectionSize(i) - 2
            caption = first(side, x + 4, w, 8, head.height() - 16)
            cell = table.cellWidget(0, i)
            y = cell.mapTo(table, QPoint(0, 0)).y()
            skip = 32 if page == QUEUE and i == 0 else 4               # the handle that moves the row
            assert abs(caption - first(panel, x + skip, w, y + 2, cell.height() - 4)) <= 3, (page, table.horizontalHeaderItem(i).text())


def test_the_format_fits_in_the_history(win):
    fill_tables(win)
    win.go(HISTORY)
    settle()
    table = win.history_page.table
    assert [table.isColumnHidden(i) for i in range(6)] == [False] * 6
    for i in range(1, 5):
        assert QLabel.text(table.cellWidget(0, i)) == table.cellWidget(0, i).text(), i
    assert QLabel.text(table.cellWidget(0, 2)) == LONGEST


def test_a_very_long_source_does_not_push_the_titles_out(win):
    fill_tables(win)
    win.history.items[0]['site'] = 'egy-nagyon-hosszu-nevu-oldal.valahol-messze.pelda.hu'
    win.history_page.refresh()
    win.go(HISTORY)
    settle()
    table = win.history_page.table
    assert table.columnWidth(1) == 240 and table.columnWidth(0) >= 150
    assert QLabel.text(table.cellWidget(0, 1)).endswith('…') and table.cellWidget(0, 1).toolTip().endswith('pelda.hu')


# ---------------------------------------------------------------- the smallest window
def test_history_in_the_smallest_window(win):
    fill_tables(win)
    win.resize(980, 680)
    win.go(HISTORY)
    settle()
    page = win.history_page
    assert not page.search.geometry().intersects(page.clear_btn.geometry())
    words = next(lb for lb in page.findChildren(QLabel) if lb.text().startswith('A befejezett'))
    assert words.height() >= words.heightForWidth(words.width()) and words.geometry().right() < page.search.x()
    hidden = [page.COLS[i] for i in range(6) if page.table.isColumnHidden(i)]
    assert hidden == ['Formátum', 'Méret'] and page.table.columnWidth(0) >= 200
    assert LONGEST in page.table.cellWidget(0, 0).toolTip() and '1023,0 MB' in page.table.cellWidget(0, 0).toolTip()
    win.resize(1280, 800)
    settle()
    assert not page.table.isColumnHidden(2) and not page.table.isColumnHidden(3)


def test_the_remaining_time_is_whole_in_the_smallest_window(win):
    fill_tables(win)
    win.go(QUEUE)
    speed = next(iter(win.queue_page.widgets.values())).speed
    for size in ((1280, 800), (980, 680)):        # how much fits depends on the letters of the system
        win.resize(*size)
        settle()
        assert QLabel.text(speed) in ('18,4 MB/s · még 1:02:05', 'még 1:02:05')
        assert speed.text() == '18,4 MB/s · még 1:02:05'


def test_the_short_text_is_only_for_too_little_room(app):
    line = Elided()
    line.setText('18,4 MB/s · még 1:02:05', 'még 1:02:05')
    for room, shown in ((2, '18,4 MB/s · még 1:02:05'), (-2, 'még 1:02:05')):
        line.resize(line.fontMetrics().horizontalAdvance('18,4 MB/s · még 1:02:05') + room, 20)
        line._fit()
        assert QLabel.text(line) == shown


def test_a_line_without_room_even_for_its_short_text(app):
    line = Elided()
    line.setText('egy hosszabb szöveg', 'rövidebb')
    line.resize(line.fontMetrics().horizontalAdvance('rövid…') + 1, 20)
    line._fit()
    assert QLabel.text(line).endswith('…') and QLabel.text(line).startswith('r')


def test_the_download_page_does_not_scroll_sideways(win):
    win.resize(980, 680)
    p = win.download_page
    subs = {code: [{'url': 'x', 'ext': 'vtt'}] for code in ('hu', 'en', 'de', 'fr', 'es')}
    analysed(p, VIDEO | {'subtitles': subs})
    assert p.subs_chip.isVisible() and p.subs_chip.y() > p.site_chip.y()               # a second line of chips
    assert p.findChild(QScrollArea).horizontalScrollBar().maximum() == 0
    assert p.analyze_btn.mapTo(p, p.analyze_btn.rect().topRight()).x() < p.width() - 14


# ---------------------------------------------------------------- the download page and the settings
@all_themes
def test_the_chosen_subtitle_is_readable_when_there_are_none(win, theme):
    win.set_theme(theme)
    p = win.download_page
    analysed(p, VIDEO)
    button = p.subs_btns['off']
    assert button.isChecked() and not button.isEnabled()
    img = button.grab().toImage()
    ground = img.pixelColor(button.width() // 2, 4).name()
    assert ground not in (palette(theme)['accent'].lower(), palette(theme)['seg_bg'].lower())     # still marked, but not as active
    assert max(contrast(c, ground) for c in colours(img, img.rect())) >= 7


def test_the_three_fields_of_stability_are_in_one_line(win):
    win.go(SETTINGS)
    settle()
    s = win.settings_page
    assert len({(w.mapTo(s, QPoint(0, 0)).y(), w.height()) for w in (s.retries, s.fragments, s.cookies)}) == 1


def test_a_square_cover_is_shown_whole(win):
    im = Image.new('RGB', (600, 600), '#80A2BC')
    ImageDraw.Draw(im).rectangle([0, 0, 600, 60], fill='#C53030')
    p = win.download_page
    analysed(p, VIDEO, png(im))
    pm = p.thumb.pixmap()
    assert p.thumb.size().toTuple() == pm.deviceIndependentSize().toSize().toTuple() == (135, 135)
    assert pm.toImage().pixelColor(pm.width() // 2, 4).red() > 150              # the top is there
    analysed(p, VIDEO | {'webpage_url': 'https://pelda.hu/2'})                  # the next one has no picture
    assert p.thumb.size().toTuple() == (240, 135) and p.thumb.text() == '▶'


@pytest.mark.parametrize('size, box', [((480, 360), (0, 45, 480, 315)), ((1280, 720), (3, 0, 1277, 720))])
def test_no_black_line_beside_the_picture(win, size, box):
    im = Image.new('RGB', size, 'black')
    im.paste('#80A2BC', box)
    analysed(win.download_page, VIDEO, png(im))
    pm = win.download_page.thumb.pixmap()
    img, (w, h) = pm.toImage(), pm.size().toTuple()
    edge = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for x in (0, w - 1) for y in range(h)]
    assert min(img.pixelColor(x, y).lightness() for x, y in edge) > 120
    assert w >= 236 and h >= 130


def test_a_broken_picture_is_no_picture(win):
    analysed(win.download_page, VIDEO, b'nem kep')
    p = win.download_page
    assert p.thumb.text() == '▶' and p.cover_lbl.text() == '♫' and p.cover_note.text() == 'Nincs borító'


# ---------------------------------------------------------------- what a list leaves behind
def test_a_bad_link_after_a_list_starts_clean(win):
    p = win.download_page
    p.audio_btn.setChecked(True)
    analysed(p, LIST)
    assert p.playlist_chk.isChecked() and p.tag_edits['title'].placeholderText() == 'számonként kitöltve'
    p.url.setText('https://pelda.hu/hibas')
    p._asked_url = 'https://pelda.hu/hibas'
    p._analyze_failed('https://pelda.hu/hibas', 'A tartalom nem található (404).')
    assert not p.playlist_chk.isChecked() and p.playlist_chk.text() == 'Teljes lejátszási lista'
    assert p.tag_edits['title'].placeholderText() == 'automatikus' and p.tag_edits['title'].isEnabled()
    assert p.track_picker.isHidden() and p.build_request().playlist is False


def test_a_tick_of_the_user_stays_after_a_bad_link(win):
    p = win.download_page
    p.playlist_chk.setChecked(True)
    p.url.setText('https://pelda.hu/hibas')
    p._asked_url = 'https://pelda.hu/hibas'
    p._analyze_failed('https://pelda.hu/hibas', 'Nincs hálózat.')
    assert p.playlist_chk.isChecked()


def test_a_list_leaves_nothing_after_several_links(win):
    p = win.download_page
    analysed(p, LIST)
    p.url.setText('https://pelda.hu/1 https://pelda.hu/2')
    p.url.setText('https://pelda.hu/1')
    assert not p.playlist_chk.isChecked() and p.playlist_chk.text() == 'Teljes lejátszási lista'
