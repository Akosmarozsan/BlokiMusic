"""How many downloads run at once: as many as still make it faster (US-64).

What is best differs from line to line and from site to site, so it is tried out. While something is waiting,
two more may start every few seconds; if everything together does not come clearly faster then, those two were
too many, and there is no new attempt for a minute. When a site refuses or drops several downloads one after
the other, half as many go on, and it takes minutes to get back. The numbers in the settings are the beginning.
YouTube has a limit of its own; when it takes the program for a robot, only one goes on from there.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

TOP = 16                # downloads at once, whatever happens
YOUTUBE = 8             # of these from YouTube: it takes more for a robot, and then gives nothing for hours
CONNECTIONS = 32        # all the rows together

STEP = 2
SETTLE = 3.0            # s after a step before it is measured: the new ones have to get going
LOOK = 5.0              # s: that long it is measured
BETTER = 1.08           # a step must bring 8% more
REST = 60.0             # s after a step that did not help
CALM = 30.0             # s without trouble before two more may start again
REMEMBER = 600.0        # s: so long it stays below the number that led to trouble
TOGETHER = 20.0         # s: two downloads in trouble within this time: there are too many. One alone may be its own fault
DEAF = 5.0              # s after going back: those that had begun before may still fail


class Pace:
    """`rows`, `items`: the numbers in the settings (rows of the queue, items of one list)."""

    def __init__(self, rows: int, items: int, clock: Callable[[], float] = time.monotonic):
        self._clock, self._lock = clock, threading.Lock()
        self._base = rows, items
        self._level = 0                          # so many more than in the settings; below 0: fewer
        self._bytes = 0
        self._begun: tuple[float, int] | None = None     # when this measurement began, and the bytes until then
        self._before: float | None = None        # bytes/s before the last step, while that is on trial
        self._rest = 0.0                         # no step before this moment
        self._trouble: tuple[float, object] | None = None        # the last one, and whose it was
        self._deaf = 0.0
        self._ceiling, self._ceiling_until = TOP, 0.0
        self._robot: float | None = None         # when YouTube last took the program for one

    @property
    def level(self) -> int:
        return self._level

    @property
    def rows(self) -> int:
        return max(1, min(TOP, self._base[0] + self._level))

    @property
    def items(self) -> int:
        return max(1, min(TOP, self._base[1] + self._level))

    @property
    def youtube(self) -> int:
        """So many may run from YouTube; more than YOUTUBE only by the user's choice."""
        most = max(YOUTUBE, *self._base)
        if self._robot is None:
            return most
        rested = self._clock() - self._robot - REMEMBER
        return 1 if rested < 0 else min(most, 1 + STEP * (1 + int(rested // CALM)))

    def arrived(self, count: int) -> None:
        """`count` bytes came, for any download."""
        with self._lock:
            self._bytes += count

    def idle(self) -> None:
        """Nothing is running: the next downloads may be of another kind, so it begins again."""
        with self._lock:
            self._level = min(0, self._level)
            self._begun = self._before = None

    def trouble(self, running: int, whose: object = None, robot: bool = False) -> bool:
        """A site refused or dropped the download `whose` while `running` of them were going on; `robot`: it is
        YouTube, and it takes the program for one. The other sites go on as before then. True = fewer now."""
        with self._lock:
            now = self._clock()
            if robot:
                self._robot = now
                return True
            if now < self._deaf:
                return False
            last, self._trouble = self._trouble, (now, whose)
            self._begun = self._before = None
            self._rest = max(self._rest, now + CALM)
            if last is None or last[1] == whose or now - last[0] > TOGETHER:
                return False
            self._ceiling, self._ceiling_until = self._level - 1, now + REMEMBER
            self._level = max(1 - max(self._base), self._level - max(1, running // 2))
            self._trouble, self._deaf = None, now + DEAF
            return True

    def tick(self, more: bool) -> bool:
        """Called every second. `more`: something is waiting that could start with a higher number.
        True = the numbers have changed."""
        with self._lock:
            now = self._clock()
            if not more:                         # then what comes now says nothing about the number
                self._begun = self._before = None
                return False
            if now < self._rest:
                return False
            if self._level < 0:
                self._level = min(0, self._level + STEP)
                self._rest = now + CALM
                return True
            if self._begun is None:
                self._begun = now, self._bytes
                return False
            since, count = self._begun
            if now - since < LOOK:
                return False
            speed = (self._bytes - count) / (now - since)
            self._begun = None
            if self._before is not None and speed < self._before * BETTER:
                self._level -= STEP
                self._before = None
                self._rest = now + REST
                return True
            self._before = None
            ceiling = self._ceiling if now < self._ceiling_until else TOP
            if self._level + STEP > ceiling or min(self._base) + self._level + STEP > TOP:
                return False
            self._before = speed
            self._level += STEP
            self._rest = now + SETTLE
            return True
