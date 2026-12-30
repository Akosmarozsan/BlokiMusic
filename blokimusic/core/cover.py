"""The cover picture.

Black bars around it (US-48, B12): sites put a picture into a frame of another shape and fill the rest with black: YouTube's smaller pictures are
4:3 with bars above and below a 16:9 video, and a square album cover gets bars at its sides. Cut to a
square, those bars would stay. A dark cover is not mistaken for them: a picture in a frame has straight,
bright edges on opposite sides.

BlokiCover (US-75): what an address calls a picture may be anything, a GIF, a dot that only counts the visitors,
or an error page. FFmpeg puts none of these into a video, and then the finished video was lost with them.
"""
from __future__ import annotations

import os

from PIL import Image
from yt_dlp.globals import postprocessors
from yt_dlp.postprocessor.common import PostProcessor

from .log import log
from .presets import COVER_PP_KEY

_BLACK = 28            # 0-255: JPEG leaves a black bar a little grey
_LINE = 5              # 0-255: a line with this share of brighter dots (2%) is still a bar
_EDGE = 0.5            # share of the picture's width that is bright where it begins
_SMALLEST = 16         # dots: less is no picture


def _lines(bright: Image.Image, rows: bool) -> bytes:
    """The share of bright dots (0-255) in each row or column."""
    w, h = bright.size
    return bright.resize((1, h) if rows else (w, 1), Image.BOX).tobytes()


def _ends(lines: bytes) -> tuple[int, int] | None:
    """The first and the last line with something on it."""
    on = [i for i, v in enumerate(lines) if v > _LINE]
    return (on[0], on[-1]) if on else None


def _bar(lines: bytes, across: bytes) -> int:
    """Thickness of two equal bars before and after the picture; 0 = no bars. `across`: the lines of the
    other direction, they tell how wide the picture is."""
    ends, sides = _ends(lines), _ends(across)
    if not ends or not sides:
        return 0
    first, last = ends
    bar, n = min(first, len(lines) - 1 - last), len(lines)
    if not bar or n - 2 * bar < n / 5:
        return 0
    near = 2 + n // 200                                        # the edge itself is blurred
    share = max(lines[first:first + near] + lines[last + 1 - near:last + 1]) / 255
    wide = (sides[1] + 1 - sides[0]) / len(across)
    return bar + 1 + n // 400 if share >= _EDGE * wide else 0


def trim_bars(img: Image.Image) -> Image.Image:
    w, h = img.size
    if abs(w - h) <= max(w, h) * 0.02:
        return img                                             # already a square cover: its own design
    if abs(w * 3 - h * 4) <= h * 0.08:                         # 4:3 with a 16:9 video in it
        ends = _ends(_lines(_bright(img), rows=True))
        if ends and min(ends[0], h - 1 - ends[1]) >= h / 8 - 2:
            cut = round(h / 8) + 1
            img = img.crop((0, cut, w, h - cut))
    for rows in (True, False):
        bright = _bright(img)
        bar = _bar(_lines(bright, rows), _lines(bright, not rows))
        if bar:
            w, h = img.size
            img = img.crop((0, bar, w, h - bar) if rows else (bar, 0, w - bar, h))
    return img


def _bright(img: Image.Image) -> Image.Image:
    return img.convert('L').point(lambda v: 255 if v > _BLACK else 0)


def _as_jpg(path: str) -> str:
    """The same picture as a real .jpg file; raises when it is not a picture."""
    jpg = os.path.splitext(path)[0] + '.jpg'
    with Image.open(path) as img:
        if min(img.size) < _SMALLEST:
            raise ValueError(f'{img.width}x{img.height}')
        made = None if img.format == 'JPEG' else img.convert('RGB')
    if made:
        made.save(jpg, 'JPEG', quality=92)
    elif path != jpg:
        os.replace(path, jpg)
    return jpg


class BlokiCoverPP(PostProcessor):
    """Runs before the download of the media, right after yt-dlp has written the picture."""

    def run(self, info):
        moves = info.get('__files_to_move') or {}
        for t in info.get('thumbnails') or []:
            path = t.get('filepath')
            if not path:
                continue
            final = moves.pop(path, None)
            try:
                t['filepath'] = _as_jpg(path)
                if final:
                    moves[t['filepath']] = os.path.splitext(final)[0] + '.jpg'
            except Exception as e:
                log.info('A borító nem használható: %s: %s', type(e).__name__, e)
                del t['filepath']
            if path != t.get('filepath') and os.path.exists(path):
                os.remove(path)
        return [], info


postprocessors.value.setdefault(COVER_PP_KEY + 'PP', BlokiCoverPP)
