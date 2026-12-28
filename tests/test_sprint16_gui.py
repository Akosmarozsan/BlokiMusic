"""Sprint 16 GUI (offscreen Qt), built after sprint16-terv/: the bar that offers to go on with the unfinished
downloads at the next start, and closing without a question (US-35)."""
import os
import subprocess
import sys
import textwrap
import threading

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication  # noqa: E402
from range_server import RangeServer  # noqa: E402
from test_sprint12_gui import WaitingEngine, wait_until  # noqa: E402

from blokimusic.core.models import DownloadRequest, DownloadResult, Mode, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import History, Settings  # noqa: E402
from blokimusic.gui import main_window as mw  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.notices import ResumeBar  # noqa: E402
from blokimusic.gui.theme import THEMES, palette  # noqa: E402

DOWNLOAD, QUEUE, HISTORY = 0, 1, 2


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def start(app, tmp_path, monkeypatch):
    """Starts the program again and again with the same settings folder; a question nobody expects is an error."""
    def question(*args):
        raise AssertionError(args[2])
    monkeypatch.setattr(mw.QMessageBox, 'question', question)
    path, windows = str(tmp_path / 's.json'), []
    # auto_parallel=False: one at a time on a slow machine too, not two after some seconds (US-64)
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, max_parallel=1,
             auto_parallel=False, clipboard_links=False, check_updates=False).save(path)

    def go(engine=None) -> MainWindow:
        w = MainWindow(path, str(tmp_path / 'h.json'), engine=engine or WaitingEngine())
        w.show()
        windows.append(w)
        return w
    yield go
    for w in windows:
        w.queue.cancel_all()
        w.queue.wait(10)
        w.saved.close()
        QApplication.processEvents()
        w.hide()


def _add(win, *names, **kw) -> list[Task]:
    tasks = [win.queue.add(DownloadRequest(url=n, output_dir=win.settings.output_dir, **kw), n, site='YouTube')
             for n in names]
    assert wait_until(lambda: tasks[0].percent > 0)
    return tasks


def _bar(win) -> str:
    """What the bar says; '' = it is not there."""
    from PySide6.QtGui import QTextDocument
    if win.resume_bar.isHidden():
        return ''
    doc = QTextDocument()
    doc.setHtml(win.resume_bar.text.text())
    return doc.toPlainText()


# ---------------------------------------------------------------- the offer
def test_unfinished_downloads_are_offered_at_the_next_start(start):
    first = start()
    _add(first, 'a', 'b', 'c <3')
    assert first.close() is True
    assert [t.status for t in first.queue.tasks] == [Status.PAUSED] * 3

    win = start()
    assert _bar(win) == '3 letöltés félbemaradt. a, b és még 1'
    assert win.stack.currentIndex() == DOWNLOAD
    assert wait_until(lambda: win.nav_buttons[QUEUE].text() == 'Sor  (3)')
    assert [t.status for t in win.queue.tasks] == [Status.PAUSED] * 3 and win.engine.started == []

    win.resume_bar.go_btn.click()
    assert win.stack.currentIndex() == QUEUE and _bar(win) == ''
    assert wait_until(lambda: win.engine.started == ['a'])
    assert [t.title for t in win.queue.tasks] == ['a', 'b', 'c <3']
    assert [t.status for t in win.queue.tasks][1:] == [Status.QUEUED] * 2
    win.go(DOWNLOAD)
    assert _bar(win) == ''


def test_later_leaves_them_paused_until_the_next_start(start):
    first = start()
    _add(first, 'a', 'b')
    first.close()
    second = start()
    second.resume_bar.later_btn.click()
    assert _bar(second) == ''
    second.go(QUEUE)
    a, b = second.queue.tasks
    second.queue.resume(b.id)                                      # one of them from its own row
    assert wait_until(lambda: b.running)
    second.go(DOWNLOAD)
    assert _bar(second) == '' and a.status is Status.PAUSED        # it does not come back
    second.close()
    assert _bar(start()) == '2 letöltés félbemaradt. a, b'


def test_the_offer_is_only_about_what_is_still_waiting_for_an_answer(start):
    first = start()
    _add(first, 'a', 'b', 'c')
    first.close()
    win = start()
    a, b, c = win.queue.tasks
    win.go(QUEUE)
    assert _bar(win) == ''                                         # the rows say the same
    win.queue.resume(a.id)
    assert wait_until(lambda: a.running)
    assert _bar(win) == ''
    win.go(DOWNLOAD)
    assert _bar(win) == '2 letöltés félbemaradt. b, c'
    win.queue.cancel(b.id)
    assert wait_until(lambda: _bar(win) == '1 letöltés félbemaradt. c')
    win.queue.cancel(c.id)
    assert wait_until(lambda: _bar(win) == '')


def test_no_offer_when_nothing_was_left(start, tmp_path):
    assert _bar(start()) == ''
    assert not (tmp_path / 'queue.json').exists()


def test_long_titles_are_cut_and_the_buttons_stay_whole(start):
    first = start()
    _add(first, 'Nagyon hosszú című koncertfelvétel, teljes előadás 2026 ráadással', 'b' * 200)
    first.close()
    win = start()
    win.resize(win.minimumSize())
    QApplication.processEvents()
    assert _bar(win).startswith('2 letöltés félbemaradt. Nagyon hosszú című koncertfelvéte…, bbb')
    for b in (win.resume_bar.go_btn, win.resume_bar.later_btn):
        assert b.width() >= b.sizeHint().width() and b.isVisible()
    assert win.width() == win.minimumWidth()


def test_a_restart_after_an_engine_update_keeps_the_downloads(start):
    """„Újraindítás most” (US-42) does not ask either: the new program offers to go on."""
    first = start()
    _add(first, 'a', 'b')
    first.settings_page.restart_btn.click()
    assert first.restart_wanted and not first.isVisible()
    assert _bar(start()) == '2 letöltés félbemaradt. a, b'


def test_a_long_title_is_not_cut_at_an_opening_bracket(app):
    """Found on the owner's PC: 'NCS Top 100 (NoCopyrightSounds) (… és még 1', "Legszebb retro magyar slágerek ('…"."""
    bar = ResumeBar()
    bar.offer(['NCS Top 100 (NoCopyrightSounds) (4 / 93 elem)', "Legszebb retro magyar slágerek ('60-as évek)"])
    assert 'NCS Top 100 (NoCopyrightSounds)…, Legszebb retro magyar slágerek…<' in bar.text.text()


@pytest.mark.parametrize('theme', THEMES)
def test_the_bar_follows_the_theme(start, theme):
    first = start()
    _add(first, 'a')
    first.close()
    win = start()
    win.set_theme(theme)
    assert palette(theme)['muted'] in win.resume_bar.text.text() and _bar(win) == '1 letöltés félbemaradt. a'
    win.resume_bar.later_btn.click()
    win.set_theme(next(t for t in THEMES if t != theme))
    assert _bar(win) == ''


# ---------------------------------------------------------------- closing
class LastStep(WaitingEngine):
    """The pause comes when only the last bit is left: this download is finished instead."""

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        try:
            return super().download(req, on_progress, cancel, on_file, job)
        except Exception:
            return DownloadResult([], req.url)


def test_what_finishes_while_closing_is_in_the_history(start, tmp_path):
    first = start(LastStep())
    _add(first, 'a', 'b', mode=Mode.AUDIO)
    assert first.close() is True
    assert [i['title'] for i in History(str(tmp_path / 'h.json')).items] == ['a']
    assert _bar(start()) == '1 letöltés félbemaradt. b'


def test_what_finishes_while_closing_stays_in_the_history_of_the_next_program(start, tmp_path):
    """Found on the owner's PC: the new program had read the history before the old one wrote its last entry."""
    old = start(LastStep())
    _add(old, 'a', 'b', mode=Mode.AUDIO)
    new = start(LastStep())
    new.go(HISTORY)
    assert new.history_page.table.rowCount() == 0
    old.close()
    assert wait_until(lambda: _bar(new) == '1 letöltés félbemaradt. b')
    assert new.history_page.table.rowCount() == 1
    _add(new, 'c', mode=Mode.AUDIO)
    assert new.close() is True
    assert [i['title'] for i in History(str(tmp_path / 'h.json')).items] == ['c', 'a']


def test_the_history_page_shows_what_the_other_window_downloaded(start, tmp_path):
    win = start()
    History(str(tmp_path / 'h.json')).add('a', 'u', 'YouTube', 'MP3', [])
    win.go(HISTORY)
    assert win.history_page.table.rowCount() == 1


def test_the_window_closes_when_the_history_cannot_be_written(start, monkeypatch):
    from blokimusic.core import settings
    first = start(LastStep())
    _add(first, 'a', 'b', mode=Mode.AUDIO)
    real = settings._atomic_write

    def write(path, data):
        if path.endswith('h.json'):
            raise OSError(28, 'No space left on device')
        real(path, data)
    monkeypatch.setattr(settings, '_atomic_write', write)
    assert first.close() is True and not first.saved.ours
    assert _bar(start()) == '1 letöltés félbemaradt. b'


def test_the_history_knows_the_site_after_a_restart(start, tmp_path):
    first = start()
    _add(first, 'a')
    first.close()
    win = start()
    win.engine.go['a'] = threading.Event()
    win.engine.go['a'].set()
    win.resume_bar.go_btn.click()
    assert wait_until(lambda: len(win.history.items) == 1)
    assert win.history.items[0]['site'] == 'YouTube'


# ---------------------------------------------------------------- two windows
def test_a_second_window_still_asks(start, monkeypatch):
    first, second = start(), start()
    a, = _add(second, 'a')
    asked = []
    monkeypatch.setattr(mw.QMessageBox, 'question', lambda *args: asked.append(args[2]) or mw.QMessageBox.No)
    assert second.close() is False and len(asked) == 1 and a.running
    monkeypatch.setattr(mw.QMessageBox, 'question', lambda *args: mw.QMessageBox.Yes)
    assert second.close() is True and a.status is Status.CANCELLED
    assert first.saved.ours


def test_a_program_started_too_soon_gets_the_queue_a_moment_later(start):
    """The old one may be busy with a conversion for some seconds after its window has disappeared."""
    old = start()
    _add(old, 'a', 'b')
    new = start()
    assert _bar(new) == '' and new.queue.tasks == []
    own, = _add(new, 'c')
    old.close()
    assert wait_until(lambda: _bar(new) == '2 letöltés félbemaradt. a, b')
    assert [t.title for t in new.queue.tasks] == ['a', 'b', 'c'] and own.running
    page = new.queue_page
    assert [page.tasks[i].title for i in page.order()] == ['a', 'b', 'c']
    assert new.close() is True                                     # its own downloads are kept from now on, too
    assert _bar(start()) == '3 letöltés félbemaradt. a, b és még 1'


# ---------------------------------------------------------------- the whole program
def test_the_program_really_ends_and_the_file_goes_on(app, start, tmp_path, monkeypatch):
    """With the real engine in a process of its own: a hidden window must not keep it running."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    (tmp_path / 'www').mkdir()
    data = os.urandom(3_000_000)
    (tmp_path / 'www' / 'nagy.mp4').write_bytes(data)
    site = RangeServer(tmp_path / 'www', rate=1_000_000)
    code = textwrap.dedent('''
        import sys
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        from blokimusic.core import options
        from blokimusic.core.models import DownloadRequest
        from blokimusic.gui.main_window import MainWindow
        options.postprocessors = lambda req: []
        settings, history, url, out = sys.argv[1:]
        app = QApplication([])
        win = MainWindow(settings, history)
        win.show()
        task = win.queue.add(DownloadRequest(url=url, output_dir=out, embed_thumbnail=False), 'Nagy')
        timer = QTimer()
        timer.timeout.connect(lambda: task.percent > 30 and win.close())
        timer.start(20)
        sys.exit(app.exec())
    ''')
    try:
        p = subprocess.run([sys.executable, '-c', code, str(tmp_path / 's.json'), str(tmp_path / 'h.json'),
                            f'{site.url}/nagy.mp4', str(tmp_path / 'ki')], timeout=60, capture_output=True, text=True,
                           encoding='utf-8', cwd=os.path.dirname(os.path.dirname(__file__)))
        assert p.returncode == 0, p.stderr
        site.log.clear()
        from blokimusic.core.engine import Engine
        win = start(Engine())
        assert _bar(win) == '1 letöltés félbemaradt. nagy'         # what its site calls it (B17)
        task, = win.queue.tasks
        assert 30 < task.percent < 100
        win.resume_bar.go_btn.click()
        assert wait_until(lambda: task.status is Status.DONE, 20)
        with open(task.files[0], 'rb') as f:
            assert f.read() == data
        assert max(site.requests('nagy.mp4')) > 0.3 * len(data) - 2048
    finally:
        site.close()
