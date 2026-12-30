"""FLAC with as many bits as the source has, and bitrates the encoders accept (US-48).

FFmpeg decodes AAC, Opus and MP3 to floating point, and its FLAC encoder then writes 24 bits: about three
times the size of 16, and not a bit more music. A source that is lossless itself keeps its depth.

The Opus and Vorbis encoders stop with an error at a bitrate that is too high for the sound: 320 kbps for a
mono or an old recording. LAME and FFmpeg's AAC encoder take their highest one by themselves.

A file that was linked directly has no page that would tell about it, only its own tags (US-77).
"""
from __future__ import annotations

from yt_dlp.globals import postprocessors
from yt_dlp.postprocessor.ffmpeg import FFmpegExtractAudioPP

from .presets import AUDIO_PP_KEY

OWN_TAGS = '_blokimusic_own_tags'         # what the downloaded file says of itself, for tags_from_info()

LOSSLESS = ('flac', 'alac', 'pcm_', 'ape', 'tta', 'wavpack', 'truehd', 'mlp', 'tak', 'shorten')


def bitrate_options(codec: str, kbps: int, rate: int, channels: int) -> list[str]:
    """What FFmpeg gets for the chosen bitrate: that, or the best this encoder can do (limits measured with FFmpeg)."""
    more = []
    if codec == 'libopus':
        kbps = min(kbps, 256 * channels)
    elif codec == 'libvorbis':
        if rate > 48000:
            rate, more = 48000, ['-ar', '48000']
        if rate < (32000 if channels > 1 else 44100) or kbps > 240 * channels:
            return [*more, '-q:a', '10']
    return [*more, '-b:a', f'{kbps}k']


class BlokiAudioPP(FFmpegExtractAudioPP):
    """Takes the place of FFmpegExtractAudio."""

    @classmethod
    def pp_key(cls):
        return 'ExtractAudio'               # the name progress messages know it by

    def run(self, info):
        if info.get('direct') and not info.get('playlist_index'):          # a feed names its files itself
            found = self.get_metadata_object(info['filepath'])
            info[OWN_TAGS] = {k.lower(): v for part in (*found.get('streams', []), found.get('format', {}))
                              for k, v in (part.get('tags') or {}).items()}
        return super().run(info)

    def run_ffmpeg(self, path, out_path, codec, more_opts):
        if codec == 'flac' and not (self.get_audio_codec(path) or '').startswith(LOSSLESS):
            more_opts = [*more_opts, '-sample_fmt', 's16']
        elif codec in ('libopus', 'libvorbis') and self._preferredquality:
            sound = next(s for s in self.get_metadata_object(path)['streams'] if s['codec_type'] == 'audio')
            more_opts = bitrate_options(codec, int(self._preferredquality), int(sound['sample_rate']), sound['channels'])
        super().run_ffmpeg(path, out_path, codec, more_opts)


# yt-dlp builds its postprocessors by key from this table (see videopp.py)
postprocessors.value.setdefault(AUDIO_PP_KEY + 'PP', BlokiAudioPP)
