"""Environment checks: FFmpeg location, yt-dlp version, updating the engine."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys


def app_dir() -> str:
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def find_ffmpeg() -> str | None:
    """Directory holding ffmpeg (+ffprobe). Order: a bundled 'ffmpeg' folder next to the app,
    the copy the setup wizard installed in the user's config folder, then PATH."""
    from .ffmpeg_setup import install_root
    exe = 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'
    for d in (os.path.join(app_dir(), 'ffmpeg', 'bin'), os.path.join(app_dir(), 'ffmpeg'),
              os.path.join(install_root(), 'bin')):
        if os.path.isfile(os.path.join(d, exe)):
            return d
    found = shutil.which('ffmpeg')
    return os.path.dirname(found) if found else None


def has_ffprobe(ffmpeg_dir: str | None) -> bool:
    exe = 'ffprobe.exe' if os.name == 'nt' else 'ffprobe'
    if ffmpeg_dir and os.path.isfile(os.path.join(ffmpeg_dir, exe)):
        return True
    return shutil.which('ffprobe') is not None


def ytdlp_version() -> str:
    try:
        from yt_dlp.version import __version__
        return __version__
    except Exception:  # pragma: no cover
        return 'ismeretlen'


def update_ytdlp(timeout: int = 300) -> tuple[bool, str]:
    """Upgrade yt-dlp with pip. A frozen .exe cannot pip-install into itself, so it reports that."""
    if getattr(sys, 'frozen', False):
        return False, 'A telepített (.exe) változatban a motor az új BlokiMusic kiadással frissül.'
    cmd = [sys.executable, '-m', 'pip', 'install', '-U', 'yt-dlp[default]']
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as e:  # pragma: no cover
        return False, str(e)
    tail = (p.stdout + p.stderr).strip().splitlines()[-3:]
    return p.returncode == 0, '\n'.join(tail)
