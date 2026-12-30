"""The playlists that were downloaded, so that next time only their new items have to be (US-71).

lists.json, next to the history, says of each list which of its items are here and which the user did not
want. New is what is in neither: it was put into the list since then, or could not be downloaded. Whether the
files are still there does not matter, somebody who deleted a song does not want it back. Music and video are
remembered apart. Clearing the history leaves this alone.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, fields, replace

from .errors import BlokiMusicError
from .lang import tr
from .models import DownloadRequest, ListSeen, MediaInfo, Mode
from .presets import AUDIO_FORMATS, VIDEO_FORMATS
from .settings import Settings, _atomic_write, _patiently, config_dir


@dataclass
class KnownList:
    """One row of the Listák page."""
    key: str
    title: str
    site: str
    folder: str                     # where its files are
    count: int                      # items that were downloaded
    time: float
    request: DownloadRequest        # how it was downloaded the last time, without the picked items


class KnownLists:
    """Like History, it reads the file before every use: a second window may have written it."""

    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(config_dir(), 'lists.json')

    def _load(self) -> list[dict]:
        def read():
            with open(self.path, encoding='utf-8') as f:
                return json.load(f)
        try:
            there = _patiently(read)
        except (OSError, ValueError):
            return []
        return [x for x in there if _is_sound(x)] if isinstance(there, list) else []

    def remember(self, seen: ListSeen, req: DownloadRequest, site: str = '', folder: str = '') -> None:
        """A list was downloaded, or some items of it."""
        lists = self._load()
        old = next((x for x in lists if x['key'] == seen.key and x['request']['mode'] == req.mode.value), None)
        if old:
            lists.remove(old)
        have = dict.fromkeys([*(old['have'] if old else []), *seen.have])
        passed = dict.fromkeys(k for k in [*(old['passed'] if old else []), *seen.passed] if k not in have)
        lists.insert(0, {'key': seen.key, 'title': seen.title, 'site': site, 'folder': folder, 'time': time.time(),
                         'have': list(have), 'passed': list(passed), 'request': asdict(replace(req, playlist_items=None))})
        try:
            _patiently(lambda: _atomic_write(self.path, lists))
        except OSError:                          # a full disk is no reason to stop; the items count as new then
            pass

    def _find(self, info: MediaInfo, mode: Mode) -> dict | None:
        return next((x for x in self._load() if x['key'] == info.list_key and x['request']['mode'] == mode.value), None)

    def have(self, info: MediaInfo, mode: Mode) -> list[int]:
        """The positions of the items that were downloaded already."""
        known = set((self._find(info, mode) or {'have': []})['have'])
        return [e.index for e in info.entries if e.key in known]

    def new(self, info: MediaInfo, mode: Mode) -> list[int] | None:
        """The positions of the new items; None = this list was not downloaded yet."""
        if not (known := self._find(info, mode)):
            return None
        seen = {*known['have'], *known['passed']}
        return [e.index for e in info.entries if e.key not in seen]

    def all(self) -> list[KnownList]:
        """The one that was downloaded the last is the first."""
        names = {f.name for f in fields(DownloadRequest)}
        return [KnownList(x['key'], str(x.get('title') or x['request']['url']), str(x.get('site') or ''),
                          str(x.get('folder') or ''), len(x['have']), x.get('time', 0),
                          DownloadRequest(**{k: v for k, v in x['request'].items() if k in names} | {'mode': Mode(x['request']['mode'])}))
                for x in self._load()]

    def look(self, known: KnownList, fetch, s: Settings) -> tuple[MediaInfo, DownloadRequest | None]:
        """Asks the site what is in the list now (`fetch`: Engine.fetch_info): the list, and the download of its new
        items when there are any."""
        info = fetch(known.request.url, cookies_browser=s.cookies_browser or None)
        new = self.new(info, known.request.mode)
        if new is None:
            raise BlokiMusicError(tr('Ezen a linken már nem ugyanaz a lista van.'))
        return info, request_for(known.request, new, s) if new else None


def request_for(req: DownloadRequest, positions: list[int], s: Settings) -> DownloadRequest:
    """The same download again for these items; what belongs to the connection is as in the settings now."""
    return replace(req, playlist=True, playlist_items=positions, retries=s.retries,
                   concurrent_fragments=s.concurrent_fragments, cookies_browser=s.cookies_browser or None)


def _is_sound(x) -> bool:
    """A damaged entry is as if the list was never downloaded."""
    if not (isinstance(x, dict) and all(isinstance(x.get(k), list) for k in ('have', 'passed'))
            and isinstance(x.get('key'), str) and isinstance(x.get('time', 0), (int, float)) and isinstance(req := x.get('request'), dict)):
        return False
    return (isinstance(req.get('url'), str) and isinstance(req.get('output_dir'), str)
            and req.get('mode') in [m.value for m in Mode]
            and req.get('video_format') in VIDEO_FORMATS and req.get('audio_format') in AUDIO_FORMATS)
