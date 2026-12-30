"""Spotify links (US-66, US-68).

Spotify's own sound is copy protected and stays where it is. Only what everybody can see is read, without an
account: the page Spotify makes for players built into other sites tells the songs of a link, and the
description of a song's own page tells its album. The sound comes from YouTube, where core/songsearch.py looks
for the same recording. For yt-dlp these are extractors like any other, so a list, a pause, an error and the
file itself work the way they do for every site.
"""
from __future__ import annotations

import copy
import re
import threading
from typing import Any
from urllib.parse import unquote

import yt_dlp
from yt_dlp.cookies import YoutubeDLCookieJar
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.networking.common import Request
from yt_dlp.networking.exceptions import HTTPError
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import ExtractorError, float_or_none, int_or_none, smuggle_url, str_or_none, traverse_obj, unsmuggle_url

from .. import __version__
from .lang import tr
from .matching import Song
from .songsearch import SongSearchIE, find

SITE = 'https://open.spotify.com'
NAME = f'BlokiMusic/{__version__} (+https://github.com/Akosmarozsan/BlokiMusic)'
MARK = 'spotify'                # this key in an analysis: what it says of the song is exact, nothing to tidy
# the raw errors; errors.py has the Hungarian sentence for each
NOT_FOUND = 'no recording on YouTube is sure to be this song'
NOT_SHOWN = 'Spotify does not show this without an account'
NOTHING = 'Spotify shows nothing at this link'
CHANGED = 'the page of Spotify looks different now'
OTHER_KIND = 'only songs, albums and playlists of Spotify are supported'

_ID = r'(?P<id>[0-9A-Za-z]{22})(?![0-9A-Za-z])'
_ANY = re.compile(r'(?:https?://)?(?:open|play)\.spotify\.com/|spotify:|https?://spotify(?:\.app)?\.link/', re.I)


def is_spotify(url: str) -> bool:
    return bool(_ANY.match(url.strip()))


def _link(kinds: str) -> str:
    """The forms in which the web page and the program hand out their links."""
    return (rf'(?:https?://(?:open|play)\.spotify\.com/(?:intl-[\w-]+/)?(?:embed/)?(?:user/[^/?#]+/)?(?P<kind>{kinds})/'
            rf'|spotify:(?:user:[^:]+:)?(?P<kind2>{kinds}):){_ID}')


def _people(subtitle: str | None) -> list[str]:
    """'Earth, Wind & Fire,\\xa0Dave' -> two artists: only the comma between them is followed by a hard space."""
    return [p.strip() for p in (subtitle or '').split(',\xa0') if p.strip()]


def _date(text: str | None) -> dict[str, Any]:
    """'1987-11-12...', '1987-11' or '1987'"""
    digits = re.sub(r'\D', '', (text or '')[:10])
    if len(digits) == 8 and digits[4:] != '0000':
        return {'release_date': digits, 'release_year': int(digits[:4])}
    return {'release_year': int(digits[:4])} if len(digits) >= 4 else {}


def _covers(urls: list[str | None]) -> dict[str, Any]:
    """The best one last. The same picture has another beginning in each size (300 and 640 dots)."""
    urls = [u for u in urls if u]
    large = [re.sub(r'(/ab67616d0000)(?:1e02|4851)', r'\1b273', u) for u in urls]
    urls = list(dict.fromkeys(urls + large))
    return {'thumbnail': urls[-1], 'thumbnails': [{'url': u, 'preference': n} for n, u in enumerate(urls)]} if urls else {}


class Known:
    """What was found out since the program started, shared by all downloads. A song that is asked for again
    (after a pause, or when YouTube refused it) must be the same recording, or its half-finished file is spoilt."""

    KEEP = 2000

    def __init__(self) -> None:
        self._songs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.refused = False            # Spotify has had enough of the questions: the album's name is not worth more

    def get(self, song_id: str) -> dict[str, Any] | None:
        with self._lock:
            return copy.deepcopy(self._songs.get(song_id))       # yt-dlp writes into what it gets

    def keep(self, song_id: str, song: dict[str, Any]) -> dict[str, Any]:
        """The one to use: the first one, when two threads looked for it at once."""
        with self._lock:
            while len(self._songs) >= self.KEEP:
                self._songs.pop(next(iter(self._songs)))
            return copy.deepcopy(self._songs.setdefault(song_id, song))


class _SpotifyBase(InfoExtractor):
    IE_DESC = False
    _PAGES = SITE

    def __init__(self, known: Known):
        super().__init__()
        self._known = known

    def _kind_and_id(self, url: str) -> tuple[str, str]:
        m = self._match_valid_url(url)
        return m['kind'] or m['kind2'], m['id']

    def _page(self, url: str, item_id: str, note: str) -> tuple[str, str]:
        """(text, final address). Without the browser's cookies: it needs no account, so none should be involved.
        Under our own name: yt-dlp calls itself a browser, and browsers get a page without the description."""
        request = Request(url, headers={'User-Agent': NAME}, extensions={'cookiejar': YoutubeDLCookieJar()})
        text, answer = self._download_webpage_handle(request, item_id, note)
        return text, answer.url

    def _entity(self, kind: str, item_id: str) -> dict[str, Any]:
        page = self._page(f'{self._PAGES}/embed/{kind}/{item_id}', item_id, 'Reading the songs')[0]
        props = traverse_obj(self._search_nextjs_data(page, item_id, default={}), ('props', 'pageProps', {dict})) or {}
        entity = traverse_obj(props, ('state', 'data', 'entity', {dict})) or {}
        if self._title(entity) and isinstance(entity.get('artists' if kind == 'track' else 'trackList'), list):
            return entity
        if entity or not ('status' in props or 'forbiddenReason' in props):
            raise ExtractorError(CHANGED, expected=True)
        raise ExtractorError(NOT_SHOWN if kind == 'playlist' else NOTHING, expected=True)       # only a playlist can be private

    def _about(self, kind: str, item_id: str) -> dict[str, str]:
        """The tags of the page that messengers make a link preview of; {} when there is no page."""
        if self._known.refused:
            return {}
        try:
            page = self._page(f'{self._PAGES}/{kind}/{item_id}', item_id, 'Reading the description')[0]
        except ExtractorError as e:
            if isinstance(e.cause, HTTPError) and e.cause.status in (403, 429):
                self._known.refused = True
            self.write_debug(f'no description: {e}')
            return {}
        return {name: text for name in ('og:description', 'og:image', 'music:album:track', 'music:release_date',
                                        'music:song_count') if (text := self._html_search_meta(name, page, default=None))}

    @staticmethod
    def _title(entity: dict[str, Any]) -> str:
        return traverse_obj(entity, 'title', 'name', expected_type=str) or ''

    @staticmethod
    def _images(entity: dict[str, Any]) -> list[str]:
        """The smallest first."""
        images = traverse_obj(entity, ('visualIdentity', 'image', lambda _, i: i['url']))
        return [i['url'] for i in sorted(images, key=lambda i: i.get('maxWidth') or 0)]


class SpotifyIE(_SpotifyBase):
    """One song. An item of a list brings along what the list told of it."""
    IE_NAME = 'Spotify'
    _VALID_URL = _link('track')

    def _song(self, song_id: str) -> dict[str, Any]:
        e = self._entity('track', song_id)
        return {'title': self._title(e), 'artists': traverse_obj(e, ('artists', ..., 'name', {str})),
                'length': float_or_none(e.get('duration'), 1000), 'explicit': e.get('isExplicit'),
                **_date(traverse_obj(e, ('releaseDate', 'isoString', {str}))), **_covers(self._images(e))}

    def _album_of(self, song_id: str) -> dict[str, Any]:
        """The description is 'Rick Astley · Whenever You Need Somebody · Song · 1987'."""
        about = self._about('track', song_id)
        parts = about.get('og:description', '').split(' · ')
        return {k: v for k, v in {
            'album': ' · '.join(parts[1:-2]) if len(parts) >= 4 else None,
            'track_number': int_or_none(about.get('music:album:track')),
            **_date(about.get('music:release_date')), **_covers([about.get('og:image')])}.items() if v}

    def _real_extract(self, url):
        url, song = unsmuggle_url(url, {})
        song_id = self._kind_and_id(url)[1]
        if known := self._known.get(song_id):
            return known
        song = song or self._song(song_id)
        if 'album' not in song:
            song = self._album_of(song_id) | song
        artists = tuple(song.get('artists') or ())
        length = song.pop('length', None)
        match = find(self._downloader, Song(song['title'], artists, length, song.get('album') or '', song.pop('explicit', None)))
        if not match:
            raise ExtractorError(NOT_FOUND, expected=True)
        link = f'https://www.youtube.com/watch?v={match.id}'
        return self._known.keep(song_id, {'album': match.album} | song | {
            '_type': 'url_transparent', 'ie_key': 'Youtube', 'url': link, 'webpage_url': link,
            'original_url': f'{SITE}/track/{song_id}', 'track': song['title'], MARK: {'kind': 'track'}})


class SpotifyListIE(_SpotifyBase):
    """An album, a playlist, or an artist's most popular songs."""
    IE_NAME = 'Spotify:list'
    _VALID_URL = _link('album|playlist|artist')

    def _real_extract(self, url):
        kind, list_id = self._kind_and_id(url)
        e = self._entity(kind, list_id)
        about = self._about(kind, list_id) if kind != 'artist' else {}
        title, covers = self._title(e), _covers(self._images(e))
        rows = traverse_obj(e, ('trackList', lambda _, r: r['title'] and re.fullmatch(r'spotify:track:\w{22}', r['uri'])))
        shared = {'album': title, 'album_artists': _people(str_or_none(e.get('subtitle'))),
                  **_date(about.get('music:release_date')), **covers} if kind == 'album' else {}
        entries = []
        for n, row in enumerate(rows, start=1):
            song_id = row['uri'].rpartition(':')[2]
            song = {'title': row['title'], 'artists': _people(row.get('subtitle')),
                    'length': float_or_none(row.get('duration'), 1000), 'explicit': row.get('isExplicit')}
            link = smuggle_url(f'{SITE}/track/{song_id}', song | shared | ({'track_number': n} if shared else {}))
            entries.append(self.url_result(link, SpotifyIE, song_id, song['title'], artists=song['artists'],
                                           duration=song['length']))
        count = int_or_none(about.get('music:song_count') or self._search_regex(
            r'· (\d+) songs?\b', about.get('og:description', ''), 'number of songs', default=None))
        missing = max(0, (count or 0) - len(e.get('trackList') or []))
        return self.playlist_result(entries, list_id, tr('{artist} – legnépszerűbb dalok', artist=title) if kind == 'artist' else title,
                                    webpage_url=f'{SITE}/{kind}/{list_id}', playlist_count=len(entries),
                                    uploader=', '.join(_people(e.get('subtitle'))) if kind != 'artist' else None,
                                    **covers, **{MARK: {'kind': kind, 'missing': missing}})


class SpotifyShortIE(_SpotifyBase):
    """spotify.link/... from a phone: a page that leads to the real link."""
    IE_NAME = 'Spotify:short'
    _VALID_URL = r'https?://spotify(?:\.app)?\.link/(?P<id>[^/?#]+)'

    def _real_extract(self, url):
        page, address = self._page(url, self._match_id(url), 'Following the link')
        if m := re.search(_link('track|album|playlist|artist'), unquote(f'{address} {page}').replace('\\/', '/')):
            return self.url_result(m[0])
        raise ExtractorError(OTHER_KIND, expected=True)


LINKS = (SpotifyIE, SpotifyListIE, SpotifyShortIE)


class SpotifyOtherIE(_SpotifyBase):
    """Podcasts, somebody's own collection... yt-dlp would only say that Spotify is protected."""
    IE_NAME = 'Spotify:other'
    _VALID_URL = r'(?:https?://(?:open|play)\.spotify\.com/|spotify:)(?P<id>.+)'

    def _real_extract(self, url):
        raise ExtractorError(NOT_SHOWN if 'collection' in self._match_id(url) else OTHER_KIND, expected=True)


class OwnFolderPP(PostProcessor):
    """Half-finished files wait in a folder that belongs to the recording (when='pre_process'). If another one
    is found when the download goes on, it must not continue the file of the first one."""

    def run(self, info):
        if info.get(MARK):
            paths = self._downloader.params['paths']
            self._downloader.params['paths'] = paths | {'temp': f'{paths["temp"]}/{info["id"]}'}
        return [], info


def open_ydl(opts: dict[str, Any], known: Known) -> yt_dlp.YoutubeDL:
    """A yt-dlp that knows Spotify too. Our extractors are asked first: yt-dlp has one that refuses the site."""
    ydl = yt_dlp.YoutubeDL(opts, auto_init=False)
    for ie in (*LINKS, SpotifyOtherIE):
        ydl.add_info_extractor(ie(known))
    ydl.add_info_extractor(SongSearchIE())
    ydl.add_default_info_extractors()
    return ydl
