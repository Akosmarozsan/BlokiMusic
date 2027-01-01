"""Download queue: runs up to N downloads in parallel threads, in the order of the list, reports every
change. A download can be paused and continued (US-53), a waiting one can be moved (US-54).

Two limits (US-51, US-55): `max_parallel` rows run at once, and one playlist loads `list_parallel` of its
items at once. The larger of the two is the number of places; every running row has one, a playlist
borrows the free ones and gives them back when another row needs them.

With `auto` (US-64) these are only where it begins: `pace.Pace` raises both while that makes the downloads
faster, and lowers them when a site cannot take so many. A row that failed because of that goes back to the
waiting ones."""
from __future__ import annotations

import itertools
import sys
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Callable

from yt_dlp.utils import DownloadCancelled

from .conversion import converting_enough
from .engine import COPYING, Engine
from .errors import BlokiMusicError, explain
from .job import DownloadPaused, Job
from .lang import tr
from .log import log
from .models import AudioSource, DownloadRequest, LeftOut, ListSeen, Mode, Progress, Status
from .pace import CONNECTIONS, Pace
from .quality import audio_kbps
from .youtube import sound_from_youtube

_ids = itertools.count(1)

MAX_PARALLEL = 8        # what can be chosen; the pace may go further, up to pace.TOP
UPDATE_EVERY = 0.1      # s: a running row is redrawn at most this often
BEAT = 1.0              # s: how often it is looked at whether more may run
ASKED = 1.0             # s: a playlist that wants more places asks several times in this time
WAIT_AGAIN = 10.0       # s: before a row the site was too busy for starts again, the second time twice as long
TIMES_AGAIN = 2


@dataclass
class Task:
    request: DownloadRequest
    title: str
    site: str = ''                  # 'YouTube', for the history
    id: int = field(default_factory=lambda: next(_ids))
    status: Status = Status.QUEUED
    percent: float = 0.0
    speed: float | None = None
    eta: int | None = None
    error: str = ''
    detail: str = ''                # the raw text behind the error (US-46)
    files: list[str] = field(default_factory=list)
    playlist_index: int | None = None
    playlist_count: int | None = None
    playlist_done: int = 0          # finished items of a playlist
    playlist_active: int = 0        # items of a playlist downloading right now
    playlist_failed: int = 0        # finished items that were left out (their reasons: `skipped`, at the end)
    skipped: list[LeftOut] = field(default_factory=list)           # playlist items left out
    incomplete: list[tuple[str, int]] = field(default_factory=list)   # what has holes in it: (title, pieces) (US-58)
    seen: ListSeen | None = None    # of a finished playlist: what of it is here now (US-71)
    retry: int = 0                  # automatic retries so far (US-43)
    again: int = 0                  # so many times it went back to the waiting ones (US-64)
    not_before: float = field(default=0.0, repr=False)          # time.monotonic()
    copying: bool = False           # it is ready, and on its way to the slow drive (US-63)
    source: AudioSource | None = None               # the sound on the site, once it is known (US-48)
    kbps: list[int] = field(default_factory=list)   # bitrates measured on the finished music files
    created: float = field(default_factory=time.time)
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    job: Job = field(default_factory=Job, repr=False)
    updated: float = field(default=0.0, repr=False)

    @property
    def finished(self) -> bool:
        return self.status in (Status.DONE, Status.ERROR, Status.CANCELLED)

    @property
    def can_fetch_left_out(self) -> bool:
        return self.status is Status.DONE and bool(self.skipped and self.job.info)

    @property
    def running(self) -> bool:
        return self.status in (Status.DOWNLOADING, Status.PROCESSING)

    @property
    def held_back(self) -> bool:
        """The site was too busy for it: it waits for its next chance (US-64)."""
        return self.status is Status.QUEUED and self.again > 0 and self.not_before > time.monotonic()

    @property
    def pausing(self) -> bool:
        """Asked to pause, but still busy with the last bit (or with a conversion, which is finished)."""
        return self.running and self.job.pause.is_set()


UpdateCb = Callable[[Task], None]


class _Places:
    """What one playlist may take from the queue's places (job.Slots)."""

    def __init__(self, queue: 'DownloadQueue', task: Task):
        self._queue, self.task, self.lent = queue, task, 0

    @property
    def most(self) -> int:
        return self._queue.list_parallel

    def borrow(self) -> bool:
        return self._queue._lend(self)

    def give_back(self) -> None:
        self._queue._take_back(self)

    def wanted(self) -> bool:
        return self._queue._needs(self)


class DownloadQueue:
    def __init__(self, engine: Engine | None = None, max_parallel: int = 3,
                 on_update: UpdateCb | None = None, list_parallel: int | None = None,
                 on_change: Callable[[], None] | None = None, auto: bool = False):
        """`list_parallel`: items of one playlist at once; None = as many as rows. `on_change`: something is
        different that should not be lost when the program ends (US-35); progress alone is not. `auto`: more of
        both when it helps (US-64)."""
        self.engine = engine or Engine()
        self.engine.on_robot = self._taken_for_a_robot
        self._max = max(1, int(max_parallel))
        self._list = max(1, int(list_parallel or max_parallel))
        self._on_update = on_update or (lambda t: None)
        self._on_change = on_change or (lambda: None)
        self._lock = threading.RLock()
        self._tasks: list[Task] = []
        self._running = 0               # places in use: the running rows and what the playlists borrowed
        self._rows = 0                  # running rows
        self._idle = threading.Condition(self._lock)
        self._pace = Pace(self._max, self._list) if auto else None
        self._beating = False
        self._refused = 0.0             # when a playlist last asked for a place and there was none

    # ---- public API -------------------------------------------------------------
    @property
    def tasks(self) -> list[Task]:
        with self._lock:
            return list(self._tasks)

    @property
    def max_parallel(self) -> int:
        """So many rows may run right now."""
        return self._pace.rows if self._pace else self._max

    @property
    def auto(self) -> bool:
        """May more run than what was set, while that is faster (US-64)?"""
        return self._pace is not None

    @property
    def list_parallel(self) -> int:
        return self._pace.items if self._pace else self._list

    def set_max_parallel(self, n: int, items: int | None = None, auto: bool = False) -> None:
        """`items`: the new limit for the items of one playlist; None = the same number."""
        with self._lock:
            before = self._max, self._list, self._pace is not None
            self._max = max(1, min(MAX_PARALLEL, int(n)))
            self._list = max(1, min(MAX_PARALLEL, int(items or n)))
            if before != (self._max, self._list, auto):
                self._pace = Pace(self._max, self._list) if auto else None
        self._pump()

    def add(self, request: DownloadRequest, title: str = '', count: int | None = None, site: str = '',
            source: AudioSource | None = None, info: dict | None = None) -> Task:
        """Known from the analysis: `count`, how many items a playlist has; `source`, the sound of a single link;
        `info`, the playlist itself."""
        task = Task(request=request, title=title or request.url, site=site, playlist_count=count, source=source)
        if request.playlist_items:
            task.job.info = info or self.engine.picked_list(request)
        with self._lock:
            self._tasks.append(task)
        self._tell(task)
        self._pump()
        return task

    def restore(self, tasks: list[Task]) -> None:
        """US-35: the paused downloads of the last time (SavedQueue.load), in front of the new ones."""
        with self._lock:
            self._tasks[:0] = tasks
        for t in tasks:
            self._tell(t)

    def cancel(self, task_id: int) -> None:
        with self._lock:
            task = self._find(task_id)
            if not task or task.finished:
                return
            task.cancel_event.set()
            if task.running:
                return                          # its thread stops at the next progress report
            task.status = Status.CANCELLED
            task.percent, task.speed, task.eta = 0.0, None, None
            self._idle.notify_all()
        task.job.discard()                      # a paused download has files already
        task.job.remove_files()
        self._tell(task)

    # ---- pause and order
    def pause(self, task_id: int) -> bool:
        """US-53: stops a waiting or running download; what it has so far stays."""
        with self._lock:
            task = self._find(task_id)
            if not task or task.finished or task.status is Status.PAUSED or task.job.pause.is_set():
                return False
            task.job.pause.set()
            if task.status is Status.QUEUED:
                task.status = Status.PAUSED
                self._idle.notify_all()
        self._tell(task)
        return True

    def resume(self, task_id: int) -> bool:
        """Continues a paused download when its turn comes (its place in the list did not change)."""
        with self._lock:
            task = self._find(task_id)
            if not task or task.finished or not task.job.pause.is_set():
                return False
            task.job.pause.clear()
            if task.status is Status.PAUSED:    # else it has not stopped yet and simply goes on
                task.status = Status.QUEUED
        self._tell(task)
        self._pump()
        return True

    def pause_all(self) -> None:
        for t in reversed(self.tasks):          # the waiting ones first, so none of them starts meanwhile
            self.pause(t.id)

    def resume_all(self) -> None:
        for t in self.tasks:
            self.resume(t.id)

    def suspend(self, timeout: float) -> bool:
        """US-35: before the program exits. Stops everything so that it can go on after the next start. A
        conversion may finish within `timeout` seconds; a longer one is cut off, and starts over then."""
        self.pause_all()
        if self.wait(timeout):
            return True
        for t in self.tasks:
            if t.running:
                t.job.leave.set()
        return self.wait(5)

    def move(self, task_id: int, before_id: int | None) -> bool:
        """US-54: puts a task in front of another one, or to the end (None)."""
        with self._lock:
            task, before = self._find(task_id), self._find(before_id) if before_id is not None else None
            if not task or task is before or (before_id is not None and not before):
                return False
            old = list(self._tasks)
            self._tasks.remove(task)
            self._tasks.insert(self._tasks.index(before) if before else len(self._tasks), task)
            moved = self._tasks != old
        self._on_change()
        return moved

    def retry(self, task_id: int) -> bool:
        """US-43: puts a failed or cancelled task back in the queue, same settings, same row."""
        with self._lock:
            task = self._find(task_id)
            if not task or task.status not in (Status.ERROR, Status.CANCELLED):
                return False
            task.status, task.error, task.files = Status.QUEUED, '', []
            task.percent, task.speed, task.eta, task.retry = 0.0, None, None, 0
            task.again, task.not_before = 0, 0.0
            task.playlist_index = None
            task.playlist_done = task.playlist_active = task.playlist_failed = 0
            task.skipped, task.incomplete, task.kbps = [], [], []
            task.cancel_event, task.job = threading.Event(), Job()
        self._tell(task)
        self._pump()
        return True

    def fetch_left_out(self, task_id: int) -> Task | None:
        """US-103: what a finished playlist had to leave out, once more, as a download of its own: cancelling that
        does not touch the songs that are here already."""
        with self._lock:
            task = self._find(task_id)
            if not task or not task.can_fetch_left_out:
                return None
            info, task.job.info = task.job.info, None       # only once
        wanted = [x.index for x in task.skipped]
        title = tr('{title} ({picked} / {n} elem)', title=info.get('title') or task.title, picked=len(wanted),
                   n=len(info.get('entries') or []))
        return self.add(replace(task.request, playlist=True, playlist_items=wanted), title, len(wanted), task.site, info=info)

    def cancel_all(self) -> None:
        for t in self.tasks:
            self.cancel(t.id)

    def clear_finished(self) -> None:
        with self._lock:
            self._tasks = [t for t in self._tasks if not t.finished]
        self._on_change()

    def wait(self, timeout: float | None = None) -> bool:
        """Block until every task finished or is paused (used by tests and on app exit)."""
        end = None if timeout is None else time.time() + timeout
        with self._lock:
            while any(not t.finished and t.status is not Status.PAUSED for t in self._tasks):
                left = None if end is None else end - time.time()
                if left is not None and left <= 0:
                    return False
                self._idle.wait(left if left is not None else 0.5)
        return True

    # ---- free places for the items of a playlist (_Places) ----------------------------
    def _lend(self, p: _Places) -> bool:
        with self._lock:
            if self._next() or self._full(p.task):
                return False
            if self._running >= self._places or p.lent + 1 >= self.list_parallel:
                self._refused = time.monotonic()
                return False
            p.lent += 1
            self._running += 1
            return True

    def _take_back(self, p: _Places) -> None:
        with self._lock:
            p.lent -= 1
            self._running -= 1
        self._pump()

    def _needs(self, p: _Places) -> bool:
        with self._lock:
            return (self._running > self._places or p.lent + 1 > self.list_parallel or self._next() is not None
                    or self._from_youtube(p.task) > self._most_from_youtube)

    # ---- internals --------------------------------------------------------------
    @property
    def _places(self) -> int:
        return max(self.max_parallel, self.list_parallel)

    def _next(self) -> Task | None:
        """The waiting task that may start as soon as there is a place."""
        return self._waiting() if self._rows < self.max_parallel else None

    def _waiting(self) -> Task | None:
        now = time.monotonic()
        return next((t for t in self._tasks
                     if t.status is Status.QUEUED and t.not_before <= now and not self._full(t)), None)

    def _full(self, task: Task) -> bool:
        """US-64: YouTube has a limit of its own, whatever the pace."""
        return self._from_youtube(task) >= self._most_from_youtube

    @property
    def _most_from_youtube(self) -> int:
        return self._pace.youtube if self._pace else sys.maxsize

    def _from_youtube(self, task: Task) -> int:
        """So many are loading from YouTube, if `task` is from there too."""
        if not sound_from_youtube(task.request.url):
            return 0
        return sum(1 + (t.job.slots.lent if t.job.slots else 0) for t in self._tasks
                   if t.running and sound_from_youtube(t.request.url))

    # ---- the pace (US-64)
    def _beat(self) -> None:
        """Runs in its own thread while there is something to do, and looks every second what may start."""
        held: list[Task] = []
        while True:
            time.sleep(BEAT)
            with self._lock:
                over = [t for t in held if t.status is Status.QUEUED and not t.held_back]
                held = [t for t in self._tasks if t.held_back]
                pace, now = self._pace, time.monotonic()
                if not pace or not (self._rows or any(t.status is Status.QUEUED for t in self._tasks)):
                    if pace:
                        pace.idle()
                    self._beating = False
                    return
                more = (self._waiting() is not None or now - self._refused < ASKED) and not converting_enough()
                pace.tick(more)
            self._pump()
            for t in over:
                self._on_update(t)               # it waits for its turn now, like the others

    def _arrived(self, count: int) -> None:
        if pace := self._pace:                   # the settings may bring another one while it is downloading
            pace.arrived(count)

    def _trouble(self, task: Task, position: int, robot: bool) -> None:
        with self._lock:
            if self._pace:
                self._pace.trouble(self._running, (task.id, position), robot)

    def _taken_for_a_robot(self) -> None:
        """YouTube asked that for a link that is looked up, perhaps before any download."""
        with self._lock:
            if self._pace:
                self._pace.trouble(self._running, robot=True)

    def _comes_again(self, task: Task, e: BlokiMusicError) -> bool:
        """The site could not take so many downloads: this one waits a little and starts again."""
        with self._lock:
            if not (self._pace and e.busy and self._running > 1 and task.again < TIMES_AGAIN):
                return False
            task.again += 1
            task.job.percents.clear()
            task.not_before = time.monotonic() + WAIT_AGAIN * task.again
            return True

    def _find(self, task_id: int) -> Task | None:
        return next((t for t in self._tasks if t.id == task_id), None)

    def _pump(self) -> None:
        with self._lock:
            while self._running < self._places and (task := self._next()):
                task.status = Status.DOWNLOADING
                task.job.slots = _Places(self, task)
                self._running += 1
                self._rows += 1
                threading.Thread(target=self._run, args=(task,), daemon=True,
                                 name=f'blokimusic-{task.id}').start()
            if self._pace and self._rows and not self._beating:
                self._beating = True
                threading.Thread(target=self._beat, daemon=True, name='blokimusic-pace').start()

    def _tell(self, task: Task) -> None:
        self._on_update(task)
        self._on_change()

    def _progress(self, task: Task, p: Progress) -> None:
        if task.cancel_event.is_set() or p.status in (Status.DONE, Status.CANCELLED, Status.PAUSED):
            return                              # _run sets the end of a task
        now = time.monotonic()
        copying = p.message == COPYING
        same = (task.status, task.retry, task.playlist_done, task.playlist_active, task.copying) == (
            p.status, p.retry, p.playlist_done, p.playlist_active, copying)
        task.status = p.status
        task.percent, task.speed, task.eta = p.percent, p.speed, p.eta
        task.retry, task.copying = p.retry, copying
        if p.playlist_count:
            task.playlist_index, task.playlist_count = p.playlist_index, p.playlist_count
        task.playlist_done, task.playlist_active = p.playlist_done, p.playlist_active
        task.playlist_failed = p.playlist_failed
        task.source = (task.source or p.source) if task.request.playlist else p.source or task.source
        if p.title and (p.site or not task.request.playlist):       # a list is not called like one of its songs (B17)
            task.title = p.title
        task.site = task.site or p.site
        if same and now - task.updated < UPDATE_EVERY:
            return
        task.updated = now
        self._on_update(task)
        if not same:
            self._on_change()

    def _run(self, task: Task) -> None:
        self._tell(task)
        task.job.arrived = self._arrived
        task.job.trouble = lambda position, robot: self._trouble(task, position, robot)
        task.job.pieces = max(1, CONNECTIONS // self.max_parallel) if self._pace else None
        status, percent = Status.ERROR, None
        try:
            res = self.engine.download(task.request, lambda p: self._progress(task, p), task.cancel_event,
                                       job=task.job)
            task.files, task.skipped, task.seen = res.files, res.failed, res.seen
            task.incomplete = res.incomplete
            if task.request.mode is Mode.AUDIO:
                task.kbps = [k for k in map(audio_kbps, res.files) if k]
            status, percent = Status.DONE, 100.0
        except DownloadPaused:
            status = Status.PAUSED
        except DownloadCancelled:
            status = Status.CANCELLED
        except Exception as e:  # never let a worker thread die silently
            if isinstance(e, BlokiMusicError) and self._comes_again(task, e):
                log.info('Túlterhelt az oldal, kicsit később újra: %s', task.request.url)
                status, percent, task.retry = Status.QUEUED, 0.0, 0
            else:
                if not isinstance(e, BlokiMusicError):
                    log.exception('Váratlan hiba letöltés közben')
                shown = explain(e)
                task.error, task.detail, task.skipped = str(shown), shown.detail, list(shown.failed)
        with self._lock:
            if status in (Status.PAUSED, Status.QUEUED):    # cancelled, paused or continued while it was stopping
                status = (Status.CANCELLED if task.cancel_event.is_set() else
                          Status.PAUSED if task.job.pause.is_set() else Status.QUEUED)
            task.speed = task.eta = None
            task.playlist_active, task.copying = 0, False
            if percent is not None:
                task.percent = percent
        if status is Status.CANCELLED:
            task.job.discard()
            task.job.remove_files()
        with self._lock:
            task.status = status
            self._running -= 1
            self._rows -= 1
            self._idle.notify_all()
        self._tell(task)
        self._pump()
