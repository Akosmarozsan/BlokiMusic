"""Shared fixtures: media generated with FFmpeg and served from a local HTTP server,
so the real yt-dlp + FFmpeg chain can be exercised without internet access."""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading

import pytest

if os.name == 'nt':       # without a screen Qt does not find the fonts of Windows: every letter would be a wide empty box
    os.environ.setdefault('QT_QPA_FONTDIR', os.path.join(os.environ['WINDIR'], 'Fonts'))

FF = shutil.which('ffmpeg')
pytestmark_ffmpeg = pytest.mark.skipif(not FF, reason='ffmpeg missing')


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def ffprobe(path: str) -> dict:
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', path],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def _make_hls(root: str, height: int, width: int) -> None:
    d = os.path.join(root, 'hls', f'{height}p')
    os.makedirs(d, exist_ok=True)
    run([FF, '-y', '-f', 'lavfi', '-i', f'testsrc2=size={width}x{height}:rate=25:duration=4',
         '-f', 'lavfi', '-i', 'sine=frequency=440:duration=4', '-c:v', 'libx264', '-preset', 'ultrafast',
         '-g', '25', '-c:a', 'aac', '-b:a', '96k', '-shortest', '-f', 'hls', '-hls_time', '1',
         '-hls_playlist_type', 'vod', '-hls_segment_filename', os.path.join(d, 'seg%02d.ts'),
         os.path.join(d, 'index.m3u8')])


@pytest.fixture(autouse=True, scope='module')
def _no_old_windows():
    """Deletes the windows a GUI test file leaves behind: each theme change repaints every one of them, so
    the later files became slower and slower (13 minutes for all the tests on GitHub)."""
    yield
    if 'PySide6.QtWidgets' not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    if QApplication.instance():
        for w in QApplication.topLevelWidgets():
            w.hide()
            w.deleteLater()
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture(scope='session')
def media_root(tmp_path_factory):
    if not FF:
        pytest.skip('ffmpeg missing')
    root = str(tmp_path_factory.mktemp('media'))
    run([FF, '-y', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=25:duration=3',
         '-f', 'lavfi', '-i', 'sine=frequency=330:duration=3', '-c:v', 'libx264', '-preset', 'ultrafast',
         '-c:a', 'aac', '-b:a', '128k', '-shortest', '-movflags', '+faststart', os.path.join(root, 'clip.mp4')])
    run([FF, '-y', '-f', 'lavfi', '-i', 'sine=frequency=523:duration=3', '-c:a', 'aac', '-b:a', '192k',
         os.path.join(root, 'song.m4a')])
    run([FF, '-y', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=1:duration=1', '-frames:v', '1',
         os.path.join(root, 'cover.jpg')])
    _make_hls(root, 360, 640)
    _make_hls(root, 720, 1280)
    with open(os.path.join(root, 'hls', 'master.m3u8'), 'w') as f:
        f.write('#EXTM3U\n#EXT-X-VERSION:3\n'
                '#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,CODECS="avc1.42c01e,mp4a.40.2"\n'
                '360p/index.m3u8\n'
                '#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,CODECS="avc1.64001f,mp4a.40.2"\n'
                '720p/index.m3u8\n')
    # an HTML page with a <video> + og tags (artist/title in the title, a cover image)
    with open(os.path.join(root, 'page.html'), 'w', encoding='utf-8') as f:
        f.write('<!doctype html><html><head><title>Teszt Előadó - Próba Dal (Official Video)</title>'
                '<meta property="og:title" content="Teszt Előadó - Próba Dal (Official Video)">'
                '<meta property="og:image" content="/cover.jpg">'
                '</head><body><video poster="/cover.jpg" src="/song.m4a"></video></body></html>')
    return root


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope='session')
def server(media_root):
    handler = functools.partial(_Quiet, directory=media_root)
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f'http://127.0.0.1:{httpd.server_address[1]}'
    httpd.shutdown()
