"""Sprint 11 – US-41: a complete engine in the installed program (B2: Bandcamp needs curl_cffi)."""
import os
import subprocess
import sys

import yt_dlp
from yt_dlp.networking.impersonate import ImpersonateTarget

import blokimusic
from blokimusic.core import system
from blokimusic.core.system import ENGINE_PACKAGE, engine_features

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts) -> str:
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as f:
        return f.read()


def test_requirements_bring_curl_cffi():
    line = next(ln for ln in _read('requirements.txt').splitlines() if ln.startswith('yt-dlp'))
    assert line.startswith('yt-dlp[default,curl-cffi]>=')
    assert ENGINE_PACKAGE == 'yt-dlp[default,curl-cffi]'


def test_the_engine_can_act_like_a_browser():
    """What the Bandcamp extractor asks for ('no impersonate target is available' without it)."""
    feats = engine_features()
    assert feats['impersonate'] > 0
    with yt_dlp.YoutubeDL({'quiet': True}) as ydl:
        assert ydl._impersonate_target_available(ImpersonateTarget('chrome'))


def test_youtube_challenge_scripts_are_there():
    assert engine_features()['ejs'] is True


def test_engine_update_keeps_curl_cffi(monkeypatch):
    seen = {}

    class Done:
        returncode, stdout, stderr = 0, 'ok', ''

    def fake_run(cmd, **kw):
        seen['cmd'] = cmd
        return Done()

    monkeypatch.setattr(system.subprocess, 'run', fake_run)
    monkeypatch.delattr(sys, 'frozen', raising=False)
    assert system.update_ytdlp()[0] is True
    assert seen['cmd'][-1] == 'yt-dlp[default,curl-cffi]'


def test_self_test_reports_the_engine(tmp_path):
    out = tmp_path / 'selftest.txt'
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', BLOKIMUSIC_SELFTEST_OUT=str(out),
               APPDATA=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path))
    p = subprocess.run([sys.executable, '-m', 'blokimusic', '--self-test'], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=120)
    line = out.read_text(encoding='utf-8')
    assert p.returncode == 0, line + p.stderr
    assert f'BlokiMusic {blokimusic.__version__}' in line
    assert 'ejs OK OK' in line and 'engine impersonate ' in line


def test_the_exe_build_collects_the_engine():
    """PyInstaller uses yt-dlp's own hook (it adds curl_cffi and the yt-dlp-ejs scripts); the build
    commands must keep collecting yt_dlp, and the self-test of the built .exe checks the result."""
    for f in (('.github', 'workflows', 'release.yml'), ('packaging', 'build_windows.bat')):
        text = _read(*f)
        assert 'requirements.txt' in text and '--collect-submodules yt_dlp' in text
    hook = os.path.join(os.path.dirname(yt_dlp.__file__), '__pyinstaller', 'hook-yt_dlp.py')
    text = open(hook, encoding='utf-8').read()
    assert 'curl_cffi' in text and 'yt_dlp_ejs' in text
