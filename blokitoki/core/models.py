"""Plain data objects shared by the core and the GUI (no Qt here)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Mode(str, Enum):
    VIDEO = 'video'
    AUDIO = 'audio'


class Status(str, Enum):
    QUEUED = 'Várakozik'
    DOWNLOADING = 'Letöltés'
    PROCESSING = 'Feldolgozás'
    DONE = 'Kész'
    ERROR = 'Hiba'
    CANCELLED = 'Megszakítva'


TAG_FIELDS = ('title', 'artist', 'album', 'album_artist', 'year', 'genre', 'track')


@dataclass
class DownloadRequest:
    url: str
    output_dir: str
    mode: Mode = Mode.VIDEO
    video_format: str = 'mp4'
    max_height: int | None = None
    max_fps: int | None = None
    audio_format: str = 'mp3'
    audio_bitrate: int = 320
    filename_template: str = '%(title)s'
    playlist: bool = False
    embed_subtitles: bool = False
    embed_thumbnail: bool = True
    square_cover: bool = True
    save_cover_jpg: bool = False
    split_artist_title: bool = True
    tag_overrides: dict[str, str] = field(default_factory=dict)
    retries: int = 10
    concurrent_fragments: int = 4
    cookies_browser: str | None = None
    prefer_h264: bool = False


@dataclass
class MediaInfo:
    url: str
    title: str
    uploader: str = ''
    artist: str = ''
    album: str = ''
    duration: int | None = None
    thumbnail: str | None = None
    site: str = ''
    upload_date: str = ''
    heights: list[int] = field(default_factory=list)
    max_fps: float | None = None
    has_video: bool = True
    is_playlist: bool = False
    entry_count: int = 0
    genre: str = ''
    track_number: int | None = None

    @property
    def duration_text(self) -> str:
        if not self.duration:
            return ''
        d = int(self.duration)
        h, rem = divmod(d, 3600)
        m, s = divmod(rem, 60)
        return f'{h}:{m:02d}:{s:02d}' if h else f'{m}:{s:02d}'


@dataclass
class Progress:
    status: Status
    percent: float = 0.0
    speed: float | None = None      # bytes / s
    eta: int | None = None          # seconds
    message: str = ''
    playlist_index: int | None = None
    playlist_count: int | None = None


@dataclass
class DownloadResult:
    files: list[str]
    title: str = ''
