"""Turns a DownloadRequest into a yt-dlp options dict. Pure: no I/O, easy to test."""
from __future__ import annotations

import os
from typing import Any, Callable

from yt_dlp.postprocessor.metadataparser import MetadataParserPP

from .models import DownloadRequest, Mode
from .presets import AUDIO_FORMATS, AUDIO_PP_KEY, MOV_PP_KEY, MOV_TAGS_PP_KEY, VIDEO_FORMATS
from .text import WIDE_COMMA

# with deno (US-41) YouTube also offers 5.1 sound at a higher bitrate; stereo plays everywhere, so
# surround is only taken when there is nothing else ('<=?': unknown channel counts qualify). The same goes
# for YouTube's '251-drc' kind: that is the sound with its volume levelled, not the original
STEREO = 'ba[audio_channels<=?2][format_id!*="-drc"]'
# what a file name can be made of; yt-dlp puts wide commas inside the names ('Jim Yosef， Ivan Jamile')
NAMES = ('title', 'artist', 'album_artist', 'creator', 'uploader', 'playlist_title')
SUB_LANGS = ['hu', 'hu-HU', 'en', 'en-US', 'en-GB']   # when no language was picked on the info card


def subtitle_plan(req: DownloadRequest) -> tuple[bool, bool]:
    """(embed into the video, keep a separate subtitle file). Only for video; embedding only into
    formats that can hold subtitles, a separate file works with every format."""
    if req.mode is not Mode.VIDEO:
        return False, False
    return bool(req.embed_subtitles and VIDEO_FORMATS[req.video_format].embeds_subtitles), bool(req.subtitle_file)


def subtitle_format(req: DownloadRequest) -> str:
    """SRT everywhere (every player knows it), except inside WEBM, which only takes WebVTT."""
    embed, _ = subtitle_plan(req)
    return 'vtt' if embed and VIDEO_FORMATS[req.video_format].merge == 'webm' else 'srt'


def subtitle_langs(req: DownloadRequest) -> list[str]:
    return list(dict.fromkeys(req.subtitle_langs)) if req.subtitle_langs else list(SUB_LANGS)


def format_selector(req: DownloadRequest) -> str:
    """yt-dlp format selector. Filters use '<=?' so formats with unknown size still qualify,
    and the last alternatives fall back to 'whatever is best' so a download never fails
    just because the exact limit is not available."""
    if req.mode is Mode.AUDIO:
        return f'{STEREO}/ba/b'
    flt = ''
    if req.max_height:
        flt += f'[height<=?{int(req.max_height)}]'
    if req.max_fps:
        flt += f'[fps<=?{int(req.max_fps)}]'
    tiers = [flt, ''] if flt else ['']
    return '/'.join(f'bv*{t}+({STEREO}/ba)/b{t}' for t in tiers)


def format_sort(req: DownloadRequest) -> list[str]:
    if req.mode is Mode.AUDIO:
        return ['lang', 'abr', 'asr']       # the original language first: a dubbed track may have more bits
    vf = VIDEO_FORMATS[req.video_format]
    if req.video_format == 'mov':
        # US-45: MOV holds H.264/HEVC only. The chosen quality counts first; at the same size H.264 wins
        # (even at a lower frame rate), so VP9/AV1 is taken, and re-encoded by movpp, only when needed
        return ['res', *vf.sort, 'fps']
    sort = ['res', 'fps', *vf.sort]
    if req.prefer_h264 and 'vcodec:h264' not in sort:
        sort += ['vcodec:h264', 'acodec:aac']
    return sort


def output_template(req: DownloadRequest) -> str:
    tmpl = (req.filename_template or '%(title)s').strip()
    if req.playlist:
        tmpl = '%(playlist_title,playlist_id|Lista)s/%(playlist_index|0)02d - ' + tmpl
    return tmpl + '.%(ext)s'


def postprocessors(req: DownloadRequest) -> list[dict[str, Any]]:
    pps: list[dict[str, Any]] = []
    if req.mode is Mode.AUDIO:
        af = AUDIO_FORMATS[req.audio_format]
        pps.append({'key': 'FFmpegThumbnailsConvertor', 'format': 'jpg', 'when': 'before_dl'})
        pps.append({
            'key': AUDIO_PP_KEY,
            'preferredcodec': af.codec,
            'preferredquality': None if af.lossless else str(req.audio_bitrate),
            'nopostoverwrites': False,
        })
        pps.append({'key': 'MetadataParser', 'when': 'pre_process', 'actions': [
            (MetadataParserPP.Actions.REPLACE, name, WIDE_COMMA, ', ') for name in NAMES]})
        # tags + cover are written by our own Tagger after the move (see engine.py)
        return pps

    vf = VIDEO_FORMATS[req.video_format]
    embed_subs, keep_subs = subtitle_plan(req)
    if embed_subs or keep_subs:
        pps.append({'key': 'FFmpegSubtitlesConvertor', 'format': subtitle_format(req), 'when': 'before_dl'})
    if req.embed_thumbnail and vf.embeds_thumbnail:
        pps.append({'key': 'FFmpegThumbnailsConvertor', 'format': 'jpg', 'when': 'before_dl'})
    if vf.final_pp == 'mov':
        pps.append({'key': MOV_PP_KEY})
    else:
        key = 'FFmpegVideoRemuxer' if vf.final_pp == 'remux' else 'FFmpegVideoConvertor'
        pps.append({'key': key, 'preferedformat': vf.key})
    if embed_subs:
        # already_have_subtitle=True keeps the subtitle files after embedding (when a file was asked for too)
        pps.append({'key': 'FFmpegEmbedSubtitle', 'already_have_subtitle': keep_subs})
    pps.append({'key': 'FFmpegMetadata', 'add_metadata': True, 'add_chapters': True, 'add_infojson': False})
    if req.embed_thumbnail and vf.embeds_thumbnail:
        if vf.final_pp == 'mov':
            pps.append({'key': MOV_TAGS_PP_KEY})      # EmbedThumbnail needs a tag block to put the cover in
        pps.append({'key': 'EmbedThumbnail', 'already_have_thumbnail': False})
    return pps


def build_ydl_opts(
    req: DownloadRequest,
    temp_dir: str,
    progress_hook: Callable[[dict], None] | None = None,
    pp_hook: Callable[[dict], None] | None = None,
    logger: Any = None,
    careful: bool = False,
) -> dict[str, Any]:
    """`careful`: the second try after an error, over one connection."""
    pieces = 1 if careful else max(1, int(req.concurrent_fragments))
    want_thumb = req.mode is Mode.AUDIO or (
        req.embed_thumbnail and VIDEO_FORMATS[req.video_format].embeds_thumbnail)
    want_subs = any(subtitle_plan(req))
    opts: dict[str, Any] = {
        'format': format_selector(req),
        'format_sort': format_sort(req),
        'outtmpl': {'default': output_template(req)},
        'paths': {'home': os.path.abspath(req.output_dir), 'temp': os.path.abspath(temp_dir)},
        'noplaylist': not req.playlist,
        'ignoreerrors': 'only_download' if req.playlist else False,
        'writethumbnail': want_thumb,
        'writesubtitles': want_subs,
        # automatic captions only for languages picked by hand on the info card, and only where the
        # site has no subtitle made by a person (yt-dlp prefers those)
        'writeautomaticsub': want_subs and bool(req.subtitle_langs),
        'subtitleslangs': subtitle_langs(req) if want_subs else [],
        'postprocessors': postprocessors(req),
        'retries': req.retries,
        'fragment_retries': req.retries,
        'extractor_retries': 3,
        'file_access_retries': 5,
        'socket_timeout': 30,
        'concurrent_fragment_downloads': pieces,
        'continuedl': True,
        'overwrites': False,
        'windowsfilenames': True,
        'trim_file_name': 180,
        'quiet': True,
        'no_warnings': True,
        'noprogress': True,
        'color': {'stdout': 'never', 'stderr': 'never'},
    }
    if req.playlist and req.playlist_items:
        opts['playlist_items'] = ','.join(str(i) for i in sorted(set(req.playlist_items)))
    if req.mode is Mode.VIDEO:
        opts['merge_output_format'] = VIDEO_FORMATS[req.video_format].merge
    if req.cookies_browser:
        opts['cookiesfrombrowser'] = (req.cookies_browser.lower(),)
    if progress_hook:
        opts['progress_hooks'] = [progress_hook]
    if pp_hook:
        opts['postprocessor_hooks'] = [pp_hook]
    if logger is not None:
        opts['logger'] = logger
    return opts
