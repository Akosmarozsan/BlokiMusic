"""Formats, qualities and bitrates offered in the UI, and how each maps to yt-dlp."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VideoFormat:
    key: str
    label: str
    merge: str               # container yt-dlp merges video+audio into
    sort: tuple[str, ...]    # yt-dlp format_sort preference (tie-breakers after resolution)
    final_pp: str            # 'remux' (stream copy), 'convert' (re-encode) or 'mov' (copy what MOV holds, US-45)
    embeds_thumbnail: bool
    embeds_subtitles: bool


@dataclass(frozen=True)
class AudioFormat:
    key: str        # file extension of the result
    label: str
    codec: str      # yt-dlp FFmpegExtractAudio preferredcodec
    lossless: bool


# US-45: our yt-dlp postprocessors for MOV (core/movpp.py)
MOV_PP_KEY = 'BlokiMov'           # MOV holds H.264/HEVC (FFmpeg: "vp9 only supported in MP4", AV1 the same)
MOV_TAGS_PP_KEY = 'BlokiMovTags'  # the empty tag block the cover goes into
FINAL_PP_KEY = 'BlokiFinal'       # tags, chapters and cover written at once (US-65, core/finalpp.py)

VIDEO_FORMATS: dict[str, VideoFormat] = {
    'mp4': VideoFormat('mp4', 'MP4 (H.264 / AAC)', 'mp4', ('vext:mp4', 'aext:m4a'), 'remux', True, True),
    'mkv': VideoFormat('mkv', 'MKV', 'mkv', (), 'remux', True, True),
    'webm': VideoFormat('webm', 'WEBM (VP9 / Opus)', 'webm', ('vext:webm', 'aext:webm'), 'convert', False, True),
    'mov': VideoFormat('mov', 'MOV', 'mp4', ('vcodec:h264', 'acodec:aac'), 'mov', True, True),
    'avi': VideoFormat('avi', 'AVI (Xvid, újrakódolva)', 'mkv', (), 'convert', False, False),
}

AUDIO_FORMATS: dict[str, AudioFormat] = {
    'mp3': AudioFormat('mp3', 'MP3', 'mp3', False),
    'm4a': AudioFormat('m4a', 'M4A (AAC)', 'm4a', False),
    'flac': AudioFormat('flac', 'FLAC (veszteségmentes)', 'flac', True),
    'opus': AudioFormat('opus', 'OPUS', 'opus', False),
    'ogg': AudioFormat('ogg', 'OGG (Vorbis)', 'vorbis', False),
    'wav': AudioFormat('wav', 'WAV (veszteségmentes)', 'wav', True),
}

# (label, max height or None for best)
QUALITIES: list[tuple[str, int | None]] = [
    ('Legjobb', None), ('2160p (4K)', 2160), ('1440p', 1440), ('1080p', 1080),
    ('720p', 720), ('480p', 480), ('360p', 360),
]

AUDIO_BITRATES: list[int] = [320, 256, 192, 128]


def qualities_for(available_heights: list[int]) -> list[tuple[str, int | None]]:
    """Only offer the heights the media really has (plus 'best').

    With no height information (e.g. audio-only sites) every preset stays.
    """
    if not available_heights:
        return list(QUALITIES)
    top = max(available_heights)
    out: list[tuple[str, int | None]] = [(f'Legjobb ({top}p)', None)]
    for label, h in QUALITIES[1:]:
        if h is not None and h < top and any(a <= h for a in available_heights):
            out.append((label, h))
    return out
