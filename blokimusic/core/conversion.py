"""Cancelling stops a running FFmpeg at once (it can work for minutes on a 4K video).

yt-dlp reports only the start and the end of a conversion and waits for FFmpeg in between, so there was
nothing to stop it. Its postprocessors start FFmpeg through the Popen class of their module; the one here
also looks at the cancel event of the download that runs in the same thread.
"""
from __future__ import annotations

import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from yt_dlp.postprocessor import ffmpeg
from yt_dlp.utils import DownloadCancelled, Popen

CHECK_EVERY = 0.25      # s
_current = threading.local()


@contextmanager
def stoppable(cancel: threading.Event) -> Iterator[None]:
    """FFmpeg started by this thread inside the block is killed when `cancel` is set."""
    before = getattr(_current, 'cancel', None)
    _current.cancel = cancel
    try:
        yield
    finally:
        _current.cancel = before


class StoppablePopen(Popen):
    def communicate_or_kill(self, input=None, timeout=None):
        cancel = getattr(_current, 'cancel', None)
        if cancel is None or timeout is not None:
            return super().communicate_or_kill(input=input, timeout=timeout)
        while True:
            try:
                return super().communicate(input=input, timeout=CHECK_EVERY)
            except subprocess.TimeoutExpired:            # still working; nothing it wrote is lost
                input = None                             # sent already
                if cancel.is_set():
                    self.kill(timeout=None)
                    raise DownloadCancelled('cancelled') from None
            except BaseException:
                self.kill(timeout=None)
                raise


ffmpeg.Popen = StoppablePopen
