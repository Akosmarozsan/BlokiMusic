"""Sprint 12 GUI (offscreen Qt), built after sprint12-terv/: pause and continue in each row and for all
rows (US-53), the order by dragging, by keys and from the menu (US-54), playlists side by side (US-51)."""
import os
import threading
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from yt_dlp.utils import DownloadCancelled  # noqa: E402

from blokimusic.core.engine import Engine  # noqa: E402
from blokimusic.core.job import DownloadPaused  # noqa: E402
from blokimusic.core.models import DownloadRequest, DownloadResult, Progress, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.queue_page import FORMAT, QueuePage, fmt_eta, state_text  # noqa: E402
from blokimusic.gui.theme import THEMES  # noqa: E402

SHOTS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'screens')
URL = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def wait_until(cond, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def _task(tmp_path, status, title='Dal', **kw) -> Task:
    req = DownloadRequest(url=URL, output_dir=str(tmp_path), playlist=kw.pop('playlist', False))
    t = Task(req, title, status=status)
    for k, v in kw.items():
        setattr(t, k, v)
    return t


class WaitingEngine(Engine):
    """A download runs until go[title] is set, or it is paused or cancelled."""

    def __init__(self):
        super().__init__()
        self.go: dict[str, threading.Event] = {}
        self.started: list[str] = []

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        self.started.append(req.url)
        while not self.go.setdefault(req.url, threading.Event()).wait(0.005):
            if cancel.is_set():
                raise DownloadCancelled('cancelled')
            if job.pause.is_set():
                raise DownloadPaused
            on_progress(Progress(Status.DOWNLOADING, 40.0, speed=2 * 1048576, eta=75))
        return DownloadResult([], req.url)


@pytest.fixture
def win(app, tmp_path):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, max_parallel=1,
             clipboard_links=False, check_updates=False).save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'), engine=WaitingEngine())
    w.resize(1280, 680)
    w.show()
    w.go(1)
    yield w
    w.queue.cancel_all()
    w.queue.wait(10)
    QApplication.processEvents()
    w.hide()


def _add(win, *names) -> list[Task]:
    tasks = [win.queue.add(DownloadRequest(url=n, output_dir=win.settings.output_dir), n) for n in names]
    assert wait_until(lambda: all(t.id in win.queue_page.rows for t in tasks) and tasks[0].running)
    return tasks


def _titles(page: QueuePage) -> list[str]:
    return [page.tasks[i].title for i in page.order()]


# ---------------------------------------------------------------- what a row says
def test_the_second_line_says_what_is_going_on(app, tmp_path):
    t = _task(tmp_path, Status.QUEUED)
    assert state_text(t, 3) == 'Várakozik, 3. a sorban'
    t.status, t.playlist_active = Status.DOWNLOADING, 3       # how many at once: the Elemek column (US-56)
    assert state_text(t) == 'Letöltés'
    t.job.pause.set()
    assert state_text(t) == 'Szüneteltetés…'
    t.status = Status.PAUSED
    assert state_text(t) == 'Szünetel'
    t.status, t.skipped = Status.DONE, [('Hiányzó dal', 'A tartalom nem található (404).')]
    assert state_text(t) == 'Kész, 1 elem kimaradt'
    page = QueuePage()
    page.update_task(t)
    assert 'Hiányzó dal: A tartalom nem található (404).' in page.widgets[t.id].sub.toolTip()
    assert [fmt_eta(s) for s in (None, 5, 75, 3725)] == ['', '0:05', '1:15', '1:02:05']


def test_playlist_row_counts_the_finished_items(app, tmp_path):
    page = QueuePage()
    t = _task(tmp_path, Status.DOWNLOADING, 'Album', playlist=True, playlist_count=12, playlist_done=4,
              playlist_active=3, percent=41.0, speed=9.4 * 1048576, eta=74)
    page.update_task(t)
    row = page.widgets[t.id]
    assert row.title.text() == 'Album' and row.items.text() == '4 / 12 kész' and row.speed.text() == '9,4 MB/s · még 1:14'
    assert row.percent.text() == '41%'


@pytest.mark.parametrize('status, pause, handle', [
    (Status.QUEUED, 'Szünet', True), (Status.DOWNLOADING, 'Szünet', False), (Status.PAUSED, 'Folytatás', True),
    (Status.DONE, None, False), (Status.ERROR, None, False), (Status.CANCELLED, None, False)])
def test_pause_button_and_handle_only_where_they_work(app, tmp_path, status, pause, handle):
    page = QueuePage()
    t = _task(tmp_path, status)
    page.update_task(t)
    row = page.widgets[t.id]
    assert row.pause.isHidden() is (pause is None) and row.handle.isHidden() is not handle
    if pause:
        assert row.pause.text() == pause and row.pause.toolTip()


def test_the_summary_counts_and_adds_up_the_speed(app, tmp_path):
    page = QueuePage()
    assert page.summary.text() == 'A sor üres.' and page.all_btn.isHidden()
    for t in (_task(tmp_path, Status.DOWNLOADING, speed=1048576.0), _task(tmp_path, Status.DOWNLOADING, speed=2097152.0),
              _task(tmp_path, Status.QUEUED), _task(tmp_path, Status.PAUSED), _task(tmp_path, Status.DONE)):
        page.update_task(t)
    assert page.summary.text() == '2 fut · 1 várakozik · 1 szünetel · 1 kész · összesen 3,0 MB/s'


# ---------------------------------------------------------------- pause
def test_pause_and_continue_from_the_row(win):
    a, b = _add(win, 'a', 'b')
    row = win.queue_page.widgets[a.id]
    assert wait_until(lambda: a.percent == 40.0)
    row.pause.click()
    assert wait_until(lambda: a.status is Status.PAUSED and row.pause.text() == 'Folytatás')
    assert wait_until(lambda: b.running) and row.bar.value() == 400        # what it had stays visible
    assert win.nav_buttons[1].text() == 'Sor  (2)'
    row.pause.click()
    assert wait_until(lambda: a.status is Status.QUEUED and row.pause.text() == 'Szünet')
    assert wait_until(lambda: 'b' in win.engine.go)
    win.engine.go['b'].set()
    assert wait_until(lambda: a.running)
    win.engine.go['a'].set()
    assert wait_until(lambda: a.status is Status.DONE and row.pause.isHidden())


def test_pause_all_then_continue_all(win):
    tasks = _add(win, 'a', 'b', 'c')
    btn = win.queue_page.all_btn
    assert not btn.isHidden() and btn.text() == 'Összes szüneteltetése'
    btn.click()
    assert wait_until(lambda: all(t.status is Status.PAUSED for t in tasks) and btn.text() == 'Összes folytatása')
    assert win.engine.started == ['a']
    btn.click()
    assert wait_until(lambda: tasks[0].running and btn.text() == 'Összes szüneteltetése')
    win.queue.cancel_all()
    assert wait_until(lambda: btn.isHidden())


def test_closing_with_a_paused_download_asks_first(win, monkeypatch):
    from blokimusic.gui import main_window as mw
    a, = _add(win, 'a')
    win.queue.pause(a.id)
    assert wait_until(lambda: a.status is Status.PAUSED)
    asked = []
    monkeypatch.setattr(mw.QMessageBox, 'question', lambda *args: asked.append(args[2]) or mw.QMessageBox.No)
    assert win.close() is False
    assert len(asked) == 1 and a.status is Status.PAUSED


# ---------------------------------------------------------------- order
def _mouse(kind, widget, pos: QPoint, button=Qt.LeftButton):
    QApplication.sendEvent(widget, QMouseEvent(kind, QPointF(widget.mapFromGlobal(pos)), QPointF(pos), button,
                                               Qt.LeftButton, Qt.NoModifier))


def _drag_to(page: QueuePage, task: Task, before: Task | None):
    """Presses the row's handle, moves to the upper edge of `before` (None: under the last row), lets go."""
    handle, view = page.widgets[task.id].handle, page.table.viewport()
    if before is None:
        last = page.rows[page.order()[-1]]
        y = page.table.rowViewportPosition(last) + page.table.rowHeight(last) - 2
    else:
        y = page.table.rowViewportPosition(page.rows[before.id]) + 4
    _mouse(QEvent.MouseButtonPress, handle, handle.mapToGlobal(QPoint(8, 8)))
    _mouse(QEvent.MouseMove, handle, view.mapToGlobal(QPoint(20, y)))
    assert not page.drop_line.isHidden()
    _mouse(QEvent.MouseButtonRelease, handle, view.mapToGlobal(QPoint(20, y)))
    assert page.drop_line.isHidden()


def test_dragging_changes_the_order_of_the_queue(win):
    a, b, c, d = _add(win, 'a', 'b', 'c', 'd')
    page = win.queue_page
    _drag_to(page, d, b)
    assert _titles(page) == ['a', 'd', 'b', 'c'] == [t.title for t in win.queue.tasks]
    assert page.widgets[d.id].sub.text().startswith('Várakozik, 1. a sorban')
    assert page.widgets[c.id].sub.text().startswith('Várakozik, 3. a sorban')
    _drag_to(page, d, None)
    assert _titles(page) == ['a', 'b', 'c', 'd'] == [t.title for t in win.queue.tasks]
    _drag_to(page, b, c)                                                   # dropped where it was
    assert _titles(page) == ['a', 'b', 'c', 'd']
    _drag_to(page, c, b)
    win.engine.go['a'].set()
    assert wait_until(lambda: c.running)                                   # and it really comes next
    assert win.engine.started == ['a', 'c']


def test_arrow_keys_and_menu_change_the_order(win):
    a, b, c, d = _add(win, 'a', 'b', 'c', 'd')
    page = win.queue_page
    handle = page.widgets[d.id].handle
    QTest.keyClick(handle, Qt.Key_Up)
    assert _titles(page) == ['a', 'b', 'd', 'c']
    QTest.keyClick(handle, Qt.Key_Up)
    QTest.keyClick(handle, Qt.Key_Up)                                      # above it runs 'a': stays
    assert _titles(page) == ['a', 'd', 'b', 'c']
    QTest.keyClick(handle, Qt.Key_Down)
    assert _titles(page) == ['a', 'b', 'd', 'c'] == [t.title for t in win.queue.tasks]
    menu = page.row_menu(c.id)
    assert [x.text() for x in menu.actions()] == ['Legelsőnek', 'Feljebb', 'Lejjebb', 'Legutolsónak']
    assert [x.isEnabled() for x in menu.actions()] == [True, True, False, False]
    menu.actions()[0].trigger()
    assert _titles(page) == ['a', 'c', 'b', 'd']
    page.row_menu(c.id).actions()[3].trigger()
    assert _titles(page) == ['a', 'b', 'd', 'c'] == [t.title for t in win.queue.tasks]
    assert page.row_menu(a.id) is None                                     # a running one has no place


def test_order_survives_clearing_the_finished_rows(win):
    a, b, c = _add(win, 'a', 'b', 'c')
    win._move_task(c.id, b.id)
    win.engine.go['a'].set()
    assert wait_until(lambda: a.status is Status.DONE and c.running)
    win.queue_page.clear_btn.click()
    assert _titles(win.queue_page) == ['c', 'b']


# ---------------------------------------------------------------- settings and look
def test_more_parallel_downloads_can_be_chosen(win):
    s = win.settings_page
    assert [s.parallel.itemData(i) for i in range(s.parallel.count())] == list(range(1, 9))
    s.parallel.setCurrentIndex(s.parallel.findData(8))
    s.save_btn.click()
    assert win.queue.max_parallel == 8 and Settings.load(win.settings_path).max_parallel == 8


def test_narrow_window_gives_the_room_to_the_titles(win):
    page = win.queue_page
    assert not page.table.isColumnHidden(FORMAT)
    win.resize(980, 680)
    assert wait_until(lambda: page.table.isColumnHidden(FORMAT))
    assert page.table.columnWidth(0) >= 180


@pytest.mark.parametrize('theme', [t for _, t in THEMES])
def test_queue_screenshots(win, tmp_path, theme):
    win.set_theme(theme)
    for t in (_task(tmp_path, Status.DOWNLOADING, 'Első Album', playlist=True, playlist_count=12, playlist_done=4,
                    playlist_active=3, percent=41.0, speed=9.4 * 1048576, eta=74),
              _task(tmp_path, Status.PAUSED, 'Koncertfelvétel', percent=27.0), _task(tmp_path, Status.QUEUED, 'Podcast'),
              _task(tmp_path, Status.DONE, 'Esti vonat', percent=100.0)):
        win.queue_page.update_task(t)
    QApplication.processEvents()
    os.makedirs(SHOTS, exist_ok=True)
    assert win.grab().save(os.path.join(SHOTS, f'sprint12-sor-{theme}.png'))
    win.queue_page.rebuild([])
