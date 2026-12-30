"""System checks shown by the first-run setup wizard (US-16)."""
from __future__ import annotations

import os
import tempfile
import urllib.request
from dataclasses import dataclass
from enum import Enum

from .ffmpeg_setup import BASE_URL, CHECKSUMS, SetupError, exe, run_version
from .lang import tr
from .system import find_ffmpeg, ytdlp_version


class Level(str, Enum):
    OK = 'ok'
    WARN = 'warn'
    ERROR = 'error'


@dataclass
class Check:
    key: str
    title: str
    level: Level
    detail: str


REQUIRED = ('engine', 'ffmpeg', 'ffprobe', 'folder')


def check_engine() -> Check:
    v = ytdlp_version()
    if not v:
        return Check('engine', tr('Letöltőmotor'), Level.ERROR, tr('A yt-dlp nincs telepítve.'))
    return Check('engine', tr('Letöltőmotor'), Level.OK, f'yt-dlp {v}')


def check_tool(name: str, ffmpeg_dir: str | None) -> Check:
    title = 'FFmpeg' if name == 'ffmpeg' else 'FFprobe'
    missing = ('Nem található – videó összefűzéshez és konvertáláshoz kell' if name == 'ffmpeg'
               else 'Nem található – az FFmpeg csomaggal együtt érkezik')
    if not ffmpeg_dir:
        return Check(name, title, Level.ERROR, tr(missing))
    try:
        first = run_version(exe(ffmpeg_dir, name))
    except SetupError as e:
        return Check(name, title, Level.ERROR, str(e))
    short = ' '.join(first.split()[:3])
    return Check(name, title, Level.OK, f'{short} · {ffmpeg_dir}')


def check_folder(path: str) -> Check:
    try:
        os.makedirs(path, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix='.mg-write-test-'):
            pass
    except OSError:
        return Check('folder', tr('Letöltési mappa'), Level.ERROR,
                     tr('{path} – nem írható. Válassz másik mappát a Beállításokban.', path=path))
    return Check('folder', tr('Letöltési mappa'), Level.OK, tr('{path} – írható', path=path))


def check_network(url: str = f'{BASE_URL}/{CHECKSUMS}', timeout: int = 8) -> Check:
    try:
        req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': 'BlokiMusic-setup'})
        with urllib.request.urlopen(req, timeout=timeout):
            pass
    except Exception:
        return Check('network', tr('Internetkapcsolat'), Level.WARN,
                     tr('A GitHub nem érhető el – az FFmpeg letöltéséhez internet kell.'))
    return Check('network', tr('Internetkapcsolat'), Level.OK, tr('GitHub elérhető'))


def run_checks(output_dir: str, ffmpeg_dir: str | None = None, network_url: str | None = None) -> list[Check]:
    ff = ffmpeg_dir if ffmpeg_dir is not None else find_ffmpeg()
    net = check_network(network_url) if network_url else check_network()
    return [check_engine(), check_tool('ffmpeg', ff), check_tool('ffprobe', ff), check_folder(output_dir), net]


def all_required_ok(checks: list[Check]) -> bool:
    return all(c.level is Level.OK for c in checks if c.key in REQUIRED)
