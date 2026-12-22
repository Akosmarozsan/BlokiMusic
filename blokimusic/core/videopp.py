"""Our own yt-dlp postprocessors for video files: the file is what the list promised (US-45, US-47).

BlokiVideo   puts the video into an MP4 or MOV, converting only what does not belong there. FFmpeg refuses
             VP9 and AV1 in a MOV ("vp9 only supported in MP4"). An MP4 holds them, but not every television
             and phone plays them, so there the user decides (`h264`). The sound is AAC in both. A frame rate
             higher than asked for (`max_fps`) is lowered in the same step.
BlokiFps     the frame rate for the other kinds of file. YouTube's 720p of a 60 fps video exists only with
             60 fps; choosing by frame rate gave 480p instead.
BlokiMovTags an empty tag block for the cover of a MOV.
"""
from __future__ import annotations

import os
from typing import Any

from mutagen.mp4 import MP4
from yt_dlp.globals import postprocessors
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
from yt_dlp.utils import prepend_extension, replace_extension

from .presets import FPS_PP_KEY, MOV_TAGS_PP_KEY, VIDEO_PP_KEY

# what each container may hold without conversion
VIDEO = {
    'mov': frozenset({'h264', 'hevc', 'mpeg4', 'mjpeg', 'prores', 'png'}),
    'mp4': frozenset({'h264', 'hevc', 'av1', 'vp9', 'mpeg4', 'mpeg2video', 'mpeg1video'}),
}
AUDIO = {
    'mov': frozenset({'aac', 'mp3', 'alac', 'ac3', 'pcm_s16le', 'pcm_s24le'}),
    'mp4': frozenset({'aac'}),
}
COVER = frozenset({'mjpeg', 'png'})
FPS_SLACK = 0.5             # 30.02 fps is still 30


def _h264(out: int | str, any_player: bool = True, rate: str = '') -> list[str]:
    """`any_player`: 8-bit 4:2:0, the only kind every device decodes; otherwise the pixels stay as they are.
    `rate`: the lower frame rate, if needed."""
    even = 'crop=trunc(iw/2)*2:trunc(ih/2)*2'           # H.264 has no odd sizes, VP9 and AV1 have
    return [f'-c:{out}', 'libx264', f'-preset:{out}', 'veryfast', f'-crf:{out}', '20',
            *([f'-pix_fmt:{out}', 'yuv420p'] if any_player else []),
            f'-filter:{out}', f'fps={rate},{even}' if rate else even]


def codec_options(streams: list[dict[str, Any]], container: str, h264: bool = False,
                  max_fps: float | None = None) -> tuple[list[str], bool]:
    """FFmpeg output options for these ffprobe streams; True when something has to be converted.
    `h264`: no other picture codec will do. A picture converted for its frame rate becomes H.264 too."""
    opts: list[str] = []
    changed = False
    out = 0
    for s in streams:
        kind, codec = s.get('codec_type'), s.get('codec_name')
        if kind not in ('video', 'audio', 'subtitle'):
            continue                                    # data / chapter tracks: there is no place for them
        opts += ['-map', f'0:{s["index"]}']
        cover = bool((s.get('disposition') or {}).get('attached_pic'))
        if kind == 'video' and cover:
            new = [] if codec in COVER else [f'-c:{out}', 'mjpeg']
        elif kind == 'video':
            rate = lower_rate(s.get('avg_frame_rate') or '', max_fps) if max_fps else None
            fits = codec in ({'h264'} if h264 else VIDEO[container])
            new = [] if fits and not rate else _h264(out, rate=rate or '')
        elif kind == 'audio':
            new = [] if codec in AUDIO[container] else [f'-c:{out}', 'aac', f'-b:{out}', '192k']
        else:
            new = [] if codec == 'mov_text' else [f'-c:{out}', 'mov_text']
        opts += new or [f'-c:{out}', 'copy']
        changed = changed or bool(new)
        out += 1
    return opts, changed


class BlokiVideoPP(FFmpegPostProcessor):
    """Takes the place of FFmpegVideoRemuxer for MP4 and MOV."""

    def __init__(self, downloader=None, container='mp4', h264=False, max_fps=None):
        super().__init__(downloader)
        self._container, self._only_h264, self._max_fps = container, h264, max_fps

    def run(self, info):
        src, ext = info['filepath'], info['ext'].lower()
        opts, changed = codec_options(self.get_metadata_object(src).get('streams', []), self._container,
                                      self._only_h264, self._max_fps)
        if ext == self._container and not changed:
            return [], info
        out = replace_extension(src, self._container, ext)
        self.to_screen(f'{"Converting" if changed else "Remuxing"} to {self._container}; Destination: {out}')
        _write(self, src, out, opts)
        info['filepath'] = out
        info['format'] = info['ext'] = self._container
        return [src] if out != src else [], info


def _write(pp: FFmpegPostProcessor, src: str, out: str, opts: list[str]) -> None:
    """Runs FFmpeg; when the file keeps its name, through a file beside it."""
    if out != src:
        pp.run_ffmpeg(src, out, opts)
        return
    temp = prepend_extension(src, 'temp')
    pp.run_ffmpeg(src, temp, opts)
    os.replace(temp, src)


def lower_rate(rate: str, limit: float) -> str | None:
    """'60000/1001' with limit 30 -> '60000/2002' (every second picture); None = it is low enough, or unknown."""
    try:
        num, den = (int(x) for x in rate.split('/'))
        fps = num / den
    except (ValueError, ZeroDivisionError):
        return None
    if fps <= limit + FPS_SLACK:
        return None
    step = 2
    while fps / step > limit + FPS_SLACK:
        step += 1
    return f'{num}/{den * step}'


class BlokiFpsPP(FFmpegPostProcessor):
    def __init__(self, downloader=None, limit=30):
        super().__init__(downloader)
        self._limit = limit

    def run(self, info):
        src = info['filepath']
        streams = self.get_metadata_object(src).get('streams', [])
        rate = next((s.get('avg_frame_rate') or '' for s in streams if s.get('codec_type') == 'video'), '')
        lower = lower_rate(rate, self._limit)
        if not lower:
            return [], info
        ext = info['ext'].lower()
        codec = (['-c:v:0', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '5', '-row-mt', '1',
                  '-b:v:0', '0', '-crf:v:0', '30', '-filter:v:0', f'fps={lower}'] if ext == 'webm'
                 else _h264('v:0', any_player=ext != 'mkv', rate=lower))        # an MKV may hold HDR (10-bit)
        self.to_screen(f'Lowering the frame rate from {rate} to {lower}')
        _write(self, src, src, [*self.stream_copy_opts(), *codec])
        return [], info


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
for _key, _pp in ((VIDEO_PP_KEY, BlokiVideoPP), (FPS_PP_KEY, BlokiFpsPP), (MOV_TAGS_PP_KEY, BlokiMovTagsPP)):
    postprocessors.value.setdefault(_key + 'PP', _pp)
