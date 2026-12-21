"""Sprint 11 GUI (offscreen Qt), US-43: "Újra" on a failed or cancelled row, the automatic retry shows
in the row, the status comes first in the row's second line. Built after sprint11-terv/1-2."""
import os
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from blokimusic.core.engine import BlokiMusicError, Engine  # noqa: E402
from blokimusic.core.models import DownloadRequest, DownloadResult, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.pages import QueuePage  # noqa: E402
from blokimusic.gui.theme import THEMES  # noqa: E402

SHOTS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'screens')
URL = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def wait_until(cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def _task(tmp_path, status, **kw) -> Task:
    t = Task(DownloadRequest(url=URL, output_dir=str(tmp_path)), 'Me at the zoo')
    t.status = status
    for k, v in kw.items():
        setattr(t, k, v)
    return t


def _row(page: QueuePage, task: Task):
    row = page.rows[task.id]
    sub = page.table.cellWidget(row, 0).findChildren(QLabel)[1]
    btn = page.table.cellWidget(row, 5).findChild(QPushButton)
    return sub, btn


@pytest.mark.parametrize('status, text, kind', [
    (Status.QUEUED, 'Mégse', 'danger'), (Status.DOWNLOADING, 'Mégse', 'danger'),
    (Status.PROCESSING, 'Mégse', 'danger'), (Status.DONE, 'Mappa', 'small'),
    (Status.ERROR, 'Újra', 'small'), (Status.CANCELLED, 'Újra', 'small'),
])
def test_every_row_has_a_working_button(app, tmp_path, status, text, kind):
    page = QueuePage()
    task = _task(tmp_path, status, error='Valami hiba.' if status is Status.ERROR else '')
    page.update_task(task)
    _, btn = _row(page, task)
    assert (btn.text(), btn.objectName(), btn.isEnabled()) == (text, kind, True)
    assert btn.toolTip()


def test_status_comes_first_in_the_second_line(app, tmp_path):
    page = QueuePage()
    cases = [
        (_task(tmp_path, Status.QUEUED), f'Várakozik · {URL}'),
        (_task(tmp_path, Status.CANCELLED, percent=40.0), f'Megszakítva · {URL}'),
        (_task(tmp_path, Status.DONE, percent=100.0), f'Kész · {URL}'),
        (_task(tmp_path, Status.DOWNLOADING, retry=1), f'Újrapróbálás… · {URL}'),
        (_task(tmp_path, Status.ERROR, error='A szerver megtagadta a hozzáférést (403).'),
         'Hiba: A szerver megtagadta a hozzáférést (403).'),
    ]
    for task, want in cases:
        page.update_task(task)
        sub, _ = _row(page, task)
        assert sub.text() == want
    err_sub, _ = _row(page, cases[-1][0])
    assert err_sub.objectName() == 'errorText'


def test_buttons_signal_the_right_action(app, tmp_path):
    page = QueuePage()
    retried, cancelled = [], []
    page.retry_requested.connect(retried.append)
    page.cancel_requested.connect(cancelled.append)
    failed, running = _task(tmp_path, Status.ERROR, error='x'), _task(tmp_path, Status.DOWNLOADING)
    for t in (failed, running):
        page.update_task(t)
    _row(page, failed)[1].click()
    _row(page, running)[1].click()
    assert retried == [failed.id] and cancelled == [running.id]


def test_a_retried_row_gets_its_cancel_button_back(app, tmp_path):
    page = QueuePage()
    task = _task(tmp_path, Status.CANCELLED)
    page.update_task(task)
    task.status = Status.DOWNLOADING
    page.update_task(task)
    _, btn = _row(page, task)
    assert (btn.text(), btn.objectName(), btn.isEnabled()) == ('Mégse', 'danger', True)


class _FailsOnce(Engine):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        self.calls += 1
        if self.calls == 1:
            raise BlokiMusicError('A szerver megtagadta a hozzáférést (403), újrapróbálás után is.')
        path = os.path.join(req.output_dir, 'Me at the zoo.mp4')
        with open(path, 'wb') as f:
            f.write(b'x')
        return DownloadResult([path], 'Kész')


def test_retry_from_the_queue_finishes_the_download(app, tmp_path):
    eng = _FailsOnce()
    w = MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'), engine=eng)
    w.resize(1280, 560)
    w.show()
    try:
        task = w._enqueue(DownloadRequest(url=URL, output_dir=str(tmp_path)), 'Me at the zoo')
        assert wait_until(lambda: task.status is Status.ERROR)
        page = w.queue_page
        sub, btn = _row(page, task)
        assert btn.text() == 'Újra' and sub.text().startswith('Hiba: A szerver megtagadta')
        assert 'hibás' in page.summary.text()
        btn.click()
        assert wait_until(lambda: task.status is Status.DONE and _row(page, task)[1].text() == 'Mappa')
        assert eng.calls == 2 and page.table.rowCount() == 1           # same row, not a new one
        assert _row(page, task)[0].text() == f'Kész · {URL}'
        assert [h['title'] for h in w.history.items] == ['Me at the zoo']  # recorded once
        assert 'hibás' not in page.summary.text()
    finally:
        w.queue.wait(10)
        w.hide()


def test_queue_screenshots_in_every_theme(app, tmp_path):
    w = MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'))
    w.banner.hide()
    w.resize(1280, 560)
    w.show()
    try:
        rows = [
            _task(tmp_path, Status.DOWNLOADING, percent=18.0, speed=9 * 1048576, eta=52, retry=1),
            _task(tmp_path, Status.ERROR, error='A szerver megtagadta a hozzáférést (403), újrapróbálás után is. '
                                                 'Próbáld újra kicsit később.'),
            _task(tmp_path, Status.CANCELLED, percent=40.0),
            _task(tmp_path, Status.DONE, percent=100.0),
        ]
        for t in rows:
            w.queue_page.update_task(t)
        w.go(1)
        os.makedirs(SHOTS, exist_ok=True)
        for _, theme in THEMES:
            w.set_theme(theme)
            QApplication.processEvents()
            img = w.grab()
            assert not img.isNull()
            img.save(os.path.join(SHOTS, f'sprint11-sor-{theme}.png'))
    finally:
        w.hide()
