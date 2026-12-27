"""File names in the download folder: never overwrite, never skip because a name is taken (US-44).

When the work was done on another drive (US-63), the finished file is copied over here: under a name of its
own first, so nobody takes half a video for a whole one, and one file at a time for each drive. A hard disk
that writes two files at once spends its time moving the head, and a USB stick is not faster either.
"""
from __future__ import annotations

import errno
import os
import shutil
import threading
from collections.abc import Callable, Iterable

BLOCK = 4 << 20             # bytes read and written at once
SYNC_EVERY = 16 << 20       # bytes between two flushes: else Windows takes a whole video into memory within a
                            # second, the row shows 100%, and then nothing moves and nothing can be stopped

_drives: dict[int, threading.Lock] = {}
_drives_lock = threading.Lock()


def _numbered(path: str, n: int) -> str:
    stem, ext = os.path.splitext(path)
    return path if n < 2 else f'{stem} ({n}){ext}'


def unique_path(path: str, taken: Iterable[str] = ()) -> str:
    """`path` if it is free, else 'Name (2).ext', 'Name (3).ext' … (names in `taken` count as used)."""
    taken = set(taken)
    n = 1
    while True:
        candidate = _numbered(path, n)
        if candidate not in taken and not os.path.lexists(candidate):
            return candidate
        n += 1


def renamed_sibling(old_media: str, new_media: str, sibling: str) -> str:
    """Where a file that belongs to a media file goes when the media moves and maybe gets a number.

    'Cím.hu.srt' next to 'Cím.mp4' becomes 'Cím (2).hu.srt' next to 'Cím (2).mp4'; a file whose name
    does not start with the media's name keeps its name.
    """
    old_stem = os.path.splitext(os.path.basename(old_media))[0]
    new_stem = os.path.splitext(os.path.basename(new_media))[0]
    name = os.path.basename(sibling)
    if name.startswith(old_stem + '.'):
        name = new_stem + name[len(old_stem):]
    return os.path.join(os.path.dirname(new_media), name)


def drive_of(folder: str) -> int:
    """A number for the drive a folder is on."""
    return os.stat(folder).st_dev


def _nothing(*_) -> None:
    pass


def carry(src: str, dst: str, check: Callable[[], None] = _nothing,
          on_bytes: Callable[[int, int], None] = _nothing) -> None:
    """Copies `src` to `dst` on another drive. `check` is called often and may raise to stop it; the next call
    then goes on where this one stopped. When it returns, the file really is on the drive, so a USB stick can
    be pulled out."""
    with _drives_lock:
        turn = _drives.setdefault(drive_of(os.path.dirname(dst)), threading.Lock())
    while not turn.acquire(timeout=0.2):         # another file is on its way to the same drive
        check()
    try:
        size = os.path.getsize(src)
        done = os.path.getsize(dst) if os.path.exists(dst) else 0
        if done > size:
            done = 0
        if shutil.disk_usage(os.path.dirname(dst)).free < size - done:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), dst)
        with open(src, 'rb', buffering=0) as f, open(dst, 'r+b' if done else 'wb', buffering=0) as g:
            f.seek(done)
            g.seek(done)
            waiting = 0
            while True:
                check()
                block = f.read(BLOCK)
                left = memoryview(block)
                while left:                      # an unbuffered write may take less than it was given
                    left = left[g.write(left):]
                done += len(block)
                waiting += len(block)
                if waiting >= SYNC_EVERY or not block:
                    os.fsync(g.fileno())
                    waiting = 0
                    on_bytes(done, size)
                if not block:
                    break
        try:
            shutil.copystat(src, dst)
        except OSError:                          # not every file system keeps the date
            pass
    finally:
        turn.release()


def move_into_place(media: str, siblings: list[str], target: str, half: str = '',
                    check: Callable[[], None] = _nothing,
                    on_bytes: Callable[[int, int], None] = _nothing) -> tuple[str, list[str]]:
    """Moves `media` (and the files that belong to it) to `target`, or to the first free numbered name.

    Nothing that already exists is overwritten: the media's new name is claimed with an exclusive create
    first, so two downloads finishing at the same moment cannot pick the same name.
    `half`: the name on the target's drive for a file that has to be copied there (carry); `check` and
    `on_bytes` are for that too.
    Returns the final media path and the final sibling paths.
    """
    os.makedirs(os.path.dirname(target), exist_ok=True)
    far = bool(half) and drive_of(os.path.dirname(media)) != drive_of(os.path.dirname(target))
    if far:
        carry(media, half, check, on_bytes)
    n = 1
    while True:
        final = _numbered(target, n)
        moved = [renamed_sibling(media, final, s) for s in siblings]
        if not any(os.path.lexists(p) for p in moved):
            try:
                os.close(os.open(final, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except FileExistsError:
                pass
        n += 1
    try:
        os.replace(half if far else media, final)
    except OSError:
        if far:
            os.remove(final)                     # the empty one that kept the name
            raise
        # another drive, although nobody said so
        shutil.move(media, final)
    if far:
        try:
            os.remove(media)
        except OSError:                          # it goes with its temp folder
            pass
    for src, dst in zip(siblings, moved):
        try:
            os.replace(src, dst)
        except OSError:
            shutil.move(src, dst)
    return final, moved
