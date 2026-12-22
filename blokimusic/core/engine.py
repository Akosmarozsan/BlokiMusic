"""yt-dlp wrapper: fetch info, download one request with progress and cancel support."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
from typing import Any, Callable

import yt_dlp
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import DownloadCancelled, DownloadError

from .files import move_into_place
from .info import parse_info
from . import movpp  # noqa: F401  (registers the MOV step with yt-dlp before any download)
from .models import DownloadRequest, DownloadResult, MediaInfo, Mode, Progress, Status
from .options import build_ydl_opts
from .postprocess import finish_file
from .subtitles import SUB_EXTS
from .system import find_deno, find_ffmpeg, js_runtimes

ProgressCb = Callable[[Progress], None]
FileCb = Callable[[str, dict[str, Any], DownloadRequest], None]


_MEDIA_EXTS = ('.mp4', '.mkv', '.webm', '.mov', '.avi', '.m4a', '.mp3', '.opus', '.ogg', '.flac', '.wav')
_FORMAT_PART = re.compile(r'\.f[\w-]+\.\w+$')     # 'Cím.f137.mp4': one stream before the merge


class BlokiMusicError(Exception):
    """Error with a message that can be shown to the user as-is (Hungarian)."""


_FRIENDLY = [
    ('Unsupported URL', 'Ez a link nem támogatott, vagy nem médiát tartalmaz.'),
    ('is not a valid URL', 'Érvénytelen link.'),
    ('Video unavailable', 'A videó nem érhető el.'),
    ('Private video', 'Ez egy privát videó.'),
    ('not available in your country', 'A tartalom nem érhető el ebben az országban.'),
    ('Sign in to confirm your age', 'Korhatáros tartalom: a Beállításokban válassz böngészőt a sütikhez.'),
    ('Sign in', 'Bejelentkezés szükséges: a Beállításokban válassz böngészőt a sütikhez.'),
    ('HTTP Error 404', 'A tartalom nem található (404).'),
    # no 'update the engine' advice: the installed .exe cannot do that yet (B5, US-42)
    ('HTTP Error 403', 'A szerver megtagadta a hozzáférést (403), újrapróbálás után is. Próbáld újra kicsit később.'),
    ('ffmpeg not found', 'Az FFmpeg nem található. Telepítsd: winget install ffmpeg'),
    ('ffprobe and ffmpeg not found', 'Az FFmpeg nem található. Telepítsd: winget install ffmpeg'),
    ('Requested format is not available', 'A kért formátum nem érhető el ennél a tartalomnál.'),
    ('timed out', 'A kapcsolat időtúllépés miatt megszakadt.'),
    ('Conversion failed', 'Az átalakítás nem sikerült.'),
    ('Unable to download', 'A letöltés nem sikerült (hálózati hiba).'),
]


# US-43 (B4): errors that are often gone a moment later (YouTube's 403 on a stream URL that went stale,
# a dropped connection). One automatic retry runs the whole download again, with a fresh analysis.
AUTO_RETRIES = 1
_TRANSIENT = ('http error 403', 'http error 429', 'http error 500', 'http error 502', 'http error 503',
              'http error 504', 'timed out', 'connection reset', 'connection aborted', 'remote end closed',
              'incompleteread', 'unable to download', 'got error')


def is_transient(exc: BaseException) -> bool:
    """True for download errors worth one more try (never for a failed conversion)."""
    chain, e = [], exc
    while e is not None and len(chain) < 5:
        chain.append(str(e).lower())
        e = e.__cause__ or e.__context__
    text = ' | '.join(chain)
    return 'postprocessing' not in text and any(t in text for t in _TRANSIENT)


def friendly_error(exc: BaseException) -> str:
    msg = str(exc)
    for needle, text in _FRIENDLY:
        if needle.lower() in msg.lower():
            return text
    msg = msg.replace('ERROR: ', '').strip()
    return msg[:300] or exc.__class__.__name__


class _QuietLogger:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        self.errors.append(msg)


class _FinalFilePP(PostProcessor):
    """Runs after yt-dlp moved the finished file into the staging folder.

    yt-dlp writes into a staging folder inside the temp folder, never straight into the download folder:
    there it would take a file with the same name for this download and skip it (US-44, B1). Here the music
    gets its tags and cover first, then the file (with its subtitle files and cover JPG) moves into the
    download folder, under a free name ('Cím (2).mp4' when 'Cím.mp4' is taken).
    """

    def __init__(self, downloader, req: DownloadRequest, collected: list[str],
                 on_file: FileCb | None, cancel: threading.Event, staging: str, output_dir: str):
        super().__init__(downloader)
        self._req, self._collected, self._on_file, self._cancel = req, collected, on_file, cancel
        self._staging, self._output_dir = staging, output_dir

    def run(self, info):
        if self._cancel.is_set():
            raise DownloadCancelled('cancelled')
        path = info.get('filepath')
        if not (path and os.path.exists(path)):
            return [], info
        if self._on_file:
            self._on_file(path, info, self._req)
        subs = subtitle_files(info, path) if self._req.subtitle_file else []
        cover_jpg = os.path.splitext(path)[0] + '.jpg'
        covers = [cover_jpg] if (self._req.mode is Mode.AUDIO and self._req.save_cover_jpg
                                 and os.path.isfile(cover_jpg)) else []
        try:
            rel = os.path.relpath(path, self._staging)
        except ValueError:                      # another drive on Windows: not ours to move
            rel = os.pardir
        if rel.startswith(os.pardir):
            final, moved = path, subs + covers
        else:
            final, moved = move_into_place(path, subs + covers, os.path.join(self._output_dir, rel))
        info['filepath'] = final
        self._collected.append(final)
        # the result lists the media and its subtitle files (the cover JPG stays out, as before)
        self._collected.extend(p for p in moved[:len(subs)] if p not in self._collected)
        return [], info


def subtitle_files(info: dict[str, Any], media_path: str) -> list[str]:
    """The subtitle files yt-dlp moved next to the media (they keep the media's name: Title.hu.srt)."""
    folder = os.path.dirname(media_path)
    found: list[str] = []
    for sub in (info.get('requested_subtitles') or {}).values():
        fp = (sub or {}).get('filepath')
        if not fp:
            continue
        final = os.path.join(folder, os.path.basename(fp))
        if final.lower().endswith(SUB_EXTS) and os.path.isfile(final) and final not in found:
            found.append(final)
    return sorted(found)


class Engine:
    def __init__(self, ffmpeg_dir: str | None = None, deno_path: str | None = None):
        self.ffmpeg_dir = ffmpeg_dir if ffmpeg_dir is not None else find_ffmpeg()
        self.deno_path = deno_path if deno_path is not None else find_deno()

    def _base(self) -> dict[str, Any]:
        o: dict[str, Any] = {'quiet': True, 'no_warnings': True, 'noprogress': True,
                             'js_runtimes': js_runtimes(self.deno_path)}
        if self.ffmpeg_dir:
            o['ffmpeg_location'] = self.ffmpeg_dir
        return o

    def fetch_info(self, url: str, playlist: bool = True, cookies_browser: str | None = None) -> MediaInfo:
        url = (url or '').strip()
        if not url:
            raise BlokiMusicError('Adj meg egy linket.')
        opts = self._base() | {
            'skip_download': True,
            'noplaylist': not playlist,
            'extract_flat': 'in_playlist',
            'logger': _QuietLogger(),
        }
        if cookies_browser:
            opts['cookiesfrombrowser'] = (cookies_browser.lower(),)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except DownloadError as e:
            raise BlokiMusicError(friendly_error(e)) from e
        if not info:
            raise BlokiMusicError('Nem sikerült adatot olvasni a linkről.')
        return parse_info(ydl.sanitize_info(info), url)

    def download(self, req: DownloadRequest, on_progress: ProgressCb | None = None,
                 cancel: threading.Event | None = None, on_file: FileCb | None = None) -> DownloadResult:
        cancel = cancel or threading.Event()
        emit = on_progress or (lambda p: None)
        attempt = 0
        while True:
            try:
                return self._download_once(req, emit, cancel, on_file, attempt)
            except BlokiMusicError as e:
                if attempt >= AUTO_RETRIES or cancel.is_set() or not is_transient(e):
                    raise
                attempt += 1
                emit(Progress(Status.DOWNLOADING, 0.0, message='Újrapróbálás…', retry=attempt))

    def _download_once(self, req: DownloadRequest, emit: ProgressCb, cancel: threading.Event,
                       on_file: FileCb | None, attempt: int) -> DownloadResult:
        os.makedirs(req.output_dir, exist_ok=True)
        temp_dir = tempfile.mkdtemp(prefix='.blokimusic-', dir=req.output_dir)
        staging = os.path.join(temp_dir, 'kesz')
        collected: list[str] = []
        state = {'index': None, 'count': None}

        def hook(d: dict[str, Any]) -> None:
            if cancel.is_set():
                raise DownloadCancelled('cancelled')
            info = d.get('info_dict') or {}
            # with only some items picked, playlist_index keeps the item's place in the whole list,
            # playlist_autonumber counts the picked ones (1/N), which is what the progress shows
            state['index'] = info.get('playlist_autonumber') or info.get('playlist_index') or state['index']
            state['count'] = info.get('n_entries') or info.get('playlist_count') or state['count']
            if d['status'] == 'downloading':
                total = d.get('total_bytes') or d.get('total_bytes_estimate')
                done = d.get('downloaded_bytes') or 0
                if total:
                    pct = 100.0 * done / total
                elif d.get('fragment_count'):
                    pct = 100.0 * (d.get('fragment_index') or 0) / d['fragment_count']
                else:
                    pct = 0.0
                emit(Progress(Status.DOWNLOADING, min(pct, 100.0), d.get('speed'), d.get('eta'),
                              playlist_index=state['index'], playlist_count=state['count'], retry=attempt))
            elif d['status'] == 'finished':
                emit(Progress(Status.PROCESSING, 100.0, playlist_index=state['index'],
                              playlist_count=state['count'], retry=attempt))

        def pp_hook(d: dict[str, Any]) -> None:
            if cancel.is_set():
                raise DownloadCancelled('cancelled')
            if d.get('status') == 'started':
                emit(Progress(Status.PROCESSING, 100.0, message=d.get('postprocessor', ''),
                              playlist_index=state['index'], playlist_count=state['count'], retry=attempt))

        logger = _QuietLogger()
        opts = self._base() | build_ydl_opts(req, temp_dir, hook, pp_hook, logger)
        opts['paths'] = {**opts['paths'], 'home': staging}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.add_post_processor(_FinalFilePP(ydl, req, collected, on_file or finish_file, cancel,
                                                    staging, os.path.abspath(req.output_dir)),
                                       when='after_move')
                info = ydl.extract_info(req.url, download=True)
            if cancel.is_set():
                raise DownloadCancelled('cancelled')
            if not collected:
                detail = logger.errors[-1] if logger.errors else 'A letöltés nem hozott létre fájlt.'
                raise BlokiMusicError(friendly_error(Exception(detail)))
            emit(Progress(Status.DONE, 100.0))
            return DownloadResult(collected, (info or {}).get('title', ''))
        except DownloadCancelled:
            self._remove(collected)
            emit(Progress(Status.CANCELLED, 0.0))
            raise
        except BlokiMusicError:
            raise
        except (DownloadError, Exception) as e:
            kept = self._keep_original(temp_dir, req.output_dir) if 'postprocessing' in str(e).lower() else None
            if kept:
                # US-45: a failed conversion must not throw away a finished download
                raise BlokiMusicError('Az átalakítás nem sikerült, de a letöltött eredeti fájl megmaradt a '
                                      f'mappában: {os.path.basename(kept)}') from e
            raise BlokiMusicError(friendly_error(e)) from e
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @staticmethod
    def _keep_original(temp_dir: str, output_dir: str) -> str | None:
        """After a failed conversion: moves the downloaded media (the largest finished file in the temp
        folder, merged files before single-format parts) into the download folder under a free name."""
        found = []
        for folder, _, names in os.walk(temp_dir):
            for n in names:
                low = n.lower()
                if not low.endswith(_MEDIA_EXTS) or any(x in low for x in ('.part', '.ytdl', '.temp.')):
                    continue
                p = os.path.join(folder, n)
                found.append((not _FORMAT_PART.search(low), os.path.getsize(p), p))
        if not found:
            return None
        best = max(found)[2]
        try:
            return move_into_place(best, [], os.path.join(os.path.abspath(output_dir), os.path.basename(best)))[0]
        except OSError:
            return None

    @staticmethod
    def _remove(paths: list[str]) -> None:
        for p in paths:
            try:
                os.remove(p)
            except OSError:
                pass
