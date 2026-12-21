"""Download queue: runs up to N downloads in parallel threads, reports every change."""
from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from yt_dlp.utils import DownloadCancelled

from .engine import Engine, BlokiMusicError, friendly_error
from .models import DownloadRequest, Progress, Status

_ids = itertools.count(1)


@dataclass
class Task:
    request: DownloadRequest
    title: str
    id: int = field(default_factory=lambda: next(_ids))
    status: Status = Status.QUEUED
    percent: float = 0.0
    speed: float | None = None
    eta: int | None = None
    error: str = ''
    files: list[str] = field(default_factory=list)
    playlist_index: int | None = None
    playlist_count: int | None = None
    retry: int = 0                  # automatic retries so far (US-43)
    created: float = field(default_factory=time.time)
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def finished(self) -> bool:
        return self.status in (Status.DONE, Status.ERROR, Status.CANCELLED)


UpdateCb = Callable[[Task], None]


class DownloadQueue:
    def __init__(self, engine: Engine | None = None, max_parallel: int = 3,
                 on_update: UpdateCb | None = None):
        self.engine = engine or Engine()
        self._max = max(1, int(max_parallel))
        self._on_update = on_update or (lambda t: None)
        self._lock = threading.RLock()
        self._tasks: list[Task] = []
        self._running = 0
        self._idle = threading.Condition(self._lock)

    # ---- public API -------------------------------------------------------------
    @property
    def tasks(self) -> list[Task]:
        with self._lock:
            return list(self._tasks)

    @property
    def max_parallel(self) -> int:
        return self._max

    def set_max_parallel(self, n: int) -> None:
        with self._lock:
            self._max = max(1, min(10, int(n)))
        self._pump()

    def add(self, request: DownloadRequest, title: str = '') -> Task:
        task = Task(request=request, title=title or request.url)
        with self._lock:
            self._tasks.append(task)
        self._on_update(task)
        self._pump()
        return task

    def cancel(self, task_id: int) -> None:
        with self._lock:
            task = self._find(task_id)
            if not task or task.finished:
                return
            task.cancel_event.set()
            if task.status is Status.QUEUED:
                task.status = Status.CANCELLED
                self._on_update(task)
                self._idle.notify_all()

    def retry(self, task_id: int) -> bool:
        """US-43: puts a failed or cancelled task back in the queue, same settings, same row."""
        with self._lock:
            task = self._find(task_id)
            if not task or task.status not in (Status.ERROR, Status.CANCELLED):
                return False
            task.status, task.error, task.files = Status.QUEUED, '', []
            task.percent, task.speed, task.eta, task.retry = 0.0, None, None, 0
            task.playlist_index = task.playlist_count = None
            task.cancel_event = threading.Event()
        self._on_update(task)
        self._pump()
        return True

    def cancel_all(self) -> None:
        for t in self.tasks:
            self.cancel(t.id)

    def clear_finished(self) -> None:
        with self._lock:
            self._tasks = [t for t in self._tasks if not t.finished]

    def wait(self, timeout: float | None = None) -> bool:
        """Block until every task finished (used by tests and on app exit)."""
        end = None if timeout is None else time.time() + timeout
        with self._lock:
            while any(not t.finished for t in self._tasks):
                left = None if end is None else end - time.time()
                if left is not None and left <= 0:
                    return False
                self._idle.wait(left if left is not None else 0.5)
        return True

    # ---- internals --------------------------------------------------------------
    def _find(self, task_id: int) -> Task | None:
        return next((t for t in self._tasks if t.id == task_id), None)

    def _pump(self) -> None:
        with self._lock:
            while self._running < self._max:
                task = next((t for t in self._tasks if t.status is Status.QUEUED), None)
                if task is None:
                    return
                task.status = Status.DOWNLOADING
                self._running += 1
                threading.Thread(target=self._run, args=(task,), daemon=True,
                                 name=f'blokimusic-{task.id}').start()

    def _progress(self, task: Task, p: Progress) -> None:
        if task.cancel_event.is_set() and p.status is not Status.CANCELLED:
            return
        task.status = p.status if p.status is not Status.DONE else task.status
        task.percent, task.speed, task.eta = p.percent, p.speed, p.eta
        task.retry = p.retry
        if p.playlist_index:
            task.playlist_index, task.playlist_count = p.playlist_index, p.playlist_count
        self._on_update(task)

    def _run(self, task: Task) -> None:
        self._on_update(task)
        try:
            res = self.engine.download(task.request, lambda p: self._progress(task, p), task.cancel_event)
            task.files = res.files
            task.status, task.percent, task.speed, task.eta = Status.DONE, 100.0, None, None
        except DownloadCancelled:
            task.status, task.speed, task.eta = Status.CANCELLED, None, None
        except BlokiMusicError as e:
            task.status, task.error = Status.ERROR, str(e)
        except Exception as e:  # never let a worker thread die silently
            task.status, task.error = Status.ERROR, friendly_error(e)
        finally:
            with self._lock:
                self._running -= 1
                self._idle.notify_all()
            self._on_update(task)
            self._pump()
