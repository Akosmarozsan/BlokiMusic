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


# --- US-41: JavaScript runtime (deno) for YouTube -------------------------------------------------

def _fake_exe(folder) -> str:
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, system.DENO_EXE)
    with open(p, 'w') as f:
        f.write('')
    return p


def _isolate(monkeypatch, tmp_path):
    from blokimusic.core import settings
    monkeypatch.setattr(system, 'app_dir', lambda: str(tmp_path / 'app'))
    monkeypatch.setattr(settings, 'config_dir', lambda: str(tmp_path / 'cfg'))
    monkeypatch.setattr(system.shutil, 'which', lambda name: None)


def test_deno_next_to_the_app_comes_first(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    assert system.find_deno() is None
    in_cfg = _fake_exe(tmp_path / 'cfg' / 'deno')
    assert system.find_deno() == in_cfg
    in_sub = _fake_exe(tmp_path / 'app' / 'deno')
    assert system.find_deno() == in_sub


def test_deno_beside_the_exe(monkeypatch, tmp_path):
    """Where yt-dlp itself would look in a frozen app on Windows: next to BlokiMusic.exe."""
    _isolate(monkeypatch, tmp_path)
    _fake_exe(tmp_path / 'cfg' / 'deno')
    beside = _fake_exe(tmp_path / 'app')
    assert system.find_deno() == beside


def test_deno_from_path_is_the_last_resort(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(system.shutil, 'which', lambda name: '/x/deno' if name == 'deno' else None)
    assert system.find_deno() == '/x/deno'


def test_the_engine_hands_deno_to_yt_dlp():
    from blokimusic.core.engine import Engine
    assert Engine(deno_path='/opt/deno/deno')._base()['js_runtimes'] == {'deno': {'path': '/opt/deno/deno'}}
    # nothing found: yt-dlp's own lookup (its default)
    assert Engine(deno_path='')._base()['js_runtimes'] == {'deno': {}}


def test_a_broken_deno_has_no_version(tmp_path):
    assert system.deno_version(_fake_exe(tmp_path)) is None


def _real_deno():
    for p in (os.environ.get('BLOKIMUSIC_TEST_DENO'), system.find_deno()):
        if p and system.deno_version(p):
            return p
    return None


def test_youtube_challenges_run_in_deno():
    """With a real deno, yt-dlp's YouTube extractor sees the runtime and runs its challenge solver
    (yt-dlp-ejs) in it. A made-up player has no challenge in it, so the solver answering
    'unexpected structure' means the whole chain started."""
    import pytest
    deno = _real_deno()
    if not deno:
        pytest.skip('nincs deno (BLOKIMUSIC_TEST_DENO)')
    from yt_dlp.extractor.youtube.jsc.provider import JsChallengeProviderError

    from blokimusic.core.engine import Engine
    with yt_dlp.YoutubeDL(Engine(deno_path=deno)._base()) as ydl:
        ie = ydl.get_info_extractor('Youtube')
        ie.initialize()
        providers = ie._jsc_director.providers
        assert providers['Deno'].is_available()
        p = providers['Deno']
        with pytest.raises(JsChallengeProviderError, match='unexpected structure'):
            p._run_js_runtime(p._construct_stdin('var x = 1;', False, []))
    assert engine_features()['deno'] is None or engine_features()['deno'].startswith('2.')
