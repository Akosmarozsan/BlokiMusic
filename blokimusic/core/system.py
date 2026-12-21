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


DENO_EXE = 'deno.exe' if os.name == 'nt' else 'deno'


def find_deno() -> str | None:
    """deno, the JavaScript runtime yt-dlp needs for YouTube (US-41; without it YouTube offers fewer
    formats and fails more often). Order: bundled next to the app, a copy in the user's config folder,
    then PATH. None = not found (yt-dlp then looks for it the default way)."""
    from .settings import config_dir
    for d in (app_dir(), os.path.join(app_dir(), 'deno'), os.path.join(config_dir(), 'deno')):
        p = os.path.join(d, DENO_EXE)
        if os.path.isfile(p):
            return p
    return shutil.which('deno')


def js_runtimes(deno_path: str | None) -> dict[str, dict[str, str]]:
    """yt-dlp's js_runtimes option: the deno we found, or yt-dlp's own default lookup."""
    return {'deno': {'path': deno_path}} if deno_path else {'deno': {}}


def deno_version(deno_path: str | None) -> str | None:
    """The version yt-dlp sees, or None when it cannot run it or the version is too old."""
    from yt_dlp.utils._jsruntime import DenoJsRuntime
    try:
        info = DenoJsRuntime(deno_path).info
    except Exception:  # pragma: no cover
        return None
    return info.version if info and info.supported else None


def has_ffprobe(ffmpeg_dir: str | None) -> bool:
    exe = 'ffprobe.exe' if os.name == 'nt' else 'ffprobe'
    if ffmpeg_dir and os.path.isfile(os.path.join(ffmpeg_dir, exe)):
        return True
    return shutil.which('ffprobe') is not None


# yt-dlp with its default extras and curl_cffi: some sites (Bandcamp, US-41) only answer a browser-like
# client ("impersonation"), which yt-dlp can only do through curl_cffi
ENGINE_PACKAGE = 'yt-dlp[default,curl-cffi]'


def engine_features() -> dict[str, object]:
    """What the bundled engine can do: browser impersonation targets (curl_cffi), the YouTube
    challenge scripts (yt-dlp-ejs) and the JavaScript runtime that runs them (deno version or None).
    The self-test of the built .exe fails when impersonation or the scripts are missing."""
    import yt_dlp
    from yt_dlp.dependencies import yt_dlp_ejs
    with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True}) as ydl:
        targets = ydl._get_available_impersonate_targets()
    return {'impersonate': len(targets), 'ejs': yt_dlp_ejs is not None, 'deno': deno_version(find_deno())}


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
    cmd = [sys.executable, '-m', 'pip', 'install', '-U', ENGINE_PACKAGE]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as e:  # pragma: no cover
        return False, str(e)
    tail = (p.stdout + p.stderr).strip().splitlines()[-3:]
    return p.returncode == 0, '\n'.join(tail)
