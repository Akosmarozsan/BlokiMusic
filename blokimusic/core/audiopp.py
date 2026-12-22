"""FLAC with as many bits as the source has (US-48).

FFmpeg decodes AAC, Opus and MP3 to floating point, and its FLAC encoder then writes 24 bits: about three
times the size of 16, and not a bit more music. A source that is lossless itself keeps its depth.
"""
from __future__ import annotations

from yt_dlp.globals import postprocessors
from yt_dlp.postprocessor.ffmpeg import FFmpegExtractAudioPP

from .presets import AUDIO_PP_KEY

LOSSLESS = ('flac', 'alac', 'pcm_', 'ape', 'tta', 'wavpack', 'truehd', 'mlp', 'tak', 'shorten')


class BlokiAudioPP(FFmpegExtractAudioPP):
    """Takes the place of FFmpegExtractAudio."""

    @classmethod
    def pp_key(cls):
        return 'ExtractAudio'               # the name progress messages know it by

    def run_ffmpeg(self, path, out_path, codec, more_opts):
        if codec == 'flac' and not (self.get_audio_codec(path) or '').startswith(LOSSLESS):
            more_opts = [*more_opts, '-sample_fmt', 's16']
        super().run_ffmpeg(path, out_path, codec, more_opts)


# yt-dlp builds its postprocessors by key from this table (see movpp.py)
postprocessors.value.setdefault(AUDIO_PP_KEY + 'PP', BlokiAudioPP)
