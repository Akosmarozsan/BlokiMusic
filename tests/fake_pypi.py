"""A PyPI on this computer: yt-dlp wheels made from the installed package, under any version number."""
from __future__ import annotations

import hashlib
import http.server
import importlib.util
import json
import os
import re
import threading
import zipfile


def _package_dir(name: str) -> str:
    return os.path.dirname(importlib.util.find_spec(name).origin)


def make_wheel(path: str, package: str, version: str, replace: dict[str, str] | None = None,
               extra: dict[str, str] | None = None) -> str:
    """Zips an installed package as a wheel. `replace`: other content for some of its files."""
    src, replace = _package_dir(package), replace or {}
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for folder, dirs, names in os.walk(src):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            for n in names:
                full = os.path.join(folder, n)
                rel = os.path.relpath(full, src).replace(os.sep, '/')
                if rel in replace:
                    z.writestr(f'{package}/{rel}', replace[rel])
                elif rel == 'version.py' and package == 'yt_dlp':
                    with open(full, encoding='utf-8') as f:
                        z.writestr(f'{package}/{rel}', re.sub(r"(__version__ = )'[^']*'", rf"\1'{version}'", f.read()))
                else:
                    z.write(full, f'{package}/{rel}')
        if package == 'yt_dlp':         # as in the real wheel: man page and shell completions
            z.writestr(f'{package}-{version}.data/data/share/man/man1/yt-dlp.1', '.TH')
        z.writestr(f'{package}-{version}.dist-info/METADATA', f'Name: {package}\nVersion: {version}\n')
        for name, text in (extra or {}).items():
            z.writestr(name, text)
    return path


class FakePyPI:
    """`pages`: path -> JSON of PyPI's API, `files`: path -> file on the disk, `faults`: path -> how many requests
    end with a lost connection first; `half`: after half of the answer."""

    def __init__(self, folder: str):
        self.folder, self.pages, self.files, self.asked = folder, {}, {}, []
        self.faults, self.half = {}, False
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.asked.append(self.path)
                if self.path in outer.pages:
                    body = json.dumps(outer.pages[self.path]).encode()
                elif self.path in outer.files:
                    with open(outer.files[self.path], 'rb') as f:
                        body = f.read()
                else:
                    self.send_error(404)
                    return
                fault = outer.faults.get(self.path, 0)
                if fault:
                    outer.faults[self.path] = fault - 1
                    if not outer.half:
                        self.close_connection = True
                        return
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body[:len(body) // 2] if fault else body)

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}'

    def close(self) -> None:
        self.httpd.shutdown()

    def _file(self, path: str) -> dict:
        name = os.path.basename(path)
        self.files[f'/files/{name}'] = path
        with open(path, 'rb') as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        return {'packagetype': 'bdist_wheel', 'filename': name, 'url': f'{self.url}/files/{name}',
                'size': os.path.getsize(path), 'digests': {'sha256': sha}, 'yanked': False}

    def publish(self, engine: str, version: str, ejs: str, ejs_version: str = '0.9.0',
                python: str = '>=3.11') -> dict:
        """Puts these two wheels out as the newest. Returns the page of yt-dlp, to be changed by a test."""
        page = {'info': {'version': version, 'requires_python': python, 'requires_dist': [
                    'mutagen; extra == "default"', f'yt-dlp-ejs=={ejs_version}; extra == "default"']},
                'urls': [{'packagetype': 'sdist', 'url': f'{self.url}/files/x.tar.gz', 'filename': 'x.tar.gz',
                          'size': 1, 'digests': {'sha256': '0' * 64}, 'yanked': False}, self._file(engine)]}
        self.pages['/pypi/yt-dlp/json'] = page
        self.pages[f'/pypi/yt-dlp-ejs/{ejs_version}/json'] = {
            'info': {'version': ejs_version, 'requires_python': python, 'requires_dist': None},
            'urls': [self._file(ejs)]}
        return page
