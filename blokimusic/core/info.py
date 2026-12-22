"""Turns a raw yt-dlp info dict into a MediaInfo, plus small metadata helpers."""
from __future__ import annotations

import re
from typing import Any

from .models import MediaInfo, PlaylistEntry
from .subtitles import available_langs

_SPLIT_RE = re.compile(r'^\s*(?P<artist>.+?)\s+[-–—]\s+(?P<title>.+?)\s*$')
_NOISE_RE = re.compile(
    r'\s*[\(\[](?:official\s*(?:music\s*)?(?:video|audio|lyric(?:s)?\s*video|visualizer)|'
    r'lyrics?|audio|hd|4k|hq|videoclip|klip)[\)\]]\s*', re.I)


def clean_title(title: str) -> str:
    return _NOISE_RE.sub(' ', title or '').strip()


def split_artist_title(title: str) -> tuple[str, str] | None:
    """'Artist - Title (Official Video)' -> ('Artist', 'Title'); None if no separator."""
    m = _SPLIT_RE.match(clean_title(title))
    if not m:
        return None
    return m.group('artist').strip(), m.group('title').strip()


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
        dur = e.get('duration')
        out.append(PlaylistEntry(
            index=i,
            title=str(e.get('title') or e.get('track') or e.get('id') or e.get('url') or f'{i}. elem'),
            uploader=re.sub(r'\s*-\s*Topic$', '', e.get('artist') or e.get('uploader') or e.get('channel') or ''),
            duration=int(dur) if isinstance(dur, (int, float)) and dur > 0 else None,
        ))
    return out


def parse_info(info: dict[str, Any], url: str) -> MediaInfo:
    is_pl = info.get('_type') in ('playlist', 'multi_video')
    raw_entries = list(info.get('entries') or []) if is_pl else []
    entries = [e for e in raw_entries if e]
    fmts = info.get('formats') or []
    fps_vals = [f['fps'] for f in fmts if f.get('fps')]
    thumb = info.get('thumbnail')
    if not thumb and info.get('thumbnails'):
        thumb = info['thumbnails'][-1].get('url')
    if not thumb and entries:
        thumb = entries[0].get('thumbnail') or ((entries[0].get('thumbnails') or [{}])[-1].get('url'))
    track = info.get('track_number')
    return MediaInfo(
        url=info.get('webpage_url') or url,
        title=info.get('title') or info.get('id') or url,
        uploader=info.get('uploader') or info.get('channel') or info.get('creator') or '',
        artist=info.get('artist') or ', '.join(info.get('artists') or []) or '',
        album=info.get('album') or '',
        duration=int(info['duration']) if info.get('duration') else None,
        thumbnail=thumb,
        site=info.get('extractor_key') or info.get('ie_key') or info.get('extractor') or '',
        upload_date=info.get('upload_date') or '',
        heights=available_heights(fmts) if not is_pl else [],
        max_fps=max(fps_vals) if fps_vals else None,
        has_video=_has_video(info) if not is_pl else True,
        is_playlist=is_pl,
        entry_count=info.get('playlist_count') or len(entries),
        genre=info.get('genre') or ', '.join(info.get('genres') or []) or '',
        track_number=int(track) if isinstance(track, (int, float, str)) and str(track).isdigit() else None,
        entries=playlist_entries(raw_entries),
        subtitles=available_langs(info) if not is_pl else [],
    )


def tags_from_info(info: dict[str, Any], split: bool = True,
                   overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Best metadata for a music file from what the site gives us.
    Order: explicit site fields > 'Artist - Title' split of the title > uploader."""
    title = info.get('track') or info.get('title') or ''
    artist = info.get('artist') or ', '.join(info.get('artists') or []) or ''
    if split and not artist:
        parts = split_artist_title(info.get('title') or '')
        if parts:
            artist, title = parts
    if not artist:
        artist = info.get('uploader') or info.get('channel') or info.get('creator') or ''
        artist = re.sub(r'\s*-\s*Topic$', '', artist)
    title = clean_title(title) or title
    date = info.get('release_date') or info.get('upload_date') or ''
    year = str(info.get('release_year') or (date[:4] if len(date) >= 4 else ''))
    track = info.get('track_number') or info.get('playlist_index') or ''
    tags = {
        'title': title,
        'artist': artist,
        'album': info.get('album') or (info.get('playlist_title') if info.get('playlist_index') else '') or '',
        'album_artist': info.get('album_artist') or ', '.join(info.get('album_artists') or []) or artist,
        'year': year,
        'genre': info.get('genre') or ', '.join(info.get('genres') or []) or '',
        'track': str(track) if track else '',
        'comment': info.get('webpage_url') or '',
    }
    for k, v in (overrides or {}).items():
        if v is not None and str(v).strip():
            tags[k] = str(v).strip()
    return tags
