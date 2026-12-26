"""Finds a song on YouTube by its name (US-67): first among YouTube Music's songs, the record companies' own
uploads, then among the ordinary videos. core/matching.py decides which result is the same recording."""
from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import groupby, islice
from typing import Any

import yt_dlp
from yt_dlp.extractor.youtube import YoutubeMusicSearchURLIE
from yt_dlp.utils import parse_duration, traverse_obj

from .log import log
from .matching import Candidate, Song, best, from_video, plain_title

RESULTS = 20            # what one page of YouTube Music has
_LENGTH = re.compile(r'(?:\d+:)?\d?\d:\d\d')


class SongSearchIE(YoutubeMusicSearchURLIE):
    """yt-dlp's own YouTube Music search gives the titles only; this one also reads the artists, the album
    and the length from the same answer."""
    IE_NAME = 'youtube:music:songs'
    IE_DESC = False
    _VALID_URL = r'blokimusic-songs:(?P<id>.+)'
    _TESTS: list = []

    def __init__(self, downloader=None):
        super().__init__(downloader)
        self._settings: dict[str, Any] = {}

    def _download_ytcfg(self, client, video_id):
        """The same for every search, so the page it comes from is asked for once."""
        if client not in self._settings:
            self._settings[client] = super()._download_ytcfg(client, video_id)
        return self._settings[client]

    def _music_reponsive_list_entry(self, renderer):         # the name is spelled like this in yt-dlp
        entry = super()._music_reponsive_list_entry(renderer)
        if not entry or 'GREY_OUT' in str(renderer.get('musicItemRendererDisplayPolicy')):
            return None                                       # cannot be played in this country
        return entry | _second_line(renderer) | {'explicit': 'MUSIC_EXPLICIT_BADGE' in traverse_obj(
            renderer, ('badges', ..., 'musicInlineBadgeRenderer', 'icon', 'iconType'))}

    def _real_extract(self, url):
        query = self._match_id(url)
        found = self._search_results(query, self._SECTIONS['songs'], default_client='web_music')
        return self.playlist_result(list(islice(found, RESULTS)), query, query)


def _second_line(renderer: dict[str, Any]) -> dict[str, Any]:
    """'Sam Fender & Olivia Dean • People Watching • 4:12'; the next column has the number of plays."""
    out: dict[str, Any] = {}
    runs = traverse_obj(renderer, ('flexColumns', 1, 'musicResponsiveListItemFlexColumnRenderer',
                                   'text', 'runs', lambda _, r: r['text']))
    for dot, group in groupby(runs, key=lambda r: r['text'].strip() == '•'):
        part = list(group)
        text = ''.join(r['text'] for r in part).strip()
        if dot:
            continue
        if _LENGTH.fullmatch(text):
            out['duration'] = parse_duration(text)
        elif any(i.startswith('MPRE') for i in traverse_obj(part, (..., 'navigationEndpoint', 'browseEndpoint', 'browseId'))):
            out['album'] = text
        else:
            out.setdefault('artist', text)       # not every artist has a page to link to
    return out


def _songs(ydl: yt_dlp.YoutubeDL, query: str) -> Iterator[Candidate]:
    for e in ydl.get_info_extractor(SongSearchIE.ie_key()).extract(f'blokimusic-songs:{query}')['entries']:
        if e.get('ie_key') == 'Youtube' and e.get('title'):
            yield Candidate(e['id'], e['title'], (e.get('artist') or '',), e.get('duration'), e.get('album') or '',
                            e.get('explicit'), official=True)


def _videos(ydl: yt_dlp.YoutubeDL, query: str) -> Iterator[Candidate]:
    for e in ydl.get_info_extractor('YoutubeSearch').extract(f'ytsearch{RESULTS // 2}:{query}')['entries']:
        if e and e.get('title') and e.get('live_status') not in ('is_live', 'is_upcoming'):
            yield from_video(e['id'], e['title'], e.get('channel') or '', e.get('duration'))


def find(ydl: yt_dlp.YoutubeDL, song: Song) -> Candidate | None:
    """None: nothing there is sure to be the same recording."""
    query = f'{song.artists[0] if song.artists else ""} {plain_title(song.title)}'.strip()
    try:
        sure = best(song, _songs(ydl, query))
    except (AttributeError, TypeError):      # a newer engine (US-42) may have other insides than SongSearchIE knows
        log.exception('A YouTube Music keresője nem működik ezzel a motorral')
        sure = None
    return sure or best(song, _videos(ydl, query))
