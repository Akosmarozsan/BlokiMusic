"""What a download keeps between two runs: pause and continue (US-53), and the slots it may use (US-51)."""
from __future__ import annotations

import gc
import glob
import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

from yt_dlp.utils import DownloadCancelled

from .models import LeftOut

TRIM = 1024      # bytes
FOLDER_PREFIX = '.blokimusic-'
# a file in the temp folder while a download writes there; still there = it was not stopped properly. It lists
# what is finished, a line for each: [position, files]
RUNNING = 'fut'
PREVIEW = -1      # instead of a number of missing pieces: the site gave a short sample only (US-78)


class DownloadPaused(DownloadCancelled):
    """Stops yt-dlp the way a cancel does (it lets this exception through everywhere), but the
    half-finished files stay for the next run."""

    msg = 'paused'


class Slots(Protocol):
    """How a playlist asks the queue for more parallel downloads than the one it already has."""

    @property
    def most(self) -> int:
        """At most this many at once."""

    def borrow(self) -> bool:
        """True: one more download may start now (give it back when it ends)."""

    def give_back(self) -> None: ...

    def wanted(self) -> bool:
        """True: a borrowed slot should go back after the current item, somebody is waiting for it."""


class Job:
    """The state of one download that outlives a pause.

    `folder`    the hidden temp folder with the half-finished files
    `finished`  position -> files already in the download folder (position 0: not a playlist)
    `failed`    position -> the playlist item that could not be downloaded, and why
    `percents`  how far the half-finished items of a playlist are (ListProgress keeps it); 0: not a playlist
    `quick`     position -> in which way its streams were looked up (US-57): the two ways may choose different
                streams, and the half-finished file goes on with its own one only
    `holes`     position -> pieces the site did not give, and the file has to do without (US-58), or PREVIEW
    `info`      the analysis, so continuing does not analyse again; `reused` = it may be out of date
    `leave`     the program is closing: a pause does not wait for the end of a conversion either
    `arrived`   is told how many bytes came, `trouble` for which position the site refused or dropped a connection
                (True: it takes the program for a robot); `pieces`: so many connections at most (all US-64)
    `ready`     position -> (file, the files that belong to it, its place): finished in a temp folder on a
                faster drive (US-63), and on its way to the download folder; a pause does not lose it
    """

    def __init__(self) -> None:
        self.pause = threading.Event()
        self.leave = threading.Event()
        self.folder: str | None = None
        self.finished: dict[int, list[str]] = {}
        self.failed: dict[int, LeftOut] = {}
        self.percents: dict[int, float] = {}
        self.quick: dict[int, bool] = {}
        self.holes: dict[int, int] = {}
        self.info: dict[str, Any] | None = None
        self.reused = False
        self.slots: Slots | None = None
        self.arrived: Callable[[int], None] = lambda count: None
        self.trouble: Callable[[int, bool], None] = lambda position, robot: None
        self.pieces: int | None = None
        self.output_dir = ''
        self.cramped = False                     # the faster drive became full: go on in the download folder
        self.ready: dict[int, tuple[str, list[str], str]] = {}
        self._noting = threading.Lock()

    @property
    def files(self) -> list[str]:
        return [p for i in sorted(self.finished) for p in self.finished[i]]

    def open_folder(self, output_dir: str, elsewhere: Callable[[], str | None] = lambda: None) -> str:
        """The temp folder; the same one after a pause, so yt-dlp finds its half-finished files. A new one is
        made in the download folder, or where `elsewhere` says."""
        os.makedirs(output_dir, exist_ok=True)
        self.output_dir = output_dir
        if not (self.folder and os.path.isdir(self.folder)):
            self.ready.clear()
            self.folder = tempfile.mkdtemp(prefix=FOLDER_PREFIX, dir=elsewhere() or output_dir)
        with open(os.path.join(self.folder, RUNNING), 'w', encoding='utf-8') as f:
            f.writelines(json.dumps(x) + '\n' for x in self.finished.items())
        return self.folder

    @property
    def elsewhere(self) -> bool:
        """The work is not done in the download folder (US-63)."""
        return bool(self.folder) and os.path.abspath(os.path.dirname(self.folder)) != os.path.abspath(self.output_dir)

    def here(self) -> str:
        """The name that belongs to the temp folder, in the download folder."""
        return os.path.join(os.path.abspath(self.output_dir), os.path.basename(self.folder or ''))

    def workplace(self, position: int, room: bool = True) -> str:
        """The folder for the half-finished files of one item (0: not a playlist). `room` = False: there is
        none on the faster drive, so a new one is made in the download folder after all."""
        name = f'{position:04d}' if position else ''
        there, here = os.path.join(self.folder or '', name), os.path.join(self.here(), name)
        begun = os.path.isdir(there) and (position or set(os.listdir(there)) - {RUNNING})
        path = here if self.elsewhere and (os.path.isdir(here) or not (begun or room)) else there
        os.makedirs(path, exist_ok=True)
        return path.rstrip('/\\')

    def on_faster_drive(self, position: int) -> bool:
        """Is this item being made on the faster drive?"""
        name = f'{position:04d}' if position else ''
        return self.elsewhere and not os.path.isdir(os.path.join(self.here(), name))

    def start_over_here(self, position: int) -> str:
        """The faster drive is full: this item starts again in the download folder. Returns its new folder."""
        self.cramped = True
        there = self.workplace(position)         # still the one on the faster drive
        for name in os.listdir(there):
            if name != RUNNING:
                delete(os.path.join(there, name))
        if position:
            delete(there)
        self.percents.pop(position, None)
        self.holes.pop(position, None)
        return self.workplace(position, room=False)

    def half(self, position: int) -> str:
        """The name of a finished file in the download folder until it has arrived there whole."""
        return f'{self.here()}-{position}.part'

    def finish(self, position: int, files: list[str]) -> None:
        """`files` are ready in the download folder. The saved queue (US-35) hears of it up to a second later;
        if the program is stopped before that, the note keeps the same files from being downloaded again."""
        self.finished[position] = files
        try:
            with self._noting, open(os.path.join(self.folder or '', RUNNING), 'a', encoding='utf-8') as f:
                f.write(json.dumps([position, files]) + '\n')
        except OSError:                          # a full disk: the saved queue may still hear of it
            pass

    def make_continuable(self) -> None:
        """Cuts a little off the end of the half-finished files, so that something is always missing.

        A stop can come right after the last byte arrived, before yt-dlp renames the file. Continuing
        then asks the server for nothing, the server answers with an error (416), and yt-dlp leaves
        out that piece of the stream.
        """
        if self.leave.is_set():                  # a conversion was cut off: its half file looks like a finished one
            if 0 not in self.ready:              # what is finished and was being copied is whole, though
                for item in self._unfinished_items() if self.ready else traces(self.folder, self.output_dir):
                    delete(item)
            self.percents.clear()
            self.quick.clear()
            if not self.ready:
                self.folder = None
                return
        for folder, _, names in [x for base in traces(self.folder, self.output_dir) for x in os.walk(base)]:
            for name in names:
                path = os.path.join(folder, name)
                # a file that is put together from pieces has a .ytdl file, and is right as it is
                if not name.endswith('.part') or os.path.exists(path.removesuffix('.part') + '.ytdl'):
                    continue
                size = os.path.getsize(path)
                if size > TRIM:
                    os.truncate(path, size - TRIM)
                else:
                    os.remove(path)
        if self.folder and os.path.exists(mark := os.path.join(self.folder, RUNNING)):
            os.remove(mark)

    def _unfinished_items(self) -> list[str]:
        """The item folders of a playlist, except of those whose file is ready."""
        return [os.path.join(base, name) for base in {self.folder or '', self.here()} if os.path.isdir(base)
                for name in os.listdir(base) if name.isdigit() and int(name) not in self.ready]

    def discard(self) -> None:
        """Deletes the temp folder (after a finished, failed or cancelled download)."""
        folder, self.folder, self.info = self.folder, None, None
        self.ready.clear()
        for wait in (0, 0.1, 0.5, 1.0):
            if not (left := traces(folder, self.output_dir)):
                return
            if wait:            # Windows does not delete a file that is still open somewhere
                gc.collect()
                time.sleep(wait)
            for path in left:
                delete(path)

    def remove_files(self) -> None:
        for p in self.files:
            try:
                os.remove(p)
            except OSError:
                pass
        self.finished.clear()


def traces(folder: str | None, output_dir: str) -> list[str]:
    """Everything a download with this temp folder has lying about: the folder, and when that is on a faster
    drive, what goes by its name in the download folder (a half copied file, a second temp folder)."""
    if not folder:
        return []
    named = glob.glob(glob.escape(os.path.join(os.path.abspath(output_dir), os.path.basename(folder))) + '*'
                      ) if output_dir else []
    return list(dict.fromkeys([*([folder] if os.path.isdir(folder) else []),
                               *(p for p in named if os.path.abspath(p) != os.path.abspath(folder))]))


def delete(path: str) -> None:
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
        return
    try:
        os.remove(path)
    except OSError:
        pass


def release(exc: BaseException) -> None:
    """Closes the files an interrupted download left open.

    yt-dlp does not close the .part file when a progress hook stops it: the file lives on in the
    traceback, with data not written out yet. Continuing before that is on the disk would spoil the file.
    """
    seen = set()
    todo: list[BaseException | None] = [exc]
    while todo:
        e = todo.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        todo += [e.__cause__, e.__context__]
        e.__traceback__ = None
        if getattr(e, 'exc_info', None):         # yt-dlp's own errors keep a second traceback here
            e.exc_info = None
    gc.collect()
