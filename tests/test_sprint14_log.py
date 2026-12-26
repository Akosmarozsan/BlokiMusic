"""US-46: naplo.txt, the log a bug report can be made from; and errors that name the step that failed."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading

import pytest
from yt_dlp.postprocessor.common import PostProcessingError

from blokimusic.core import log as applog
from blokimusic.core import videopp
from blokimusic.core.conversion import StoppablePopen, failed_output, stoppable
from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.models import DownloadRequest, Mode, Status
from blokimusic.core.queue import DownloadQueue
from conftest import FF

needs_ffmpeg = pytest.mark.skipif(not FF, reason='ffmpeg missing')
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def logfile(tmp_path):
    path = tmp_path / 'konyvtar' / 'naplo.txt'
    applog.start(str(path))
    yield path
    applog.stop()


def _read(path) -> str:
    return path.read_text(encoding='utf-8')


# ---------------------------------------------------------------- the file

def test_nothing_is_written_until_the_program_starts_it(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))
    applog.log.error('senki sem kérte')
    assert os.listdir(tmp_path) == []


def test_log_lies_next_to_the_settings(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))
    if sys.platform != 'darwin':
        assert applog.log_path() == os.path.join(str(tmp_path), 'BlokiMusic', 'naplo.txt')


def test_lines_have_time_level_and_accents(logfile):
    applog.log.info('Elemzés: árvíztűrő')
    applog.log.error('baj van')
    lines = _read(logfile).splitlines()
    assert lines[-2].endswith('Elemzés: árvíztűrő') and lines[-2][:2] == '20'
    assert 'HIBA' in lines[-1] and 'HIBA' not in lines[-2]


def test_starting_twice_writes_each_line_once(logfile):
    applog.start(str(logfile))
    applog.log.info('egyszer')
    assert _read(logfile).count('egyszer') == 1


def test_log_stays_small(tmp_path):
    path = tmp_path / 'naplo.txt'
    applog.start(str(path), limit=10_000)
    try:
        for i in range(1000):
            applog.log.info('sor %04d %s', i, 'x' * 50)
        assert sorted(os.listdir(tmp_path)) == ['naplo-regi.txt', 'naplo.txt']
        assert all(p.stat().st_size <= 10_000 for p in tmp_path.iterdir())
        assert 'sor 0999' in _read(path)
    finally:
        applog.stop()
    assert applog.LIMIT * 2 <= 4 * 1024 * 1024


def test_a_folder_that_cannot_be_written_does_not_stop_the_program(tmp_path):
    (tmp_path / 'fajl').write_text('ez nem mappa')
    assert applog.start(str(tmp_path / 'fajl' / 'naplo.txt')) is None
    applog.log.info('ez elveszik, de nem baj')
    applog.stop()


@pytest.mark.parametrize('raw, kept, gone', [
    ('https://user:titok@example.com/a', 'https://example.com/a', 'titok'),
    ('open https://r1.googlevideo.com/videoplayback?expire=1&ip=1.2.3.4&sig=abc&x=' + 'y' * 90 + ' failed',
     'https://r1.googlevideo.com/videoplayback?… failed', '1.2.3.4'),
    ('https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1', 'watch?v=dQw4w9WgXcQ&list=PL1', None),
    ('https://example.com/a?token=abcd&v=1', 'https://example.com/a?token=…&v=1', 'abcd'),
])
def test_links_lose_what_is_private(logfile, raw, kept, gone):
    applog.log.info('%s', raw)
    text = _read(logfile)
    assert kept in text and (gone is None or gone not in text)


def test_user_name_in_paths_is_left_out(logfile):
    applog.log.info('Kész: %s', os.path.join(os.path.expanduser('~'), 'Downloads', 'dal.mp3'))
    assert f'~{os.sep}Downloads' in _read(logfile) and os.path.expanduser('~') not in _read(logfile)


def test_a_crash_is_logged(tmp_path):
    """Exceptions nobody caught, in the main thread and in others, end up in the file."""
    path = tmp_path / 'naplo.txt'
    code = ('import sys, threading\nfrom blokimusic.core import log\nlog.start(sys.argv[1])\n'
            't = threading.Thread(target=lambda: 1 / 0); t.start(); t.join()\nraise RuntimeError("főszál")')
    subprocess.run([sys.executable, '-c', code, str(path)], cwd=REPO, capture_output=True, timeout=60)
    text = _read(path)
    assert 'ZeroDivisionError' in text and 'RuntimeError: főszál' in text and 'Traceback' in text


def test_first_line_tells_the_versions(logfile):
    applog.log_versions()
    text = _read(logfile)
    from blokimusic import __version__
    from yt_dlp.version import __version__ as engine
    assert f'BlokiMusic {__version__}' in text and engine in text and 'Python' in text


# ---------------------------------------------------------------- what the engine writes into it

def test_failed_analysis_is_logged_with_the_raw_text(logfile, server):
    with pytest.raises(BlokiMusicError) as e:
        Engine().fetch_info(f'{server}/nincs.mp4')
    assert '404' in str(e.value) and 'HTTP Error 404' in e.value.detail
    text = _read(logfile)
    assert f'{server}/nincs.mp4' in text and 'HTTP Error 404' in text


@needs_ffmpeg
def test_a_download_leaves_its_story(logfile, server, tmp_path):
    req = DownloadRequest(url=f'{server}/clip.mp4', output_dir=str(tmp_path / 'ki'))
    Engine().download(req)
    text = _read(logfile)
    assert f'Letöltés: {server}/clip.mp4' in text and 'mp4' in text and 'Kész' in text and 'clip.mp4' in text


@needs_ffmpeg
def test_the_queue_keeps_the_raw_text(server, tmp_path):
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(DownloadRequest(url=f'{server}/nincs.mp4', output_dir=str(tmp_path)), 'Nincs')
    assert q.wait(30) and task.status is Status.ERROR
    assert '404' in task.error and 'HTTP Error 404' in task.detail
    assert 'HTTP Error' not in task.error


# ---------------------------------------------------------------- FFmpeg's own reason

@needs_ffmpeg
def test_ffmpegs_last_words_are_kept():
    with stoppable(threading.Event()):
        assert failed_output() == ''
        StoppablePopen.run([FF, '-i', '/nincs/ilyen.mp4', '-f', 'null', '-'], text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert 'No such file' in failed_output()
    with stoppable(threading.Event()):
        assert failed_output() == ''            # the next download starts clean


@needs_ffmpeg
def test_a_full_disk_during_conversion_is_told(server, tmp_path, monkeypatch, logfile):
    """FFmpeg ends with 'Conversion failed!'; the reason stands in the lines before that."""
    def full(self, info):
        StoppablePopen.run([sys.executable, '-c', 'import sys; sys.exit("av_interleaved_write_frame(): No space '
                            'left on device\\nConversion failed!")'], text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        raise PostProcessingError('Conversion failed!')
    monkeypatch.setattr(videopp.BlokiVideoPP, 'run', full)
    monkeypatch.setattr(Engine, '_keep_original', staticmethod(lambda *a: None))
    with pytest.raises(BlokiMusicError) as e:
        Engine().download(DownloadRequest(url=f'{server}/clip.mp4', output_dir=str(tmp_path / 'ki'),
                                          video_format='mov'))
    assert str(e.value).startswith('Betelt a lemez') and 'No space left' in e.value.detail
    assert 'No space left on device' in _read(logfile)


@needs_ffmpeg
def test_nothing_downloaded_is_told_in_hungarian(server, tmp_path):
    """yt-dlp ended without an error and without a file."""
    e = Engine()
    from blokimusic.core import engine as mod

    class Empty(mod._Downloader):
        def run(self, *a, **kw):
            return {}, []
    orig, mod._Downloader = mod._Downloader, Empty
    try:
        with pytest.raises(BlokiMusicError, match='nem hozott létre fájlt'):
            e.download(DownloadRequest(url=f'{server}/clip.mp4', output_dir=str(tmp_path), mode=Mode.VIDEO))
    finally:
        mod._Downloader = orig


def test_library_loggers_do_not_reach_the_file(logfile):
    logging.getLogger('PIL').error('más könyvtár')
    assert 'más könyvtár' not in _read(logfile)
