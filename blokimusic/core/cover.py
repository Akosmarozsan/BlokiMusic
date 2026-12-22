"""Black bars around a cover (US-48, B12).

Sites put a picture into a frame of another shape and fill the rest with black: YouTube's smaller pictures are
4:3 with bars above and below a 16:9 video, and a square album cover gets bars at its sides. Cut to a
square, those bars would stay. A dark cover is not mistaken for them: a picture in a frame has straight,
bright edges on opposite sides.
"""
from __future__ import annotations

from PIL import Image

_BLACK = 28            # 0-255: JPEG leaves a black bar a little grey
_LINE = 5              # 0-255: a line with this share of brighter dots (2%) is still a bar
_EDGE = 0.5            # share of the picture's width that is bright where it begins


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
