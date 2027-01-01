"""Plain data objects shared by the core and the GUI (no Qt here)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .subtitles import SubtitleLang


class Mode(str, Enum):
    VIDEO = 'video'
    AUDIO = 'audio'


class Status(str, Enum):
    QUEUED = 'Várakozik'
    DOWNLOADING = 'Letöltés'
    PROCESSING = 'Feldolgozás'
    PAUSED = 'Szünetel'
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
    playlist: bool | None = False             # None = as the link itself is: the engine finds it out (US-70)
    playlist_items: list[int] | None = None   # 1-based list positions; None = the whole list
    embed_subtitles: bool = False
    subtitle_file: bool = False               # keep the subtitles as .srt next to the video
    subtitle_langs: list[str] = field(default_factory=list)   # chosen on the info card; [] = hu + en
    embed_thumbnail: bool = True
    square_cover: bool = True
    save_cover_jpg: bool = False
    split_artist_title: bool = True
    tag_overrides: dict[str, str] = field(default_factory=dict)
    retries: int = 10
    concurrent_fragments: int = 4
    cookies_browser: str | None = None
    to_h264: bool = False                     # MP4: convert a picture that is not H.264 (US-47)


def format_duration(seconds: float | None) -> str:
    if not seconds:
        return ''
    d = int(seconds)
    h, rem = divmod(d, 3600)
    m, s = divmod(rem, 60)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m}:{s:02d}'


@dataclass
class PlaylistEntry:
    """One item of a playlist, as the quick (flat) analysis sees it."""
    index: int                      # 1-based position in the list, what yt-dlp's playlist_items expects
    title: str
    uploader: str = ''
    duration: int | None = None
    key: str = ''                   # what the site knows it by, wherever it stands in the list (US-71)

    @property
    def duration_text(self) -> str:
        return format_duration(self.duration)


@dataclass(frozen=True)
class AudioSource:
    """The sound a site has: 'aac', 'opus', 'mp3'... and its bitrate when it is known."""
    codec: str
    kbps: int | None = None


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
    entries: list[PlaylistEntry] = field(default_factory=list)
    subtitles: list[SubtitleLang] = field(default_factory=list)   # hu and en first
    audio: AudioSource | None = None    # the best sound on offer
    sound_from: str = ''                # the link names the songs only, their sound is from this site
    preview: bool = False               # its site gives a short sample only (US-78)
    missing: int = 0                    # songs of the list that its site does not show
    list_key: str = ''                  # of a playlist: the same for every form of its link (US-71)
    tag_source: dict[str, Any] = field(default_factory=dict)   # what info.suggested_tags() works from

    @property
    def duration_text(self) -> str:
        return format_duration(self.duration)


@dataclass
class Progress:
    status: Status
    percent: float = 0.0
    speed: float | None = None      # bytes / s
    eta: int | None = None          # seconds
    message: str = ''
    playlist_index: int | None = None
    playlist_count: int | None = None
    playlist_done: int = 0          # US-51: finished items of a list whose items download in parallel
    playlist_active: int = 0        # ...and how many are downloading right now
    playlist_failed: int = 0        # ...and how many of the finished ones were left out
    retry: int = 0                  # US-43: which automatic retry this is (0 = the first try)
    title: str = ''                 # of the item that is downloading
    site: str = ''                  # 'YouTube', when only the engine has looked at the link (US-70)
    source: AudioSource | None = None   # ...and its sound


@dataclass
class ListSeen:
    """US-71: a playlist as it was when it was downloaded. What could not be downloaded is in neither."""
    key: str
    title: str
    have: list[str]                 # PlaylistEntry.key of the items that were downloaded
    passed: list[str]               # ...and of those the user did not want


@dataclass(frozen=True)
class LeftOut:
    """One that is not there in the end, and why (US-103)."""
    title: str
    why: str
    index: int = 0                  # its position in the list; 0: it is in none
    url: str = ''

    def __str__(self) -> str:
        place = f'{self.index}. ' if self.index else ''
        return f'{place}{self.title}: {self.why}' + (f'\n{self.url}' if self.url else '')


@dataclass
class DownloadResult:
    files: list[str]
    title: str = ''
    failed: list[LeftOut] = field(default_factory=list)     # playlist items left out
    seen: ListSeen | None = None
    incomplete: list[tuple[str, int]] = field(default_factory=list)   # US-58: (title, pieces its site did not give or job.PREVIEW)
