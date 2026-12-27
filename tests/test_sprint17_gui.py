"""Sprint 17 GUI (offscreen Qt), built after sprint17-terv/: the switch for more downloads at once (US-64), and the
two new states of a row (US-63, US-64)."""
import json
import os
import threading
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel  # noqa: E402
from test_sprint12_gui import wait_until  # noqa: E402
from test_sprint17_pace import Site, quickly  # noqa: E402, F401

from blokimusic.core import drive  # noqa: E402
from blokimusic.core.engine import COPYING, Engine  # noqa: E402
from blokimusic.core.job import DownloadPaused  # noqa: E402
from blokimusic.core.models import DownloadRequest, DownloadResult, Progress, Status  # noqa: E402
from blokimusic.core.pace import TOP, YOUTUBE  # noqa: E402
from blokimusic.core.queue import DownloadQueue, Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.queue_page import state_text  # noqa: E402
from blokimusic.gui.theme import THEMES  # noqa: E402

COPIED, HELD = 'Másolás a mappába', 'Várakozik, mert az oldal most túlterhelt'


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def start(app, tmp_path):
    """Starts the program again and again with the same settings."""
    path, windows = str(tmp_path / 's.json'), []

    def go(engine=None, **settings) -> MainWindow:
        if settings or not os.path.exists(path):
            Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, clipboard_links=False,
                     check_updates=False, **settings).save(path)
        w = MainWindow(path, str(tmp_path / 'h.json'), engine=engine or Engine())
        w.resize(1280, 820)
        w.show()
        windows.append(w)
        return w
    go.path = path
    yield go
    for w in windows:
        w.queue.cancel_all()
        w.queue.wait(10)
        w.saved.close()
        QApplication.processEvents()
        w.hide()


def _open_settings(win):
    """The page is laid out when it is first seen."""
    page = win.settings_page
    win.go(next(i for i in range(win.stack.count()) if win.stack.widget(i) is page))
    assert wait_until(lambda: page.auto_chk.isVisible() and page.auto_chk.y() > page.list_parallel.y() + 20)
    return page


def _add(win, count, url='http://helyi/{}') -> list[Task]:
    return [win.queue.add(DownloadRequest(url=url.format(n), output_dir=win.settings.output_dir), f'{n}. dal')
            for n in range(1, count + 1)]


def _says(win, task) -> str:
    """What is written under the title of a row, without the link."""
    row = win.queue_page.widgets.get(task.id)
    return row.sub.text().split(' · ')[0] if row else ''


class Web(Engine):
    """The program's engine, with the downloads of a pretended site."""

    def __init__(self, site):
        super().__init__()
        self.site = site

    def download(self, *args, **kw):
        return self.site.download(*args, **kw)


# ---------------------------------------------------------------- the switch
def test_the_switch_is_on_and_says_its_limits(start):
    page = start().settings_page
    assert page.auto_chk.isChecked()
    texts = ' '.join(w.text() for kind in (QCheckBox, QLabel) for w in page.findChildren(kind))
    assert f'legfeljebb {TOP}' in texts and f'A YouTube-ról legfeljebb {YOUTUBE}' in texts


def test_who_updates_gets_it_switched_on(start):
    start(max_parallel=2).hide()
    with open(start.path, encoding='utf-8') as f:
        saved = json.load(f)
    del saved['auto_parallel']                           # as 2.3.0 wrote it
    with open(start.path, 'w', encoding='utf-8') as f:
        json.dump(saved, f)
    win = start()
    assert win.queue.auto and win.settings_page.auto_chk.isChecked() and win.queue.max_parallel == 2


def test_the_switch_works_at_once_and_is_remembered(start):
    win = start()
    assert win.queue.auto
    win.settings_page.auto_chk.click()
    assert win.queue.auto                                # only „Mentés” makes it so
    win.settings_page.save_btn.click()
    assert not win.queue.auto and (win.queue.max_parallel, win.queue.list_parallel) == (3, 8)
    again = start()
    assert not again.queue.auto and not again.settings_page.auto_chk.isChecked()
    again.settings_page.auto_chk.click()
    again.settings_page.save_btn.click()
    assert again.queue.auto and Settings.load(start.path).auto_parallel


def test_saving_something_else_does_not_start_the_pace_again(start):
    win = start()
    before = win.queue._pace
    win.settings_page.template.setText('%(id)s')
    win.settings_page.save_btn.click()
    assert win.queue._pace is before


def test_the_tab_key_follows_what_is_on_the_screen(start):
    page = _open_settings(start())
    order, w = [], page.parallel
    for _ in range(12):
        order += [w] if w in (page.parallel, page.list_parallel, page.auto_chk, page.theme) else []
        w = w.nextInFocusChain()
    assert order == [page.parallel, page.list_parallel, page.auto_chk, page.theme]
    tops = [w.mapTo(page, w.rect().topLeft()).y() for w in order]
    assert tops[0] == tops[1] < tops[2] < tops[3]


@pytest.mark.parametrize('theme', [key for _, key in THEMES])
@pytest.mark.parametrize('width', [1280, 900])
def test_the_texts_fit_in_every_theme(start, theme, width):
    win = start(theme=theme)
    win.resize(width, 820)
    chk = _open_settings(win).auto_chk
    assert chk.width() >= chk.sizeHint().width()
    hint = next(w for w in win.settings_page.findChildren(QLabel) if w.text().startswith('A fenti két számról'))
    assert hint.height() >= hint.heightForWidth(hint.width())
    assert chk.mapTo(win, chk.rect().bottomLeft()).y() <= hint.mapTo(win, hint.rect().topLeft()).y()


def test_more_run_from_the_window_too_until_it_is_switched_off(start, quickly):  # noqa: F811
    site = Site(took=0.3)
    win = start(engine=Web(site), max_parallel=1)
    _add(win, 60)
    assert wait_until(lambda: site.now > 3 and int(win.queue_page.summary.text().split(' fut')[0]) > 3, 20)
    win.settings_page.auto_chk.click()
    win.settings_page.save_btn.click()
    assert wait_until(lambda: site.now <= 1, 5)
    site.peak = 0
    wait_until(lambda: False, 1)
    assert site.peak == 1


# ---------------------------------------------------------------- the rows
def _row(status, **kw) -> Task:
    return Task(DownloadRequest(url='http://helyi/1', output_dir='x'), 'Dal', status=status, **kw)


def test_what_a_row_says():
    assert state_text(_row(Status.PROCESSING, copying=True)) == COPIED
    held = _row(Status.QUEUED, again=1, not_before=time.monotonic() + 60)
    assert state_text(held, 3) == HELD
    held.not_before = time.monotonic() - 1
    assert state_text(held, 3) == 'Várakozik, 3. a sorban'
    held.not_before, held.status = time.monotonic() + 60, Status.PAUSED
    assert state_text(held) == Status.PAUSED.value
    stopping = _row(Status.PROCESSING, copying=True)
    stopping.job.pause.set()
    assert state_text(stopping) == 'Szüneteltetés…'


class Copying(Engine):
    """Its file is ready, and is on its way to the slow drive until `go` is set."""

    def __init__(self):
        super().__init__()
        self.go = threading.Event()

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        on_progress(Progress(Status.DOWNLOADING, 100.0))
        while not self.go.wait(0.01):
            if job.pause.is_set() or cancel.is_set():
                raise DownloadPaused
            on_progress(Progress(Status.PROCESSING, 41.0, message=COPYING))
        return DownloadResult([], 'Dal')


def test_the_row_says_that_the_file_is_being_copied(start):
    engine = Copying()
    win = start(engine=engine)
    task, = _add(win, 1)
    assert wait_until(lambda: _says(win, task) == COPIED)
    row = win.queue_page.widgets[task.id]
    assert row.percent.text() == '41%' and row.bar.property('state') == 'proc'
    row.pause.click()
    assert wait_until(lambda: _says(win, task) == Status.PAUSED.value)
    engine.go.set()
    row.pause.click()
    assert wait_until(lambda: _says(win, task) == Status.DONE.value)


def test_the_row_says_why_it_waits_only_while_that_is_so(start, quickly):  # noqa: F811
    """After the site's break it waits for its turn like the others, even if nothing else happens in the queue."""
    win = start(engine=Web(Site(took=60, most=1)), max_parallel=2)
    first, second = _add(win, 2)
    assert wait_until(lambda: _says(win, second) == HELD) and first.running and second.again == 1
    win.queue._full = lambda task: True                  # no place for it yet
    assert wait_until(lambda: _says(win, second) == 'Várakozik, 1. a sorban', 5)


def test_the_queue_tells_when_the_break_is_over(quickly, monkeypatch):  # noqa: F811
    told = []
    q = DownloadQueue(Site(took=3), max_parallel=1, on_update=lambda t: told.append((t.id, t.held_back)), auto=True)
    monkeypatch.setattr(q, '_full', lambda t: t is waiting)
    waiting = _row(Status.QUEUED, again=1, not_before=time.monotonic() + 0.4)
    q._tasks.append(waiting)
    q.add(DownloadRequest(url='http://helyi/2', output_dir='x'))
    end = time.time() + 3
    while (waiting.id, False) not in told and time.time() < end:
        time.sleep(0.01)
    assert told.count((waiting.id, False)) == 1 and waiting.status is Status.QUEUED
    q.cancel_all()
    assert q.wait(10)


# ---------------------------------------------------------------- the uninstaller
def test_the_uninstaller_deletes_the_same_folder_that_the_program_uses(monkeypatch):
    monkeypatch.setattr(drive.os, 'name', 'nt')
    monkeypatch.setenv('LOCALAPPDATA', '/helyi')
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, 'packaging', 'blokimusic.iss'), encoding='utf-8-sig') as f:
        iss = f.read()
    folder = '/'.join(drive.work_root().replace('\\', '/').split('/')[-2:])
    assert f'Type: filesandordirs; Name: "{{localappdata}}\\{folder}"'.replace('/', '\\') in iss.replace('/', '\\')
