"""Sprint 22, GUI: a sample of a song never looks like the whole song (US-78)."""
import os
from dataclasses import replace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from blokimusic.core.info import parse_info  # noqa: E402
from blokimusic.core.job import PREVIEW  # noqa: E402
from blokimusic.core.models import DownloadRequest, LeftOut, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402

DOWNLOAD, QUEUE = range(2)
NOTE = 'Csak előzetes: a SoundCloud ebből a dalból kb. 30 másodpercet ad ki, a teljes dal előfizetéshez kötött.'


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def win(app, tmp_path):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, check_updates=False,
             clipboard_links=False, last_mode='audio').save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'))
    w.resize(980, 680)
    w.show()
    yield w
    w.hide()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def _song(*formats: str) -> dict:
    return {'title': 'Egy dal', 'extractor_key': 'Soundcloud', 'webpage_url': 'https://soundcloud.com/eloado/egy-dal',
            'formats': [{'format_id': f, 'acodec': 'mp3', 'vcodec': 'none'} for f in formats]}


def _analysed(win, info, **more):
    win.go(DOWNLOAD)
    page = win.download_page
    page.url.setText(info['webpage_url'])
    page.set_info(replace(parse_info(info, info['webpage_url']), **more), None)
    QApplication.processEvents()
    return page.source_lbl


def test_the_card_says_before_the_download_that_only_a_sample_comes(win):
    lbl = _analysed(win, _song('http_mp3_1_0_preview'))
    assert lbl.text() == NOTE and lbl.isVisible() and lbl.objectName() == 'warnText'
    assert lbl.width() >= lbl.sizeHint().width() or lbl.wordWrap()         # the whole sentence can be read in the smallest window
    assert not _analysed(win, _song('http_mp3_1_0')).isVisible()


def test_the_other_notes_of_the_card_are_no_warnings(win):
    _analysed(win, _song('http_mp3_1_0_preview'))
    lbl = _analysed(win, _song('http_mp3_1_0'), sound_from='YouTube')
    assert lbl.text() == 'Megegyező felvétel a YouTube-ról.' and lbl.objectName() == 'muted'


def _finished(playlist=False, **kw):
    return Task(DownloadRequest(url='https://pelda.hu/x', output_dir='D:', playlist=playlist), 'Egy dal', status=Status.DONE, percent=100, **kw)


@pytest.mark.parametrize('task, text', [
    (_finished(incomplete=[('Egy dal', PREVIEW)]), 'Kész, de csak előzetes'),
    (_finished(True, incomplete=[('1. dal', PREVIEW), ('2. dal', PREVIEW)]), 'Kész, 2 csak előzetes'),
    (_finished(True, incomplete=[('1. dal', PREVIEW), ('2. dal', 3)], skipped=[LeftOut('3. dal', 'Nincs meg.')]),
     'Kész, 1 hiányos, 1 csak előzetes, 1 kimaradt')])
def test_the_row_says_that_only_a_sample_came(win, task, text):
    win.go(QUEUE)
    win.queue_page.update_task(task)
    row, tip = win.queue_page.widgets[task.id], win.queue_page.widgets[task.id].sub.toolTip()
    assert row.sub.text().split(' · ')[0] == text
    assert row.sub.objectName() == 'warnText' and row.bar.property('state') == 'proc'
    samples = [title for title, n in task.incomplete if n == PREVIEW]
    assert 'Csak előzetes, mert az oldal a teljes dalt nem adja ki:\n' + '\n'.join(samples) in tip
    assert '-1' not in tip and ('2. dal: 3 darab hiányzik' in tip) is (len(samples) < len(task.incomplete))
