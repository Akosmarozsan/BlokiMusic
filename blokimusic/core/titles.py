"""The name of a song without what the uploader wrote around it (US-48).

'Cartoon, Jéja - On & On (feat. Daniel Levi) | Electronic Pop | NCS - Copyright Free Music' is the song
'On & On (feat. Daniel Levi)' by 'Cartoon, Jéja'. What tells one recording from another stays: live,
remix, remastered, acoustic...
"""
from __future__ import annotations

import re

from .text import fold, plain_commas

# words about the upload, not the song; a part made only of these (and at least one of _ABOUT) goes
_ABOUT = frozenset('''official video audio lyric lyrics visualizer visualiser hd hq uhd 4k 8k 720p 1080p 1440p 2160p
    clip videoclip videoklip klip mv m/v hivatalos dalszoveg dalszoveggel ncs nocopyrightsounds copyright
    download'''.split())
_WITH = frozenset('music free no release released sounds with full new original only zenei'.split())
_YEAR = re.compile(r'(?:19|20)\d\d')
_BRACKETS = re.compile(r'\s*[(\[【]([^()\[\]【】]*)[)\]】]\s*')
_DASH = re.compile(r'\s+[-–—]\s+')
_LINE = re.compile(r'\s+[|｜¦]+\s*|\s*[|｜¦]+\s+')      # 'A | B', but not 'AC|DC'
_OFFICIAL = re.compile(r'\s(?=(?:official|hivatalos)\s)', re.I)
_VERSION = re.compile(r'\b(?:live|acoustic|unplugged|session|remix|cover|version|instrumental|karaoke|'
                      r'elo|elobol|akusztikus|koncert|feldolgozas)\b')
_SPLIT = re.compile(r'^\s*(?P<artist>.+?)\s+[-–—]\s+(?P<title>.+?)\s*$')
_BETWEEN_NAMES = re.compile(r'\s*[,;&+/]\s*|\s+(?:x|vs\.?|and|es|feat\.?|ft\.?|featuring|with)\s+')


def _about_upload(part: str) -> bool:
    words = re.findall(r'[\w/]+', fold(part))
    return any(w in _ABOUT for w in words) and all(
        w in _ABOUT or w in _WITH or _YEAR.fullmatch(w) for w in words)


def _main_part(title: str) -> str:
    """The song's part of 'Song | Genre | Label'."""
    parts = [p.strip() for p in _LINE.split(title) if p.strip()]
    kept = [p for p in parts if not _about_upload(p)]
    if len(parts) < 2 or not kept:
        return title
    main = next((p for p in kept if _DASH.search(p)), kept[0])
    rest = [p for p in kept if p is not main]
    versions = [p for p in rest if _VERSION.search(fold(p))]
    # nothing says that the other parts are only about the upload: they may be the title itself
    if len(kept) == len(parts) and not _DASH.search(main) and len(versions) < len(rest):
        return title
    return ' '.join([main, *(f'({p})' for p in versions)])


def clean_title(title: str) -> str:
    text = _BRACKETS.sub(lambda m: ' ' if _about_upload(m[1]) else m[0], title or '')
    text = _main_part(' '.join(text.split()))
    while (cuts := list(_DASH.finditer(text))) and _about_upload(text[cuts[-1].end():]):
        text = text[:cuts[-1].start()]
    cut = _OFFICIAL.search(text)
    if cut and _about_upload(text[cut.end():]):
        text = text[:cut.start()]
    return text.strip() or (title or '').strip()


def split_artist_title(title: str) -> tuple[str, str] | None:
    """'Artist - Title (Official Video)' -> ('Artist', 'Title'); None if no separator."""
    m = _SPLIT.match(clean_title(title))
    return (plain_commas(m['artist']), m['title']) if m else None


def _names(text: str) -> set[str]:
    return {n for n in _BETWEEN_NAMES.split(fold(text)) if n}


def without_artist(title: str, artist: str) -> tuple[str, str]:
    """(artist, title) when the site names the artist, and the title may begin with the name too."""
    known = _names(artist)
    if m := _SPLIT.match(title):
        named = _names(m['artist'])
        if named and named <= known:
            return artist, m['title']
        if known and known < named:              # the title knows more of them
            return plain_commas(m['artist']), m['title']
    parts = _LINE.split(title)
    if len(parts) > 1 and known:
        rest = [p for p in parts if _names(p) != known]
        if rest and len(rest) < len(parts):
            return artist, ' | '.join(rest)
    return artist, title
