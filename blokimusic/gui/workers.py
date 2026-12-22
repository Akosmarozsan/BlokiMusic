"""Background jobs for the GUI (Qt thread pool) and the queue -> Qt signal bridge."""
from __future__ import annotations

import urllib.request

from PySide6.QtCore import QObject, QRunnable, Signal

from ..core.engine import Engine
from ..core.errors import BlokiMusicError, friendly_error
from ..core.ffmpeg_setup import SetupError
from ..core.log import log


class JobSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class Job(QRunnable):
    """Runs fn() in the thread pool; result -> done, errors -> failed (user text)."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = JobSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            res = self.fn()
        except (BlokiMusicError, SetupError) as e:
            self._emit(self.signals.failed, str(e))
        except Exception as e:  # pragma: no cover - defensive
            log.exception('Váratlan hiba egy háttérmunkában')
            self._emit(self.signals.failed, friendly_error(e))
        else:
            self._emit(self.signals.done, res)

    @staticmethod
    def _emit(signal, value) -> None:
        try:
            signal.emit(value)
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


class QueueBridge(QObject):
    """DownloadQueue calls on_update from worker threads; the signal hands it to the GUI thread."""
    task_updated = Signal(object)

    def __call__(self, task) -> None:
        self.task_updated.emit(task)
