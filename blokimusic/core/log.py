"""The program's log, naplo.txt next to the settings (US-46).

It stays on this computer; the user can attach it to a bug report. So it holds what helps to find a bug
(links, chosen formats, raw errors, versions), without passwords, tokens and the Windows user name.
The rest of the core writes to `log`, which goes nowhere until the program calls start(): tests and
--self-test leave no file behind.
"""
from __future__ import annotations

import logging
import os
import platform
import re
import sys
import threading
from logging.handlers import RotatingFileHandler
from urllib.parse import urlsplit

from .settings import config_dir

FILE_NAME = 'naplo.txt'
LIMIT = 1024 * 1024         # bytes; with the earlier part (naplo-regi.txt) at most twice this

log = logging.getLogger('blokimusic')
log.addHandler(logging.NullHandler())
log.propagate = False

_LEVELS = {logging.WARNING: 'FIGYELEM ', logging.ERROR: 'HIBA ', logging.CRITICAL: 'HIBA '}
_URL = re.compile(r'https?://[^\s\'"<>„”]+')
_SECRET = re.compile(r'(?i)\b([\w-]*(?:token|key|sig|signature|auth|session|password|pass|secret)[\w-]*=)[^&\s#]+')
_LONG_QUERY = 100           # a stream link: hundreds of characters, with the user's IP address in it

_handler: logging.Handler | None = None


def _clean_url(m: re.Match) -> str:
    url = m.group()
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if '@' in parts.netloc:
        url = url.replace(parts.netloc, parts.netloc.rpartition('@')[2], 1)
    if len(parts.query) > _LONG_QUERY:
        return url.split('?', 1)[0] + '?…'
    return _SECRET.sub(r'\1…', url)


def clean(text: str) -> str:
    """The text without passwords and tokens in links, and without the user's name in paths."""
    text = _URL.sub(_clean_url, text)
    home = os.path.expanduser('~')
    return text.replace(home, '~') if len(home) > 3 else text


class _Formatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        record.tag = _LEVELS.get(record.levelno, '')
        return clean(super().format(record))


class _File(RotatingFileHandler):
    def rotation_filename(self, default_name: str) -> str:
        return os.path.join(os.path.dirname(self.baseFilename), 'naplo-regi.txt')

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except OSError:                     # a second window of the program holds the file (Windows)
            if self.stream is None:
                self.stream = self._open()

    def handleError(self, record) -> None:
        pass                                # a full disk must not stop a download because of the log


def log_path() -> str:
    return os.path.join(config_dir(), FILE_NAME)


def start(path: str | None = None, limit: int = LIMIT) -> str | None:
    """Starts writing the file. Returns its path, or None when it cannot be written."""
    global _handler
    stop()
    path = path or log_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _handler = _File(path, maxBytes=limit, backupCount=1, encoding='utf-8')
    except OSError:
        return None
    _handler.setFormatter(_Formatter('%(asctime)s  %(tag)s%(message)s', '%Y-%m-%d %H:%M:%S'))
    log.addHandler(_handler)
    log.setLevel(logging.INFO)
    _catch_crashes()
    return path


def stop() -> None:
    global _handler
    if _handler is not None:
        log.removeHandler(_handler)
        _handler.close()
        _handler = None


def log_versions() -> None:
    """The first line of each start: what is running, and where."""
    from .. import __version__
    from .system import ytdlp_version
    log.info('---- BlokiMusic %s indul | yt-dlp %s | Python %s | %s', __version__, ytdlp_version(),
             platform.python_version(), platform.platform())


_hooked = False


def _catch_crashes() -> None:
    """Exceptions nobody caught are written down too, then handled as before."""
    global _hooked
    if _hooked:
        return
    _hooked = True
    before, before_thread = sys.excepthook, threading.excepthook

    def in_main(kind, value, tb) -> None:
        log.error('Váratlan hiba', exc_info=(kind, value, tb))
        before(kind, value, tb)

    def in_thread(args) -> None:
        if args.exc_type is not SystemExit:
            log.error('Váratlan hiba egy háttérszálon', exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        before_thread(args)

    sys.excepthook, threading.excepthook = in_main, in_thread
