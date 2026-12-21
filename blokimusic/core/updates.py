"""Is there a newer BlokiMusic? Asks GitHub Releases at most once a day; any network trouble is silent.

No Qt here: the GUI runs check_for_update() in a worker thread and shows a banner when it returns a version."""
from __future__ import annotations

import json
import re
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from .. import __version__

REPO = 'Akosmarozsan/BlokiMusic'
LATEST_API = f'https://api.github.com/repos/{REPO}/releases/latest'
SETUP_NAME = 'BlokiMusic-Setup.exe'
# the stable link that always serves the newest installer (used when the API gave no asset link)
LATEST_SETUP_URL = f'https://github.com/{REPO}/releases/latest/download/{SETUP_NAME}'
CHECK_INTERVAL = 24 * 3600   # seconds; at most one request a day

_VERSION_RE = re.compile(r'^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?\s*$', re.I)


def parse_version(text: str | None) -> tuple[int, int, int] | None:
    """'v2.0.1' / '2.0.1' / '2.1' -> (2, 0, 1) / (2, 1, 0); anything else (a pre-release like
    '2.1.0-beta' too) -> None, so it is never offered as an update."""
    m = _VERSION_RE.match(text or '')
    if not m:
        return None
    return tuple(int(g or 0) for g in m.groups())  # type: ignore[return-value]


def is_newer(candidate: str | None, current: str = __version__) -> bool:
    new, cur = parse_version(candidate), parse_version(current)
    return bool(new and cur and new > cur)


@dataclass
class Release:
    version: str        # '2.0.2', without the 'v'
    setup_url: str      # the installer itself
    page_url: str = ''  # the release page with the notes


def parse_release(data: Any) -> Release | None:
    """The useful part of a GitHub 'latest release' answer; None for drafts, pre-releases and junk."""
    if not isinstance(data, dict) or data.get('draft') or data.get('prerelease'):
        return None
    ver = parse_version(str(data.get('tag_name') or ''))
    if not ver:
        return None
    setup = ''
    for asset in data.get('assets') or []:
        if isinstance(asset, dict) and asset.get('name') == SETUP_NAME:
            url = str(asset.get('browser_download_url') or '')
            if url.startswith(f'https://github.com/{REPO}/releases/'):
                setup = url
            break
    return Release('.'.join(map(str, ver)), setup or LATEST_SETUP_URL, str(data.get('html_url') or ''))


def fetch_latest(url: str = LATEST_API, timeout: float = 8.0) -> Release | None:
    """One request to GitHub. No connection, rate limit, odd answer: None, never an exception."""
    req = urllib.request.Request(url, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': f'BlokiMusic/{__version__}',
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return parse_release(json.loads(r.read(1_000_000).decode('utf-8')))
    except Exception:
        return None


def check_due(last_check: float, now: float, interval: float = CHECK_INTERVAL) -> bool:
    """A day has passed since the last successful check (or the clock went backwards)."""
    return not last_check or now - last_check >= interval or now < last_check


def check_for_update(settings, current: str = __version__, now: float | None = None,
                     fetch: Callable[[], Release | None] = fetch_latest) -> Release | None:
    """The newer release to offer, or None.

    Asks GitHub only when the check is on and a day has passed; what it learnt is kept in the settings
    (latest_version, latest_setup_url, last_update_check) so the banner can come back on the next start
    without a new request. The caller saves the settings."""
    if not settings.check_updates:
        return None
    now = time.time() if now is None else now
    if check_due(settings.last_update_check, now):
        rel = fetch()
        if rel is not None:   # a failed check is simply tried again on the next start
            settings.last_update_check = now
            settings.latest_version = rel.version
            settings.latest_setup_url = rel.setup_url
    if is_newer(settings.latest_version, current):
        return Release(settings.latest_version, settings.latest_setup_url or LATEST_SETUP_URL)
    return None
