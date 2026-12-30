"""The quick YouTube lookup (US-57).

Before each download YouTube has to be asked where the video's streams are. yt-dlp asks in the name of two
players: one needs a JavaScript puzzle solved in deno for every single video, and that took most of the
time; the other ('visionos') offers the same qualities without a puzzle. So the second one is asked alone
first, and yt-dlp asks in its usual, complete way only when that did not work: the quick player does not
know the video (made for children, private...), or YouTube hands out the first piece of its stream and then
answers 403, which happened to about every fourth song when measured (2026-12-22).
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any

from .spotify import is_spotify

# without the '-' ones yt-dlp would ask other players for a video made for children, and be content with
# the fewer qualities those know
QUICK = {'youtube': {'player_client': ['visionos', '-ios_producer', '-web_embedded']}}
_YOUTUBE = re.compile(r'(?:(?:https?:)?//)?(?:[\w-]+\.)*(?:youtube(?:-nocookie)?\.com|youtu\.be)(?::\d+)?/', re.I)
_CHANNEL = re.compile(r'((?:https?://)?(?:[\w-]+\.)*youtube\.com/(?:@|c/|user/|channel/)[^/?#\s]+)(?:/featured)?/?(?:[?#]\S*)?', re.I)
NO_VIDEOS = 'does not have a videos tab'
QUICK_PIECE_RETRIES = 0      # a refused piece stays refused (98 retries, none of them helped): on to the complete way
QUICK_MARK = '_blokimusic_quick'         # in an analysis made in the quick way; yt-dlp drops '_' keys


def sound_from_youtube(url: str) -> bool:
    """YouTube's own links, and Spotify's: their sound comes from there (US-67)."""
    return bool(_YOUTUBE.match(url.strip())) or is_spotify(url)


def channel_videos(url: str) -> str | None:
    """The videos of a channel when `url` is the channel itself (US-76): yt-dlp would look through its live videos and
    Shorts too, and give a list of three lists."""
    m = _CHANNEL.fullmatch(url.strip())
    return f'{m[1]}/videos' if m else None


def lookup_failed(exc: BaseException) -> bool:
    """True when YouTube did not tell where the streams are (and not the download itself went wrong)."""
    seen = 0
    e: BaseException | None = exc
    while e is not None and seen < 5:
        if '[youtube' in str(e).lower():
            return True
        e, seen = e.__cause__ or e.__context__, seen + 1
    return False


def starts_in(info: dict[str, Any]) -> float:
    """How many seconds YouTube still makes the streams of this analysis wait (until its ad could be skipped)."""
    return max([f.get('available_at') or 0 for f in info.get('formats') or []], default=0) - time.time()


class QuickLookup:
    """Decides whether the quick way is tried. Now and then it fails, that is all right; when it fails more
    often than not, every video goes the complete way at once, until the program starts again."""

    GIVE_UP = 4

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._misses = 0

    def wanted(self, url: str, cookies_browser: str | None = None) -> bool:
        """Not with cookies: the quick player cannot sign in."""
        with self._lock:
            return sound_from_youtube(url) and not cookies_browser and self._misses < self.GIVE_UP

    def learn(self, quick: bool, info: dict[str, Any] | None, cookies_browser: str | None = None) -> None:
        """`info`: what was found in the end, `quick`: in which way."""
        if not cookies_browser and (info or {}).get('extractor_key') == 'Youtube':
            with self._lock:
                self._misses = max(0, self._misses - 1) if quick else self._misses + 1

    @staticmethod
    def args(quick: bool) -> dict[str, Any]:
        return dict(QUICK) if quick else {}
