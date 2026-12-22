"""Sprint 11 – US-41: deno (JavaScript runtime for YouTube) ships with the program.

The download is pinned (version + SHA-256) and only the deno program itself is taken out of the zip."""
import hashlib
import os
import zipfile

import pytest

from blokimusic.core import deno_setup
from blokimusic.core.ffmpeg_setup import SetupError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _zip(path, members: dict[str, bytes]) -> str:
    with zipfile.ZipFile(path, 'w') as z:
        for name, data in members.items():
            z.writestr(name, data)
    return path


def _fetch_from(src):
    seen = []

    def fetch(url, dest, on_progress=None, cancel=None):
        seen.append(url)
        with open(src, 'rb') as f, open(dest, 'wb') as out:
            out.write(f.read())
    fetch.seen = seen
    return fetch


def _pin(monkeypatch, archive):
    digest = hashlib.sha256(open(archive, 'rb').read()).hexdigest()
    monkeypatch.setitem(deno_setup.ASSETS, ('windows', 'x64'), ('deno-x86_64-pc-windows-msvc.zip', digest))


def test_pinned_release_for_the_installer():
    name, digest = deno_setup.asset_for('Windows', 'AMD64')
    assert name == 'deno-x86_64-pc-windows-msvc.zip' and len(digest) == 64
    assert deno_setup.RELEASE_URL == f'https://github.com/denoland/deno/releases/download/v{deno_setup.DENO_VERSION}'
    assert deno_setup.exe_name('Windows') == 'deno.exe' and deno_setup.exe_name('Linux') == 'deno'
    assert deno_setup.asset_for('Darwin', 'arm64') is None


def test_only_the_program_is_taken(monkeypatch, tmp_path):
    archive = _zip(tmp_path / 'd.zip', {'deno.exe': b'MZ-deno', '../evil.exe': b'x', 'README': b'r'})
    _pin(monkeypatch, archive)
    fetch = _fetch_from(archive)
    target = tmp_path / 'app' / 'deno'
    path = deno_setup.install_deno(str(target), system='Windows', machine='AMD64', fetch=fetch, check_runs=False)
    assert path == str(target / 'deno.exe')
    assert open(path, 'rb').read() == b'MZ-deno'
    assert sorted(os.listdir(target)) == ['deno.exe']           # staging folder gone, nothing else
    assert not (tmp_path / 'app' / 'evil.exe').exists()
    assert fetch.seen == [f'{deno_setup.RELEASE_URL}/deno-x86_64-pc-windows-msvc.zip']


def test_a_changed_file_is_never_used(tmp_path):
    archive = _zip(tmp_path / 'd.zip', {'deno.exe': b'not the real one'})
    with pytest.raises(SetupError, match='ellenőrzőösszeg'):
        deno_setup.install_deno(str(tmp_path / 't'), system='Windows', machine='AMD64',
                                fetch=_fetch_from(archive), check_runs=False)
    assert os.listdir(tmp_path / 't') == []


def test_a_zip_without_deno_stops(monkeypatch, tmp_path):
    archive = _zip(tmp_path / 'd.zip', {'sub/deno.exe': b'x'})
    _pin(monkeypatch, archive)
    with pytest.raises(SetupError, match='nincs meg a program'):
        deno_setup.install_deno(str(tmp_path / 't'), system='Windows', machine='AMD64',
                                fetch=_fetch_from(archive), check_runs=False)


def test_a_deno_that_does_not_run_is_not_installed(monkeypatch, tmp_path):
    archive = _zip(tmp_path / 'd.zip', {'deno.exe': b'garbage'})
    _pin(monkeypatch, archive)
    with pytest.raises(SetupError, match='nem indul'):
        deno_setup.install_deno(str(tmp_path / 't'), system='Windows', machine='AMD64', fetch=_fetch_from(archive))
    assert os.listdir(tmp_path / 't') == []


def test_unknown_machine(tmp_path):
    with pytest.raises(SetupError, match='nincs beépített'):
        deno_setup.install_deno(str(tmp_path), system='Darwin', machine='arm64', fetch=None)


def test_licence_ships_with_it():
    text = open(os.path.join(ROOT, 'packaging', 'third_party', 'deno-LICENSE.md'), encoding='utf-8').read()
    assert text.startswith('MIT License') and 'the Deno authors' in text


def test_real_download_matches_the_pin(tmp_path):
    """Downloads the real Linux build (43 MB) and runs it; skipped without internet."""
    import subprocess
    import sys
    if not os.environ.get('BLOKIMUSIC_NET_TESTS'):
        pytest.skip('BLOKIMUSIC_NET_TESTS=1 kell hozzá (43 MB letöltés)')
    p = subprocess.run([sys.executable, os.path.join(ROOT, 'packaging', 'get_deno.py'), str(tmp_path / 'deno')],
                       capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr
    assert f'deno {deno_setup.DENO_VERSION}' in p.stdout
    assert sorted(os.listdir(tmp_path / 'deno')) == ['LICENSE.md', deno_setup.exe_name()]


def _read(*parts) -> str:
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as f:
        return f.read()


def test_the_build_puts_deno_next_to_the_program():
    wf = _read('.github', 'workflows', 'release.yml')
    step = wf.index('python packaging\\get_deno.py dist\\BlokiMusic\\deno')
    assert wf.index('pyinstaller --noconfirm') < step < wf.index('- name: Program önellenőrzése')
    # the signing request carries only our own exe, never deno
    assert 'path: dist/BlokiMusic/BlokiMusic.exe' in wf
    assert 'python packaging\\get_deno.py dist\\BlokiMusic\\deno' in _read('packaging', 'build_windows.bat')
    # the installer takes the whole program folder, deno included
    assert 'Source: "..\\dist\\BlokiMusic\\*"' in _read('packaging', 'blokimusic.iss')


def test_installer_test_checks_deno():
    ps = _read('packaging', 'test_installer.ps1')
    assert "'deno.exe', 'LICENSE.md'" in ps and 'js deno \\d' in ps
    assert 'a deno az eltavolitas utan is megmaradt' in ps


def _self_test(tmp_path, deno):
    import subprocess
    import sys
    code = ('import sys; sys.frozen = True\n'
            'from blokimusic.core import system\n'
            f'system.find_deno = lambda: {deno!r}\n'
            'from blokimusic.__main__ import self_test\n'
            'raise SystemExit(self_test())\n')
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', BLOKIMUSIC_SELFTEST_OUT=str(tmp_path / 'out.txt'),
               HOME=str(tmp_path), APPDATA=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path))
    p = subprocess.run([sys.executable, '-c', code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    return p.returncode, (tmp_path / 'out.txt').read_text(encoding='utf-8')


def test_installed_program_without_deno_fails_its_self_test(tmp_path):
    rc, line = _self_test(tmp_path, None)
    assert rc == 1 and line.rstrip().endswith('| js deno nincs')


def test_installed_program_with_deno_passes(tmp_path):
    deno = os.environ.get('BLOKIMUSIC_TEST_DENO')
    if not deno:
        pytest.skip('nincs deno (BLOKIMUSIC_TEST_DENO)')
    rc, line = _self_test(tmp_path, deno)
    assert rc == 0, line
    assert f'| js deno {deno_setup.DENO_VERSION}' in line
