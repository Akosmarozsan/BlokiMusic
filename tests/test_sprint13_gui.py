"""Sprint 13, GUI: the "Elemek" column says how many items a playlist has, how many are ready and how many
are downloading right now (US-56)."""
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication  # noqa: E402

from blokimusic.core.models import DownloadRequest, LeftOut, Mode, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.queue_page import FORMAT, ITEMS, QueuePage, items_text  # noqa: E402
from blokimusic.gui.theme import THEMES  # noqa: E402

LONG = 'Naplemente a Balatonon, teljes drónfelvétel kísérőzenével, 4K-ban'


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def win(app, tmp_path):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, check_updates=False,
             clipboard_links=False).save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'))
    w.resize(1280, 680)
    w.show()
    w.go(1)
    yield w
    w.hide()


def _task(tmp_path, status, title='Cím', playlist=False, **state) -> Task:
    t = Task(DownloadRequest(url='https://pelda.hu/lista', output_dir=str(tmp_path), mode=Mode.AUDIO, playlist=playlist), title)
    t.status = status
    for k, v in state.items():
        setattr(t, k, v)
    return t


def _album(tmp_path, status=Status.DOWNLOADING, **state) -> Task:
    return _task(tmp_path, status, 'Első Album', True, **({'playlist_count': 12, 'playlist_done': 4,
                                                          'playlist_active': 6, 'percent': 48.0} | state))


@pytest.mark.parametrize('state, texts', [
    (dict(status=Status.QUEUED, playlist_done=0, playlist_active=0), ('12 elem', '')),
    (dict(), ('4 / 12 kész', '6 töltődik most')),
    (dict(playlist_done=0, playlist_active=1), ('0 / 12 kész', '1 töltődik most')),
    # an item that was left out is finished, but it is not ready
    (dict(playlist_done=5, playlist_failed=1), ('4 / 12 kész', '6 töltődik most')),
    (dict(status=Status.PAUSED, playlist_active=0), ('4 / 12 kész', '')),
    (dict(status=Status.DONE, playlist_done=12, playlist_active=0, playlist_failed=1,
          skipped=[LeftOut('Törölt dal', 'nem elérhető')]), ('11 / 12 kész', '1 kimaradt')),
    (dict(playlist_count=None, playlist_done=0, playlist_active=0), ('', '')),
])
def test_what_the_column_says(app, tmp_path, state, texts):
    assert items_text(_album(tmp_path, **state)) == texts
    assert items_text(_task(tmp_path, Status.DOWNLOADING)) == ('', '')


def test_the_column_is_there_only_with_a_playlist(app, tmp_path):
    page = QueuePage()
    song, album = _task(tmp_path, Status.DOWNLOADING), _album(tmp_path)
    page.update_task(song)
    assert page.table.isColumnHidden(ITEMS)
    page.update_task(album)
    assert not page.table.isColumnHidden(ITEMS)
    row = page.widgets[album.id]
    assert (row.items.text(), row.active.text(), row.active.objectName()) == ('4 / 12 kész', '6 töltődik most', 'active')
    assert page.widgets[song.id].items.text() == '' and page.widgets[song.id].active.isHidden()
    page.rebuild([song])
    assert page.table.isColumnHidden(ITEMS)


def test_the_header_counts_every_item_downloading(app, tmp_path):
    page = QueuePage()
    page.update_task(_task(tmp_path, Status.DOWNLOADING))
    assert page.summary.text() == '1 fut'
    page.update_task(_album(tmp_path))
    assert page.summary.text() == '2 fut · 7 elem egyszerre'


def test_a_long_title_ends_in_dots(win, tmp_path):
    t = _task(tmp_path, Status.DOWNLOADING, LONG)
    page = win.queue_page
    page.update_task(_album(tmp_path))
    page.update_task(t)
    win.resize(1000, 680)
    QApplication.processEvents()
    title = page.widgets[t.id].title
    assert title.text() == LONG
    shown = super(type(title), title).text()
    assert shown.endswith('…') and LONG.startswith(shown[:-1])
    assert title.fontMetrics().horizontalAdvance(shown) <= title.width()


def test_narrow_window_still_shows_the_items(win, tmp_path):
    page = win.queue_page
    page.update_task(_album(tmp_path))
    win.resize(980, 680)
    QApplication.processEvents()
    assert page.table.isColumnHidden(FORMAT) and not page.table.isColumnHidden(ITEMS)
    row = page.widgets[next(iter(page.widgets))]
    assert row.active.sizeHint().width() <= row.active.width()
    assert page.table.columnWidth(0) >= 150       # 180 with the program's own letters, less with wider ones
    assert row.pause.geometry().right() < row.main.geometry().left()      # the buttons do not touch


@pytest.mark.parametrize('width', [1280, 980])
def test_the_counters_fit_with_larger_letters_too(win, tmp_path, width):
    page, album = win.queue_page, _album(tmp_path)
    win.resize(width, 680)
    page.update_task(album)
    row = page.widgets[album.id]
    row.active.setStyleSheet('font-size: 15pt')
    page.update_task(album)
    QApplication.processEvents()
    assert 128 < row.active.sizeHint().width() <= row.active.width()


@pytest.mark.parametrize('theme', [t for _, t in THEMES])
def test_screenshots(win, tmp_path, theme):
    win.set_theme(theme)
    for t in (_album(tmp_path, speed=14.2 * 1048576, eta=38), _task(tmp_path, Status.DOWNLOADING, LONG, percent=62.0, speed=8e6, eta=41),
              _album(tmp_path, Status.PAUSED, playlist_count=30, playlist_done=8, playlist_active=0),
              _album(tmp_path, Status.QUEUED, playlist_done=0, playlist_active=0, percent=0.0),
              _album(tmp_path, Status.DONE, playlist_done=12, playlist_active=0, percent=100.0, skipped=[LeftOut('a', 'b')])):
        win.queue_page.update_task(t)
    out = os.environ.get('BLOKI_SHOTS') or str(tmp_path)
    for w in (1280, 980):
        win.resize(w, 560)
        QApplication.processEvents()
        assert win.grab().save(os.path.join(out, f'sor-{theme}-{w}.png'))


# ---------------------------------------------------------------- US-55: how many items of a list at once
def test_items_at_once_can_be_chosen(win):
    s = win.settings_page
    assert win.queue.list_parallel == 8 and s.list_parallel.currentData() == 8
    assert [s.list_parallel.itemData(i) for i in range(s.list_parallel.count())] == list(range(1, 9))
    s.list_parallel.setCurrentIndex(s.list_parallel.findData(5))
    s.save_btn.click()
    assert (win.queue.max_parallel, win.queue.list_parallel) == (3, 5)
    saved = Settings.load(win.settings_path)
    assert (saved.max_parallel, saved.list_parallel) == (3, 5)


@pytest.mark.parametrize('theme', [t for _, t in THEMES])
def test_settings_screenshots(win, tmp_path, theme):
    win.go(3)
    win.set_theme(theme)
    win.resize(1100, 680)
    QApplication.processEvents()
    out = os.environ.get('BLOKI_SHOTS') or str(tmp_path)
    assert win.grab().save(os.path.join(out, f'beall-{theme}.png'))
