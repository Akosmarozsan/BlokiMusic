"""What a music file really sounds like: the bitrate the queue shows (US-48, B16).

A sound that is in the chosen format already is copied, not encoded again, so it keeps its own bitrate
whatever was chosen. Encoded again it gets the chosen one, which makes a weaker source no better.
"""
from __future__ import annotations

import os
from statistics import median
from typing import Any

import mutagen

from .lang import tr
from .models import AudioSource, DownloadRequest
from .presets import AUDIO_FORMATS

_CODECS = (('mp4a', 'aac'), ('aac', 'aac'), ('opus', 'opus'), ('vorbis', 'vorbis'), ('mp3', 'mp3'), ('flac', 'flac'),
           ('alac', 'alac'), ('pcm', 'pcm'), ('wav', 'pcm'))
_LOSSLESS = ('flac', 'alac', 'pcm')
_SPELLED = {'opus': 'Opus', 'vorbis': 'Vorbis'}         # the others are written in capitals
_COPIED = {'m4a': 'aac', 'opus': 'opus', 'ogg': 'vorbis', 'mp3': 'mp3', 'flac': 'flac'}


def _of_format(f: dict[str, Any]) -> AudioSource | None:
    codec = str(f.get('acodec') or 'none').lower()
    if codec == 'none':
        return None
    kbps = f.get('abr') or (f.get('tbr') if f.get('vcodec') == 'none' else None)
    return AudioSource(next((name for start, name in _CODECS if codec.startswith(start)), codec),
                       round(kbps) if kbps else None)


def audio_source(info: dict[str, Any]) -> AudioSource | None:
    """The sound of the chosen format, or of the best one when none is chosen yet."""
    if chosen := _of_format(info):
        return chosen
    found = [s for f in info.get('formats') or [] if 'drc' not in str(f.get('format_id'))
             and (f.get('audio_channels') or 2) <= 2 and (s := _of_format(f))]
    return max(found, key=lambda s: s.kbps or 0, default=None)


def kept_as_is(audio_format: str, source: AudioSource | None) -> bool:
    return source is not None and _COPIED.get(audio_format) == source.codec


def audio_kbps(path: str) -> int | None:
    """The bitrate of a finished file, without its cover; None for lossless or unreadable files."""
    try:
        f = mutagen.File(path)
        if f is None or path.lower().endswith(('.flac', '.wav')):
            return None
        rate = getattr(f.info, 'bitrate', 0)
        if (not rate or path.lower().endswith('.ogg')) and f.info.length:     # Vorbis only tells the nominal one
            covers = [*(f.get('covr') or []), *(f.get('METADATA_BLOCK_PICTURE') or [])] if f.tags else []
            rate = (os.path.getsize(path) - sum(len(c) for c in covers)) * 8 / f.info.length
        return round(rate / 1000) or None
    except (OSError, mutagen.MutagenError):
        return None


def quality_note(audio_format: str, source: AudioSource | None) -> str:
    """What the source allows, for the page where the format and the bitrate are chosen."""
    if source is None or not source.kbps or source.codec in _LOSSLESS:
        return ''
    if kept_as_is(audio_format, source):
        return tr('A forrás hangja változtatás nélkül kerül a fájlba ({kbps} kbps), a bitráta itt nem számít.', kbps=source.kbps)
    codec = _SPELLED.get(source.codec, source.codec.upper())
    if AUDIO_FORMATS[audio_format].lossless:
        return tr('A forrás {kbps} kbps-os {codec}: a {format} ennél nem szól jobban, csak nagyobb.',
                  kbps=source.kbps, codec=codec, format=audio_format.upper())
    return tr('A forrás {kbps} kbps-os {codec}: nagyobb bitrátától nem szól jobban.', kbps=source.kbps, codec=codec)


def audio_text(req: DownloadRequest, source: AudioSource | None = None, kbps: list[int] | tuple = ()) -> tuple[str, str]:
    """What to call the result: ('MP3 · 320 kbps', 'forrás: 160 kbps'). The second part is there only when the
    source is weaker than what the file is encoded with. `kbps`: measured on the finished files."""
    name = AUDIO_FORMATS[req.audio_format].key.upper()
    weaker = source.kbps if source and source.codec not in _LOSSLESS else None
    if AUDIO_FORMATS[req.audio_format].lossless:
        return name, tr('forrás: {kbps} kbps', kbps=weaker) if weaker else ''
    copied = kept_as_is(req.audio_format, source)
    rate = round(median(kbps)) if kbps else source.kbps if copied and source.kbps else req.audio_bitrate
    text = f'{name} · {rate} kbps'
    if kbps and max(kbps) - min(kbps) > max(kbps) * 0.05:
        text = f'{name} · {min(kbps)}–{max(kbps)} kbps'
    return text, tr('forrás: {kbps} kbps', kbps=weaker) if weaker and not copied and weaker < rate * 0.95 else ''
