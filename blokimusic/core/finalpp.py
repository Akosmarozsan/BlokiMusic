"""The last step of a video, with fewer writes to the drive (US-65).

yt-dlp puts picture and sound together, then writes the whole file again for the tags, and MP4 files twice
each time ('faststart': the index goes from the end to the beginning); the cover pushes everything further once
more. Seven times the size of an MP4 was written, nine times that of a MOV. Now the steps in between leave the
index at the end (NO_FASTSTART), and BlokiFinal writes tags, chapters and cover at once, with room kept for the
index at the beginning. The finished file is the same kind as before.

Should that not work with a file, yt-dlp's own steps follow.
"""
from __future__ import annotations

import os
from typing import Any

from yt_dlp.globals import postprocessors
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.postprocessor.embedthumbnail import EmbedThumbnailPP
from yt_dlp.postprocessor.ffmpeg import FFmpegMetadataPP
from yt_dlp.utils import PostProcessingError

from .presets import FINAL_PP_KEY

FASTSTART, NO_FASTSTART = ['-movflags', '+faststart'], ['-movflags', '-faststart']
COVERS = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png'}
SPARE = 128 << 10           # bytes: the short tags, and what the index grows by when the file is written again
CHAPTER = 1024              # bytes of the index for one chapter


def index_size(path: str) -> int | None:
    """The size of an MP4's index ('moov'); None when it has none, or not all of it in one place."""
    size, found = os.path.getsize(path), None
    with open(path, 'rb') as f:
        at = 0
        while at + 8 <= size:
            f.seek(at)
            head = f.read(16)
            length, kind = int.from_bytes(head[:4], 'big'), head[4:8]
            if length == 1:
                length = int.from_bytes(head[8:16], 'big')
            if kind == b'moof' or 0 < length < 8:
                return None
            if kind == b'moov':
                found = length
            if not length:                       # up to the end of the file
                break
            at += length
    return found


class BlokiFinalPP(FFmpegMetadataPP):
    """Takes the place of FFmpegMetadata and EmbedThumbnail for MP4 and MKV."""

    def __init__(self, downloader=None, cover=True):
        super().__init__(downloader, add_metadata=True, add_chapters=True, add_infojson=False)
        self._cover = cover
        self._movflags, self._inputs, self._more = FASTSTART, [], []

    def _configuration_args(self, exe, keys=None, **kwargs):
        got = super()._configuration_args(exe, keys, **kwargs)
        return [*got, *self._movflags] if '' in (keys or []) else got        # '': for the file that is written

    def run_ffmpeg_multiple_files(self, input_paths, out_path, opts, **kwargs):
        inputs = [p for p in input_paths if p]
        more = [str(len(inputs)) + o[len('COVER'):] if o.startswith('COVER') else o for o in self._more]
        return super().run_ffmpeg_multiple_files([*inputs, *self._inputs], out_path, [*opts, *more], **kwargs)

    @PostProcessor._restrict_to(images=False)
    def run(self, info):
        cover = self._cover_file(info) if self._cover else None
        try:
            self._plan(info, cover)
        except (PostProcessingError, OSError, ValueError) as e:
            self.write_debug(f'not at once: {e}')
            return self._one_by_one(info)
        try:
            done, info = super().run(info)
        except PostProcessingError as e:
            self.write_debug(f'not at once: {e}')
            return self._one_by_one(info)
        if cover:
            self._delete_downloaded_files(cover, info=info)
        return done, info

    def _one_by_one(self, info):
        self._movflags, self._inputs, self._more = FASTSTART, [], []
        done, info = super().run(info)
        if self._cover:
            more, info = EmbedThumbnailPP(self._downloader).run(info)
            done = [*done, *more]
        return done, info

    @staticmethod
    def _cover_file(info: dict[str, Any]) -> str | None:
        """The one EmbedThumbnail would take."""
        path = next((t['filepath'] for t in reversed(info.get('thumbnails') or []) if t.get('filepath')), None)
        return path if path and os.path.exists(path) else None

    def _plan(self, info: dict[str, Any], cover: str | None) -> None:
        path, ext = info['filepath'], info['ext'].lower()
        self._movflags, self._inputs, self._more = NO_FASTSTART, [], []
        mime = COVERS.get(os.path.splitext(cover)[1].lower()) if cover else None
        streams = self.get_metadata_object(path).get('streams', []) if cover else []
        if cover and (not mime or any((s.get('disposition') or {}).get('attached_pic') for s in streams)):
            raise ValueError('a cover of another kind, or one that is there already')
        if ext == 'mp4':
            index = index_size(path)
            if index is None:
                raise ValueError('no index')
            text = len(str(info.get('description') or '').encode('utf-8', 'replace'))     # it is written twice
            room = (index + index // 8 + SPARE + 2 * text + CHAPTER * len(info.get('chapters') or [])
                    + (os.path.getsize(cover) if cover else 0))
            self._more = ['-moov_size', str(room)]
            if cover:
                pictures = sum(s.get('codec_type') == 'video' for s in streams)
                self._inputs = [cover]
                self._more += ['-map', 'COVER:v', f'-disposition:v:{pictures}', 'attached_pic']
        elif cover and ext == 'mkv':
            attached = sum(s.get('codec_type') == 'attachment' for s in streams)
            self._more = ['-attach', self._ffmpeg_filename_argument(cover),
                          f'-metadata:s:t:{attached}', f'mimetype={mime}',
                          f'-metadata:s:t:{attached}', f'filename=cover{".png" if mime.endswith("png") else ".jpg"}']


def fits() -> bool:
    """Has this yt-dlp all that BlokiFinal builds on? A newer engine is asked before it is used (core/trial.py)."""
    return all(callable(getattr(FFmpegMetadataPP, name, None)) for name in (
        '_configuration_args', 'run_ffmpeg_multiple_files', 'get_metadata_object', '_delete_downloaded_files',
        '_ffmpeg_filename_argument', '_restrict_to'))


postprocessors.value.setdefault(FINAL_PP_KEY + 'PP', BlokiFinalPP)
