"""The phone trial (US-81): the program's core makes an MP3 on Android, and tells how it went.

The app calls run() on a background thread and shows the JSON it gives back; nobody can attach a debugger to that
phone, so everything that was learnt is in there. FFmpeg, ffprobe and QuickJS are programs of their own in the app's
native library folder, under lib*.so names. The core is loaded inside the first step: how long that takes is a
result too.
"""
from __future__ import annotations

import functools
import http.server
import json
import logging
import os
import platform
import re
import subprocess
import threading
import time
import traceback
from contextlib import contextmanager, nullcontext

FFMPEG, FFPROBE, QJS = 'libffmpeg.so', 'libffprobe.so', 'libqjs.so'
_PAGE = ('<!doctype html><html><head><title>Teszt Előadó - Próba Dal (Official Video)</title>'
         '<meta property="og:title" content="Teszt Előadó - Próba Dal (Official Video)">'
         '<meta property="og:image" content="/cover.jpg">'
         '</head><body><video poster="/cover.jpg" src="/song.m4a"></video></body></html>')


def is_youtube(link: str) -> bool:
    from blokimusic.core.youtube import sound_from_youtube
    return sound_from_youtube(link)


def run(native_dir: str, work_dir: str, link: str = '') -> str:
    """The whole trial. Returns JSON {ok, steps, files, error, detail} and never raises."""
    result = {'ok': False, 'steps': [], 'files': [], 'error': '', 'detail': ''}
    try:
        _trial(native_dir, work_dir, link.strip(), result)
        result['ok'] = True
    except Exception as e:
        detail = getattr(e, 'detail', None)      # a BlokiMusicError has it, and its words are for the user
        if detail is None:
            result['error'], result['detail'] = 'A próba váratlan hibával leállt.', traceback.format_exc()
        else:
            result['error'], result['detail'] = str(e), detail
    return json.dumps(result, ensure_ascii=False)


def _trial(native_dir: str, work_dir: str, link: str, result: dict) -> None:
    steps = result['steps']
    with _step(steps, 'start') as step:
        import yt_dlp.version

        from blokimusic.core import lang
        from blokimusic.core.engine import Engine
        from blokimusic.core.errors import BlokiMusicError
        from blokimusic.core.log import log
        from blokimusic.core.models import DownloadRequest, Mode
        lang.use('hu')
        step['detail'] = f'yt-dlp {yt_dlp.version.__version__}, Python {platform.python_version()}'

    ffmpeg, ffprobe, qjs = (os.path.join(native_dir, name) for name in (FFMPEG, FFPROBE, QJS))
    with _step(steps, 'tools') as step:
        for path in (ffmpeg, ffprobe, qjs):
            if not os.path.isfile(path):
                raise BlokiMusicError(f'Hiányzik az app egyik része: {os.path.basename(path)}')
        versions = []
        # QuickJS has no version switch: its help begins with the version, and may end with an error code
        for path, switch in ((ffmpeg, '-version'), (ffprobe, '-version'), (qjs, '--help')):
            try:
                done = _call([path, switch])
                line = next((s for s in (done.stdout + done.stderr).splitlines() if re.search(r'\bversion \d', s)), '')
                said = '' if line and (done.returncode == 0 or path == qjs) else _last_lines(done)
            except (OSError, subprocess.SubprocessError) as e:
                said = str(e)
            if said:
                raise BlokiMusicError(f'Nem indul el az app egyik része: {os.path.basename(path)}', said)
            versions.append(line)
        step['detail'] = '\n'.join(versions)

    engine = Engine(ffmpeg_dir=ffmpeg, deno_path=qjs)
    os.makedirs(work_dir, exist_ok=True)
    with nullcontext(link) if link else _sample(ffmpeg, os.path.join(work_dir, 'minta')) as url:
        if is_youtube(url):
            # before the lookup: that one starts a complete analysis in the background, which would skew the time
            with _step(steps, 'scripts') as step, _warnings(log) as warned:
                try:
                    info = engine._analyse(url, False, None, quick=False)
                    step['detail'] = f'{len(info.get("formats") or [])} formátum'
                except Exception as e:           # the trial goes on: the quick lookup may still work
                    step['detail'] = f'{e}\n{getattr(e, "detail", "")}'.strip()
                step['detail'] = '\n'.join([step['detail'], *warned])
        with _step(steps, 'lookup') as step:
            info = engine.fetch_info(url, playlist=False)
            step['detail'] = f'{info.title}, {info.duration_text or "ismeretlen hossz"}'
        with _step(steps, 'download') as step:
            files = engine.download(DownloadRequest(url, os.path.join(work_dir, 'ki'), mode=Mode.AUDIO,
                                                    audio_format='mp3', audio_bitrate=320)).files
            result['files'] = files
            step['detail'] = ', '.join(f'{lang.number(os.path.getsize(f) / 1_000_000)} MB' for f in files)

    with _step(steps, 'h264') as step:           # the phone's own video encoder; a failure is only noted
        video = os.path.join(work_dir, 'h264.mp4')
        try:
            done = _call([ffmpeg, '-hide_banner', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=25:duration=2',
                          '-c:v', 'h264_mediacodec', video])
            step['detail'] = 'rendben' if done.returncode == 0 else _last_lines(done)
        except (OSError, subprocess.SubprocessError) as e:
            step['detail'] = str(e)
        finally:
            if os.path.exists(video):
                os.remove(video)


@contextmanager
def _step(steps: list, name: str):
    """Adds the step to `steps` with its time, also when it fails."""
    step = {'name': name, 'seconds': 0.0, 'detail': ''}
    began = time.monotonic()
    try:
        yield step
    except Exception as e:
        step['detail'] = str(e)
        raise
    finally:
        step['seconds'] = round(time.monotonic() - began, 1)
        steps.append(step)


@contextmanager
def _warnings(log: logging.Logger):
    """What the core warns about meanwhile. yt-dlp does not fail when QuickJS cannot solve YouTube's puzzle, it only
    warns and leaves formats out, and the app has no log file."""
    said: list[str] = []
    handler = logging.Handler(logging.WARNING)
    handler.emit = lambda record: said.append(record.getMessage())
    log.addHandler(handler)
    try:
        yield said
    finally:
        log.removeHandler(handler)


def _call(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace',
                          timeout=60)


def _last_lines(done: subprocess.CompletedProcess) -> str:
    """What a program said last (the cause is often a few lines above the end), or else the code it ended with."""
    lines = [s.strip() for s in (done.stdout + done.stderr).splitlines() if s.strip()]
    return '\n'.join(lines[-10:]) if lines else f'exit code {done.returncode}'


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


@contextmanager
def _sample(ffmpeg: str, folder: str):
    """For an empty link: a page with a song and its cover, made here and served to this phone only."""
    from blokimusic.core.errors import BlokiMusicError
    os.makedirs(folder, exist_ok=True)
    # only what an LGPL build of FFmpeg has
    for made in (['-f', 'lavfi', '-i', 'sine=frequency=523:duration=3', '-c:a', 'aac', '-b:a', '192k', 'song.m4a'],
                 ['-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=1:duration=1', '-frames:v', '1', '-c:v', 'mjpeg',
                  'cover.jpg']):
        done = _call([ffmpeg, '-y', *made[:-1], os.path.join(folder, made[-1])])
        if done.returncode:
            raise BlokiMusicError('Nem sikerült elkészíteni a próbamintát.', _last_lines(done))
    with open(os.path.join(folder, 'page.html'), 'w', encoding='utf-8') as f:
        f.write(_PAGE)
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Quiet, directory=folder))
    threading.Thread(target=server.serve_forever, name='sample-server', daemon=True).start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}/page.html'
    finally:
        server.shutdown()
        server.server_close()
