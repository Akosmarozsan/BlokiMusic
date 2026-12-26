"""Is a recording found on YouTube the one the user chose on Spotify? (US-67)

Another version of a song is worse than none: nobody notices it before listening. So a candidate has to pass
every test (title, artist, length), and only then does its score count against the others.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher

from .text import fold
from .titles import artist_and_title, channel_name, name_parts


@dataclass(frozen=True)
class Song:
    title: str
    artists: tuple[str, ...]
    duration: float | None = None
    album: str = ''
    explicit: bool | None = None


@dataclass(frozen=True)
class Candidate:
    id: str
    title: str
    artists: tuple[str, ...] = ()
    duration: float | None = None
    album: str = ''
    explicit: bool | None = None
    official: bool = False          # the record company's own upload, not somebody's video


# a recording with one of these is another one: both titles must have the same of them
_OTHER = frozenset('''live elo eloben elobol koncert koncertfelvetel concert remix rmx mix bootleg mashup rework dub vip acoustic
    akusztikus unplugged session sessions instrumental instrumentalis karaoke cover feldolgozas tribute parody parodia
    nightcore slowed sped speed reverb 8d lofi boosted demo extended orchestral szimfonikus acapella cappella medley
    reprise loop hour hours teaser preview reaction tutorial lesson'''.split())
_CONCERT = frozenset('live elo eloben elobol koncert koncertfelvetel concert unplugged'.split())
# with the accents: 'élő' in an album's name, but not ELO, the band
_CONCERT_ALBUM = re.compile(r'\b(?:live|élő(?:ben|ből)?|koncert\w*|concerts?|unplugged)\b')
_IN_BRACKETS = re.compile(r'[(\[][^)\]]*[)\]]')
# these may differ, the length tells whether it matters
_SAME = frozenset('''remaster remastered remasterizado digital digitally mono stereo version verzio single album radio edit
    original deluxe bonus track explicit clean official audio video lyric lyrics from the'''.split())
_YEAR = re.compile(r'(?:19|20)\d\d')
_WITH = re.compile(r'\s*[(\[](?:feat|ft|featuring|with|km|k[oö]zr)\b\.?[^)\]]*[)\]]|'
                   r'\s+(?:feat|ft|featuring)\b\.?\s.*?(?=\s[-–—]\s|[(\[]|$)', re.I)
_REST = re.compile(r'\s[-–—]\s|[(\[]')                       # where 'Song - 2011 Remaster', 'Song (Live)' tells the version
_OWN_VERSION = re.compile(r"(\w+)['’]s (?:version|verzio)")      # 'Taylor's Version' was recorded again
_NUMBER = {'i': '1', 'ii': '2', 'iii': '3', 'iv': '4', 'v': '5'}
_PART = re.compile(r'\b(?:pt|part|vol|volume|no|resz)\b\W*(\d+|i{1,3}|iv|v)\b')
_APOSTROPHES = re.compile(r"['’`´]")

CLOSE = 3.0             # s: another release of the same recording may be this much off
SAME_FILE = 1.0         # s: the very same release; Spotify tells thousandths, YouTube whole seconds
ALIKE = 0.85            # of the title's letters, for 'Choosin'' and 'Choosing'


def _plain(title: str) -> str:
    text = _OWN_VERSION.sub(r'\1sversion cover', fold(title))
    text = _PART.sub(lambda m: f'part {_NUMBER.get(m[1], m[1])}', text)
    return _APOSTROPHES.sub('', text)


def plain_title(title: str) -> str:
    """What to look for: 'Raindance (feat. Tems)' -> 'Raindance'"""
    return _WITH.sub('', title).strip() or title


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r'\w+', text) if w not in ('and', 'es')]


def _title_parts(title: str) -> tuple[list[str], list[str]]:
    """'Song (feat. X) - 2011 Remaster' -> (['song'], ['2011', 'remaster'])"""
    text = _WITH.sub('', _plain(title)).strip() or _plain(title)
    cut = next((m for m in _REST.finditer(text) if _words(text[:m.start()])), None)
    return (_words(text[:cut.start()]), _words(text[cut.start():])) if cut else (_words(text), [])


def _numbers(words: Iterable[str]) -> Counter:
    return Counter(w for w in words if w.isdigit())


def _alike(a: list[str], b: list[str]) -> float:
    one, other = ''.join(a), ''.join(b)
    return 1.0 if one == other else SequenceMatcher(None, one, other, autojunk=False).ratio()


def _title_score(song: Song, title: str, concert: bool = False) -> tuple[float, int] | None:
    """(how much alike, how many words about the version are only in one of them); None: another song.
    `concert`: the album has told already that it is one, so only one of the titles may say it."""
    base, rest = _title_parts(song.title)
    base2, rest2 = _title_parts(title)
    if not base and not base2:                   # a title of signs only: '???'
        return (1.0, 0) if song.title.strip() == title.strip() else None
    all1, all2 = Counter(base + rest), Counter(base2 + rest2)
    if any(all1[w] != all2[w] and not (concert and w in _CONCERT) for w in _OTHER):
        return None
    if (alike := _alike(base, base2)) < ALIKE:
        if (alike := _alike(base + rest, base2 + rest2)) < ALIKE:      # 'Song (Part Two)' and 'Song Part Two'
            return None
    if _numbers(base) - all2 or _numbers(base2) - all1:      # 'Part 1' is not 'Part 2', however much alike
        return None
    known = {w for name in (*song.artists, song.album) for w in _words(_plain(name))}
    different = [w for w in ((all1 - all2) + (all2 - all1)) if w not in known and w not in base and w not in base2]
    if 'remix' in rest + rest2 or 'mix' in rest + rest2:     # whose remix it is counts
        if [w for w in different if w not in _SAME and not _YEAR.fullmatch(w)]:
            return None
    return alike, len(different)


def _artist_score(song: Song, artists: Iterable[str]) -> float:
    found = {n for a in artists for n in name_parts(a)}
    whole = ' '.join(''.join(_words(fold(a))) for a in artists)
    for rank, artist in enumerate(song.artists):
        names = name_parts(artist)
        if names and (set(names) <= found or (len(j := ''.join(_words(fold(artist)))) >= 4 and j in whole)):
            return 1.0 if rank == 0 else 0.7
    return 0.0


def _concert(album: str, title: str) -> bool:
    """Is it the album that tells? 'Live Forever' on the album 'Live Forever' is no concert."""
    return bool(set(_CONCERT_ALBUM.findall(album.lower())) - set(_CONCERT_ALBUM.findall(title.lower())))


def _same_release(song: Song, c: Candidate) -> bool:
    """The same album, whatever stands in brackets after its name ('(Live)', '(Deluxe)'), and the same length."""
    names = [_words(_plain(_IN_BRACKETS.sub('', album))) for album in (song.album, c.album)]
    notes = set(_words(_plain(c.album))) - set(_words(_plain(song.album)))
    return bool(c.official and song.duration and c.duration and abs(song.duration - c.duration) <= SAME_FILE
                and names[0] and names[0] == names[1] and not notes & _OTHER)


def score(song: Song, c: Candidate) -> float | None:
    """None: not the same recording."""
    same_release = _same_release(song, c)
    concert = same_release and _concert(song.album, '')
    if not (titles := _title_score(song, c.title, concert)):
        return None
    if song.album and c.album and not concert and _concert(song.album, song.title) != _concert(c.album, c.title):
        return None
    alike, different = titles
    artist = _artist_score(song, c.artists)
    same_album = bool(song.album) and _words(_plain(song.album)) == _words(_plain(c.album))
    points = 0.0
    if song.duration:
        if not c.duration:
            return None
        off = abs(song.duration - c.duration)
        if off > CLOSE:
            return None
        points = 1.0 - 0.5 * off / CLOSE
    # another name ('Кино' and 'Kino', a band and its members) is let through when all the rest fits
    if not artist and not (c.official and (same_album or same_release) and alike == 1.0 and song.duration):
        return None
    points += 2.0 * alike + 1.5 * artist - 0.15 * different
    points += 0.5 * c.official + 0.3 * same_album
    if song.explicit is not None and c.explicit is not None:
        points += 0.2 * (song.explicit == c.explicit)
    return points


def best(song: Song, candidates: Iterable[Candidate]) -> Candidate | None:
    """The first of the best ones, or None when none of them is sure to be the same recording."""
    scored = [(s, -i, c) for i, c in enumerate(candidates) if (s := score(song, c)) is not None]
    return max(scored, key=lambda x: x[:2])[2] if scored else None


def from_video(video_id: str, title: str, channel: str, duration: float | None) -> Candidate:
    """A search result of YouTube itself: there the artist is somewhere in the title, or in the channel's name."""
    official = bool(re.search(r'\s-\sTopic$', channel or ''))
    artist, song = (channel_name(channel), title) if official else artist_and_title(title, channel or '')
    return Candidate(video_id, song, (artist, channel_name(channel or '')), duration, official=official)
