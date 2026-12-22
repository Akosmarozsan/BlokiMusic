"""A local server like the big sites: byte ranges, a delay per request, a speed limit per connection."""
from __future__ import annotations

import http.server
import os
import threading
import time
from urllib.parse import parse_qs, urlsplit

TYPES = {'.html': 'text/html', '.mp4': 'video/mp4', '.m4a': 'audio/mp4', '.jpg': 'image/jpeg',
         '.xml': 'application/rss+xml', '.m3u8': 'application/vnd.apple.mpegurl', '.ts': 'video/mp2t'}


class RangeServer:
    """`rate`: bytes per second for one request (0 = no limit); `latency`: seconds before each answer;
    `fail`: path -> list of status codes to answer first. Records `log` (path, first byte) and the most
    requests (`peak`) and different files (`peak_files`) served at one moment."""

    def __init__(self, root: str, latency: float = 0.0, rate: int = 0):
        self.root, self.latency, self.rate = str(root), latency, rate
        self.fail: dict[str, list[int]] = {}
        self.log: list[tuple[str, int]] = []
        self.active: list[str] = []
        self.peak = self.peak_files = 0
        self.lock = threading.Lock()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def do_HEAD(self):
                outer.serve(self, body=False)

            def do_GET(self):
                outer.serve(self)

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def requests(self, name: str) -> list[int]:
        """The first byte of every request for a file."""
        return [start for path, start in self.log if path == '/' + name]

    def serve(self, h, body: bool = True) -> None:
        parts = urlsplit(h.path)
        path = os.path.join(self.root, parts.path.lstrip('/'))
        time.sleep(self.latency)
        code = self.fail[parts.path].pop(0) if self.fail.get(parts.path) else None
        if code or not os.path.isfile(path):
            h.send_response(code or 404)
            h.send_header('Content-Length', '0')
            h.end_headers()
            return
        size = os.path.getsize(path)
        first, last, status = 0, size - 1, 200
        query = parse_qs(parts.query).get('range')         # YouTube's way of asking for a piece
        if query:
            a, b = query[0].split('-')
            first, last = int(a), min(int(b), size - 1)
        base, total = first, last - first + 1
        header = h.headers.get('Range')
        if header:
            a, b = header.removeprefix('bytes=').split('-')
            if int(a) >= total:
                h.send_response(416)
                h.send_header('Content-Length', '0')
                h.end_headers()
                return
            first, last, status = base + int(a), min(base + int(b), last) if b else last, 206
        self.log.append((parts.path, first))
        h.send_response(status)
        if status == 206:
            h.send_header('Content-Range', f'bytes {first - base}-{last - base}/{total}')
        h.send_header('Content-Type', TYPES.get(os.path.splitext(path)[1], 'application/octet-stream'))
        h.send_header('Accept-Ranges', 'bytes')
        h.send_header('Content-Length', str(last - first + 1))
        h.end_headers()
        if not body:
            return
        with self.lock:
            self.active.append(parts.path)
            self.peak = max(self.peak, len(self.active))
            self.peak_files = max(self.peak_files, len(set(self.active)))
        try:
            began, sent, left = time.perf_counter(), 0, last - first + 1
            with open(path, 'rb') as f:
                f.seek(first)
                while left:
                    chunk = f.read(min(16384, left))
                    h.wfile.write(chunk)
                    left -= len(chunk)
                    sent += len(chunk)
                    if self.rate:
                        time.sleep(max(0.0, sent / self.rate - (time.perf_counter() - began)))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            with self.lock:
                self.active.remove(parts.path)


def write_feed(root: str, base: str, names: list[str], title: str = 'Teszt Lista') -> str:
    """A playlist whose items are links of their own, like a YouTube list (yt-dlp reads it as RSS)."""
    items = ''.join(f'<item><title>{t}</title><link>{base}/{f}</link>'
                    f'<enclosure url="{base}/{f}" type="audio/mp4"/></item>' for t, f in names)
    with open(os.path.join(root, 'feed.xml'), 'w', encoding='utf-8') as f:
        f.write('<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>'
                f'<title>{title}</title>{items}</channel></rss>')
    return f'{base}/feed.xml'
