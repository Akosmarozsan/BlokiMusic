"""yt-dlp wrapper: fetch info, download one request with progress, pause and cancel support."""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
from typing import Any, Callable

import yt_dlp
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import DownloadCancelled, DownloadError

from .conversion import stoppable
from .files import move_into_place
from .fragments import SIZE, PiecesPP, arrived, pieces_per_item
from .info import parse_info
from .job import DownloadPaused, Job, release
from . import audiopp, movpp  # noqa: F401  (registers our steps with yt-dlp before any download)
from .models import DownloadRequest, DownloadResult, MediaInfo, Mode, Progress, Status
from .options import build_ydl_opts
from .playlist import Item, ListProgress, is_playlist, playlist_fields, playlist_items, run_items
from .postprocess import finish_file
from .quality import audio_source
from .sites import TidyPP, name_tracks
from .spotify import CHANGED, NOT_FOUND, NOT_SHOWN, OTHER_KIND, Known, OwnFolderPP, open_ydl
from .subtitles import SUB_EXTS
from .system import find_deno, find_ffmpeg, js_runtimes
from .youtube import QUICK_MARK, QUICK_PIECE_RETRIES, QuickLookup, lookup_failed, starts_in

ProgressCb = Callable[[Progress], None]
FileCb = Callable[[str, dict[str, Any], DownloadRequest], None]


_MEDIA_EXTS = ('.mp4', '.mkv', '.webm', '.mov', '.avi', '.m4a', '.mp3', '.opus', '.ogg', '.flac', '.wav')
_FORMAT_PART = re.compile(r'\.f[\w-]+\.\w+$')     # 'Cím.f137.mp4': one stream before the merge


class BlokiMusicError(Exception):
    """Error with a message that can be shown to the user as-is (Hungarian)."""


_FRIENDLY = [
    (NOT_FOUND, 'Ehhez a dalhoz nem találtunk biztosan ugyanolyan felvételt a YouTube-on, ezért nem töltöttük le.'),
    (NOT_SHOWN, 'Ezt a Spotify belépés nélkül nem mutatja meg. A lejátszási listát a Spotifyban lehet nyilvánossá tenni.'),
    (CHANGED, 'A Spotify oldala megváltozott, ezért a dal adatait most nem tudjuk kiolvasni.'),
    (OTHER_KIND, 'A Spotifyról dal, album és lejátszási lista linkje használható.'),
    ('Unsupported URL', 'Ez a link nem támogatott, vagy nem médiát tartalmaz.'),
    ('is not a valid URL', 'Érvénytelen link.'),
    ('Video unavailable', 'A videó nem érhető el.'),
    ('Private video', 'Ez egy privát videó.'),
    ('not available in your country', 'A tartalom nem érhető el ebben az országban.'),
    ('Sign in to confirm your age', 'Korhatáros tartalom: a Beállításokban válassz böngészőt a sütikhez.'),
    ('not a bot', 'A YouTube most túl sok kérést lát erről a gépről. Várj néhány percet, és próbáld újra; '
                  'segít, ha a Beállításokban kevesebb elem jön egyszerre.'),
    ('Sign in', 'Bejelentkezés szükséges: a Beállításokban válassz böngészőt a sütikhez.'),
    ('HTTP Error 404', 'A tartalom nem található (404).'),
    # no 'update the engine' advice: the installed .exe cannot do that yet (B5, US-42)
    ('HTTP Error 403', 'A szerver megtagadta a hozzáférést (403), újrapróbálás után is. Próbáld újra kicsit később.'),
    ('ffmpeg not found', 'Az FFmpeg nem található. Telepítsd: winget install ffmpeg'),
    ('ffprobe and ffmpeg not found', 'Az FFmpeg nem található. Telepítsd: winget install ffmpeg'),
    ('Requested format is not available', 'A kért formátum nem érhető el ennél a tartalomnál.'),
    ('write to closed file', 'A szerver a fájl egy részét újrapróbálás után sem adta oda. Próbáld újra kicsit később.'),
    ('unable to continue', 'A szerver a fájl egy részét újrapróbálás után sem adta oda. Próbáld újra kicsit később.'),
    ('timed out', 'A kapcsolat időtúllépés miatt megszakadt.'),
    ('Conversion failed', 'Az átalakítás nem sikerült.'),
    ('Unable to download', 'A letöltés nem sikerült (hálózati hiba).'),
]


# US-43 (B4): errors that are often gone a moment later (YouTube's 403 on a stream URL that went stale,
# a dropped connection). One automatic retry runs the whole download again, with a fresh analysis.
AUTO_RETRIES = 1
_TRANSIENT = ('http error 403', 'http error 429', 'http error 500', 'http error 502', 'http error 503',
              'http error 504', 'timed out', 'connection reset', 'connection aborted', 'remote end closed',
              'incompleteread', 'unable to download', 'got error',
              # a piece of the file was refused, even when asked again. yt-dlp closes the file then, and a
              # piece arriving on another connection may run into that first
              'not found, unable to continue', 'write to closed file')

LATER_WAIT = 5.0        # s: before the songs a site was too busy for get another chance, at the end of a list


def is_transient(exc: BaseException) -> bool:
    """True for download errors worth one more try (never for a failed conversion)."""
    chain, e = [], exc
    while e is not None and len(chain) < 5:
        chain.append(str(e).lower())
        e = e.__cause__ or e.__context__
    text = ' | '.join(chain)
    return 'postprocessing' not in text and any(t in text for t in _TRANSIENT)


def _too_busy(text: str) -> bool:
    """True for an error that may be gone when nothing else is loading any more."""
    text = text.lower()
    return is_transient(Exception(text)) and not any(
        no in text for no in ('http error 404', 'http error 410', 'not a bot'))


def _before_processing(exc: BaseException) -> bool:
    """False when the download itself was fine and only the conversion failed: no use downloading again."""
    return 'postprocessing' not in str(exc.__cause__ or exc).lower()


def friendly_error(exc: BaseException) -> str:
    msg = str(exc)
    for needle, text in _FRIENDLY:
        if needle.lower() in msg.lower():
            return text
    msg = msg.replace('ERROR: ', '').strip()
    return msg[:300] or exc.__class__.__name__


class _QuietLogger:
    """`on_step` is called whenever yt-dlp says what it does next (it hands even its normal messages here)."""

    def __init__(self, on_step: Callable[[], None] = lambda: None) -> None:
        self.errors: list[str] = []
        self._on_step = on_step

    def debug(self, msg: str) -> None:
        self._on_step()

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

    def __init__(self, downloader, req: DownloadRequest, on_file: FileCb, cancel: threading.Event):
        super().__init__(downloader)
        self._req, self._on_file, self._cancel = req, on_file, cancel
        self.staging = ''                       # set for each item by _Downloader
        self.collected: list[str] = []

    def run(self, info):
        if self._cancel.is_set():
            raise DownloadCancelled('cancelled')
        path = info.get('filepath')
        if not (path and os.path.exists(path)):
            return [], info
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
            final, moved = path, subs + covers
        else:
            final, moved = move_into_place(path, subs + covers,
                                           os.path.join(os.path.abspath(self._req.output_dir), rel))
        info['filepath'] = final
        self.collected.append(final)
        # the result lists the media and its subtitle files (the cover JPG stays out, as before)
        self.collected.extend(p for p in moved[:len(subs)] if p not in self.collected)
        return [], info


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
        self.logger = _QuietLogger(self._step)
        opts = base | build_ydl_opts(req, '', self._hook, self._pp_hook, self.logger, careful=attempt > 0)
        if job.info:
            opts.pop('playlist_items', None)     # the items are picked already
        self.ydl = open_ydl(opts, songs)
        self.ydl.add_post_processor(TidyPP(self.ydl), when='pre_process')
        self.ydl.add_post_processor(OwnFolderPP(self.ydl), when='pre_process')
        self.ydl.add_post_processor(PiecesPP(self.ydl), when='before_dl')
        self.ydl.add_post_processor(_WaitPP(self.ydl, self._stop_if_asked), when='before_dl')
        self._final = _FinalFilePP(self.ydl, req, on_file, cancel)
        self.ydl.add_post_processor(self._final, when='after_move')

    def __enter__(self) -> '_Downloader':
        self.ydl.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self.ydl.__exit__(*exc)

    def run(self, folder: str, start: Callable[[yt_dlp.YoutubeDL], dict | None],
            emit: ProgressCb, quick: bool = False, pieces: int = 0) -> tuple[dict | None, list[str]]:
        """Downloads what `start(ydl)` starts, with its half-finished files in `folder`; `pieces`: over
        this many connections, when not as the request says."""
        self.ydl.params['extractor_args'] = QuickLookup.args(quick)
        self.ydl.params['fragment_retries'] = min(self._retries, QUICK_PIECE_RETRIES) if quick else self._retries
        if pieces:
            self.ydl.params['concurrent_fragment_downloads'] = pieces
        self._final.staging = os.path.join(folder, 'kesz')
        self._final.collected = files = []
        self._emit, self._arrived = emit, False
        self.logger.errors.clear()
        self.ydl.params['paths'] = {'home': self._final.staging, 'temp': folder}
        try:
            with stoppable(self._cancel):
                info = start(self.ydl)
        except BaseException:
            for p in files if self._cancel.is_set() else []:
                _remove(p)
            raise
        return info, files

    def _stop_if_asked(self) -> None:
        if self._cancel.is_set():
            raise DownloadCancelled('cancelled')
        if self._job.pause.is_set():
            raise DownloadPaused

    def _step(self) -> None:
        """Before each page or cover yt-dlp asks for: these can be many, and no progress hook runs there.
        Once media has arrived only a cancel stops here, a pause must not cut a conversion in two."""
        if self._cancel.is_set() or not self._arrived:
            self._stop_if_asked()

    def _hook(self, d: dict[str, Any]) -> None:
        self._stop_if_asked()
        self._arrived = True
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
            self._send(Status.DOWNLOADING, min(pct, 100.0), speed=speed, eta=eta)
        elif d['status'] == 'finished':
            self._send(Status.PROCESSING, 100.0)

    def _pp_hook(self, d: dict[str, Any]) -> None:
        if self._cancel.is_set():       # a pause waits for a running conversion instead of losing it
            raise DownloadCancelled('cancelled')
        # the steps before the download (cover, subtitles) are not the end of it: no 100% for those
        if d.get('status') == 'started' and self._arrived:
            self._send(Status.PROCESSING, 100.0, message=d.get('postprocessor', ''))

    def _send(self, status: Status, percent: float, **kw) -> None:
        self._emit(Progress(status, percent, playlist_index=self._index, playlist_count=self._count,
                            retry=self._attempt, **self._about, **kw))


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

    def _base(self) -> dict[str, Any]:
        o: dict[str, Any] = {'quiet': True, 'no_warnings': True, 'noprogress': True,
                             'js_runtimes': js_runtimes(self.deno_path)}
        if self.ffmpeg_dir:
            o['ffmpeg_location'] = self.ffmpeg_dir
        return o

    # ---- analysis ---------------------------------------------------------------
    def fetch_info(self, url: str, playlist: bool = True, cookies_browser: str | None = None) -> MediaInfo:
        url = (url or '').strip()
        if not url:
            raise BlokiMusicError('Adj meg egy linket.')
        info = self._analyse(url, playlist, cookies_browser)
        key = (url, bool(playlist), cookies_browser or '')
        if self._keep_info(key, info) and info.get(QUICK_MARK) and not is_playlist(info):
            self._look_completely(key)
        return parse_info(info, url)

    def _look_completely(self, key: tuple) -> None:
        """While the user looks at the info card: the complete analysis of a YouTube video, in the background.
        Its streams are faster and never refused, but it takes longer, and YouTube makes them wait."""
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
        while True:
            try:
                with open_ydl(opts | {'extractor_args': QuickLookup.args(quick)}, self._songs) as ydl:
                    ydl.add_post_processor(TidyPP(ydl), when='pre_process')
                    info = ydl.extract_info(url, download=False)
                    name_tracks(ydl, info)
                break
            except DownloadError as e:
                if not (quick and lookup_failed(e)):
                    raise BlokiMusicError(friendly_error(e)) from e
                release(e)
                quick = False
        if not info:
            raise BlokiMusicError('Nem sikerült adatot olvasni a linkről.')
        if learn:
            self._quick.learn(quick, info, cookies_browser)
        info = ydl.sanitize_info(info)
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

    def _kept_info(self, req: DownloadRequest, quick: bool = True) -> dict[str, Any] | None:
        """The analysis made for the info card; `quick`: the quick one will do."""
        def find(which: bool) -> dict[str, Any] | None:
            with self._infos_lock:
                kept = [self._infos.get((*key, which)) for key in self._info_keys(req)]
            return next((info for at, info in filter(None, kept) if time.monotonic() - at < self.INFO_TTL
                         and (req.playlist or not is_playlist(info))), None)

        complete, fast = find(False), find(True) if quick else None
        return fast if fast and (not complete or starts_in(complete) > 1) else complete

    def _complete_info(self, req: DownloadRequest, stopped: Callable[[], bool]) -> dict[str, Any] | None:
        """The complete analysis, if there is one or it is just being made."""
        with self._infos_lock:
            looking = [e for e in map(self._looking.get, self._info_keys(req)) if e]
        while looking and not stopped() and not looking[0].wait(0.1):
            pass
        return self._kept_info(req, quick=False)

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
        while True:
            job.quick[0] = quick
            try:
                result = self._download_once(req, emit, cancel, on_file or finish_file, attempt, job, quick)
                break
            except DownloadPaused as e:
                release(e)
                failure: BaseException = DownloadPaused()
            except DownloadCancelled as e:
                release(e)
                failure = DownloadCancelled('cancelled')
            except BlokiMusicError as e:
                stale, transient = job.reused and _before_processing(e), is_transient(e)
                refused = quick and (transient or lookup_failed(e))
                release(e)
                failure = e
                if not cancel.is_set() and (stale or refused or (transient and attempt < AUTO_RETRIES)):
                    # once more, with a complete analysis, going on with what has arrived so far
                    job.info = self._complete_info(req, lambda: cancel.is_set() or job.pause.is_set()) if refused else None
                    job.reused, quick = job.info is not None, False
                    job.percents.pop(0, None)    # it may be another stream
                    if job.info:
                        self._quick.learn(False, job.info, req.cookies_browser)
                    job.make_continuable()
                    if not stale and not refused:
                        attempt += 1
                        emit(Progress(Status.DOWNLOADING, 0.0, message='Újrapróbálás…', retry=attempt))
                    continue
            if isinstance(failure, DownloadPaused):
                job.make_continuable()
                emit(Progress(Status.PAUSED))
                raise failure
            job.discard()
            if isinstance(failure, DownloadCancelled):
                job.remove_files()
                emit(Progress(Status.CANCELLED, 0.0))
            raise failure
        job.discard()
        emit(Progress(Status.DONE, 100.0))
        return result

    def _download_once(self, req: DownloadRequest, emit: ProgressCb, cancel: threading.Event,
                       on_file: FileCb, attempt: int, job: Job, quick: bool) -> DownloadResult:
        folder = job.open_folder(req.output_dir)
        if job.info is None and req.playlist:
            job.info = self._analyse(req.url, True, req.cookies_browser, req.playlist_items)
            if cancel.is_set():
                raise DownloadCancelled('cancelled')
        if is_playlist(job.info):
            return self._download_list(req, emit, cancel, on_file, attempt, job, folder)

        def start(ydl: yt_dlp.YoutubeDL) -> dict | None:
            if job.info is None:
                return ydl.extract_info(req.url, download=True)
            return ydl.process_ie_result(ydl.sanitize_info(job.info, True), download=True)

        before = job.percents.get(0, 0.0)        # how far it was when it stopped

        def show(p: Progress) -> None:
            """The row does not step back when it continues: a piece on its way counts again as soon as it goes on."""
            nonlocal before
            if p.status is Status.DOWNLOADING:
                if p.percent >= before:
                    before = 0.0
                job.percents[0] = p.percent = max(p.percent, before)
            emit(p)

        try:
            with _Downloader(self._base(), req, cancel, job, on_file, attempt, self._songs) as d:
                info, files = d.run(folder, start, show, quick)
                errors = d.logger.errors
        except DownloadCancelled:
            raise
        except Exception as e:
            kept = self._keep_original(folder, req.output_dir) if 'postprocessing' in str(e).lower() else None
            if kept:
                # US-45: a failed conversion must not throw away a finished download
                raise BlokiMusicError('Az átalakítás nem sikerült, de a letöltött eredeti fájl megmaradt a '
                                      f'mappában: {os.path.basename(kept)}') from e
            raise BlokiMusicError(friendly_error(e)) from e
        if cancel.is_set():
            job.finished[0] = files
            raise DownloadCancelled('cancelled')
        if not files:
            detail = Exception(errors[-1] if errors else 'A letöltés nem hozott létre fájlt.')
            raise BlokiMusicError(friendly_error(detail)) from detail
        if job.info is None:                     # it was looked up here, not taken from the info card
            self._quick.learn(quick, info, req.cookies_browser)
        return DownloadResult(files, (info or {}).get('title', ''))

    def _download_list(self, req: DownloadRequest, emit: ProgressCb, cancel: threading.Event,
                       on_file: FileCb, attempt: int, job: Job, folder: str) -> DownloadResult:
        """US-51: the items of a playlist side by side, as many as job.slots allows (without it: one)."""
        info = job.info
        items = playlist_items(info, req.playlist_items)
        if not items:
            raise BlokiMusicError('A lista üres, nincs mit letölteni.')
        job.failed.clear()
        progress = ListProgress(len(items), sum(1 for i in items if i.index in job.finished), attempt, emit,
                                job.percents)

        together = min(len(items), job.slots.most if job.slots else 1)
        pieces = 1 if attempt else pieces_per_item(together, int(req.concurrent_fragments))
        later: list[Item] = []                   # the site was too busy for these

        def worker(next_item: Callable[[], Item | None]) -> None:
            with _Downloader(self._base(), req, cancel, job, on_file, attempt, self._songs) as d:
                while (item := next_item()) is not None:
                    if self._download_item(d, item, playlist_fields(info, item, len(items)), req, job,
                                           os.path.join(folder, f'{item.index:04d}'), progress, pieces):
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
        if not job.files:
            raise BlokiMusicError(job.failed[min(job.failed)][1])
        return DownloadResult(job.files, info.get('title') or '', [job.failed[i] for i in sorted(job.failed)])

    def _download_item(self, d: _Downloader, item: Item, fields: dict[str, Any], req: DownloadRequest,
                       job: Job, folder: str, progress: ListProgress, pieces: int) -> bool:
        """True: it did not work now, but may when the rest of the list is ready."""
        os.makedirs(folder, exist_ok=True)

        def start(ydl: yt_dlp.YoutubeDL) -> dict | None:
            entry = ydl.sanitize_info(item.entry, True)
            if entry.get('_type') == 'video':
                entry |= fields                  # analysed as part of the list: may hold older numbers
            return ydl.process_ie_result(entry, download=True, extra_info=dict(fields))

        progress.item(item.order, Progress(Status.DOWNLOADING))
        quick = job.quick.get(item.index, self._quick.wanted(str(item.entry.get('url') or ''), req.cookies_browser))
        retried = busy = False
        while True:
            job.quick[item.index] = quick
            try:
                info, files = d.run(folder, start, lambda p: progress.item(item.order, p), quick,
                                    1 if retried else pieces)
                error = d.logger.errors[-1] if d.logger.errors else 'A letöltés nem hozott létre fájlt.'
            except DownloadCancelled as e:       # paused or cancelled: run_items stops the others
                release(e)
                progress.dropped(item.order)
                return False
            except Exception as e:
                files, error = [], str(e)
                release(e)
            if files:
                self._quick.learn(quick, info, req.cookies_browser)
                job.failed.pop(item.index, None)
                break
            transient = is_transient(Exception(error))
            if quick and (transient or lookup_failed(Exception(error))):
                quick = False                    # YouTube's quick way did not work: the complete one
            elif transient and not retried:
                retried = True
            else:
                message = friendly_error(Exception(error))
                kept = self._keep_original(folder, req.output_dir) if 'postprocessing' in error.lower() else None
                if kept:
                    files = [kept]
                    message = 'Az átalakítás nem sikerült, az eredeti fájl megmaradt.'
                busy = not files and _too_busy(error)
                job.failed[item.index] = (item.title, message)
                break
        if files:
            job.finished[item.index] = files
        shutil.rmtree(folder, ignore_errors=True)
        progress.finished(item.order, bool(files))
        return busy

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
