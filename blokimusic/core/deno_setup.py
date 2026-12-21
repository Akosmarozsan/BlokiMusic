"""Gets deno, the JavaScript runtime yt-dlp needs for YouTube (US-41).

One pinned release from deno's GitHub page, checked against a SHA-256 written here (so a changed
or swapped file is never used). Only the single 'deno' / 'deno.exe' file is taken from the zip,
into a staging file first, then it must run (`deno --version`) before it replaces anything.
Used at build time by packaging/get_deno.py (the installer carries it next to BlokiMusic.exe).

deno is MIT-licensed (packaging/third_party/deno-LICENSE.md goes next to it). yt-dlp runs it
without any permission (no network, no files) and only with the solver scripts of yt-dlp-ejs.
"""
from __future__ import annotations

import os
import platform
import shutil
import stat
import tempfile
import threading
import zipfile

from .ffmpeg_setup import ProgressCb, SetupError, download, normalize_platform, sha256_file

DENO_VERSION = '2.9.9'
RELEASE_URL = f'https://github.com/denoland/deno/releases/download/v{DENO_VERSION}'
# (system, machine) -> (zip name, its SHA-256 from deno's own .sha256sum files for v2.9.9)
ASSETS: dict[tuple[str, str], tuple[str, str]] = {
    ('windows', 'x64'): ('deno-x86_64-pc-windows-msvc.zip',
                         'efdeb5d780faba02b4af2dddaaae6b360c188f97f0e43774df56e0240b7aeade'),
    ('linux', 'x64'): ('deno-x86_64-unknown-linux-gnu.zip',
                       '96d071a7efe3104f3aab665ea4cfd7be8268a9b0e1ecdb4648b0108da91dd909'),
}


def asset_for(system: str | None = None, machine: str | None = None) -> tuple[str, str] | None:
    return ASSETS.get(normalize_platform(system, machine))


def exe_name(system: str | None = None) -> str:
    return 'deno.exe' if (system or platform.system()).lower().startswith('win') else 'deno'


def extract_deno(archive: str, dest: str, name: str) -> None:
    """Writes the archive's top-level `name` (and nothing else) to `dest`."""
    try:
        with zipfile.ZipFile(archive) as z:
            members = [i for i in z.infolist() if i.filename == name and not i.is_dir()
                       and not stat.S_ISLNK(i.external_attr >> 16)]
            if len(members) != 1:
                raise SetupError('A deno-csomagban nincs meg a program; a telepítés leállt.')
            with z.open(members[0]) as src, open(dest, 'wb') as out:
                shutil.copyfileobj(src, out)
    except (zipfile.BadZipFile, EOFError) as e:
        raise SetupError('A letöltött deno-csomag sérült. Próbáld újra.') from e
    if not dest.endswith('.exe'):
        os.chmod(dest, os.stat(dest).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def install_deno(target_dir: str, *, system: str | None = None, machine: str | None = None,
                 on_progress: ProgressCb | None = None, cancel: threading.Event | None = None,
                 fetch=download, check_runs: bool = True) -> str:
    """Downloads, verifies and puts deno into target_dir. Returns the program's path."""
    from .system import deno_version
    asset = asset_for(system, machine)
    if not asset:
        raise SetupError('Ehhez a géphez nincs beépített deno-csomag.')
    zip_name, want = asset
    name = exe_name(system)
    os.makedirs(target_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix='.deno-', dir=target_dir)
    try:
        archive = os.path.join(work, zip_name)
        fetch(f'{RELEASE_URL}/{zip_name}', archive, on_progress, cancel)
        if sha256_file(archive) != want:
            raise SetupError('A letöltött deno ellenőrzőösszege nem egyezik; nem használom.')
        staged = os.path.join(work, name)
        extract_deno(archive, staged, name)
        if check_runs and deno_version(staged) != DENO_VERSION:
            raise SetupError('A letöltött deno nem indul el ezen a gépen.')
        final = os.path.join(target_dir, name)
        os.replace(staged, final)
        return final
    finally:
        shutil.rmtree(work, ignore_errors=True)
