"""What happens to each finished file: tags + cover for music (called by the Engine)."""
from __future__ import annotations

import glob
import os
from typing import Any

from .info import tags_from_info
from .models import DownloadRequest, Mode
from .tagger import prepare_cover, write_tags

_IMG_EXT = ('.jpg', '.jpeg', '.png', '.webp')


def find_cover_files(path: str, info: dict[str, Any]) -> list[str]:
    """Thumbnail files yt-dlp wrote for this media (it records them, plus a stem match as fallback)."""
    found: list[str] = []
    for t in info.get('thumbnails') or []:
        fp = t.get('filepath')
        if fp and os.path.isfile(fp) and fp not in found:
            found.append(fp)
    stem = os.path.splitext(path)[0]
    for ext in _IMG_EXT:
        for fp in glob.glob(glob.escape(stem) + ext):
            if fp not in found:
                found.append(fp)
    return found


def finish_file(path: str, info: dict[str, Any], req: DownloadRequest) -> None:
    """Engine on_file callback. Music: write all tags + cover, then keep or drop the image file."""
    covers = find_cover_files(path, info)
    if req.mode is not Mode.AUDIO:
        return
    cover_bytes = None
    if covers:
        try:
            cover_bytes = prepare_cover(covers[0], square=req.square_cover)
        except Exception:
            cover_bytes = None
    tags = tags_from_info(info, split=req.split_artist_title, overrides=req.tag_overrides)
    write_tags(path, tags, cover_bytes if req.embed_thumbnail else None)
    for c in covers:
        try:
            os.remove(c)
        except OSError:
            pass
    if req.save_cover_jpg and cover_bytes:
        with open(os.path.splitext(path)[0] + '.jpg', 'wb') as f:
            f.write(cover_bytes)
