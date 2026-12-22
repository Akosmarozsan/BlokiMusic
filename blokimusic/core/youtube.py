"""The quick YouTube lookup (US-57).

Before each download YouTube has to be asked where the video's streams are. yt-dlp asks in the name of two
players: one needs a JavaScript puzzle solved in deno for every single video, and that took most of the
time; the other ('visionos') offers the same qualities without a puzzle. So the second one is asked alone
first, and only when it does not know the video does yt-dlp ask in its usual, complete way.
"""
from __future__ import annotations

import threading
from typing import Any

QUICK = {'youtube': {'player_client': ['visionos']}}


def lookup_failed(exc: BaseException) -> bool:
    """True when YouTube did not tell where the streams are (and not the download itself went wrong)."""
    seen = 0
    e: BaseException | None = exc
    while e is not None and seen < 5:
        if '[youtube' in str(e).lower():
            return True
        e, seen = e.__cause__ or e.__context__, seen + 1
    return False


class QuickLookup:
    """Decides whether the quick way is tried. If YouTube stops answering it, a few videos show that,
    and from then on every video goes the complete way at once, until the program starts again."""

    GIVE_UP = 3

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._misses = 0

    def wanted(self, cookies_browser: str | None = None) -> bool:
        """Not with cookies: the quick player cannot sign in."""
        with self._lock:
            return not cookies_browser and self._misses < self.GIVE_UP

    def learn(self, quick: bool, info: dict[str, Any] | None, cookies_browser: str | None = None) -> None:
        """`info`: what was found in the end, `quick`: in which way."""
        if not cookies_browser and (info or {}).get('extractor_key') == 'Youtube':
            with self._lock:
                self._misses = 0 if quick else self._misses + 1

    @staticmethod
    def args(quick: bool) -> dict[str, Any]:
        return dict(QUICK) if quick else {}
