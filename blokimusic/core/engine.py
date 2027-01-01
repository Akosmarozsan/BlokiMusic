"""yt-dlp wrapper: fetch info, download one request with progress, pause and cancel support."""
from __future__ import annotations

import errno
import os
import re
import shutil
import threading
import time
from typing import Any, Callable

import yt_dlp
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import DownloadCancelled, DownloadError

from . import drive, pace
from .conversion import failed_output, stoppable
from .errors import (BlokiMusicError, asks_if_robot, before_processing, cause_of, explain, is_transient, raw_text,
                     too_busy, whole_text)
from .files import move_into_place
from .formats import VideoPreview, preview
from .fragments import SIZE, PiecesPP, arrived, of_all, pieces_per_item
from .info import parse_info, picture_size
from .job import PREVIEW, DownloadPaused, Job, release
from .lang import tr
from .log import log
from . import audiopp, cover, finalpp, videopp  # noqa: F401  (registers our steps with yt-dlp before any download)
from .models import DownloadRequest, DownloadResult, MediaInfo, Mode, Progress, Status
from .options import build_ydl_opts
from .playlist import Item, ListProgress, is_playlist, one_list, playlist_fields, playlist_items, run_items, what_was_seen
from .postprocess import finish_file
from .quality import audio_source
from .settings import default_download_dir
from .sites import TidyPP, is_preview, name_tracks, site_name
from .spotify import Known, OwnFolderPP, open_ydl
from .subtitles import SUB_EXTS
from .system import find_deno, find_ffmpeg, js_runtimes
from .youtube import NO_VIDEOS, QUICK_MARK, QUICK_PIECE_RETRIES, QuickLookup, channel_videos, lookup_failed, starts_in

ProgressCb = Callable[[Progress], None]
FileCb = Callable[[str, dict[str, Any], DownloadRequest], None]


_MEDIA_EXTS = ('.mp4', '.mkv', '.webm', '.mov', '.avi', '.m4a', '.mp3', '.opus', '.ogg', '.flac', '.wav')
_FORMAT_PART = re.compile(r'\.f[\w-]+\.\w+$')     # 'Cím.f137.mp4': one stream before the merge


AUTO_RETRIES = 1        # US-43: a passing error (core/errors.py) gets the whole download run once more
LATER_WAIT = 5.0        # s: before the songs a site was too busy for get another chance, at the end of a list


class _QuietLogger:
    """`on_step` is called whenever yt-dlp says what it does next (it hands even its normal messages here),
    `on_hole` when it goes on without a piece of the file."""

    def __init__(self, on_step: Callable[[], None] = lambda: None, on_hole: Callable[[], None] = lambda: None) -> None:
        self.errors: list[str] = []
        self._on_step, self._on_hole = on_step, on_hole

    def debug(self, msg: str) -> None:
        if 'error' in msg.lower():              # 'Got error: ... Retrying (1/10)...'
            log.info('%s', msg)
        if 'Skipping fragment' in msg:
            log.warning('%s', msg)
            self._on_hole()
        self._on_step()

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        log.warning('%s', msg)

    def error(self, msg: str) -> None:
        log.error('%s', msg)
        self.errors.append(msg)


class _FinalFilePP(PostProcessor):
    """Runs after yt-dlp moved the finished file into the staging folder.

    yt-dlp writes into a staging folder inside the temp folder, never straight into the download folder:
    there it would take a file with the same name for this download and skip it (US-44, B1). Here the music
    gets its tags and cover first, then the file (with its subtitle files and cover JPG) moves into the
    download folder, under a free name ('Cím (2).mp4' when 'Cím.mp4' is taken).
    """

    def __init__(self, downloader, req: DownloadRequest, on_file: FileCb, cancel: threading.Event, job: Job,
                 deliver: Callable[[], list[str]]):
        super().__init__(downloader)
        self._req, self._on_file, self._cancel, self._job, self._deliver = req, on_file, cancel, job, deliver
        self.staging, self.position = '', 0     # set for each item by _Downloader
        self.collected: list[str] = []

    def run(self, info):
        if self._cancel.is_set():
            raise DownloadCancelled('cancelled')
        path = info.get('filepath')
        if not (path and os.path.exists(path)):
            return [], info
        if is_preview(info):
            self._job.holes[self.position] = PREVIEW
        self._on_file(path, info, self._req)
        subs = subtitle_files(info, path) if self._req.subtitle_file else []
        cover_jpg = os.path.splitext(path)[0] + '.jpg'
        covers = [cover_jpg] if (self._req.mode is Mode.AUDIO and self._req.save_cover_jpg
                                 and os.path.isfile(cover_jpg)) else []
        try:
            rel = os.path.relpath(path, self.staging)
        except ValueError:                      # another drive on Windows: not ours to move
            rel = os.pardir
        if rel.startswith(os.pardir):
            files = [path, *subs, *covers]
        else:
            self._job.ready[self.position] = (path, subs + covers,
                                              os.path.join(os.path.abspath(self._req.output_dir), rel))
            files = self._deliver()
        info['filepath'] = files[0]
        log.info('Elkészült: %s | %s', files[0], _chosen(info))
        # the result lists the media and its subtitle files (the cover JPG stays out, as before)
        self.collected += [p for p in files if not (covers and p == files[-1])]
        return [], info


def _found(info: dict[str, Any]) -> str:
    """One line for the log about an analysis."""
    what = (f'lista, {len([e for e in info.get("entries") or [] if e])} elem' if is_playlist(info)
            else f'{len(info.get("formats") or [])} formátum')
    return f'{info.get("extractor_key") or "?"}, {what}'


def _wanted(req: DownloadRequest) -> str:
    if req.mode is Mode.AUDIO:
        return f'{req.audio_format}, {req.audio_bitrate} kbps' + (', lista' if req.playlist else '')
    return (f'{req.video_format}, {req.max_height or "legjobb"}, fps {req.max_fps or "legjobb"}'
            + (', lista' if req.playlist else ''))


def _chosen(info: dict[str, Any]) -> str:
    """The streams yt-dlp took: number, size, codecs."""
    return ' + '.join(f'{f.get("format_id")} {f.get("width") or "?"}x{f.get("height") or "?"} '
                      f'{f.get("fps") or "?"} fps {f.get("vcodec") or "?"}/{f.get("acodec") or "?"}'
                      for f in info.get('requested_formats') or [info])


class _WaitPP(PostProcessor):
    """YouTube lets a download start only when the ad before the video could be skipped ('available_at').
    yt-dlp sleeps through that in one go; waiting here, before it, keeps pause and cancel quick."""

    def __init__(self, downloader, stop_if_asked: Callable[[], None]):
        super().__init__(downloader)
        self._stop_if_asked = stop_if_asked

    def run(self, info):
        at = max(f.get('available_at') or 0 for f in info.get('requested_formats') or [info])
        while (left := at - time.time()) > 0:
            self._stop_if_asked()
            time.sleep(min(left, 0.1))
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


def _reusable(info: dict[str, Any] | None) -> bool:
    """A playlist only when its items are links, not analysed streams that could expire one by one."""
    return bool(info) and (not is_playlist(info) or all(
        e.get('_type') in ('url', 'url_transparent') for e in info.get('entries') or [] if e))


class _Downloader:
    """One yt-dlp instance that downloads one item after the other: a single link, or the items one
    worker gets from a playlist (kept between them, so what yt-dlp learnt about the site is reused)."""

    def __init__(self, base: dict[str, Any], req: DownloadRequest, cancel: threading.Event, job: Job,
                 on_file: FileCb, attempt: int, songs: Known):
        self._cancel, self._job, self._attempt, self._retries = cancel, job, attempt, req.retries
        self._emit: ProgressCb = lambda p: None
        self._index = self._count = None
        self._about: dict[str, Any] = {}        # title and sound of the current item
        self._arrived = False                   # some media of the current item is here
        self._counted: dict[str, int] = {}      # file -> its bytes that are counted already
        self.logger = _QuietLogger(self._step, self._hole)
        opts = base | build_ydl_opts(req, '', self._hook, self._pp_hook, self.logger, careful=attempt > 0)
        opts['retry_sleep_functions'] = {'http': self._wait_for_network}
        if job.info:
            opts.pop('playlist_items', None)     # the items are picked already
        self.ydl = open_ydl(opts, songs)
        self.ydl.add_post_processor(TidyPP(self.ydl), when='pre_process')
        self.ydl.add_post_processor(OwnFolderPP(self.ydl), when='pre_process')
        self.ydl.add_post_processor(PiecesPP(self.ydl), when='before_dl')
        self.ydl.add_post_processor(_WaitPP(self.ydl, self._stop_if_asked), when='before_dl')
        self._final = _FinalFilePP(self.ydl, req, on_file, cancel, job, self._deliver)
        self.ydl.add_post_processor(self._final, when='after_move')

    def __enter__(self) -> '_Downloader':
        self.ydl.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self.ydl.__exit__(*exc)

    def run(self, folder: str, start: Callable[[yt_dlp.YoutubeDL], dict | None],
            emit: ProgressCb, quick: bool = False, pieces: int = 0,
            position: int = 0, last: bool = False) -> tuple[dict | None, list[str]]:
        """Downloads what `start(ydl)` starts, with its half-finished files in `folder`; `pieces`: over
        this many connections, when not as the request says; `position`: of an item in its list; `last`: there
        is no other try, so a piece the site does not give may be missing from the file (US-58)."""
        self.ydl.params['skip_unavailable_fragments'] = last
        self.ydl.params['extractor_args'] = QuickLookup.args(quick)
        self.ydl.params['fragment_retries'] = min(self._retries, QUICK_PIECE_RETRIES) if quick else self._retries
        if pieces:
            self.ydl.params['concurrent_fragment_downloads'] = pieces
        self._final.staging, self._final.position = os.path.join(folder, 'kesz'), position
        self._final.collected = files = []
        self._emit, self._arrived = emit, False
        self._counted.clear()
        self.logger.errors.clear()
        self.ydl.params['paths'] = {'home': self._final.staging, 'temp': folder}
        try:
            with stoppable(self._cancel, self._job.leave):
                info = start(self.ydl)
        except BaseException:
            for p in files if self._cancel.is_set() else []:
                _remove(p)
            raise
        return info, files

    def finish_copying(self, position: int, emit: ProgressCb) -> list[str]:
        """The file was ready and on its way to the download folder when a pause came."""
        self._emit, self._final.position = emit, position
        return self._deliver()

    def _deliver(self) -> list[str]:
        return deliver(self._job, self._final.position, self._stop_if_asked,
                       lambda percent: self._send(Status.PROCESSING, percent, message=COPYING))

    def _stop_if_asked(self) -> None:
        stop_if_asked(self._cancel, self._job)

    def _wait_for_network(self, n: int) -> None:
        """US-58: yt-dlp asks again at once, and so gives up in no time when the network is gone for some seconds.
        With 10 tries this waits for nearly a minute. `n`: how many times it was asked again already."""
        until = time.monotonic() + min(8.0, 0.5 * 2 ** n)
        while time.monotonic() < until:
            self._stop_if_asked()
            time.sleep(0.05)

    def _hole(self) -> None:
        """A piece is left out. That is for a site that does not have it: without a connection all the rest
        would be left out too."""
        lost = next((e for e in self.logger.errors if 'Giving up' in e and 'HTTP Error' not in e), None)
        if lost:
            raise DownloadError(lost)
        self._job.holes[self._final.position] = self._job.holes.get(self._final.position, 0) + 1

    def _step(self) -> None:
        """Before each page or cover yt-dlp asks for: these can be many, and no progress hook runs there.
        Once media has arrived only a cancel stops here, a pause must not cut a conversion in two."""
        if self._cancel.is_set() or not self._arrived:
            self._stop_if_asked()

    def _hook(self, d: dict[str, Any]) -> None:
        self._stop_if_asked()
        self._arrived = True
        self._count_bytes(d)
        info = d.get('info_dict') or {}
        # with only some items picked, playlist_index keeps the item's place in the whole list,
        # playlist_autonumber counts the picked ones (1/N), which is what the progress shows
        self._index = info.get('playlist_autonumber') or info.get('playlist_index') or self._index
        self._count = info.get('n_entries') or info.get('playlist_count') or self._count
        self._about = {'title': info.get('title') or '', 'source': audio_source(info)}
        if d['status'] == 'downloading':
            done, total = arrived(d)
            if total:
                pct = 100.0 * done / total
            elif d.get('fragment_count'):
                pct = 100.0 * (d.get('fragment_index') or 0) / d['fragment_count']
            else:
                pct = 0.0
            speed, eta = d.get('speed'), d.get('eta')
            if eta is not None and speed and info.get(SIZE):
                eta = int((info[SIZE] - done) / speed)
            self._send(Status.DOWNLOADING, of_all(info, min(pct, 100.0)), speed=speed, eta=eta)
        elif d['status'] == 'finished' and of_all(info, 100.0) == 100.0:
            self._send(Status.PROCESSING, 100.0)

    def _count_bytes(self, d: dict[str, Any]) -> None:
        """What is here at the first report of a file may be from before a pause."""
        name, here = d.get('filename') or '', d.get('downloaded_bytes') or 0
        new, self._counted[name] = here - self._counted.get(name, here), here
        if new > 0:
            self._job.arrived(new)

    def _pp_hook(self, d: dict[str, Any]) -> None:
        if self._cancel.is_set():       # a pause waits for a running conversion instead of losing it
            raise DownloadCancelled('cancelled')
        # the steps before the download (cover, subtitles) are not the end of it: no 100% for those
        if d.get('status') == 'started' and self._arrived:
            self._send(Status.PROCESSING, 100.0, message=d.get('postprocessor', ''))

    def _send(self, status: Status, percent: float, **kw) -> None:
        self._emit(Progress(status, percent, playlist_index=self._index, playlist_count=self._count,
                            retry=self._attempt, **self._about, **kw))


COPYING = 'Másolás'


class NotDelivered(DownloadCancelled):
    """The finished file could not be copied into the download folder. As a DownloadCancelled it goes through
    yt-dlp, which would hide an ordinary error of one item of a list."""

    def __init__(self, message: str, files: list[str]):
        super().__init__(message)
        self.message, self.files = message, files

    @property
    def detail(self) -> str:
        """The raw text behind it, for the log and for „Részletek”."""
        return raw_text(self.__cause__) if self.__cause__ else ''


def stop_if_asked(cancel: threading.Event, job: Job) -> None:
    if cancel.is_set():
        raise DownloadCancelled('cancelled')
    if job.pause.is_set():
        raise DownloadPaused


def deliver(job: Job, position: int, check: Callable[[], None], on_percent: Callable[[float], None]) -> list[str]:
    """Puts a finished file (job.ready) into the download folder; from a faster drive (US-63) it is copied
    there, and a pause or a cancel does not wait for the end of that. Returns the file and what belongs to it."""
    media, siblings, target = job.ready[position]
    try:
        final, moved = move_into_place(media, siblings, target, job.half(position) if job.elsewhere else '', check,
                                       lambda done, size: on_percent(100.0 * done / max(1, size)))
    except OSError as e:
        del job.ready[position]
        if not job.elsewhere:
            raise
        _remove(job.half(position))
        raise NotDelivered(*rescue(media, siblings, target, e)) from e
    del job.ready[position]
    return [final, *moved]


def rescue(media: str, siblings: list[str], target: str, why: OSError) -> tuple[str, list[str]]:
    """Keeps a finished download on the drive where it is, when the one it was meant for is full or gone.
    Returns what to tell and the files."""
    folder = os.path.dirname(target)
    if not os.path.isdir(folder):
        reason = tr('a meghajtó nem érhető el')
    elif is_no_space(why):
        reason = tr('megtelt a meghajtó')
    elif os.path.getsize(media) >= 4 << 30:
        reason = tr('ez a meghajtó valószínűleg nem tárol 4 GB-nál nagyobb fájlt')
    else:
        reason = why.strerror or str(why)
    told = tr('A kész fájlt nem sikerült ide átmásolni: {folder} ({reason}).', folder=folder, reason=reason)
    try:
        final, moved = move_into_place(media, siblings, os.path.join(default_download_dir(), os.path.basename(media)))
    except OSError:
        return told, []
    return told + ' ' + tr('Itt van: {file}', file=final), [final, *moved]


def is_no_space(e: OSError) -> bool:
    return e.errno == errno.ENOSPC or getattr(e, 'winerror', None) in (39, 112)


def expected_size(info: dict[str, Any] | None, req: DownloadRequest) -> int:
    """About how big the download will be; before that is known, a generous guess."""
    sizes = [f.get('filesize') or f.get('filesize_approx') or 0 for f in (info or {}).get('formats') or []
             if (f.get('vcodec') in (None, 'none') if req.mode is Mode.AUDIO
                 else not req.max_height or picture_size(f) <= req.max_height)]
    return max(sizes, default=0) or (512 << 20 if req.mode is Mode.AUDIO else 4 << 30)


def name_length(info: dict[str, Any] | None) -> int:
    """Of the title, for a list with the longest title in it."""
    entries = [e for e in (info or {}).get('entries') or [] if e]
    return len(str((info or {}).get('title') or 100 * 'x')) + max([len(str(e.get('title') or '')) for e in entries], default=0)


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


class Engine:
    # US-52: the analysis behind the info card is used for the download too, while it is this fresh
    INFO_TTL = 15 * 60
    INFO_KEEP = 16          # a YouTube video has two

    def __init__(self, ffmpeg_dir: str | None = None, deno_path: str | None = None):
        self.ffmpeg_dir = ffmpeg_dir if ffmpeg_dir is not None else find_ffmpeg()
        self.deno_path = deno_path if deno_path is not None else find_deno()
        self._infos: dict[tuple, tuple[float, dict[str, Any]]] = {}
        self._infos_lock = threading.Lock()
        self._looking: dict[tuple, threading.Event] = {}        # complete lookups in the background
        self._quick = QuickLookup()
        self._songs = Known()
        self.on_robot: Callable[[], None] = lambda: None        # the queue wants to know (US-64)
        self._robot: float | None = None         # when YouTube last took the program for one

    def _base(self) -> dict[str, Any]:
        o: dict[str, Any] = {'quiet': True, 'no_warnings': True, 'noprogress': True,
                             'js_runtimes': js_runtimes(self.deno_path)}
        if self.ffmpeg_dir:
            o['ffmpeg_location'] = self.ffmpeg_dir
        return o

    def _tell_trouble(self, job: Job, position: int, text: str) -> None:
        """US-64: tells the queue when an error may come from too many downloads at once."""
        robot = asks_if_robot(text)
        if robot:
            self._robot = time.monotonic()
        if robot or too_busy(text):
            job.trouble(position, robot)

    # ---- analysis ---------------------------------------------------------------
    def fetch_info(self, url: str, playlist: bool = True, cookies_browser: str | None = None) -> MediaInfo:
        url = (url or '').strip()
        if not url:
            raise BlokiMusicError(tr('Adj meg egy linket.'))
        info = self._analyse(url, playlist, cookies_browser)
        key = (url, bool(playlist), cookies_browser or '')
        if self._keep_info(key, info) and info.get(QUICK_MARK) and not is_playlist(info):
            self._look_completely(key)
        return parse_info(info, url)

    def _look_completely(self, key: tuple) -> None:
        """While the user looks at the info card: the complete analysis of a YouTube video, in the background.
        Its streams are faster and never refused, but it takes longer, and YouTube makes them wait. While
        YouTube takes the program for a robot, nothing is asked that is not needed."""
        if self._robot is not None and time.monotonic() - self._robot < pace.REMEMBER:
            return
        with self._infos_lock:
            if key in self._looking:
                return
            self._looking[key] = done = threading.Event()

        def look() -> None:
            try:
                self._keep_info(key, self._analyse(*key, quick=False))
            except BlokiMusicError as e:
                release(e)                       # the quick one is there
            finally:
                with self._infos_lock:
                    self._looking.pop(key, None)
                done.set()
        threading.Thread(target=look, name='complete-lookup', daemon=True).start()

    def _analyse(self, url: str, playlist: bool, cookies_browser: str | None,
                 items: list[int] | None = None, quick: bool | None = None) -> dict[str, Any]:
        log.info('Elemzés: %s', url)
        opts = self._base() | {
            'skip_download': True,
            'noplaylist': not playlist,
            'extract_flat': 'in_playlist',
            'logger': _QuietLogger(),
        }
        if cookies_browser:
            opts['cookiesfrombrowser'] = (cookies_browser.lower(),)
        if items:
            opts['playlist_items'] = ','.join(str(i) for i in sorted(set(items)))
        learn = quick is None
        if quick is None:
            quick = self._quick.wanted(url, cookies_browser)
        link = channel_videos(url) or url
        while True:
            try:
                with open_ydl(opts | {'extractor_args': QuickLookup.args(quick)}, self._songs) as ydl:
                    ydl.add_post_processor(TidyPP(ydl), when='pre_process')
                    info = ydl.extract_info(link, download=False)
                    name_tracks(ydl, info)
                break
            except DownloadError as e:
                if link != url and NO_VIDEOS in str(e):
                    release(e)
                    link = url                   # what else it has: live videos, Shorts
                    continue
                if asks_if_robot(whole_text(e)):
                    log.warning('A YouTube robotnak nézi a programot (elemzés közben)')
                    self._robot = time.monotonic()
                    self.on_robot()
                if not (quick and lookup_failed(e)):
                    raise explain(e) from e
                release(e)
                quick = False
                log.info('A gyors lekérdezés nem ismeri, most a teljes jön')
        if not info:
            raise BlokiMusicError(tr('Nem sikerült adatot olvasni a linkről.'))
        if learn:
            self._quick.learn(quick, info, cookies_browser)
        info = one_list(ydl.sanitize_info(info))
        log.info('Elemezve: %s', _found(info))
        if quick:
            info[QUICK_MARK] = True
        return info

    def _keep_info(self, key: tuple, info: dict[str, Any]) -> bool:
        live = [info, *(e for e in info.get('entries') or [] if e)]
        if any(i.get('is_live') or i.get('live_status') in ('is_live', 'is_upcoming', 'post_live') for i in live):
            return False
        key = (*key, bool(info.get(QUICK_MARK)))
        with self._infos_lock:
            self._infos.pop(key, None)
            self._infos[key] = (time.monotonic(), info)
            while len(self._infos) > self.INFO_KEEP:
                self._infos.pop(next(iter(self._infos)))
        return True

    @staticmethod
    def _info_keys(req: DownloadRequest) -> list[tuple]:
        """A single video is the same whether or not a list was asked for."""
        return [(req.url.strip(), pl, req.cookies_browser or '') for pl in ((True,) if req.playlist else (False, True))]

    def _kept_info(self, req: DownloadRequest, quick: bool = True, ttl: float = 0) -> dict[str, Any] | None:
        """The analysis made for the info card; `quick`: the quick one will do."""
        def find(which: bool) -> dict[str, Any] | None:
            with self._infos_lock:
                kept = [self._infos.get((*key, which)) for key in self._info_keys(req)]
            return next((info for at, info in filter(None, kept) if time.monotonic() - at < (ttl or self.INFO_TTL)
                         and (req.playlist or not is_playlist(info))), None)

        complete, fast = find(False), find(True) if quick else None
        return fast if fast and (not complete or starts_in(complete) > 1) else complete

    def picked_list(self, req: DownloadRequest) -> dict[str, Any] | None:
        """The list the user picked items from. Kept with the download, the numbers of the items stay right
        however long it waits, also when the list changes on the site."""
        info = self._kept_info(req, ttl=24 * 3600) if req.playlist and req.playlist_items else None
        return info if is_playlist(info) and _reusable(info) else None

    def _complete_info(self, req: DownloadRequest, stopped: Callable[[], bool]) -> dict[str, Any] | None:
        """The complete analysis, if there is one or it is just being made."""
        with self._infos_lock:
            looking = [e for e in map(self._looking.get, self._info_keys(req)) if e]
        while looking and not stopped() and not looking[0].wait(0.1):
            pass
        return self._kept_info(req, quick=False)

    def preview(self, req: DownloadRequest) -> VideoPreview | None:
        """US-47: what the download will give, for an analysed video; None = nothing to tell."""
        info = self._kept_info(req) if req.mode is Mode.VIDEO else None
        if not info or is_playlist(info):
            return None
        try:
            return preview(info, req)
        except Exception:                       # it is only a hint, the download tells what is wrong
            log.exception('Az előnézet nem sikerült')
            return None

    # ---- download ---------------------------------------------------------------
    def download(self, req: DownloadRequest, on_progress: ProgressCb | None = None,
                 cancel: threading.Event | None = None, on_file: FileCb | None = None,
                 job: Job | None = None) -> DownloadResult:
        """Downloads a request. With a `job`, setting job.pause stops it with DownloadPaused, and calling
        again with the same job goes on from there."""
        cancel, job = cancel or threading.Event(), job or Job()
        emit = on_progress or (lambda p: None)
        if job.info is None:
            job.info = self._kept_info(req)
        if not _reusable(job.info):
            job.info = None
        # stream links expire (also during a long pause): an error may only mean that. The items of a
        # playlist are looked up one by one when their turn comes, so those are always fresh
        job.reused = job.info is not None and not is_playlist(job.info)
        attempt = 0
        quick = (bool(job.info.get(QUICK_MARK)) if job.info else
                 job.quick.get(0, self._quick.wanted(req.url, req.cookies_browser)))
        log.info('Letöltés: %s (%s)', req.url, _wanted(req))
        while True:
            job.quick[0] = quick
            try:
                result = self._download_once(req, emit, cancel, on_file or finish_file, attempt, job, quick)
                break
            except NotDelivered as e:
                failure: BaseException = BlokiMusicError(e.message, e.detail)
                log.error('Nem sikerült átmásolni: %s [%s]', e.message, e.detail)
                release(e)
            except DownloadPaused as e:
                release(e)
                failure = DownloadPaused()
            except DownloadCancelled as e:
                release(e)
                failure = DownloadCancelled('cancelled')
            except BlokiMusicError as e:
                stale, transient = job.reused and before_processing(e), is_transient(e)
                refused, text = quick and (transient or lookup_failed(e)), whole_text(e)
                e.busy = too_busy(text)
                release(e)
                failure = e
                log.error('Nem sikerült: %s [%s]', e, e.detail)
                if self._make_room(job) and not cancel.is_set():
                    log.info('Betelt a gyorsabb meghajtó, újra a letöltési mappában')
                    continue
                # the quick way is refused now and then however few are running, and an old link always
                if not cancel.is_set() and (asks_if_robot(text) or not (refused or stale)):
                    self._tell_trouble(job, 0, text)
                if not cancel.is_set() and (stale or refused or (transient and attempt < AUTO_RETRIES)):
                    # once more, with a complete analysis, going on with what has arrived so far
                    job.info = self._complete_info(req, lambda: cancel.is_set() or job.pause.is_set()) if refused else None
                    job.reused, quick = job.info is not None, False
                    job.percents.pop(0, None)    # it may be another stream
                    job.holes.pop(0, None)
                    if job.info:
                        self._quick.learn(False, job.info, req.cookies_browser)
                    job.make_continuable()
                    log.info('Újra, teljes elemzéssel')
                    if not stale and not refused:
                        attempt += 1
                        emit(Progress(Status.DOWNLOADING, 0.0, message='Újrapróbálás…', retry=attempt))
                    continue
            if isinstance(failure, DownloadPaused):
                job.make_continuable()
                log.info('Szünetel: %s', req.url)
                emit(Progress(Status.PAUSED))
                raise failure
            job.discard()
            if isinstance(failure, DownloadCancelled):
                job.remove_files()
                log.info('Megszakítva: %s', req.url)
                emit(Progress(Status.CANCELLED, 0.0))
            raise failure
        info = job.info
        job.discard()
        if result.failed:
            job.info = info                      # for DownloadQueue.fetch_left_out(): the same songs at the same places
        log.info('Kész: %s', ', '.join(result.files))
        for x in result.failed:
            log.warning('Kimaradt a listából: %s: %s', x.title, x.why)
        emit(Progress(Status.DONE, 100.0))
        return result

    def _download_once(self, req: DownloadRequest, emit: ProgressCb, cancel: threading.Event,
                       on_file: FileCb, attempt: int, job: Job, quick: bool) -> DownloadResult:
        if job.info is None and req.playlist is not False:
            job.info = self._analyse(req.url, bool(req.playlist), req.cookies_browser, req.playlist_items)
            if req.playlist is None:
                self._take_as_it_is(req, job.info, emit)
                quick = job.quick[0] = bool(job.info.get(QUICK_MARK))
            if cancel.is_set():
                raise DownloadCancelled('cancelled')
        size = expected_size(job.info, req)
        try:
            folder = job.open_folder(req.output_dir, lambda: drive.faster_place(req.output_dir, size, name_length(job.info)))
        except OSError as e:
            if 0 in job.ready:                   # the USB stick was pulled out during a pause
                raise NotDelivered(*rescue(*job.ready.pop(0), e)) from e
            raise BlokiMusicError(tr('Nem tudok írni a letöltési mappába: {folder}', folder=req.output_dir)) from e
        with drive.promised(folder, size if job.elsewhere else 0):
            if is_playlist(job.info):
                return self._download_list(req, emit, cancel, on_file, attempt, job)
            return self._download_one(req, emit, cancel, on_file, attempt, job, quick)

    @staticmethod
    def _take_as_it_is(req: DownloadRequest, info: dict[str, Any], emit: ProgressCb) -> None:
        """US-70: nobody has seen yet what this link is. A playlist's own link means the whole list, a video's
        only that video, also when it was opened from a list; what has no picture is music."""
        about = parse_info(info, req.url)
        req.playlist = about.is_playlist
        if not about.has_video:
            req.mode = Mode.AUDIO
        emit(Progress(Status.DOWNLOADING, playlist_count=about.entry_count if about.is_playlist else None,
                      title=about.title, site=site_name(about.site), source=about.audio))

    @staticmethod
    def _make_room(job: Job, position: int = 0) -> bool:
        """After an error: True when the faster drive has become full, and the item now starts again in the
        download folder (US-63)."""
        # when it was full for one item of a list, the others running into it at the same time find room again
        if not job.on_faster_drive(position) or not (job.cramped or drive.is_full(job.folder)):
            return False
        job.start_over_here(position)
        return True

    def _download_one(self, req: DownloadRequest, emit: ProgressCb, cancel: threading.Event,
                      on_file: FileCb, attempt: int, job: Job, quick: bool) -> DownloadResult:
        if 0 in job.ready:                       # a pause came while it was copied from the faster drive
            files = deliver(job, 0, lambda: stop_if_asked(cancel, job),
                            lambda percent: emit(Progress(Status.PROCESSING, percent, message=COPYING)))
            job.finish(0, files)
            return self._finished(job, files, job.info)
        folder = job.workplace(0, not job.cramped)

        def start(ydl: yt_dlp.YoutubeDL) -> dict | None:
            if job.info is None:
                return ydl.extract_info(req.url, download=True)
            return ydl.process_ie_result(ydl.sanitize_info(job.info, True), download=True)

        def show(p: Progress) -> None:
            """The row does not step back, not when it continues either: a piece on its way counts again as soon as it goes on."""
            if p.status is Status.DOWNLOADING:
                job.percents[0] = p.percent = max(p.percent, job.percents.get(0, 0.0))
            emit(p)

        errors: list[str] = []
        try:
            with _Downloader(self._base(), req, cancel, job, on_file, attempt, self._songs) as d:
                errors = d.logger.errors
                info, files = d.run(folder, start, show, quick, 0 if attempt else self._pieces(req, job),
                                    last=attempt > 0)
        except DownloadCancelled:
            raise
        except Exception as e:
            kept = (self._keep_original(folder, req.output_dir, job.half(0))
                    if 'postprocessing' in str(e).lower() else None)
            shown = cause_of(e, errors, failed_output())
            if kept:
                # US-45: a failed conversion must not throw away a finished download
                shown = BlokiMusicError(tr('Az átalakítás nem sikerült, de a letöltött eredeti fájl megmaradt a mappában: {file}',
                                           file=os.path.basename(kept)), shown.detail)
            raise shown from e
        if files:
            job.finish(0, files)
        if cancel.is_set():
            raise DownloadCancelled('cancelled')
        if not files:
            shown = cause_of(None, errors)
            raise shown from Exception(shown.detail)
        if job.info is None:                     # it was looked up here, not taken from the info card
            self._quick.learn(quick, info, req.cookies_browser)
        return self._finished(job, files, info)

    @staticmethod
    def _finished(job: Job, files: list[str], info: dict[str, Any] | None) -> DownloadResult:
        title = (info or {}).get('title') or ''
        return DownloadResult(files, title, incomplete=[(title, job.holes[0])] if job.holes.get(0) else [])

    @staticmethod
    def _pieces(req: DownloadRequest, job: Job) -> int:
        """Connections for this download: as the request says, or fewer when many run side by side."""
        return max(1, min(int(req.concurrent_fragments), job.pieces or req.concurrent_fragments))

    def _download_list(self, req: DownloadRequest, emit: ProgressCb, cancel: threading.Event,
                       on_file: FileCb, attempt: int, job: Job) -> DownloadResult:
        """US-51: the items of a playlist side by side, as many as job.slots allows (without it: one)."""
        info = job.info
        items = playlist_items(info, req.playlist_items)
        if not items:
            raise BlokiMusicError(tr('A lista üres, nincs mit letölteni.'))
        job.failed.clear()
        progress = ListProgress(len(items), sum(1 for i in items if i.index in job.finished), attempt, emit,
                                job.percents)

        together = min(len(items), job.slots.most if job.slots else 1)
        pieces = 1 if attempt else pieces_per_item(together, int(req.concurrent_fragments))
        later: list[Item] = []                   # the site was too busy for these

        def worker(next_item: Callable[[], Item | None]) -> None:
            with _Downloader(self._base(), req, cancel, job, on_file, attempt, self._songs) as d:
                while (item := next_item()) is not None:
                    if self._download_item(d, item, playlist_fields(info, item, len(items)), req, job, progress,
                                           pieces, attempt > 0):
                        later.append(item)

        def stopped() -> bool:
            return cancel.is_set() or job.pause.is_set()

        run_items([i for i in items if i.index not in job.finished], worker, job.slots, stopped)
        if later:                                # one by one, and only as long as it helps
            again, later = sorted(later, key=lambda i: i.order), []
            end = time.monotonic() + LATER_WAIT
            while time.monotonic() < end and not stopped():
                time.sleep(0.1)
            run_items(again, worker, None, lambda: stopped() or bool(later))
            if job.pause.is_set():
                for item in again:               # those not tried yet get their chance when the list continues
                    if item not in later:
                        job.failed.pop(item.index, None)
        if cancel.is_set():
            raise DownloadCancelled('cancelled')
        left = [i for i in items if i.index not in job.finished and i.index not in job.failed]
        if left:                                 # only a pause stops the workers before the end
            raise DownloadPaused
        failed = [job.failed[i] for i in sorted(job.failed)]
        if not job.files:
            nothing = BlokiMusicError(failed[0].why)
            nothing.failed = failed
            raise nothing
        return DownloadResult(job.files, info.get('title') or '', failed,
                              what_was_seen(info, items, job.finished),
                              [(i.title, job.holes[i.index]) for i in items if i.index in job.finished and job.holes.get(i.index)])

    def _download_item(self, d: _Downloader, item: Item, fields: dict[str, Any], req: DownloadRequest,
                       job: Job, progress: ListProgress, pieces: int, retried: bool) -> bool:
        """True: it did not work now, but may when the rest of the list is ready."""
        folder = job.workplace(item.index, not job.elsewhere or (not job.cramped and drive.has_room(job.folder)))

        def start(ydl: yt_dlp.YoutubeDL) -> dict | None:
            entry = ydl.sanitize_info(dict(item.entry), True)    # a copy: yt-dlp writes into it, and the queue is saving it
            if entry.get('_type') == 'video':
                entry |= fields                  # analysed as part of the list: may hold older numbers
            return ydl.process_ie_result(entry, download=True, extra_info=dict(fields))

        progress.item(item.order, Progress(Status.DOWNLOADING))
        quick = job.quick.get(item.index, self._quick.wanted(str(item.entry.get('url') or ''), req.cookies_browser))
        busy = False
        while True:
            job.quick[item.index] = quick
            info = None
            try:
                if item.index in job.ready:      # a pause came while it was copied from the faster drive
                    files = d.finish_copying(item.index, lambda p: progress.item(item.order, p))
                else:
                    info, files = d.run(folder, start, lambda p: progress.item(item.order, p), quick,
                                        1 if retried else pieces, item.index, retried)
                shown = cause_of(None, d.logger.errors, failed_output())
            except NotDelivered as e:
                files = e.files
                job.failed[item.index] = item.left_out(e.message)
                log.error('Nem sikerült átmásolni: %s: %s [%s]', item.title, e.message, e.detail)
                release(e)
                break
            except DownloadCancelled as e:       # paused or cancelled: run_items stops the others
                release(e)
                progress.dropped(item.order)
                return False
            except Exception as e:
                files, shown = [], cause_of(e, d.logger.errors, failed_output())
                release(e)
            if files:
                self._quick.learn(quick, info, req.cookies_browser)
                job.failed.pop(item.index, None)
                break
            if self._make_room(job, item.index):
                log.info('Betelt a gyorsabb meghajtó, újra a letöltési mappában: %s', item.title)
                folder = job.workplace(item.index)
                continue
            error = shown.detail
            transient = is_transient(Exception(error))
            refused = quick and (transient or lookup_failed(Exception(error)))
            if asks_if_robot(error) or not refused:
                self._tell_trouble(job, item.index, ' | '.join([error, *d.logger.errors]))
            if refused:
                quick = False                    # YouTube's quick way did not work: the complete one
                continue
            if transient and not retried:
                retried = True
            else:
                message = str(shown)
                log.error('Nem sikerült: %s: %s [%s]', item.title, message, error)
                kept = (self._keep_original(folder, req.output_dir, job.half(item.index))
                        if 'postprocessing' in error.lower() else None)
                if kept:
                    files = [kept]
                    message = tr('Az átalakítás nem sikerült, az eredeti fájl megmaradt.')
                busy = not files and too_busy(error)
                job.failed[item.index] = item.left_out(message)
                break
        if files:
            job.finish(item.index, files)
        shutil.rmtree(folder, ignore_errors=True)
        job.ready.pop(item.index, None)
        progress.finished(item.order, bool(files))
        return busy

    @staticmethod
    def _keep_original(temp_dir: str, output_dir: str, half: str = '') -> str | None:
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
            return move_into_place(best, [], os.path.join(os.path.abspath(output_dir), os.path.basename(best)), half)[0]
        except OSError:
            return None
