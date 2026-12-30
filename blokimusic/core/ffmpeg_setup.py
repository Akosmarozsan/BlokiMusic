"""Downloads, verifies and installs FFmpeg for the current machine (US-17, US-18).

Source: the official yt-dlp FFmpeg builds on GitHub, which publish a checksums.sha256 file.
Steps: pick package -> download (resumable progress, cancellable) -> SHA-256 check ->
extract only <top>/bin/* into a staging folder -> run `ffmpeg -version` / `ffprobe -version`
-> swap the staging folder into place. Any failure removes everything it created.
"""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from .lang import tr
from .settings import config_dir

BASE_URL = 'https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest'
CHECKSUMS = 'checksums.sha256'
CHUNK = 256 * 1024
SKIP_BINARIES = {'ffplay', 'ffplay.exe'}   # the player is not needed

_ASSETS = {
    ('windows', 'x64'): 'ffmpeg-master-latest-win64-gpl-shared.zip',
    ('windows', 'arm64'): 'ffmpeg-master-latest-winarm64-gpl-shared.zip',
    ('windows', 'x86'): 'ffmpeg-master-latest-win32-gpl-shared.zip',
    ('linux', 'x64'): 'ffmpeg-master-latest-linux64-gpl.tar.xz',
    ('linux', 'arm64'): 'ffmpeg-master-latest-linuxarm64-gpl.tar.xz',
}

MANUAL_HINT = {
    'windows': 'winget install ffmpeg',
    'darwin': 'brew install ffmpeg',
    'linux': 'sudo apt install ffmpeg',
}


class SetupError(Exception):
    """Failure with a message that can be shown as-is."""


class ConnectionLost(SetupError):
    """The server could not be reached, or the answer broke off: it may be fine a moment later."""


class Step(str, Enum):                     # in Hungarian, tr() when it is shown
    DOWNLOAD = 'Letöltés a GitHubról'
    VERIFY = 'SHA-256 ellenőrzés a hivatalos listával'
    EXTRACT = 'Kicsomagolás (csak a bin mappa)'
    TEST = 'Futtatási próba (ffmpeg -version, ffprobe -version)'
    DONE = 'Kész'


@dataclass
class SetupProgress:
    step: Step
    done: int = 0
    total: int = 0
    speed: float | None = None

    @property
    def percent(self) -> float:
        return 100.0 * self.done / self.total if self.total else 0.0


@dataclass
class InstallResult:
    bin_dir: str
    version: str
    asset: str


ProgressCb = Callable[[SetupProgress], None]


def normalize_platform(system: str | None = None, machine: str | None = None) -> tuple[str, str]:
    system = (system or platform.system()).lower()
    m = (machine or platform.machine()).lower()
    if m in ('amd64', 'x86_64', 'x64'):
        arch = 'x64'
    elif m in ('arm64', 'aarch64', 'armv8', 'armv8l'):
        arch = 'arm64'
    elif m in ('x86', 'i386', 'i686'):
        arch = 'x86'
    else:
        arch = m
    return system, arch


def asset_for(system: str | None = None, machine: str | None = None) -> str | None:
    """Package name for this OS/CPU, or None when there is no official build (e.g. macOS)."""
    return _ASSETS.get(normalize_platform(system, machine))


def manual_hint(system: str | None = None) -> str:
    return MANUAL_HINT.get((system or platform.system()).lower(), tr('Telepítsd az FFmpeg-et a rendszered csomagkezelőjével.'))


def install_root() -> str:
    return os.path.join(config_dir(), 'ffmpeg')


def parse_checksums(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and len(parts[0]) == 64:
            out[parts[1].lstrip('*')] = parts[0].lower()
    return out


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(CHUNK), b''):
            h.update(block)
    return h.hexdigest()


_BROKE_OFF = 'A kapcsolat megszakadt letöltés közben. Próbáld újra.'


def _open(url: str, timeout: int):
    req = urllib.request.Request(url, headers={'User-Agent': 'BlokiMusic-setup'})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise SetupError(tr('A letöltés nem sikerült (HTTP {code}).', code=e.code)) from e
    except (urllib.error.URLError, OSError) as e:
        raise ConnectionLost(tr('Nincs internetkapcsolat, vagy a GitHub nem érhető el. '
                                'Próbáld újra később, vagy telepítsd kézzel.')) from e


def fetch_text(url: str, timeout: int = 20, limit: int = 1024 * 1024) -> str:
    with _open(url, timeout) as r:
        try:
            data = r.read(limit)
        except OSError as e:
            raise ConnectionLost(tr(_BROKE_OFF)) from e
        if len(data) < min(limit, int(r.headers.get('Content-Length') or 0)):
            raise ConnectionLost(tr(_BROKE_OFF))
        return data.decode('utf-8', 'replace')


def download(url: str, dest: str, on_progress: ProgressCb | None = None,
             cancel: threading.Event | None = None, timeout: int = 30) -> None:
    cancel = cancel or threading.Event()
    start = time.monotonic()
    with _open(url, timeout) as r, open(dest, 'wb') as f:
        total = int(r.headers.get('Content-Length') or 0)
        done = 0
        last = 0.0
        while True:
            if cancel.is_set():
                raise SetupError(tr('A letöltést megszakítottad.'))
            try:
                chunk = r.read(CHUNK)
            except OSError as e:
                raise ConnectionLost(tr(_BROKE_OFF)) from e
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            now = time.monotonic()
            if on_progress and (now - last > 0.1 or done == total):
                last = now
                el = max(now - start, 1e-6)
                on_progress(SetupProgress(Step.DOWNLOAD, done, total, done / el))
    if total and done != total:
        raise ConnectionLost(tr('A letöltött fájl hiányos. Próbáld újra.'))


def _safe_name(member_path: str) -> str | None:
    """'<top>/bin/<file>' -> '<file>'; anything else (other folders, traversal, absolute) -> None."""
    p = member_path.replace('\\', '/')
    if p.startswith('/') or ':' in p.split('/')[0]:
        return None
    parts = [x for x in p.split('/') if x]
    if len(parts) != 3 or parts[1] != 'bin' or '..' in parts or parts[0] in ('.', '..'):
        return None
    name = parts[2]
    if name in SKIP_BINARIES or name.startswith('.'):
        return None
    return name


def extract_bin(archive: str, target_dir: str) -> list[str]:
    """Extracts only regular files from <top>/bin/ into target_dir. Returns the file names."""
    os.makedirs(target_dir, exist_ok=True)
    names: list[str] = []

    def write(name: str, src) -> None:
        dst = os.path.join(target_dir, name)
        if os.path.dirname(os.path.abspath(dst)) != os.path.abspath(target_dir):
            raise SetupError(tr('Gyanús fájlnév a csomagban; a telepítés leállt.'))
        with open(dst, 'wb') as out:
            shutil.copyfileobj(src, out)
        if os.name != 'nt':
            os.chmod(dst, os.stat(dst).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        names.append(name)

    try:
        if archive.endswith('.zip'):
            with zipfile.ZipFile(archive) as z:
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    if stat.S_ISLNK(info.external_attr >> 16):
                        continue
                    name = _safe_name(info.filename)
                    if name:
                        with z.open(info) as src:
                            write(name, src)
        else:
            with tarfile.open(archive) as t:
                for m in t.getmembers():
                    if not m.isfile():          # skips symlinks, hardlinks, devices, dirs
                        continue
                    name = _safe_name(m.name)
                    if name:
                        src = t.extractfile(m)
                        if src:
                            with src:
                                write(name, src)
    except (zipfile.BadZipFile, tarfile.TarError, EOFError) as e:
        raise SetupError(tr('A letöltött csomag sérült. Próbáld újra.')) from e
    return names


def exe(bin_dir: str, name: str) -> str:
    return os.path.join(bin_dir, name + ('.exe' if os.name == 'nt' else ''))


def run_version(path: str, timeout: int = 20) -> str:
    """First line of `<tool> -version`, or raises SetupError."""
    if not os.path.isfile(path):
        raise SetupError(tr('Hiányzik: {file}', file=os.path.basename(path)))
    kw = {}
    if os.name == 'nt':
        kw['creationflags'] = 0x08000000   # CREATE_NO_WINDOW: no console flash
    try:
        p = subprocess.run([path, '-version'], capture_output=True, text=True, timeout=timeout, **kw)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SetupError(tr('A(z) {file} nem indul el ezen a gépen.', file=os.path.basename(path))) from e
    first = (p.stdout or '').strip().splitlines()[:1]
    if p.returncode != 0 or not first or 'version' not in first[0]:
        raise SetupError(tr('A(z) {file} hibásan fut (kód: {code}).', file=os.path.basename(path), code=p.returncode))
    return first[0]


def verify_bin_dir(bin_dir: str) -> str:
    version = run_version(exe(bin_dir, 'ffmpeg'))
    run_version(exe(bin_dir, 'ffprobe'))
    return version


def install_ffmpeg(on_progress: ProgressCb | None = None, cancel: threading.Event | None = None,
                   base_url: str = BASE_URL, root: str | None = None,
                   system: str | None = None, machine: str | None = None) -> InstallResult:
    emit = on_progress or (lambda p: None)
    cancel = cancel or threading.Event()

    def stop_if_cancelled():
        if cancel.is_set():
            raise SetupError(tr('A telepítést megszakítottad.'))

    root = root or install_root()
    asset = asset_for(system, machine)
    if not asset:
        raise SetupError(tr('Ehhez a rendszerhez nincs hivatalos FFmpeg-csomag. Telepítsd kézzel: {command}',
                            command=manual_hint(system)))
    os.makedirs(root, exist_ok=True)
    work = tempfile.mkdtemp(prefix='.setup-', dir=root)
    try:
        emit(SetupProgress(Step.DOWNLOAD))
        sums = parse_checksums(fetch_text(f'{base_url}/{CHECKSUMS}'))
        expected = sums.get(asset)
        if not expected:
            raise SetupError(tr('A hivatalos ellenőrzőlista nem tartalmazza a csomagot; a telepítés leállt.'))
        archive = os.path.join(work, asset)
        download(f'{base_url}/{asset}', archive, emit, cancel)

        emit(SetupProgress(Step.VERIFY))
        if sha256_file(archive) != expected:
            raise SetupError(tr('A letöltött fájl ellenőrzőösszege nem egyezik – lehet sérült vagy hamisított. '
                                'Nem telepítettük.'))
        stop_if_cancelled()

        emit(SetupProgress(Step.EXTRACT))
        staging = os.path.join(work, 'bin')
        names = extract_bin(archive, staging)
        if not any(n.startswith('ffmpeg') for n in names) or not any(n.startswith('ffprobe') for n in names):
            raise SetupError(tr('A csomagból hiányzik az ffmpeg vagy az ffprobe.'))
        os.remove(archive)
        stop_if_cancelled()

        emit(SetupProgress(Step.TEST))
        version = verify_bin_dir(staging)
        stop_if_cancelled()

        final = os.path.join(root, 'bin')
        old = os.path.join(work, 'old-bin')
        if os.path.isdir(final):
            os.replace(final, old)
        os.replace(staging, final)
        emit(SetupProgress(Step.DONE, 1, 1))
        return InstallResult(final, version, asset)
    finally:
        shutil.rmtree(work, ignore_errors=True)
