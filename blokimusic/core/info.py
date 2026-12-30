"""Turns a raw yt-dlp info dict into a MediaInfo, plus small metadata helpers."""
from __future__ import annotations

import re
from typing import Any

from .audiopp import OWN_TAGS
from .models import MediaInfo, PlaylistEntry
from .playlist import is_playlist, item_key, list_key
from .quality import audio_source
from .sites import is_address, is_preview, person
from .spotify import MARK
from .subtitles import available_langs
from .text import plain_commas
from .titles import artist_and_title, channel_name, clean_title, without_artist

# what tags_from_info() looks at; kept from the analysis for suggested_tags()
_TAG_KEYS = ('title', 'track', 'artist', 'artists', 'album', 'album_artist', 'album_artists', 'uploader', 'channel',
             'creator', 'creators', 'release_year', 'release_date', 'upload_date', 'genre', 'genres', 'track_number',
             'playlist_index', 'playlist_title', 'webpage_url', MARK)


_VIDEO_EXTS = frozenset({'mp4', 'm4v', 'webm', 'mkv', 'mov', 'avi', 'ogv', 'flv', 'mpg', 'mpeg', 'wmv', '3gp', 'ts'})


def _is_video(fmt: dict[str, Any]) -> bool:
    """Some sites (Internet Archive, B13) do not tell the codec: then the kind of file decides."""
    vcodec = fmt.get('vcodec')
    if vcodec is None:
        return (fmt.get('ext') or '').lower() in _VIDEO_EXTS
    return vcodec != 'none'


def picture_size(fmt: dict[str, Any]) -> int:
    """The 1080 of '1080p': the shorter side, so an upright 1080x1920 video is 1080p too, as the sites call it
    (yt-dlp's 'res' is the same). 0 = unknown."""
    return int(min((side for side in (fmt.get('height'), fmt.get('width')) if side), default=0))


def available_heights(formats: list[dict[str, Any]] | None) -> list[int]:
    return sorted({picture_size(f) for f in formats or [] if f.get('height') and _is_video(f)}, reverse=True)


def _has_video(info: dict[str, Any]) -> bool:
    fmts = info.get('formats') or []
    if fmts:
        return any(_is_video(f) for f in fmts)
    return info.get('vcodec') not in ('none',)


def playlist_entries(entries: list[dict[str, Any]] | None) -> list[PlaylistEntry]:
    """The items of a flat playlist; positions are 1-based like yt-dlp's playlist_items."""
    out: list[PlaylistEntry] = []
    for i, e in enumerate(entries or [], start=1):
        if not e:
            continue
        dur, name = e.get('duration'), str(e.get('id') or e.get('url') or '')
        out.append(PlaylistEntry(
            index=i,
            title=str(e.get('title') or e.get('track') or ('' if name.isdigit() else name) or f'{i}. elem'),
            uploader=re.sub(r'\s*-\s*Topic$', '', _joined(e, 'artists', 'artist') or person(e)),
            duration=int(dur) if isinstance(dur, (int, float)) and dur > 0 else None,
            key=item_key(e),
        ))
    return out


def parse_info(info: dict[str, Any], url: str) -> MediaInfo:
    is_pl = is_playlist(info)
    raw_entries = list(info.get('entries') or []) if is_pl else []
    entries = [e for e in raw_entries if e]
    fmts = info.get('formats') or []
    fps_vals = [f['fps'] for f in fmts if f.get('fps')]
    thumb = info.get('thumbnail')
    if not thumb and info.get('thumbnails'):
        thumb = info['thumbnails'][-1].get('url')
    if not thumb and entries:
        thumb = entries[0].get('thumbnail') or ((entries[0].get('thumbnails') or [{}])[-1].get('url'))
    track, spotify = info.get('track_number'), info.get(MARK)
    return MediaInfo(
        url=info.get('webpage_url') or url,
        title=info.get('title') or info.get('id') or url,
        uploader=person(info),
        artist=_joined(info, 'artists', 'artist'),
        album=info.get('album') or '',
        duration=int(info['duration']) if info.get('duration') else None,
        thumbnail=thumb,
        site='Spotify' if spotify else info.get('extractor_key') or info.get('ie_key') or info.get('extractor') or '',
        upload_date='' if spotify else info.get('upload_date') or '',         # the video's day says nothing of the song
        heights=available_heights(fmts) if not is_pl and not spotify else [],
        max_fps=max(fps_vals) if fps_vals else None,
        has_video=not spotify and (is_pl or _has_video(info)),
        is_playlist=is_pl,
        entry_count=info.get('playlist_count') or len(entries),
        genre=_joined(info, 'genres', 'genre'),
        track_number=int(track) if isinstance(track, (int, float, str)) and str(track).isdigit() else None,
        entries=playlist_entries(raw_entries),
        subtitles=available_langs(info) if not is_pl else [],
        audio=(audio_source({'formats': fmts}) or audio_source(info)) if not is_pl else None,
        sound_from='YouTube' if spotify else '',
        preview=bool(fmts) and all(map(is_preview, fmts)),
        missing=(spotify or {}).get('missing') or 0,
        list_key=list_key(info) if is_pl else '',
        tag_source={k: info[k] for k in _TAG_KEYS if info.get(k)},
    )


def _joined(info: dict[str, Any], many: str, one: str) -> str:
    """'artists' before 'artist': yt-dlp joins the second from the first, with wide commas inside the names."""
    return ', '.join(plain_commas(n) for n in info.get(many) or []) or plain_commas(info.get(one) or '')


def tags_from_info(info: dict[str, Any], split: bool = True,
                   overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Best metadata for a music file from what the site gives us.
    Order: what a file linked directly says of itself > explicit site fields > 'Artist - Title' split of the title > uploader.
    `overrides`: typed by the user; an empty one clears the field (but a file always has a title).
    What Spotify says is exact: nothing to tidy or to split, and a playlist is not the album of its songs."""
    exact = bool(info.get(MARK))
    title = plain_commas(clean_title(info.get('track') or info.get('title') or ''))
    artist = _joined(info, 'artists', 'artist') or _joined(info, 'creators', 'creator')
    artist = '' if is_address(artist) else artist
    uploader = person(info)
    if exact:
        title = info.get('title') or title
    elif split and artist:
        artist, title = without_artist(title, artist)
    elif split:
        artist, title = artist_and_title(info.get('title') or title, uploader)
    artist = artist or channel_name(uploader)
    date = info.get('release_date') or (not exact and info.get('upload_date')) or ''
    year = str(info.get('release_year') or (date[:4] if len(date) >= 4 else ''))
    in_list = info.get('playlist_index') and not exact
    track = info.get('track_number') or (info['playlist_index'] if in_list else '') or ''
    tags = {
        'title': title,
        'artist': artist,
        'album': info.get('album') or (info.get('playlist_title') if in_list else '') or '',
        'album_artist': _joined(info, 'album_artists', 'album_artist') or artist,
        'year': year,
        'genre': _joined(info, 'genres', 'genre'),
        'track': str(track) if track else '',
        'comment': info.get('webpage_url') or '',
    }
    own = {k: v for k, v in (info.get(OWN_TAGS) or {}).items() if k in tags and k != 'comment' and v}
    if own:
        tags |= {'album_artist': own.get('artist') or artist, 'year': info[OWN_TAGS].get('date', '')[:4] or year} | own
    for k, v in (overrides or {}).items():
        if v is not None and (str(v).strip() or k != 'title'):
            tags[k] = str(v).strip()
    return tags


def suggested_tags(media: MediaInfo, split: bool = True) -> dict[str, str]:
    """What the fields hold after the analysis: the tags the file gets if nobody changes them (US-48).
    For a playlist only the album, the rest differs from song to song."""
    if media.is_playlist:
        mixed = media.tag_source.get(MARK, {}).get('kind') in ('playlist', 'artist')
        return {'album': '' if mixed else media.title}
    tags = tags_from_info(media.tag_source, split)
    del tags['comment']
    return tags
