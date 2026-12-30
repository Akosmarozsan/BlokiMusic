"""Formats, qualities and bitrates offered in the UI, and how each maps to yt-dlp."""
from __future__ import annotations

from dataclasses import dataclass

from .lang import tr


@dataclass(frozen=True)
class VideoFormat:
    key: str
    label: str
    merge: str               # container yt-dlp merges video+audio into
    sort: tuple[str, ...]    # yt-dlp format_sort preference (tie-breakers after resolution)
    final_pp: str            # 'own' (copies what fits, videopp.py), 'remux' (copies) or 'convert' (re-encodes)
    embeds_thumbnail: bool
    embeds_subtitles: bool


@dataclass(frozen=True)
class AudioFormat:
    key: str        # file extension of the result
    label: str
    codec: str      # yt-dlp FFmpegExtractAudio preferredcodec
    lossless: bool


# our yt-dlp postprocessors (core/videopp.py)
VIDEO_PP_KEY = 'BlokiVideo'       # MP4 and MOV with the right codecs in them (US-45, US-47)
FPS_PP_KEY = 'BlokiFps'           # a lower frame rate at the same size (US-47)
MOV_TAGS_PP_KEY = 'BlokiMovTags'  # the empty tag block the cover goes into
COVER_PP_KEY = 'BlokiCover'       # the picture is a real JPG, or there is none (US-75, core/cover.py)
FINAL_PP_KEY = 'BlokiFinal'       # tags, chapters and cover written at once (US-65, core/finalpp.py)

AUDIO_PP_KEY = 'BlokiAudio'         # core/audiopp.py: FLAC with the source's bit depth (US-48)

VIDEO_FORMATS: dict[str, VideoFormat] = {
    'mp4': VideoFormat('mp4', 'MP4 (H.264 / AAC)', 'mp4', ('vext:mp4', 'vcodec:h264', 'aext:m4a', 'acodec:aac', 'hdr:sdr'),
                       'own', True, True),
    'mkv': VideoFormat('mkv', 'MKV', 'mkv', (), 'remux', True, True),
    'webm': VideoFormat('webm', 'WEBM (VP9 / Opus)', 'webm', ('vext:webm', 'aext:webm'), 'convert', False, True),
    'mov': VideoFormat('mov', 'MOV', 'mp4', ('vcodec:h264', 'acodec:aac', 'hdr:sdr'), 'own', True, True),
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

# (label in Hungarian, max height or None for best)
QUALITIES: list[tuple[str, int | None]] = [
    ('Legjobb', None), ('2160p (4K)', 2160), ('1440p', 1440), ('1080p', 1080),
    ('720p', 720), ('480p', 480), ('360p', 360),
]

AUDIO_BITRATES: list[int] = [320, 256, 192, 128]


def qualities_for(available_heights: list[int]) -> list[tuple[str, int | None]]:
    """Only offer the heights the media really has (plus 'best'): each with the smallest preset it fits
    into, because that is what the settings remember.

    With no height information (e.g. audio-only sites) every preset stays.
    """
    if not available_heights:
        return [(tr(label), h) for label, h in QUALITIES]
    top = max(available_heights)
    out: list[tuple[str, int | None]] = [(tr('Legjobb ({size}p)', size=top), None)]
    presets = [(label, h) for label, h in QUALITIES if h is not None and h < top]
    for (label, h), smaller in zip(presets, [h for _, h in presets[1:]] + [0]):
        real = max((a for a in available_heights if a <= h), default=0)
        if real > smaller:
            out.append((label if real == h else f'{real}p', h))
    return out


def nearest_quality(offered: list[int | None], wanted: int | None) -> int | None:
    """The offered height for a remembered one: the largest that is not above it. Within the best one's
    size (nothing between) that is the best itself (None)."""
    heights = sorted(h for h in offered if h is not None)
    if wanted is None or not heights or wanted in heights:
        return wanted if heights else None
    if wanted > heights[-1]:
        return None
    return max((h for h in heights if h <= wanted), default=heights[0])
