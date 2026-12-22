"""Downloads that come in pieces (HLS, DASH, and YouTube files cut up here).

Safe continue (US-53): yt-dlp saves next to the .part file how many pieces are already in it. With
several pieces coming at once its progress hook overwrites that number from the download threads, so for
a moment it can be higher than the truth; a pause in that moment would leave out pieces when continuing.
The name of the piece being written holds the right number, so that is what we save.

Several connections (US-52): yt-dlp fetches a YouTube file in chunks, one after the other. PiecesPP turns
the chunks into pieces, so they come side by side ("Párhuzamos darabok" in the settings).
"""
from __future__ import annotations

import re
from typing import Any

from yt_dlp.downloader.fragment import FragmentFD
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import update_url_query

MIN_PIECE = 1 << 20
MAX_CONNECTIONS = 16         # of a whole playlist

_PIECE = re.compile(r'-Frag(\d+)$')
_write_ytdl_file = getattr(FragmentFD, '_write_ytdl_file', None)


def _write_true_index(self, ctx):
    m = _PIECE.search(ctx.get('fragment_filename_sanitized') or '')
    if m:
        ctx = {**ctx, 'fragment_index': int(m.group(1))}
    return _write_ytdl_file(self, ctx)


if _write_ytdl_file is not None and _write_ytdl_file.__name__ != '_write_true_index':
    FragmentFD._write_ytdl_file = _write_true_index


def pieces_per_item(items: int, chosen: int) -> int:
    """How many connections one of `items` parallel downloads may use, when `chosen` is the setting."""
    return max(1, min(chosen, MAX_CONNECTIONS // max(1, items)))


def cut_into_pieces(fmt: dict[str, Any], connections: int) -> bool:
    """Turns one YouTube format into pieces for `connections` parallel connections; False = left alone.

    The same thing as yt-dlp's own `youtube:formats=dashy`, but for the chosen format only: that option
    drops every format of unknown size, and would already have to be set for the analysis.
    """
    chunk = (fmt.get('downloader_options') or {}).get('http_chunk_size')
    size = fmt.get('filesize')
    if connections < 2 or not chunk or not size or fmt.get('protocol') not in ('http', 'https'):
        return False
    piece = min(int(chunk), max(MIN_PIECE, -(-size // (2 * connections))))
    if size <= piece:
        return False
    fmt['fragments'] = [
        {'url': update_url_query(fmt['url'], {'range': f'{start}-{min(start + piece, size) - 1}'})}
        for start in range(0, size, piece)]
    fmt['protocol'] = 'http_dash_segments'
    fmt.pop('downloader_options')
    return True


class PiecesPP(PostProcessor):
    """Runs before each download (when='before_dl')."""

    def run(self, info):
        params = self._downloader.params
        cut = False
        if str(info.get('extractor_key') or '').startswith('Youtube') and not info.get('is_live'):
            connections = params.get('concurrent_fragment_downloads') or 1
            cut = any([cut_into_pieces(f, connections) for f in info.get('requested_formats') or [info]])
        # yt-dlp leaves out a piece it cannot get. That is right for a stream with a missing bit,
        # but a file cut up here must be whole, or fail
        params['skip_unavailable_fragments'] = not cut
        return [], info
