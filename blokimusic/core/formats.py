"""What a download is going to give, told before it starts (US-47).

YouTube has H.264 only up to 1080p, so "MP4 (H.264 / AAC)" in 4K means either another codec or a conversion.
The answer comes from yt-dlp itself, with the same options the download uses, so it is not a guess.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import yt_dlp

from .info import picture_size
from .lang import tr
from .models import DownloadRequest
from .options import format_selector, format_sort
from .presets import VIDEO_FORMATS
from .videopp import FPS_SLACK

_NAMES = [(r'avc|[hx]264', 'H.264'), (r'av0?1', 'AV1'), (r'vp0?9', 'VP9'), (r'hev|hvc|[hx]265|bytevc1', 'H.265'),
          (r'vp0?8', 'VP8'), (r'mp4v|mpeg4|h263', 'MPEG-4'), (r'theora', 'Theora')]

_NEEDED = ('id', 'title', 'extractor', 'extractor_key', 'webpage_url', 'duration')


def codec_name(vcodec: str | None) -> str:
    """'avc1.64002a' -> 'H.264'; '' when the site did not tell."""
    raw = (vcodec or '').lower()
    if raw in ('', 'none'):
        return ''
    return next((name for pattern, name in _NAMES if re.match(pattern, raw)), vcodec)


@dataclass(frozen=True)
class VideoPreview:
    size: int                   # 1080 for 1080p; 0 = unknown
    fps: float | None
    codec: str                  # of the site's stream: 'AV1'; '' = unknown
    h264: bool | None           # the picture in the file is H.264; None = unknown
    h264_size: int              # the largest size within the chosen limit that exists in H.264; 0 = none
    slower_fps: bool            # the frame rate has to be lowered by conversion


def preview(info: dict[str, Any], req: DownloadRequest) -> VideoPreview | None:
    """The streams yt-dlp takes for `req` from an analysed video. No network; None when there is no picture."""
    opts = {'quiet': True, 'no_warnings': True, 'simulate': True, 'format': format_selector(req),
            'format_sort': format_sort(req)}
    # only what the selection needs: the captions of a YouTube video alone are thousands of entries
    copy = {k: info[k] for k in _NEEDED if k in info} | {'formats': [dict(f) for f in info.get('formats') or [info]]}
    with yt_dlp.YoutubeDL(opts, auto_init=False) as ydl:        # no extractors: nothing is looked up
        got = ydl.process_ie_result(copy, download=False)
    video = next((f for f in got.get('requested_formats') or [got] if f.get('vcodec') != 'none'), None)
    if video is None:
        return None
    codec, fps = codec_name(video.get('vcodec')), video.get('fps')
    sizes = [picture_size(f) for f in info.get('formats') or [] if codec_name(f.get('vcodec')) == 'H.264']
    slower = bool(req.max_fps and fps and fps > req.max_fps + FPS_SLACK)
    h264 = codec == 'H.264' if codec else None
    if slower and VIDEO_FORMATS[req.video_format].final_pp == 'own':
        h264 = True                                         # videopp.py converts it for the frame rate anyway
    return VideoPreview(picture_size(video), fps, codec, h264,
                        max((s for s in sizes if not req.max_height or s <= req.max_height), default=0), slower)


def video_note(p: VideoPreview | None, req: DownloadRequest) -> str:
    """What to tell on the download page before the download; '' when the file will be what the list says."""
    if p is None:
        return ''
    where = tr('{size}p-ben', size=p.size) if p.size else tr('Ebben a videóban')
    told = []
    if p.h264 is False and req.video_format == 'mp4':
        told.append(tr('{where} csak {codec} van, ezt nem minden tévé és telefon játssza le.', where=where, codec=p.codec))
        if p.h264_size:
            told.append(tr('H.264-ben legfeljebb {size}p.', size=p.h264_size))
    if p.h264 is False and req.video_format == 'mov':
        told.append(tr('{where} csak {codec} van, a MOV-ba viszont H.264 kell: a program átkódolja, hosszú videónál ez '
                       'sokáig tart.', where=where, codec=p.codec))
    if p.slower_fps:
        told.append(tr('{where} csak {fps:.0f} fps van: a program átszámolja {wanted}-ra, hosszú videónál ez sokáig tart.',
                       where=where, fps=p.fps, wanted=req.max_fps))
    return ' '.join(told)
