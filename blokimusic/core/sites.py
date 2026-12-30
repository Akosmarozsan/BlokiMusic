"""What yt-dlp gives of single sites, made fit for the user (US-48).

- The items of a SoundCloud list come without titles, only with numbers: name_tracks() asks for them.
- archive.org names the uploader by an e-mail address, and the only song of a web page is called 'Title (1)':
  TidyPP corrects these before a file name or a tag is made of them.
- The address of a Videa cover ends in '.3'; yt-dlp takes that for a dangerous kind of file and stops the whole download (US-75).
- TikTok calls every sound that is no song 'original sound - NASA' (US-77).
- SoundCloud gives a 30-second sample of the songs that need a subscription; yt-dlp takes it when there is nothing else,
  and only the format's name tells (US-78).
- site_name() is what the program calls a site; yt-dlp's names tell the parts of a site apart ('SoundcloudSet').
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

import yt_dlp
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import determine_ext

NAMES = {'Youtube': 'YouTube', 'Soundcloud': 'SoundCloud', 'Vimeo': 'Vimeo', 'TikTok': 'TikTok', 'Bandcamp': 'Bandcamp',
         'Twitter': 'X / Twitter', 'Facebook': 'Facebook', 'Instagram': 'Instagram', 'Twitch': 'Twitch',
         'Dailymotion': 'Dailymotion', 'ArchiveOrg': 'archive.org', 'Generic': 'Weboldal', 'HTML5MediaEmbed': 'Weboldal'}
_EMAIL = re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')
_PICTURES = ('jpg', 'jpeg', 'png', 'webp', 'gif')
_NO_SONG = re.compile(r'original sound\b', re.I)
_AT_ONCE = 50                # names asked from SoundCloud in one request, as its own page does


def site_name(key: str) -> str:
    return next((name for start, name in NAMES.items() if key.startswith(start)), key or 'Weboldal')


def is_preview(fmt: dict[str, Any]) -> bool:
    return str(fmt.get('format_id')).endswith('_preview')


def is_address(name: str) -> bool:
    return bool(_EMAIL.fullmatch(name.strip()))


def person(info: dict[str, Any]) -> str:
    """Who uploaded it: a name, never an e-mail address."""
    names = (str(info.get(k) or '') for k in ('uploader', 'channel', 'creator'))
    return next((n for n in names if n and not is_address(n)), '')


def name_tracks(ydl: yt_dlp.YoutubeDL, info: dict[str, Any] | None) -> None:
    """Gives the songs of a SoundCloud list their titles. Without them the list is still good for downloading,
    so nothing that goes wrong here stops the analysis."""
    songs = {str(e['id']): e for e in (info or {}).get('entries') or []
             if e and e.get('ie_key') == 'Soundcloud' and e.get('id') and not e.get('title')}
    key = next((k for e in songs.values() for k in parse_qs(urlsplit(e.get('url') or '').query).get('secret_token', [])), None)
    ids = list(songs)
    if not ids:
        return
    try:
        site = ydl.get_info_extractor('SoundcloudSet')
        site.initialize()
        for i in range(0, len(ids), _AT_ONCE):
            query = {'ids': ','.join(ids[i:i + _AT_ONCE])} | ({'playlistId': str(info['id']), 'playlistSecretToken': key} if key else {})
            for t in site._call_api(site._API_V2_BASE + 'tracks', info['id'], 'Downloading titles', query=query, headers=site._HEADERS):
                length = t.get('duration')
                songs[str(t['id'])].update({k: v for k, v in {
                    'title': t.get('title'), 'uploader': (t.get('user') or {}).get('username'),
                    'duration': length / 1000 if length else None}.items() if v})
    except Exception as e:                   # a site's private interface: anything may change in it
        ydl.write_debug(f'no titles from SoundCloud: {e}')


class TidyPP(PostProcessor):
    """Runs before anything is made of the data (when='pre_process')."""

    def run(self, info):
        if is_address(str(info.get('uploader') or '')):
            info['uploader'] = person(info) or None
        if _NO_SONG.match(str(info.get('track') or '')):
            del info['track']
        # yt-dlp numbers the media of a page even when there is only one; the old id tells that
        page, _, number = str(info.get('id') or '').rpartition('-')
        if (info.get('extractor_key') == 'HTML5MediaEmbed' and number == '1'
                and f'generic {page}' in (info.get('_old_archive_ids') or [])):
            info['title'] = str(info.get('title') or '').removesuffix(' (1)')
        for t in info.get('thumbnails') or []:
            if (t.get('ext') or determine_ext(t.get('url'), 'jpg')).lower() not in _PICTURES:
                t['ext'] = 'jpg'                 # what it really is, core/cover.py looks at
        return [], info
