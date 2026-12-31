"""The phone trial (US-81): the program's core makes an MP3 on Android, and tells how it went.

The app calls run() on a background thread and shows the JSON it gives back; nobody can attach a debugger to that
phone, so everything that was learnt is in there. The same is in <work_dir>/allapot.json while it runs, so a run
that is cut short is not lost. FFmpeg, ffprobe and QuickJS are programs of their own in the app's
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
    """The whole trial. Returns JSON {ok, steps, files, error, detail, log} and never raises."""
    result = {'ok': False, 'steps': [], 'files': [], 'error': '', 'detail': '', 'log': []}
    began = time.monotonic()
    state = os.path.join(work_dir, 'allapot.json')
    lock = threading.RLock()                     # the core logs from its own threads too
    now = ''                                     # the step that is running

    def save(step: str | None = None) -> None:
        """Writes the result so far, whole or not at all: the app may be ended at any moment."""
        nonlocal now
        with lock:
            now = now if step is None else step
            try:
                os.makedirs(work_dir, exist_ok=True)
                with open(state + '.tmp', 'w', encoding='utf-8') as f:
                    json.dump({**result, 'now': now}, f, ensure_ascii=False)
                os.replace(state + '.tmp', state)
            except (OSError, ValueError):
                pass                             # the screen loses the news, the trial goes on

    def note(message: str) -> None:
        from blokimusic.core.log import clean
        with lock:
            result['log'].append(f'{time.monotonic() - began:.1f} s  {clean(message)}')
            del result['log'][:-200]
            save()

    logger = logging.getLogger('blokimusic')
    level = logger.level
    logger.setLevel(logging.INFO)
    try:
        with _listening(logging.INFO, note):
            _trial(native_dir, work_dir, link.strip(), result, save)
        result['ok'] = True
    except Exception as e:
        detail = getattr(e, 'detail', None)      # a BlokiMusicError has it, and its words are for the user
        if detail is None:
            result['error'], result['detail'] = 'A próba váratlan hibával leállt.', traceback.format_exc()
        else:
            result['error'], result['detail'] = str(e), detail
    finally:
        logger.setLevel(level)
    save('')
    with lock:
        return json.dumps(result, ensure_ascii=False)


def _trial(native_dir: str, work_dir: str, link: str, result: dict, save) -> None:
    step_of = functools.partial(_step, result['steps'], save)
    with step_of('start') as step:
        import yt_dlp.version

        from blokimusic.core import lang
        from blokimusic.core.engine import Engine
        from blokimusic.core.errors import BlokiMusicError
        from blokimusic.core.models import DownloadRequest, Mode, format_duration
        lang.use('hu')
        step['detail'] = f'yt-dlp {yt_dlp.version.__version__}, Python {platform.python_version()}'

    ffmpeg, ffprobe, qjs = (os.path.join(native_dir, name) for name in (FFMPEG, FFPROBE, QJS))
    with step_of('tools') as step:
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
            warned: list[str] = []
            with step_of('scripts') as step, _listening(logging.WARNING, warned.append), _counting_quickjs() as runs:
                try:
                    info = engine._analyse(url, False, None, quick=False)
                    said = f'{len(info.get("formats") or [])} formátum'
                except Exception as e:           # the trial goes on: the quick lookup may still work
                    said = f'{e}\n{getattr(e, "detail", "")}'.strip()
                # the complete lookup asks a player that needs no script too: formats alone prove nothing
                ran = 'a QuickJS nem futott'
                if runs:
                    ran = f'QuickJS: {len(runs)} futás, {lang.number(sum(seconds for seconds, _ in runs))} mp'
                    failed = sum(failed for _, failed in runs)
                    ran += f', ebből {failed} hibával' if failed else ''
                step['detail'] = '\n'.join([said, ran, *warned])
        with step_of('lookup') as step:
            info = engine.fetch_info(url, playlist=False)
            if info.is_playlist:
                raise BlokiMusicError('Ez egy lejátszási lista linkje. Egyetlen videó linkjét add meg.')
            step['detail'] = f'{info.title}, {info.duration_text or "ismeretlen hossz"}'
        with step_of('download') as step:
            done = engine.download(DownloadRequest(url, os.path.join(work_dir, 'ki'), mode=Mode.AUDIO,
                                                   audio_format='mp3', audio_bitrate=320))
            result['files'] = done.files
            said = [_about_mp3(f, lang.number, format_duration) for f in done.files]
            if done.incomplete:
                said.append('A fájl hiányos: az oldal nem adta oda az egészet.')
            step['detail'] = '\n'.join(said)

    with step_of('h264') as step:           # the phone's own video encoder; a failure is only noted
        video = os.path.join(work_dir, 'h264.mp4')
        try:
            done = _call([ffmpeg, '-hide_banner', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=25:duration=2',
                          '-c:v', 'h264_mediacodec', video])
            step['detail'] = 'rendben' if done.returncode == 0 else _last_lines(done)
        except (OSError, subprocess.SubprocessError) as e:
            heard = getattr(e, 'stderr', None)       # bytes, of a program that did not end in time
            step['detail'] = '\n'.join([str(e), *_tail(heard.decode('utf-8', 'replace') if heard else '')])
        finally:
            if os.path.exists(video):
                os.remove(video)


@contextmanager
def _step(steps: list, save, name: str):
    """Adds the step to `steps` with its time, also when it fails."""
    step = {'name': name, 'seconds': 0.0, 'detail': ''}
    began = time.monotonic()
    save(name)
    try:
        yield step
    except Exception as e:
        step['detail'] = str(e)
        raise
    finally:
        step['seconds'] = round(time.monotonic() - began, 1)
        steps.append(step)
        save()


@contextmanager
def _listening(level: int, take):
    """Hands `take` what the core logs meanwhile, from `level` up: the app has no log file. yt-dlp does not fail
    when QuickJS cannot solve YouTube's puzzle, it only warns and leaves formats out."""
    log = logging.getLogger('blokimusic')
    handler = logging.Handler(level)
    handler.emit = lambda record: take(record.getMessage())
    log.addHandler(handler)
    try:
        yield
    finally:
        log.removeHandler(handler)


@contextmanager
def _counting_quickjs():
    """(seconds, failed) of each time yt-dlp runs QuickJS meanwhile."""
    from yt_dlp.extractor.youtube.jsc._builtin.quickjs import QuickJSJCP
    own = QuickJSJCP.__dict__['_run_js_runtime']
    runs: list[tuple[float, bool]] = []

    def counted(self, stdin):
        began, failed = time.monotonic(), True
        try:
            said = own(self, stdin)
            failed = False
            return said
        finally:
            runs.append((time.monotonic() - began, failed))

    QuickJSJCP._run_js_runtime = counted
    try:
        yield runs
    finally:
        QuickJSJCP._run_js_runtime = own


def _about_mp3(path: str, number, duration) -> str:
    """Read back from the finished file: a cover that could not be used is left out without an error."""
    from mutagen.mp3 import MP3
    mp3 = MP3(path)
    cover = 'van' if mp3.tags and mp3.tags.getall('APIC') else 'nincs'
    return (f'{number(os.path.getsize(path) / 1_000_000)} MB, {duration(mp3.info.length)}, '
            f'{round(mp3.info.bitrate / 1000)} kbps, borító: {cover}')


def _call(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace',
                          timeout=60)


def _tail(text: str) -> list[str]:
    """What a program said last: the cause is often a few lines above the end."""
    return [s.strip() for s in text.splitlines() if s.strip()][-10:]


def _last_lines(done: subprocess.CompletedProcess) -> str:
    """Its last words and the code it ended with: a crash may leave no word of its own."""
    return '\n'.join([*_tail(done.stdout + done.stderr), f'exit code {done.returncode}'])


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
