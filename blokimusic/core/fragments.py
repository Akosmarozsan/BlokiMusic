"""Downloads that come in pieces (HLS, DASH, and YouTube files cut up here).

Safe continue (US-53): yt-dlp saves next to the .part file how many pieces are already in it. With
several pieces coming at once its progress hook overwrites that number from the download threads, so for
a moment it can be higher than the truth; a pause in that moment would leave out pieces when continuing.
The name of the piece being written holds the right number, so that is what we save.
A refused piece did harm in the same way (US-58): its download thread closed the file while another piece was
being written into it, and that one was then missing after continuing. Now only the writing thread closes it.
An HLS stream is also read differently when it goes on: its first piece (EXT-X-MAP) comes again and sets
the count back, so after a second pause the pieces were there twice; and the pieces already here were not
counted when working out the key (AES-128 without IV) and the place (EXT-X-BYTERANGE) of the others. So
the list is read as if nothing was here yet, and what is here is left out of it afterwards.

Several connections (US-52): yt-dlp fetches a YouTube file in chunks, one after the other. PiecesPP turns
the chunks into pieces, so they come side by side ("Párhuzamos darabok" in the settings).

Both together: the number of connections can be another one when a download continues (the automatic retry
uses one, a playlist's share depends on the settings), and with it the size of the pieces. So a
half-finished file keeps the pieces it was begun with; they are noted down next to it ('.pieces').
With the size, that also tells when another stream comes under the same name (US-57: the quick and the
complete lookup may choose differently): what is there of the first one is not continued then.

How far it is: yt-dlp guesses the size of such a file from the pieces, and with several coming at once it
guesses too much (15% was shown when 82% was here). It also leaves out the pieces that were here before a
pause. The size is known, so arrived() works it out from that.
"""
from __future__ import annotations

import glob
import json
import os
import re
import threading
from typing import Any

from yt_dlp.downloader.fragment import FragmentFD
from yt_dlp.downloader.hls import HlsFD
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import update_url_query

MIN_PIECE = 1 << 20
MAX_CONNECTIONS = 16         # of a whole playlist

SIZE, HERE = '_blokimusic_size', '_blokimusic_here'      # of a file cut up here: all of it; its pieces from before
PARTS = '_blokimusic_parts'         # of a video in two files: format -> how much of the whole it is

_PIECE = re.compile(r'-Frag(\d+)$')
_write_ytdl_file = getattr(FragmentFD, '_write_ytdl_file', None)


def _write_true_index(self, ctx):
    m = _PIECE.search(ctx.get('fragment_filename_sanitized') or '')
    if m:
        ctx = {**ctx, 'fragment_index': int(m.group(1))}
    return _write_ytdl_file(self, ctx)


if _write_ytdl_file is not None and _write_ytdl_file.__name__ != '_write_true_index':
    FragmentFD._write_ytdl_file = _write_true_index


class _PiecesFile:
    """The file the pieces are written into; only the thread that writes it can close it."""

    def __init__(self, stream):
        self._stream, self._writer = stream, threading.get_ident()

    def close(self) -> None:
        if threading.get_ident() == self._writer:
            self._stream.close()

    def __getattr__(self, name):
        return getattr(self._stream, name)


_load_pieces = FragmentFD.download_and_append_fragments


def _load_pieces_safely(self, ctx, *args, **kwargs):
    ctx['dest_stream'] = _PiecesFile(ctx['dest_stream'])
    return _load_pieces(self, ctx, *args, **kwargs)


if _load_pieces.__name__ != '_load_pieces_safely':
    FragmentFD.download_and_append_fragments = _load_pieces_safely

_start_hls, _load_hls = HlsFD._prepare_and_start_frag_download, HlsFD.download_and_append_fragments


def _start_from_the_beginning(self, ctx, info_dict):
    _start_hls(self, ctx, info_dict)
    ctx['pieces_here'], ctx['fragment_index'] = ctx['fragment_index'], 0


def _load_what_is_missing(self, ctx, fragments, info_dict, **kwargs):
    ctx['fragment_index'] = here = ctx.pop('pieces_here', 0)
    return _load_hls(self, ctx, [f for f in fragments if f['frag_index'] > here], info_dict, **kwargs)


if _start_hls.__name__ != '_start_from_the_beginning':
    HlsFD._prepare_and_start_frag_download = _start_from_the_beginning
    HlsFD.download_and_append_fragments = _load_what_is_missing


def pieces_per_item(items: int, chosen: int) -> int:
    """How many connections one of `items` parallel downloads may use, when `chosen` is the setting."""
    return max(1, min(chosen, MAX_CONNECTIONS // max(1, items)))


def _read(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _write(path: str, data: dict[str, Any]) -> None:
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)


def _forget_pieces(path: str) -> None:
    """Deletes the pieces waiting to be put into the half-finished file, but not the file."""
    for kind in ('.ytdl', '.pieces', '.part-Frag*'):
        for p in glob.glob(glob.escape(path) + kind):
            os.remove(p)


def _starts(path: str, size: int, piece: int) -> list[int]:
    """Where the pieces of the file at `path` begin, going on with what is there of it."""
    part = path + '.part'
    have = os.path.getsize(part) if os.path.isfile(part) else 0
    old = _read(path + '.pieces')
    if old.get('size') == size and old.get('starts'):
        done = _read(path + '.ytdl').get('downloader', {}).get('current_fragment', {}).get('index', 0)
        if [*old['starts'], size][done:done + 1] == [have]:
            return old['starts']
    _forget_pieces(path)
    if have > size or old.get('size', size) != size:     # the beginning of another file
        os.remove(part)
        have = 0
    starts = list(range(have, size, piece))
    if have:                                     # came in one go so far: that is one piece, and it is done
        starts.insert(0, 0)
        _write(path + '.ytdl', {'downloader': {'current_fragment': {'index': 1}}})
    _write(path + '.pieces', {'size': size, 'starts': starts})
    return starts


def _in_one_go(path: str, size: int | None) -> None:
    """The file at `path` comes, or goes on, over one connection; what is there of another file is deleted."""
    before = _read(path + '.pieces').get('size')
    _forget_pieces(path)
    if before and size and before != size and os.path.isfile(path + '.part'):
        os.remove(path + '.part')
    if size and os.path.isdir(os.path.dirname(path)):
        _write(path + '.pieces', {'size': size})


def cut_into_pieces(fmt: dict[str, Any], connections: int, path: str = '') -> bool:
    """Turns one YouTube format into pieces for `connections` parallel connections; False = left alone.
    `path`: the file it is downloaded into (without '.part').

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
    starts = _starts(path, size, piece) if path else list(range(0, size, piece))
    fmt['fragments'] = [
        {'url': update_url_query(fmt['url'], {'range': f'{start}-{end - 1}'})}
        for start, end in zip(starts, [*starts[1:], size])]
    fmt['protocol'] = 'http_dash_segments'
    fmt.pop('downloader_options')
    fmt[SIZE] = size
    # one that is still on its way ('.part' at the end too) is counted by yt-dlp when it goes on
    fmt[HERE] = sum(os.path.getsize(p) for p in glob.glob(glob.escape(path) + '.part-Frag*') if not p.endswith('.part')) if path else 0
    return True


def arrived(report: dict[str, Any]) -> tuple[int, int | None]:
    """(bytes here, bytes in all or None) out of a progress report of yt-dlp."""
    info, done = report.get('info_dict') or {}, report.get('downloaded_bytes') or 0
    if info.get(SIZE):
        return min(done + info[HERE], info[SIZE]), info[SIZE]
    return done, report.get('total_bytes') or report.get('total_bytes_estimate')


def _weights(formats: list[dict[str, Any]]) -> list[int]:
    """Their sizes, or when the site does not tell those, about what they usually are to each other."""
    sizes = [int(f.get('filesize') or f.get('filesize_approx') or 0) for f in formats]
    return sizes if all(sizes) else [1 if f.get('vcodec') == 'none' else 9 for f in formats]


def of_all(info: dict[str, Any], percent: float) -> float:
    """US-79: picture and sound often come as two files, one after the other. `percent` of the one that
    `info` is about -> percent of them together."""
    parts = info.get(PARTS) or {}
    if info.get('format_id') not in parts:
        return percent
    at, weights = list(parts).index(info['format_id']), list(parts.values())
    return (100.0 * sum(weights[:at]) + percent * weights[at]) / sum(weights)


class PiecesPP(PostProcessor):
    """Runs before each download (when='before_dl')."""

    def _path(self, info: dict[str, Any], fmt: dict[str, Any]) -> str:
        """The file yt-dlp is going to download this format into."""
        path = self._downloader.prepare_filename(info, 'temp')
        if not info.get('requested_formats'):
            return path
        return f'{os.path.splitext(path)[0]}.f{fmt["format_id"]}.{fmt["ext"]}'

    def run(self, info):
        params = self._downloader.params
        formats = info.get('requested_formats') or []
        info[PARTS] = dict(zip([f.get('format_id') for f in formats], _weights(formats)))
        youtube = (str(info.get('extractor_key') or '').startswith('Youtube') and not info.get('is_live')
                   and info.get('live_status') not in ('is_live', 'post_live'))
        if youtube:
            connections = params.get('concurrent_fragment_downloads') or 1
            for f in formats or [info]:
                path = self._path(info, f)
                if not cut_into_pieces(f, connections, path) and f.get('protocol') in ('http', 'https'):
                    _in_one_go(path, f.get('filesize'))
            # _Downloader.run() may allow holes (US-58), but YouTube refuses all the pieces after the first one or
            # two (US-57): its file must be whole, or fail
            params['skip_unavailable_fragments'] = False
        return [], info
