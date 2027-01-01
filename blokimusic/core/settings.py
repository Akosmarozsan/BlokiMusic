"""User settings and download history, stored as JSON in the user's config folder."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field, fields

from .lang import LANGUAGES, number, subtitle_preference, system_language, tr
from .models import LeftOut
from .text import fold

HISTORY_LIMIT = 500
THEME_KEYS = ('dark', 'light', 'oled')   # the looks in gui/theme.py; anything else becomes 'dark'
RELEASES_URL = 'https://github.com/Akosmarozsan/BlokiMusic/releases/'


APP_DIR = 'BlokiMusic'
# earlier names of the program, newest first: BlokiToki (never released, only run from source)
# and MediaGrab (up to v1.2.1)
OLD_APP_DIRS = ('BlokiToki', 'MediaGrab')


def _config_base() -> str:
    if os.name == 'nt':
        return os.environ.get('APPDATA') or os.path.expanduser('~')
    if sys.platform == 'darwin':
        return os.path.expanduser('~/Library/Application Support')
    return os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')


def migrate_old_config(base: str) -> None:
    """Move settings, history and FFmpeg from the folder of an earlier program name, once.

    Only when the new folder does not exist yet, and only the newest old folder is taken."""
    new = os.path.join(base, APP_DIR)
    if os.path.exists(new):
        return
    for name in OLD_APP_DIRS:
        old = os.path.join(base, name)
        if os.path.isdir(old):
            try:
                os.replace(old, new)
            except OSError:
                pass  # the old folder stays; the program starts with default settings
            return


def config_dir() -> str:
    base = _config_base()
    migrate_old_config(base)
    return os.path.join(base, APP_DIR)


def default_download_dir() -> str:
    return os.path.join(os.path.expanduser('~'), 'Downloads', APP_DIR)


def _norm_path(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.expanduser(path)))


def is_old_default_download_dir(path: str) -> bool:
    """True for the default download folder of an earlier program name (Downloads\\MediaGrab)."""
    home = os.path.expanduser('~')
    return bool(path) and any(_norm_path(path) == _norm_path(os.path.join(home, 'Downloads', old))
                              for old in OLD_APP_DIRS)


def _atomic_write(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        os.remove(tmp)
        raise


@dataclass
class Settings:
    output_dir: str = field(default_factory=default_download_dir)
    filename_template: str = '%(title)s'
    max_parallel: int = 3
    list_parallel: int = 8              # items of one playlist at once (US-55)
    auto_parallel: bool = True          # more of both while that is faster (US-64)
    theme: str = 'dark'
    language: str = field(default_factory=system_language)     # US-59; what lang.use() gets at the next start
    video_format: str = 'mp4'
    max_height: int | None = None
    audio_format: str = 'mp3'
    audio_bitrate: int = 320
    embed_subtitles: bool = False
    subtitle_file: bool = False                 # subtitles also as a separate .srt next to the video
    subtitle_langs: list[str] = field(default_factory=lambda: list(subtitle_preference()))   # ticked first
    embed_thumbnail: bool = True
    square_cover: bool = True
    save_cover_jpg: bool = False
    split_artist_title: bool = True
    retries: int = 10
    concurrent_fragments: int = 8
    cookies_browser: str = ''
    last_mode: str = 'video'
    setup_done: bool = False
    taskbar_tip_shown: bool = False
    check_updates: bool = True          # ask GitHub for a new BlokiMusic at most once a day
    last_update_check: float = 0.0      # time of the last successful check
    latest_version: str = ''            # what that check found
    latest_setup_url: str = ''
    clipboard_links: bool = True        # offer a link found on the clipboard

    @classmethod
    def load(cls, path: str | None = None) -> 'Settings':
        path = path or os.path.join(config_dir(), 'settings.json')
        try:
            with open(path, encoding='utf-8') as f:
                raw = json.load(f)
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in raw.items() if k in known})
        s.max_parallel = max(1, min(8, int(s.max_parallel or 3)))
        if 'list_parallel' not in raw:          # saved before 2.3
            if s.max_parallel != cls.max_parallel:
                s.list_parallel = s.max_parallel        # one number meant both; a chosen one stays
            if s.concurrent_fragments == 4:             # the default then
                s.concurrent_fragments = cls.concurrent_fragments
        s.list_parallel = max(1, min(8, int(s.list_parallel or 1)))
        s.retries = max(0, min(50, int(s.retries or 0)))
        s.concurrent_fragments = max(1, min(16, int(s.concurrent_fragments or 1)))
        if s.theme not in THEME_KEYS:
            s.theme = 'dark'
        if 'language' not in raw or s.language not in list(LANGUAGES):
            s.language = 'hu'                   # used when the program knew only Hungarian
        if not (isinstance(s.subtitle_langs, list) and all(isinstance(x, str) and 0 < len(x) <= 20
                                                           for x in s.subtitle_langs)):
            s.subtitle_langs = list(subtitle_preference())
        try:
            s.last_update_check = max(0.0, float(s.last_update_check or 0))
        except (TypeError, ValueError):
            s.last_update_check = 0.0
        s.latest_version = str(s.latest_version or '')[:20]
        if not str(s.latest_setup_url or '').startswith(RELEASES_URL):
            s.latest_setup_url = ''   # only ever open the project's own release downloads
        # an update from MediaGrab keeps every setting, but the default folder follows the new name;
        # a folder the user picked stays, and files already downloaded stay where they are
        if is_old_default_download_dir(s.output_dir):
            s.output_dir = default_download_dir()
        return s

    def save(self, path: str | None = None) -> None:
        _atomic_write(path or os.path.join(config_dir(), 'settings.json'), asdict(self))


def _patiently(action):
    """Windows refuses a file for a moment while another program reads or writes it."""
    for _ in range(9):
        try:
            return action()
        except PermissionError:
            time.sleep(0.05)
    return action()


class History:
    """Every change starts from what the file holds then: another BlokiMusic may write it too, a second window or,
    at an immediate restart, the old program that is still closing."""

    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(config_dir(), 'history.json')
        self.items: list[dict] = []
        self._unsaved: list[dict] = []           # entries that could not be written yet
        self.reload()

    def reload(self) -> None:
        def read():
            with open(self.path, encoding='utf-8') as f:
                return json.load(f)
        try:
            there = _patiently(read)
        except (OSError, ValueError):
            there = None
        if isinstance(there, list):
            self.items = there
        self.items = [i for i in self._unsaved if i not in self.items] + self.items
        del self.items[HISTORY_LIMIT:]

    def add(self, title: str, url: str, site: str, fmt: str, files: list[str], left_out: list[LeftOut] = ()) -> dict:
        size = sum(os.path.getsize(p) for p in files if os.path.exists(p))
        item = {'title': title, 'url': url, 'site': site, 'format': fmt, 'files': files,
                'size': size, 'time': time.time()} | ({'left_out': [asdict(x) for x in left_out]} if left_out else {})
        self._unsaved.insert(0, item)
        self.reload()
        self.save()
        return item

    def search(self, text: str) -> list[dict]:
        t = fold((text or '').strip())
        if not t:
            return list(self.items)
        return [i for i in self.items if t in fold(i.get('title', '') + ' ' + tr(i.get('site', '')))]

    def clear(self) -> list[dict]:
        """Empties the list; what it returns can be given to restore() (US-49)."""
        self.reload()
        removed, self.items, self._unsaved = self.items, [], []
        self.save()
        return removed

    def restore(self, removed: list[dict]) -> None:
        """Puts a cleared list back, behind what finished since then."""
        self.reload()
        self.items += [i for i in removed if i not in self.items]
        del self.items[HISTORY_LIMIT:]
        self.save()

    def save(self) -> bool:
        """A full disk is no reason to stop the program: what is new is written with the next entry then."""
        try:
            _patiently(lambda: _atomic_write(self.path, self.items))
        except OSError:
            return False
        self._unsaved.clear()
        return True


def human_size(n: int) -> str:
    size = float(n)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return f'{size:.0f} B' if unit == 'B' else f'{number(size)} {unit}'
        size /= 1024
    return f'{n} B'
