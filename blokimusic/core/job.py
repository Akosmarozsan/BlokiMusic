"""What a download keeps between two runs: pause and continue (US-53), and the slots it may use (US-51)."""
from __future__ import annotations

import gc
import json
import os
import shutil
import tempfile
import threading
import time
from typing import Any, Protocol

from yt_dlp.utils import DownloadCancelled


TRIM = 1024      # bytes
FOLDER_PREFIX = '.blokimusic-'
# a file in the temp folder while a download writes there; still there = it was not stopped properly. It lists
# what is finished, a line for each: [position, files]
RUNNING = 'fut'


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
    `failed`    position -> (title, message) of the playlist items that could not be downloaded
    `percents`  how far the half-finished items of a playlist are (ListProgress keeps it); 0: not a playlist
    `quick`     position -> in which way its streams were looked up (US-57): the two ways may choose different
                streams, and the half-finished file goes on with its own one only
    `info`      the analysis, so continuing does not analyse again; `reused` = it may be out of date
    `leave`     the program is closing: a pause does not wait for the end of a conversion either
    """

    def __init__(self) -> None:
        self.pause = threading.Event()
        self.leave = threading.Event()
        self.folder: str | None = None
        self.finished: dict[int, list[str]] = {}
        self.failed: dict[int, tuple[str, str]] = {}
        self.percents: dict[int, float] = {}
        self.quick: dict[int, bool] = {}
        self.info: dict[str, Any] | None = None
        self.reused = False
        self.slots: Slots | None = None
        self._noting = threading.Lock()

    @property
    def files(self) -> list[str]:
        return [p for i in sorted(self.finished) for p in self.finished[i]]

    def open_folder(self, output_dir: str) -> str:
        """The temp folder; the same one after a pause, so yt-dlp finds its half-finished files."""
        if not (self.folder and os.path.isdir(self.folder)):
            os.makedirs(output_dir, exist_ok=True)
            self.folder = tempfile.mkdtemp(prefix=FOLDER_PREFIX, dir=output_dir)
        with open(os.path.join(self.folder, RUNNING), 'w', encoding='utf-8') as f:
            f.writelines(json.dumps(x) + '\n' for x in self.finished.items())
        return self.folder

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
            shutil.rmtree(self.folder or '', ignore_errors=True)
            self.folder = None
            self.percents.clear()
            self.quick.clear()
            return
        for folder, _, names in os.walk(self.folder or ''):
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

    def discard(self) -> None:
        """Deletes the temp folder (after a finished, failed or cancelled download)."""
        folder, self.folder, self.info = self.folder, None, None
        for wait in (0, 0.1, 0.5, 1.0):
            if not folder or not os.path.isdir(folder):
                return
            if wait:            # Windows does not delete a file that is still open somewhere
                gc.collect()
                time.sleep(wait)
            shutil.rmtree(folder, ignore_errors=True)

    def remove_files(self) -> None:
        for p in self.files:
            try:
                os.remove(p)
            except OSError:
                pass
        self.finished.clear()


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
