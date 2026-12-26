"""Cancelling stops a running FFmpeg at once (it can work for minutes on a 4K video).

yt-dlp reports only the start and the end of a conversion and waits for FFmpeg in between, so there was
nothing to stop it. Its postprocessors start FFmpeg through the Popen class of their module; the one here
also looks at the cancel event of the download that runs in the same thread.

It keeps FFmpeg's last words as well: yt-dlp passes on only the very last line ("Conversion failed!"), and the
reason (a full disk, for example) stands in the lines before it (US-46).
"""
from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from yt_dlp.postprocessor import ffmpeg
from yt_dlp.utils import DownloadCancelled, Popen

from .job import DownloadPaused

CHECK_EVERY = 0.25      # s
_running: set[int] = set()       # the FFmpegs at work
LAST_LINES = 12         # of FFmpeg's output, after a failure
_current = threading.local()


@contextmanager
def stoppable(cancel: threading.Event, leave: threading.Event | None = None) -> Iterator[None]:
    """FFmpeg started by this thread inside the block is killed when `cancel` or `leave` (job.Job) is set."""
    before = getattr(_current, 'cancel', None), getattr(_current, 'leave', None)
    _current.cancel, _current.leave = cancel, leave
    _current.failed = ''
    try:
        yield
    finally:
        _current.cancel, _current.leave = before


def converting_enough() -> bool:
    """True when there is an FFmpeg at work for every processor: more downloads would only wait for it (US-64)."""
    return len(_running) >= (os.cpu_count() or 1)


def failed_output() -> str:
    """The end of what the last failed FFmpeg of this thread's download wrote ('' = none failed)."""
    return getattr(_current, 'failed', '')


class StoppablePopen(Popen):
    def communicate_or_kill(self, input=None, timeout=None):
        _running.add(id(self))
        try:
            out, err = self._wait_for_output(input, timeout)
        finally:
            _running.discard(id(self))
        if self.returncode and err:
            text = err if isinstance(err, str) else err.decode('utf-8', 'replace')
            _current.failed = '\n'.join(text.strip().splitlines()[-LAST_LINES:])
        return out, err

    def _wait_for_output(self, input, timeout):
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
                if _current.leave and _current.leave.is_set():
                    self.kill(timeout=None)
                    raise DownloadPaused from None
            except BaseException:
                self.kill(timeout=None)
                raise


ffmpeg.Popen = StoppablePopen
