"""Parallel download of a playlist's items (US-51). The Engine gives the pieces, this module the order."""
from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Container
from dataclasses import dataclass
from typing import Any

from yt_dlp.utils import unsmuggle_url

from .models import LeftOut, ListSeen, Progress, Status

ProgressCb = Callable[[Progress], None]


@dataclass
class Item:
    index: int              # 1-based position in the whole list (the number in the file name)
    order: int              # 1-based position among the chosen items
    entry: dict[str, Any]

    @property
    def title(self) -> str:
        return str(self.entry.get('title') or self.entry.get('id') or f'{self.index}. elem')

    def left_out(self, why: str) -> LeftOut:
        names = ', '.join(self.entry.get('artists') or [])            # a Spotify title is the title alone
        url = unsmuggle_url(str(self.entry.get('webpage_url') or self.entry.get('url') or ''))[0]
        return LeftOut(f'{names} – {self.title}' if names else self.title, why, self.index,
                       url if url.startswith(('http://', 'https://')) else '')


def is_playlist(info: dict[str, Any] | None) -> bool:
    return bool(info) and info.get('_type') in ('playlist', 'multi_video')


def one_list(info: dict[str, Any]) -> dict[str, Any]:
    """A list of lists (a YouTube channel that has only live videos and Shorts) as one."""
    entries = info.get('entries') or []
    if not any(map(is_playlist, entries)):
        return info
    entries = [item for e in entries for item in (e.get('entries') or [] if is_playlist(e) else [e])]
    return {k: v for k, v in info.items() if k != 'requested_entries'} | {'entries': entries, 'playlist_count': len(entries)}


def list_key(info: dict[str, Any]) -> str:
    return f'{info.get("extractor_key") or ""}:{info.get("id") or info.get("webpage_url") or ""}'


def item_key(entry: dict[str, Any]) -> str:
    """Its place in the list may change, this does not."""
    return str(entry.get('id') or entry.get('url') or '')


def what_was_seen(info: dict[str, Any], items: list[Item], finished: Container[int]) -> ListSeen:
    """US-71: `items` were asked for, the ones at the `finished` positions are here."""
    chosen = {item_key(i.entry) for i in items}
    return ListSeen(list_key(info), str(info.get('title') or ''),
                    [item_key(i.entry) for i in items if i.index in finished],
                    [key for e in info.get('entries') or [] if e and (key := item_key(e)) not in chosen])


def playlist_items(info: dict[str, Any], wanted: list[int] | None = None) -> list[Item]:
    """The items of an analysed playlist, only the `wanted` positions when given."""
    entries = list(info.get('entries') or [])
    positions = info.get('requested_entries') or range(1, len(entries) + 1)
    pairs = [(i, e) for i, e in zip(positions, entries) if e and (not wanted or i in set(wanted))]
    return [Item(i, n, e) for n, (i, e) in enumerate(pairs, start=1)]


def playlist_fields(info: dict[str, Any], item: Item, total: int) -> dict[str, Any]:
    """What yt-dlp tells an item about its playlist: file name, album tag and track number use it."""
    return {
        'playlist': info.get('title') or info.get('id'),
        'playlist_id': info.get('id'),
        'playlist_title': info.get('title'),
        'playlist_uploader': info.get('uploader'),
        'playlist_uploader_id': info.get('uploader_id'),
        'playlist_channel': info.get('channel'),
        'playlist_channel_id': info.get('channel_id'),
        'playlist_webpage_url': info.get('webpage_url'),
        'playlist_count': info.get('playlist_count'),
        'playlist_index': item.index,
        'playlist_autonumber': item.order,
        'n_entries': total,
    }


class ListProgress:
    """Adds up the progress of the items that download side by side into one row. `percents` says how far
    each unfinished item is; it outlives a pause, so the row does not step back when it continues."""

    def __init__(self, total: int, done: int, retry: int, emit: ProgressCb, percents: dict[int, float]):
        self.total, self.retry, self._emit, self._percents = max(1, total), retry, emit, percents
        self._lock = threading.Lock()
        self._active: dict[int, Progress] = {}
        self._done = done
        self._failed: set[int] = set()
        self._order = done                       # the furthest item started, "4/12"
        self._start = (time.monotonic(), self._percent())

    def item(self, order: int, p: Progress) -> None:
        with self._lock:
            # a video's sound starts from 0% again: do not step back
            p.percent = max(p.percent, self._percents.get(order, 0.0))
            if order not in self._failed:
                self._percents[order] = p.percent
            self._active[order] = p
            self._order = max(self._order, order)
            out = self._sum()
        self._emit(out)

    def finished(self, order: int, ok: bool = True) -> None:
        with self._lock:
            self._active.pop(order, None)
            self._percents.pop(order, None)
            if order not in self._failed:        # else it is done already, this was its second chance
                self._done += 1
            if ok:
                self._failed.discard(order)
            else:
                self._failed.add(order)
            out = self._sum()
        self._emit(out)

    def dropped(self, order: int) -> None:
        with self._lock:
            self._active.pop(order, None)

    def _percent(self) -> float:
        return min(100.0, (100.0 * self._done + sum(self._percents.values())) / self.total)

    def _sum(self) -> Progress:
        parts, percent = list(self._active.values()), self._percent()
        loading = [p for p in parts if p.status is Status.DOWNLOADING]
        t0, p0 = self._start
        spent, gained = time.monotonic() - t0, percent - p0
        eta = int(spent * (100.0 - percent) / gained) if gained >= 1 and spent > 1 else None
        return Progress(Status.DOWNLOADING if loading or not parts else Status.PROCESSING, percent,
                        sum(p.speed or 0 for p in loading) or None, eta,
                        playlist_index=self._order, playlist_count=self.total, playlist_done=self._done,
                        playlist_active=len(parts), playlist_failed=len(self._failed), retry=self.retry,
                        source=next((p.source for p in parts if p.source), None))


def run_items(items: list[Item], worker: Callable[[Callable[[], Item | None]], None], slots=None,
              stop: Callable[[], bool] = lambda: False) -> None:
    """Runs `worker(next_item)` in one thread, and in more while `slots` lends free places.

    A worker calls next_item() until it gives None. Every worker but the last one gives a place back
    when it ends (the first place is the playlist's own). Returns when all workers ended; the first
    unexpected error of a worker is raised here.
    """
    todo = deque(items)
    changed = threading.Condition()
    running = leaving = 0
    errors: list[BaseException] = []

    def next_item() -> Item | None:
        nonlocal leaving
        with changed:
            if not todo or stop() or errors:
                return None
            if slots and running - leaving > 1 and slots.wanted():
                leaving += 1                     # somebody waits in the queue: one worker makes room
                return None
            changed.notify_all()                 # taken: the next worker may come
            return todo.popleft()

    def work() -> None:
        nonlocal running, leaving
        try:
            worker(next_item)
        except BaseException as e:
            errors.append(e)
        with changed:
            running -= 1
            leaving = max(0, leaving - 1)
            others = running > 0
            changed.notify_all()
        if others:
            slots.give_back()

    def start() -> None:
        nonlocal running
        running += 1
        threading.Thread(target=work, daemon=True, name='blokimusic-item').start()

    with changed:
        start()
        while running:
            while slots and running and todo and not stop() and not errors and slots.borrow():
                start()
                changed.wait(0.3)                # let it take its item before asking for more
            changed.wait(0.3)
    if errors:
        raise errors[0]
