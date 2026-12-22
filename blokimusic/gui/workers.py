"""Background jobs for the GUI (Qt thread pool) and the queue -> Qt signal bridge."""
from __future__ import annotations

import urllib.request

from PySide6.QtCore import QObject, QRunnable, Signal

from ..core.engine import Engine
from ..core.errors import BlokiMusicError, explain
from ..core.ffmpeg_setup import SetupError
from ..core.log import log


class JobSignals(QObject):
    done = Signal(object)
    failed = Signal(str, str)       # the Hungarian sentence, and the raw text behind it ('' = nothing more to tell)


class Job(QRunnable):
    """Runs fn() in the thread pool; result -> done, errors -> failed."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = JobSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            res = self.fn()
        except (BlokiMusicError, SetupError) as e:
            self._emit(self.signals.failed, str(e), getattr(e, 'detail', ''))
        except Exception as e:
            log.exception('Váratlan hiba egy háttérmunkában')
            shown = explain(e)
            self._emit(self.signals.failed, str(shown), shown.detail)
        else:
            self._emit(self.signals.done, res)

    @staticmethod
    def _emit(signal, *values) -> None:
        try:
            signal.emit(*values)
        except RuntimeError:
            pass   # the window that asked for it was closed meanwhile: nothing to update


def fetch_bytes(url: str | None, limit: int = 8 * 1024 * 1024, timeout: int = 15) -> bytes | None:
    if not url or not url.startswith(('http://', 'https://')):
        return None
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 BlokiMusic'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(limit)
    except Exception:
        return None


def analyze(engine: Engine, url: str, playlist: bool, cookies: str | None):
    """Info + thumbnail bytes, both off the GUI thread."""
    info = engine.fetch_info(url, playlist=playlist, cookies_browser=cookies or None)
    return info, fetch_bytes(info.thumbnail)


class ProgressBridge(QObject):
    """motor.update() tells where it is from its own thread; the signal hands the words to the GUI thread."""
    told = Signal(str)

    def __call__(self, progress) -> None:
        self.told.emit(progress.text)


class QueueBridge(QObject):
    """DownloadQueue calls on_update from worker threads; the signal hands it to the GUI thread."""
    task_updated = Signal(object)

    def __call__(self, task) -> None:
        self.task_updated.emit(task)
