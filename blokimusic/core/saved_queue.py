"""The queue is still there after the program was closed (US-35).

queue.json, next to the settings, always holds the downloads that are not finished. It is written shortly
after every change, not only when the program is closed, so a power cut or a Windows restart does not lose
them either. What has been downloaded of them stays in their temp folder in the download folder. After a
normal exit they go on from there; if the program was stopped in the middle of writing, the half-finished
files are thrown away (job.RUNNING tells which), but the finished items of a playlist are never.
Its FFmpeg may go on for some seconds then, and Windows does not delete what is being written: such a folder
is deleted a little later (`leftover`), at the next start at the latest.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, fields
from typing import IO, Any

from . import drive
from .job import FOLDER_PREFIX, RUNNING, Job, delete, traces
from .models import AudioSource, DownloadRequest, LeftOut, Mode, Status
from .playlist import is_playlist
from .presets import AUDIO_FORMATS, VIDEO_FORMATS
from .queue import Task
from .settings import _atomic_write, config_dir

VERSION = 1
# what the download of a list needs of its analysis; the rest (descriptions, covers) would make a file of many MB
_LIST_KEYS = ('_type', 'id', 'title', 'uploader', 'uploader_id', 'channel', 'channel_id', 'webpage_url',
              'playlist_count', 'requested_entries', 'extractor_key')
_LINK_KEYS = ('_type', 'url', 'ie_key', 'id', 'title', 'original_url')


def _lock(path: str) -> IO | None:
    """Holds `path` until the program ends, however it ends; None = another BlokiMusic holds it."""
    f = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        f = open(path, 'a+b')
        if os.name == 'nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        if f:
            f.close()
        return None
    return f


def _small_list(info: dict[str, Any] | None) -> dict[str, Any] | None:
    """The analysis of a playlist, so its items keep their places; that of a single video soon expires."""
    if not is_playlist(info):
        return None

    def small(entry: dict[str, Any] | None) -> dict[str, Any] | None:
        # everything a 'url_transparent' entry says takes the place of what its own page says
        return {k: entry[k] for k in _LINK_KEYS if k in entry} if entry and entry.get('_type') == 'url' else entry
    return {k: info[k] for k in _LIST_KEYS if k in info} | {'entries': [small(e) for e in info.get('entries') or []]}


def _to_dict(task: Task) -> dict[str, Any]:
    job = task.job
    return {'title': task.title, 'site': task.site, 'count': task.playlist_count, 'percent': task.percent,
            'source': asdict(task.source) if task.source else None, 'request': asdict(task.request),
            'folder': job.folder, 'finished': dict(job.finished),
            'percents': dict(job.percents), 'quick': dict(job.quick), 'list': _small_list(job.info),
            'ready': dict(job.ready), 'cramped': job.cramped, 'holes': dict(job.holes),
            'error': task.error, 'detail': task.detail, 'left_out': [asdict(x) for x in task.skipped]}


def _stays(task: Task) -> bool:
    """One that failed is kept too, until it is cleared or tried again: who was not there saw nothing of it (US-104)."""
    return not task.finished or task.status is Status.ERROR


def _inside(path: Any, folder: str) -> bool:
    """Cancelling deletes the files of a download: only those in its own download folder can be meant."""
    path, folder = os.path.abspath(path), os.path.abspath(folder)
    try:
        return path != folder and os.path.commonpath([path, folder]) == folder
    except ValueError:                           # another drive
        return False


def _is_ours(folder: Any) -> bool:
    return isinstance(folder, str) and os.path.basename(folder).startswith(FOLDER_PREFIX)


def _noted(folder: str) -> dict[int, list[str]]:
    """What a download that was not stopped properly had finished (Job.finish)."""
    try:
        with open(os.path.join(folder, RUNNING), encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
    except OSError:
        return {}
    found = {}
    for line in lines:
        try:
            position, files = json.loads(line)
            found[int(position)] = [str(p) for p in files]
        except (TypeError, ValueError):          # a power cut can leave anything in it
            pass
    return found


def _sound(raw: Any) -> AudioSource | None:
    if isinstance(raw, dict) and isinstance(raw.get('codec'), str) and isinstance(raw.get('kbps'), int | None):
        return AudioSource(raw['codec'], raw.get('kbps'))
    return None


def _to_task(raw: dict[str, Any], leftover: list[str]) -> Task:
    """`leftover` gets the temp folder if it is of no more use."""
    known = {f.name for f in fields(DownloadRequest)}
    req = DownloadRequest(**{k: v for k, v in raw['request'].items() if k in known})
    req.mode = Mode(req.mode)
    if req.video_format not in VIDEO_FORMATS or req.audio_format not in AUDIO_FORMATS:
        raise ValueError('unknown format')
    task = Task(req, str(raw['title']), status=Status.PAUSED, playlist_count=raw.get('count'), site=raw.get('site') or '',
                source=_sound(raw.get('source')))
    job: Job = task.job
    job.pause.set()
    job.info = raw.get('list')
    finished = {int(i): paths for i, paths in (raw.get('finished') or {}).items()}
    folder = raw.get('folder')
    if folder and _is_ours(folder) and (_inside(folder, req.output_dir) or _inside(folder, drive.work_root())):
        if os.path.exists(os.path.join(folder, RUNNING)):
            finished |= _noted(folder)
            leftover.extend(traces(folder, req.output_dir))
        elif os.path.isdir(folder):
            job.folder, job.output_dir, job.cramped = folder, req.output_dir, bool(raw.get('cramped'))
            job.ready = {int(i): (media, list(more), target) for i, (media, more, target) in (raw.get('ready') or {}).items()
                         if os.path.isfile(media) and _inside(target, req.output_dir)
                         and all(_inside(p, folder) or _inside(p, job.here()) for p in (media, *more))}
            job.percents = {int(i): float(p) for i, p in (raw.get('percents') or {}).items()}
            job.quick = {int(i): bool(q) for i, q in (raw.get('quick') or {}).items()}
            job.holes = {int(i): int(n) for i, n in (raw.get('holes') or {}).items()}
    job.finished = {i: files for i, paths in finished.items()
                    if (files := [p for p in paths if _inside(p, req.output_dir)])}
    if req.playlist:
        task.playlist_done = len(job.finished)
        task.percent = min(100.0, (100.0 * len(job.finished) + sum(job.percents.values()))
                           / max(1, task.playlist_count or 1))
    elif job.folder:
        task.percent = float(raw.get('percent') or 0.0)
    if raw.get('error'):
        task.status, task.error, task.detail = Status.ERROR, str(raw['error']), str(raw.get('detail') or '')
        task.skipped = [LeftOut(**x) for x in raw.get('left_out') or []]
        job.pause.clear()
    return task


class SavedQueue:
    """`ours`: False when another BlokiMusic is running already; that one keeps the queue then."""

    EVERY = 1.0             # s: the file is written at most this often, except when a download ends

    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(config_dir(), 'queue.json')
        self._held: IO | None = None
        self._tasks: Callable[[], list[Task]] | None = None
        self._changed, self._closed = threading.Event(), threading.Event()
        self._hurry = threading.Event()
        self._writing = threading.RLock()
        self._written: set[int] = set()
        self.leftover: list[str] = []            # temp folders and half copied files to delete
        self.take_over()

    @property
    def ours(self) -> bool:
        return self._held is not None

    def take_over(self) -> bool:
        """Is the queue ours, or is it now, because the program that had it has ended?"""
        if not self.ours and not self._closed.is_set():
            self._held = _lock(os.path.splitext(self.path)[0] + '.lock')
        return self.ours

    def load(self) -> list[Task]:
        """The unfinished downloads of the last time, paused."""
        if not self.ours:
            return []
        try:
            with open(self.path, encoding='utf-8') as f:
                saved = json.load(f)
            raws = list(saved['tasks'])
            self.leftover = [x for x in saved.get('leftover') or [] if _is_ours(x)]
        except (OSError, ValueError, KeyError, TypeError):
            return []
        tasks = []
        for raw in raws:
            try:
                task = _to_task(raw, self.leftover)
                if 0 not in task.job.finished:   # else its file is ready, only the program did not get further
                    tasks.append(task)
            except (AttributeError, KeyError, TypeError, ValueError):
                pass                             # damaged, or from a version that knew more
        self._sweep()
        drive.sweep(t.job.folder for t in tasks if t.job.folder)
        return tasks

    def _sweep(self) -> bool:
        """Deletes the leftover temp folders and half copied files; True if there are fewer now."""
        before = self.leftover
        for path in before:
            delete(path)
        self.leftover = [p for p in before if os.path.exists(p)]
        return len(self.leftover) < len(before)

    def save(self, tasks: list[Task]) -> bool:
        with self._writing:
            if not self.ours:
                return False
            tasks = [t for t in tasks if _stays(t)]
            left = [_to_dict(t) for t in tasks]
            try:
                if left or self.leftover:
                    _atomic_write(self.path, {'version': VERSION, 'tasks': left, 'leftover': self.leftover})
                elif os.path.exists(self.path):
                    os.remove(self.path)
            except (OSError, RuntimeError):      # a full disk, on Windows something is reading the file just now, or a
                return False                     # download has changed its data in the meantime (US-74)
            self._written = {t.id for t in tasks}
            return True

    # ---- kept up to date
    def follow(self, tasks: Callable[[], list[Task]]) -> None:
        """From now on changed() leads to a save, in the background."""
        self._tasks = tasks
        if self.ours:
            if tasks() or self.leftover:
                self.changed()
            threading.Thread(target=self._keep_saving, daemon=True, name='blokimusic-saved-queue').start()

    def changed(self) -> None:
        self._changed.set()
        if self._tasks and self._written - {t.id for t in self._tasks() if _stays(t)}:
            self._hurry.set()                    # a download has ended: it must not come back after a power cut

    def _keep_saving(self) -> None:
        while True:
            changed = self._changed.wait(self.EVERY if self.leftover else None)
            if self._closed.is_set():
                return
            if not self._sweep() and not changed:
                continue
            self._changed.clear()
            self._hurry.clear()
            tasks = self._tasks()
            starting = any(t.running and not t.job.folder for t in tasks)    # its temp folder is not known yet
            if not self.save(tasks) or starting:
                self._changed.set()
            self._hurry.wait(self.EVERY)

    def close(self) -> None:
        """The last save; another BlokiMusic may take over the file afterwards."""
        if not self.ours:
            return
        self._closed.set()
        self._changed.set()
        self._hurry.set()
        with self._writing:
            self._sweep()
            for _ in range(10 if self._tasks else 0):
                if self.save(self._tasks()):
                    break
                time.sleep(0.1)
            held, self._held = self._held, None
            held.close()
