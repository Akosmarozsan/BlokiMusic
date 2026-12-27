"""The name of a song without what the uploader wrote around it (US-48).

'Cartoon, Jéja - On & On (feat. Daniel Levi) | Electronic Pop | NCS - Copyright Free Music' is the song
'On & On (feat. Daniel Levi)' by 'Cartoon, Jéja'. What tells one recording from another stays: live,
remix, remastered, acoustic...
"""
from __future__ import annotations

import re
from itertools import accumulate

from .text import fold, plain_commas

# words about the upload, not the song; a part made only of these (and at least one of _ABOUT) goes
_ABOUT = frozenset('''official video audio lyric lyrics visualizer visualiser hd hq uhd 4k 8k 720p 1080p 1440p 2160p
    clip videoclip videoklip klip mv m/v hivatalos dalszoveg dalszoveggel ncs nocopyrightsounds copyright
    download dvd visual visuals'''.split())
_WITH = frozenset('music free no release released sounds with full new original only zenei'.split())
_YEAR = re.compile(r'(?:19|20)\d\d')
_DATE = re.compile(r'(?:19|20)\d\d\W+\d\d?\W+\d\d?\W*')
_OPEN, _CLOSE = '([【', ')]】'
_BRACKETS = re.compile(r'\s*[(\[【]([^()\[\]【】]*)[)\]】]\s*')
_DASH = re.compile(r'\s+[-–—]\s+|\s+[–—](?=\S)')
_LINE = re.compile(r'\s+(?:[|｜¦]+|//)\s*|\s*(?:[|｜¦]+|//)\s+')      # 'A | B', but not 'AC|DC'
_UPLOAD = re.compile(r'\s*[|｜¦/]+\s+|\s+[-–—]\s+|\s+(?=(?:official|hivatalos)\s)', re.I)   # where that part may begin
_VERSION = re.compile(r'\b(?:live|acoustic|unplugged|session|remix|cover|version|instrumental|karaoke|'
                      r'elo|elobol|akusztikus|koncert|feldolgozas)\b')
_BETWEEN_NAMES = re.compile(r'\s*[,;&+/]\s*|\s+(?:x|vs\.?|and|es|feat\.?|ft\.?|featuring|with)\s+')
_COLON = re.compile(r'\s*:\s+')
_NOT_A_NAME = re.compile(r'\s*-\s*topic$|\s*vevo$|\s+(?:official|hivatalos)$', re.I)       # at the end of a channel's name
_IN_CHANNELS = re.compile(r'official|hivatalos|vevo|zenekar')


def _words(part: str) -> list[str]:
    return re.findall(r'm/v|\w+', fold(part))


def _about_upload(part: str) -> bool:
    words = _words(part)
    return any(w in _ABOUT for w in words) and all(
        w in _ABOUT or w in _WITH or _YEAR.fullmatch(w) for w in words)


def _outside(pattern: re.Pattern, text: str) -> list[re.Match]:
    """The matches that are not in a bracket: cutting there would leave half of a pair."""
    depth = [0, *accumulate((c in _OPEN) - (c in _CLOSE) for c in text)]
    return [m for m in pattern.finditer(text) if depth[m.start()] <= max(0, depth[-1])]


def _halves(text: str, at: re.Pattern = _DASH) -> tuple[str, str] | None:
    """'Artist - Song' -> ('Artist', 'Song'); a date in front of the dash is no artist."""
    if not (cuts := _outside(at, text)):
        return None
    before, after = text[:cuts[0].start()].strip(), text[cuts[0].end():].strip()
    return (before, after) if before and after and not _DATE.fullmatch(_LINE.split(before)[-1]) else None


def _without_upload(text: str) -> str:
    """'Song - Official Video' -> 'Song'"""
    end = keep = len(text)
    for m in reversed(_outside(_UPLOAD, text)):
        part = text[m.end():end]
        if _about_upload(part):
            keep = m.start()
        elif any(w not in _WITH and not _YEAR.fullmatch(w) for w in _words(part)):
            break
        end = m.start()
    return text[:keep]


def _in_brackets(m: re.Match) -> str:
    return ' ' if _about_upload(m[1]) else m[0].replace(m[1], _without_upload(m[1]))


def _main_part(title: str) -> str:
    """The song's part of 'Song | Genre | Label'."""
    cuts = _outside(_LINE, title)
    ends = [*(m.start() for m in cuts), len(title)]
    parts = [p for a, b in zip([0, *(m.end() for m in cuts)], ends) if (p := title[a:b].strip())]
    kept = [p for p in parts if not _about_upload(p)]
    if len(parts) < 2 or not kept:
        return title
    main = next((p for p in kept if _halves(p)), kept[0])
    rest = [p for p in kept if p is not main]
    versions = [p for p in rest if _VERSION.search(fold(p))]
    # nothing says that the other parts are only about the upload: they may be the title itself
    if len(kept) == len(parts) and not _halves(main) and len(versions) < len(rest):
        return title
    return ' '.join([main, *(f'({p})' for p in versions)])


def clean_title(title: str) -> str:
    text = ' '.join(_BRACKETS.sub(_in_brackets, title or '').split())
    return _without_upload(_main_part(text)).strip() or (title or '').strip()


def split_artist_title(title: str) -> tuple[str, str] | None:
    """'Artist - Title (Official Video)' -> ('Artist', 'Title'); None if no separator."""
    parts = _halves(clean_title(title))
    return (plain_commas(parts[0]), plain_commas(parts[1])) if parts else None


def name_parts(text: str) -> list[str]:
    return [re.sub(r'\W+', '', n) or n for n in _BETWEEN_NAMES.split(fold(text)) if n.strip()]


def channel_name(uploader: str) -> str:
    """'GABI OFFICIAL' -> 'GABI', 'Tyla - Topic' -> 'Tyla'"""
    return _NOT_A_NAME.sub('', uploader.strip()).strip() or uploader.strip()


def artist_and_title(title: str, uploader: str) -> tuple[str, str]:
    """When the site does not name the artist. The channel tells if the title has them the other way round:
    'The Emptiness Machine - Linkin Park' on Linkin Park's channel."""
    channel = {_IN_CHANNELS.sub('', n) for n in name_parts(channel_name(uploader))} - {''}
    parts = split_artist_title(title)
    if not parts:
        clean = plain_commas(clean_title(title))
        named = _halves(clean, _COLON)
        return named if named and set(name_parts(named[0])) == channel else (channel_name(uploader), clean)
    artist, song = parts
    if channel & set(name_parts(song)[:1]) and not channel & set(name_parts(artist)):
        return song, artist
    again = _halves(song)
    if again and set(name_parts(again[0])) == set(name_parts(artist)):
        song = again[1]
    return artist, song


def without_artist(title: str, artist: str) -> tuple[str, str]:
    """(artist, title) when the site names the artist, and the title may begin with the name too."""
    known = set(name_parts(artist))
    if parts := _halves(title):
        named = set(name_parts(parts[0]))
        if named and named <= known:
            return artist, parts[1]
        if known and known < named:              # the title knows more of them
            return plain_commas(parts[0]), parts[1]
    parts = _LINE.split(title)
    if len(parts) > 1 and known:
        rest = [p for p in parts if p.strip() and set(name_parts(p)) != known]
        if rest and len(rest) < len(parts):
            return artist, ' | '.join(rest)
    return artist, title
