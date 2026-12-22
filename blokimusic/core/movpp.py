"""MOV that never fails on the codec (US-45, B6).

FFmpeg's MOV muxer refuses VP9 and AV1 ("vp9 only supported in MP4"), and YouTube's best quality is
often one of those. At the chosen size the sort order prefers H.264 for MOV (options.py); when a site
has that size only in VP9/AV1, this step re-encodes only what MOV cannot hold (video to H.264, audio to
AAC, subtitles to mov_text) and copies the rest, instead of yt-dlp's plain remux that would fail.
"""
from __future__ import annotations

from typing import Any

from mutagen.mp4 import MP4
from yt_dlp.globals import postprocessors
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
from yt_dlp.utils import replace_extension

from .presets import MOV_PP_KEY, MOV_TAGS_PP_KEY

MOV_VIDEO = frozenset({'h264', 'hevc', 'mpeg4', 'mjpeg', 'prores', 'png'})
MOV_AUDIO = frozenset({'aac', 'mp3', 'alac', 'ac3', 'pcm_s16le', 'pcm_s24le'})
MOV_COVER = frozenset({'mjpeg', 'png'})


def mov_codec_options(streams: list[dict[str, Any]]) -> tuple[list[str], bool]:
    """FFmpeg output options for a MOV from these ffprobe streams; True when the video is re-encoded."""
    opts: list[str] = []
    recoded = False
    out = 0
    for s in streams:
        kind, codec = s.get('codec_type'), s.get('codec_name')
        if kind not in ('video', 'audio', 'subtitle'):
            continue                                    # data / chapter tracks: MOV has no place for them
        opts += ['-map', f'0:{s["index"]}']
        cover = bool((s.get('disposition') or {}).get('attached_pic'))
        if kind == 'video' and cover:
            opts += [f'-c:{out}', 'copy' if codec in MOV_COVER else 'mjpeg']
        elif kind == 'video' and codec not in MOV_VIDEO:
            opts += [f'-c:{out}', 'libx264', f'-preset:{out}', 'veryfast', f'-crf:{out}', '20',
                     f'-pix_fmt:{out}', 'yuv420p']
            recoded = True
        elif kind == 'audio' and codec not in MOV_AUDIO:
            opts += [f'-c:{out}', 'aac', f'-b:{out}', '192k']
        elif kind == 'subtitle' and codec != 'mov_text':
            opts += [f'-c:{out}', 'mov_text']
        else:
            opts += [f'-c:{out}', 'copy']
        out += 1
    return opts, recoded


class BlokiMovPP(FFmpegPostProcessor):
    """Takes the place of FFmpegVideoRemuxer for MOV."""

    def run(self, info):
        src, ext = info['filepath'], info['ext'].lower()
        if ext == 'mov':
            return [], info
        streams = self.get_metadata_object(src).get('streams', [])
        opts, recoded = mov_codec_options(streams)
        out = replace_extension(src, 'mov', ext)
        self.to_screen(('Converting video to H.264 for MOV' if recoded else 'Remuxing to MOV')
                       + f'; Destination: {out}')
        self.run_ffmpeg(src, out, opts)
        info['filepath'] = out
        info['format'] = info['ext'] = 'mov'
        return [src], info


class BlokiMovTagsPP(PostProcessor):
    """FFmpeg's MOV files have no iTunes-style tag block, and yt-dlp's EmbedThumbnail then gives up on the
    cover with only a warning. An empty block in place, it writes the cover as in an MP4."""

    def run(self, info):
        try:
            f = MP4(info['filepath'])
            if f.tags is None:
                f.add_tags()
                f.save()
        except Exception as e:                      # no cover is better than no video
            self.report_warning(f'no tag block for the cover: {e}')
        return [], info


# yt-dlp builds its postprocessors by key from this table (the plugin system fills it the same way)
postprocessors.value.setdefault(MOV_PP_KEY + 'PP', BlokiMovPP)
postprocessors.value.setdefault(MOV_TAGS_PP_KEY + 'PP', BlokiMovTagsPP)
