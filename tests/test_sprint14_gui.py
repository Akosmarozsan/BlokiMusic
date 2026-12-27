"""Sprint 14, GUI: the engine card (US-42), „Részletek” behind an error (US-46), and what the video format
is going to be, told before the download (US-47). Built after sprint14-terv/1-4."""
import os
import subprocess
import sys
import threading
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from blokimusic.core import formats, motor  # noqa: E402
from blokimusic.core.errors import UNKNOWN, BlokiMusicError  # noqa: E402
from blokimusic.core.ffmpeg_setup import SetupError, Step  # noqa: E402
from blokimusic.core.models import DownloadRequest, MediaInfo, PlaylistEntry, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui import error_dialog, theme  # noqa: E402
from blokimusic.gui.error_dialog import ErrorDialog  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.queue_page import QueuePage  # noqa: E402
from blokimusic.gui.workers import Job  # noqa: E402
from conftest import FF, run  # noqa: E402
from test_sprint14_formats import YT60, _info  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = 'https://www.youtube.com/watch?v=aB3xY9kLm2Q'
RAW = "[generic] Unable to parse the page: unexpected token '<' at position 0"
NEW = '2099.1.1'


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


def wait_until(cond, timeout=20) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture()
def win(app, tmp_path):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, check_updates=False,
             clipboard_links=False).save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'))
    w.resize(1280, 860)
    w.show()
    yield w
    w.hide()


@pytest.fixture()
def opened(monkeypatch):
    """The dialogs that were opened, without waiting for somebody to close them."""
    seen = []
    monkeypatch.setattr(ErrorDialog, 'exec', lambda self: seen.append(
        (self.windowTitle(), self.source, self.message, self.raw.toPlainText())))
    return seen


# ---------------------------------------------------------------- US-46: the raw text reaches the window

@pytest.mark.parametrize('error, told', [
    (BlokiMusicError('Magyar mondat.', RAW), ('Magyar mondat.', RAW)),
    (SetupError('Nincs internetkapcsolat.'), ('Nincs internetkapcsolat.', '')),
    (KeyError('valami'), (UNKNOWN, "'valami'")),
])
def test_a_failed_job_brings_the_raw_text_too(app, error, told):
    def fail():
        raise error
    got = []
    job = Job(fail)
    job.signals.failed.connect(lambda text, detail: got.append((text, detail)))
    job.run()
    assert got == [told]


def _analyze(win, url, answer):
    page = win.download_page

    def fetch_info(*_a, **_kw):
        if isinstance(answer, Exception):
            raise answer
        return answer
    win.engine.fetch_info = fetch_info
    page.url.setText(url)
    page.analyze()
    during = page.status.text(), page.status.objectName(), page.detail_btn.isVisible()
    assert wait_until(page.analyze_btn.isEnabled)
    return during


def test_details_of_a_failed_analysis(win, opened):
    page = win.download_page
    assert not page.detail_btn.isVisible()
    _analyze(win, 'https://pelda.hu/video/1234', BlokiMusicError(UNKNOWN, RAW))
    assert (page.status.text(), page.status.objectName()) == (UNKNOWN, 'errorText')
    assert page.detail_btn.isVisible() and page.detail_btn.text() == 'Részletek'
    page.url.setText('https://pelda.hu/masik')                      # the error is still about the first one
    page.detail_btn.click()
    assert opened == [('BlokiMusic – a hiba részletei', 'https://pelda.hu/video/1234', UNKNOWN, RAW)]


def test_the_error_goes_away_with_the_next_analysis(win):
    page = win.download_page
    _analyze(win, 'https://pelda.hu/1', BlokiMusicError(UNKNOWN, RAW))
    during = _analyze(win, URL, MediaInfo(url=URL, title='Cím', heights=[1080]))
    assert during == ('Elemzés…', 'muted', False)
    assert page.status.text() == '' and not page.detail_btn.isVisible()


def test_no_details_button_when_there_is_nothing_more_to_tell(win):
    page = win.download_page
    _analyze(win, 'https://pelda.hu/1', BlokiMusicError('A mi saját mondatunk.'))
    assert page.status.objectName() == 'errorText' and not page.detail_btn.isVisible()
    page.url.setText('')
    page.start_download()
    assert (page.status.text(), page.status.objectName()) == ('Adj meg egy linket.', 'muted')


def _task(tmp_path, status, **state) -> Task:
    t = Task(DownloadRequest(url='https://pelda.hu/video/1234', output_dir=str(tmp_path)), 'Koncertfelvétel')
    t.status = status
    for k, v in state.items():
        setattr(t, k, v)
    return t


def test_details_of_a_failed_row(app, tmp_path, opened):
    page = QueuePage()
    failed = _task(tmp_path, Status.ERROR, error='A tartalom nem található (404).', detail='HTTP Error 404')
    own, runs = _task(tmp_path, Status.ERROR, error='Saját mondat.'), _task(tmp_path, Status.DOWNLOADING)
    for t in (failed, own, runs):
        page.update_task(t)
    row = page.widgets[failed.id]
    assert not row.detail.isHidden() and row.pause.isHidden() and row.main.text() == 'Újra'
    assert page.widgets[own.id].detail.isHidden() and page.widgets[runs.id].detail.isHidden()
    row.detail.click()
    assert opened == [('BlokiMusic – a hiba részletei', 'Koncertfelvétel', 'A tartalom nem található (404).',
                       'HTTP Error 404')]
    failed.status = Status.QUEUED                                   # „Újra”
    page.update_task(failed)
    assert row.detail.isHidden() and not row.pause.isHidden()


def test_the_dialog_copies_the_raw_text_without_secrets(app):
    dlg = ErrorDialog('Mondat.', f'{RAW} https://pelda.hu/x?token=titok123', 'Cím')
    assert dlg.raw.isReadOnly() and 'titok123' not in dlg.raw.toPlainText()
    dlg.copy_btn.click()
    assert QGuiApplication.clipboard().text() == dlg.raw.toPlainText() and dlg.copy_btn.text() == 'Másolva'


@pytest.mark.parametrize('there', [True, False])
def test_the_log_is_opened(win, tmp_path, monkeypatch, there):
    path = tmp_path / 'naplo.txt'
    if there:
        path.write_text('sor')
    urls = []
    monkeypatch.setattr(error_dialog, 'log_path', lambda: str(path))
    monkeypatch.setattr(error_dialog.QDesktopServices, 'openUrl', lambda url: urls.append(url.toLocalFile()))
    win.settings_page.log_btn.click()
    dlg = ErrorDialog('Mondat.', RAW)
    dlg.log_btn.click()
    assert urls == [str(path) if there else str(tmp_path)] * 2


# ---------------------------------------------------------------- US-47: what the file will be

@pytest.fixture()
def page(win):
    """The download page with an analysed 4K, 60 fps YouTube video."""
    raw = _info(YT60)
    win.engine.preview = lambda req: formats.preview(raw, req) if req.mode.value == 'video' else None
    _show(win.download_page)
    return win.download_page


def _show(page, url=URL, **kw):
    page.url.setText(url)
    page._analyzed_url = url
    page.set_info(MediaInfo(url=url, title='Naplemente', heights=[2160, 1080, 720, 480], max_fps=60, **kw))


def _choose(combo, data):
    combo.setCurrentIndex(combo.findData(data))


def test_a_note_when_the_mp4_will_not_be_h264(page):
    assert page.video_note.isVisible() and page.h264_chk.isVisible()
    assert page.note_lbl.text() == ('2160p-ben csak AV1 van, ezt nem minden tévé és telefon játssza le. '
                                    'H.264-ben legfeljebb 1080p.')
    assert not page.h264_chk.isChecked() and page.build_request().to_h264 is False      # the owner's choice
    page.h264_chk.click()
    assert page.build_request().to_h264 is True and page.video_note.isVisible()


def test_no_note_when_the_file_is_what_the_list_says(page):
    page.h264_chk.click()
    _choose(page.quality, 1080)
    assert not page.video_note.isVisible()
    assert page.build_request().to_h264 is False        # a hidden tick converts nothing
    _choose(page.quality, None)
    assert page.build_request().to_h264 is True


def test_the_other_notes_only_tell(page):
    _choose(page.quality, 720)
    _choose(page.fps, 30)
    assert page.note_lbl.text().startswith('720p-ben csak 60 fps van') and page.video_note.isVisible()
    assert not page.h264_chk.isVisible() and page.build_request().to_h264 is False
    _choose(page.fps, None)
    _choose(page.quality, None)
    _choose(page.vformat, 'mov')
    assert 'a MOV-ba viszont H.264 kell' in page.note_lbl.text() and not page.h264_chk.isVisible()


def test_the_note_is_only_about_the_analysed_video(page):
    page.h264_chk.click()
    page.audio_btn.click()
    assert page.video_note.isHidden() and page.build_request().to_h264 is False
    page.video_btn.click()
    assert page.video_note.isVisible()
    page.url.setText('https://www.youtube.com/watch?v=masik')
    assert not page.video_note.isVisible() and page.build_request().to_h264 is False
    page.url.setText(URL)
    assert page.video_note.isVisible()
    _show(page)                                                     # the next video starts without the tick
    assert page.video_note.isVisible() and not page.h264_chk.isChecked()
    _show(page, is_playlist=True, entry_count=1, entries=[PlaylistEntry(1, 'Első')])
    assert not page.video_note.isVisible()


def test_the_note_goes_when_the_same_link_fails_next_time(win, page):
    page.h264_chk.click()
    _analyze(win, URL, BlokiMusicError(UNKNOWN, RAW))
    assert not page.video_note.isVisible() and page.build_request().to_h264 is False


@pytest.mark.skipif(not FF, reason='ffmpeg missing')
def test_the_tick_really_converts(win, server, media_root, tmp_path):
    """From the analysis to the finished file, with a real VP9 video."""
    run([FF, '-y', '-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=15:duration=1', '-c:v', 'libvpx-vp9', '-b:v', '200k',
         os.path.join(media_root, 'vp9.mp4')])
    with open(os.path.join(media_root, 'vp9.m3u8'), 'w') as f:
        f.write('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=200000,RESOLUTION=320x240,CODECS="vp09.00.10.08"\nvp9.mp4\n')
    page = win.download_page
    _choose(page.vformat, 'mp4')
    page.url.setText(f'{server}/vp9.m3u8')
    page.analyze()
    assert wait_until(page.analyze_btn.isEnabled) and page.status.text() == ''
    assert page.note_lbl.text().startswith('240p-ben csak VP9 van') and page.h264_chk.isVisible()
    page.h264_chk.click()
    assert page.build_request().to_h264 is True


# ---------------------------------------------------------------- US-42: the engine card

def _press(win, monkeypatch, update):
    """Presses „Motor frissítése”; `update` stands in for motor.update."""
    monkeypatch.setattr(motor, 'update', update)
    win.go(3)
    win.settings_page.update_btn.click()
    assert not win.settings_page.update_btn.isEnabled()


def _note(win):
    n = win.settings_page.engine_note
    return n.text(), n.objectName(), n.isVisible()


def test_the_card_at_rest(win):
    win.go(3)
    s = win.settings_page
    assert s.engine_lbl.text().startswith(f'yt-dlp {motor.state().version} (beépített) · FFmpeg ')
    assert not s.engine_note.isVisible() and not s.restart_btn.isVisible()
    assert [b.text() for b in (s.update_btn, s.check_btn, s.log_btn, s.save_btn) if b.isVisible()] == [
        'Motor frissítése', 'Rendszerellenőrzés', 'Napló megnyitása', 'Mentés']


def test_an_update_tells_where_it_is_and_offers_the_restart(win, monkeypatch):
    go_on = threading.Event()

    def update(on_progress, cancel):
        on_progress(motor.Progress(Step.DOWNLOAD, 45, 100, version=NEW))
        go_on.wait(20)
        return motor.Result(NEW, True)
    _press(win, monkeypatch, update)
    assert wait_until(lambda: _note(win) == (f'Frissítés: yt-dlp {NEW} letöltése… 45%', 'muted', True))
    go_on.set()
    s = win.settings_page
    assert wait_until(s.restart_btn.isVisible)
    assert _note(win) == (f'Letöltve: yt-dlp {NEW}. A BlokiMusic újraindítása után ezt használja.', 'okText', True)
    assert not s.update_btn.isVisible() and 'beépített' in s.engine_lbl.text()


def test_the_newest_engine_runs_already(win, monkeypatch):
    _press(win, monkeypatch, lambda *_: motor.Result('2026.12.12', False))
    assert wait_until(win.settings_page.update_btn.isEnabled)
    assert _note(win) == ('Már a legújabb letöltőmotor fut (yt-dlp 2026.12.12).', 'okText', True)
    assert not win.settings_page.restart_btn.isVisible()


def test_a_failed_update_tells_why(win, monkeypatch):
    def update(*_):
        raise SetupError('Nincs internetkapcsolat.')
    _press(win, monkeypatch, update)
    assert wait_until(win.settings_page.update_btn.isEnabled)
    assert _note(win) == ('A motor nem frissült. Nincs internetkapcsolat.', 'errorText', True)
    assert win.settings_page.update_btn.isVisible() and not win.settings_page.restart_btn.isVisible()


def test_the_card_tells_when_the_new_engine_did_not_start(app, tmp_path, monkeypatch):
    why = 'A frissített letöltőmotor (2026.12.20) nem indult el, ezért a program a beépítettel megy tovább.'
    monkeypatch.setattr(motor, '_state', motor.State('2026.12.12', problem=why, builtin='2026.12.12'))
    w = MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'))
    n = w.settings_page.engine_note
    assert (n.text(), n.objectName(), n.isHidden()) == (why, 'warnText', False)
    w._refresh_ffmpeg()                                             # the wizard was opened meanwhile
    assert not n.isHidden() and why not in w.settings_page.engine_lbl.text()


def test_closing_the_window_stops_the_update(win, monkeypatch):
    stopped = []

    def update(on_progress, cancel):
        stopped.append(cancel.wait(20))
        raise SetupError('A frissítést megszakítottad.')
    _press(win, monkeypatch, update)
    win.close()
    assert wait_until(lambda: stopped == [True])


def test_restart_closes_the_window(win):
    win.settings_page.restart_btn.click()
    assert win.restart_wanted and not win.isVisible()


@pytest.mark.parametrize('answer, closes', [(QMessageBox.No, False), (QMessageBox.Yes, True)])
def test_restart_asks_when_something_is_downloading(win, tmp_path, monkeypatch, answer, closes):
    asked = []
    win.saved.close()        # another BlokiMusic keeps the queue; else there is nothing to ask (US-35)
    monkeypatch.setattr(QMessageBox, 'question', lambda _p, title, text: asked.append((title, text)) or answer)
    win.queue_page.update_task(_task(tmp_path, Status.DOWNLOADING))
    win.settings_page.restart_btn.click()
    assert asked[0][0] == 'Újraindítás' and 'újraindítod' in asked[0][1]
    assert (win.restart_wanted, not win.isVisible()) == (closes, closes)
    if not closes:
        win.close()                                                 # „Nem”: an ordinary exit later stays one
        assert asked[1][0] == 'Kilépés' and not win.restart_wanted


def _program(tmp_path, first_start: str, job: float = 0, wait: float = 10) -> tuple[int, str, float]:
    """The real main() in a process of its own; `first_start`: what happens to `win` once it is open."""
    script = f"""
import time
from blokimusic import __main__ as program
from blokimusic.core import motor
from blokimusic.gui.main_window import MainWindow
from blokimusic.gui.workers import Job

def work():
    time.sleep({job})
    print('MUNKA KESZ', flush=True)

def first_start(win):
    win._start(Job(work))
    {first_start}()

motor.restart = lambda: print('UJRAINDUL', flush=True)
MainWindow.first_start = first_start
program.EXIT_WAIT = {wait}
code = program.main()
print('MAIN VEGE', flush=True)
raise SystemExit(code)
"""
    begin = time.time()
    p = subprocess.run([sys.executable, '-c', script], cwd=REPO, capture_output=True, text=True, timeout=90,
                       env=os.environ | {'QT_QPA_PLATFORM': 'offscreen', 'XDG_CONFIG_HOME': str(tmp_path)})
    return p.returncode, p.stdout, time.time() - begin


@pytest.mark.parametrize('end, starts', [('win.settings_page.restart_btn.click', 1), ('win.close', 0)])
def test_the_program_starts_again_after_it_closed(tmp_path, end, starts):
    code, out, _ = _program(tmp_path, end)
    assert code == 0 and out.count('UJRAINDUL') == starts


def test_a_job_still_running_at_exit_cannot_crash_the_program(tmp_path):
    """It would report to a window that is just being taken apart: that crashed now and then."""
    code, out, _ = _program(tmp_path, 'win.settings_page.restart_btn.click', job=1.5)
    # the new window does not wait for the old one's job
    assert code == 0 and out.split('\n')[:3] == ['UJRAINDUL', 'MUNKA KESZ', 'MAIN VEGE']


def test_a_hanging_job_does_not_keep_the_closed_program_alive(tmp_path):
    code, out, seconds = _program(tmp_path, 'win.close', job=60, wait=1)
    assert code == 0 and 'MUNKA KESZ' not in out and seconds < 40


# ---------------------------------------------------------------- looks

@pytest.mark.parametrize('name', [key for _, key in theme.THEMES])
def test_the_new_texts_are_readable_in_every_theme(name):
    from test_sprint8_blokimusic import contrast
    c = theme.palette(name)
    for fg, bg in (('ok', 'panel'), ('warn_text', 'panel'), ('err', 'panel'), ('err', 'bg'), ('muted', 'field'),
                   ('text', 'warn_bg'), ('text', 'secondary')):
        assert contrast(c[fg], c[bg]) >= 4.5, (name, fg, bg)


def test_nothing_is_cut_off_in_the_smallest_window(win, tmp_path):
    win.resize(win.minimumSize())
    win.go(3)
    s = win.settings_page
    s.engine_told('Letöltve.', 'okText', restart=True)
    win.go(1)
    q = win.queue_page
    task = _task(tmp_path, Status.ERROR, error='Hiba.', detail=RAW)
    q.update_task(task)
    QApplication.processEvents()
    for buttons, box in (((q.widgets[task.id].detail, q.widgets[task.id].main), q.table),):
        for b in buttons:
            assert b.width() >= b.sizeHint().width() - 24 and b.mapTo(box, b.rect().topRight()).x() <= box.width()
    win.go(3)
    QApplication.processEvents()
    for b in (s.restart_btn, s.check_btn, s.log_btn, s.save_btn):
        assert b.width() >= b.sizeHint().width() and b.mapTo(win, b.rect().topRight()).x() <= win.width(), b.text()
