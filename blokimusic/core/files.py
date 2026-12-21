"""File names in the download folder: never overwrite, never skip because a name is taken (US-44)."""
from __future__ import annotations

import os
import shutil
from collections.abc import Iterable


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


def move_into_place(media: str, siblings: list[str], target: str) -> tuple[str, list[str]]:
    """Moves `media` (and the files that belong to it) to `target`, or to the first free numbered name.

    Nothing that already exists is overwritten: the media's new name is claimed with an exclusive create
    first, so two downloads finishing at the same moment cannot pick the same name.
    Returns the final media path and the final sibling paths.
    """
    os.makedirs(os.path.dirname(target), exist_ok=True)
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
        os.replace(media, final)
    except OSError:
        # another drive (should not happen: the staging folder sits inside the download folder)
        shutil.move(media, final)
    for src, dst in zip(siblings, moved):
        try:
            os.replace(src, dst)
        except OSError:
            shutil.move(src, dst)
    return final, moved
