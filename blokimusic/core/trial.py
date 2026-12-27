"""Tries out a freshly downloaded engine (US-42), in a process of its own: BlokiMusic --motor-proba.

A yt-dlp that merely starts is not enough: this program builds on some of its insides (pieces, MOV, "Mégse"
during a conversion), and the installed program may lack a module the new one needs.
"""
from __future__ import annotations

import functools
import http.server
import importlib
import os
import tempfile
import threading

from . import motor


class _Clip(http.server.BaseHTTPRequestHandler):
    """One tiny 'video' on this computer: enough for yt-dlp to go through a whole analysis."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = b'\0\0\0\x18ftypmp42' + bytes(1000)
        self.send_response(200)
        self.send_header('Content-Type', 'video/mp4')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command == 'GET':
            self.wfile.write(body)

    do_HEAD = do_GET


def check(folder: str) -> None:
    """Raises when the engine in `folder` cannot do what the program needs."""
    motor.use(folder)
    yt_dlp = importlib.import_module('yt_dlp')
    if not os.path.abspath(yt_dlp.__file__).startswith(os.path.abspath(folder)):
        raise RuntimeError(f'nem az új motor indult el: {yt_dlp.__file__}')
    importlib.import_module('yt_dlp.extractor._extractors')     # every site, not only the lazy list
    from . import conversion, engine, finalpp, fragments
    from .job import Job
    from .models import DownloadRequest, Mode
    from .system import engine_features

    feats = engine_features()
    if not feats['ejs']:
        raise RuntimeError('hiányoznak a YouTube-szkriptek (yt-dlp-ejs)')
    if importlib.util.find_spec('curl_cffi') and not feats['impersonate']:
        raise RuntimeError('nem tud böngészőként kapcsolódni (curl_cffi)')
    if fragments._write_ytdl_file is None:
        raise RuntimeError('a szünet utáni folytatás nem lenne biztonságos')
    if yt_dlp.postprocessor.ffmpeg.Popen is not conversion.StoppablePopen:
        raise RuntimeError('az átalakítás nem lenne megszakítható')
    if not finalpp.fits():
        raise RuntimeError('a videók címkéi és borítója nem készülne el')

    os.environ['no_proxy'] = os.environ['NO_PROXY'] = '127.0.0.1'
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Clip))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as out:
        eng = engine.Engine()
        for mode in Mode:                       # every option and step a download uses
            req = DownloadRequest(url='x', output_dir=out, mode=mode, embed_subtitles=True)
            with engine._Downloader(eng._base(), req, threading.Event(), Job(), lambda *a: None, 0, eng._songs):
                pass
        info = eng.fetch_info(f'http://127.0.0.1:{httpd.server_address[1]}/proba.mp4')
    httpd.shutdown()
    if info.title != 'proba':
        raise RuntimeError(f'az elemzés rossz címet adott: {info.title!r}')


def run(folder: str, answer: str) -> int:
    """Writes 'OK' or the reason into the file `answer` (the installed program has no console)."""
    try:
        check(folder)
        text, code = 'OK', 0
    except BaseException as e:
        text, code = f'{type(e).__name__}: {e}', 1
    with open(answer, 'w', encoding='utf-8') as f:
        f.write(text)
    return code
