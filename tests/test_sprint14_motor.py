"""US-42: a newer yt-dlp from PyPI, without a new BlokiMusic; when it does not start, back to the built-in."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

import pytest
from yt_dlp.version import __version__ as BUILTIN

from blokimusic.core import motor
from blokimusic.core.ffmpeg_setup import SetupError, Step
from fake_pypi import FakePyPI, make_wheel

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEW = '2099.1.1'


@pytest.fixture(scope='session')
def wheels(tmp_path_factory):
    d = tmp_path_factory.mktemp('wheels')
    return {
        'good': make_wheel(str(d / f'yt_dlp-{NEW}-py3-none-any.whl'), 'yt_dlp', NEW),
        'broken': make_wheel(str(d / 'yt_dlp-2099.2.2-py3-none-any.whl'), 'yt_dlp', '2099.2.2',
                             {'YoutubeDL.py': 'import egy_modul_ami_nincs\n'}),
        'ejs': make_wheel(str(d / 'yt_dlp_ejs-0.9.0-py3-none-any.whl'), 'yt_dlp_ejs', '0.9.0'),
    }


@pytest.fixture
def config(tmp_path, monkeypatch):
    base = tmp_path / 'beallitasok'
    base.mkdir()
    monkeypatch.setenv('XDG_CONFIG_HOME', str(base))
    monkeypatch.setenv('APPDATA', str(base))
    return base / 'BlokiMusic'


@pytest.fixture
def pypi(tmp_path, monkeypatch):
    p = FakePyPI(str(tmp_path))
    monkeypatch.setattr(motor, 'PYPI', f'{p.url}/pypi')
    monkeypatch.setattr(motor, 'FILES', f'{p.url}/files/')
    yield p
    p.close()


@pytest.fixture
def no_trial(monkeypatch):
    """Leaves out the slow trial run in a process of its own (tested separately)."""
    monkeypatch.setattr(motor, 'try_out', lambda folder: None)


# ---------------------------------------------------------------- version numbers

@pytest.mark.parametrize('newer, older', [
    ('2026.12.30', '2026.12.12'), ('2027.01.05', '2026.12.30'), ('2026.12.12.1', '2026.12.12'),
    ('2026.12.2', '2026.11.30'), (NEW, BUILTIN)])
def test_newer_version(newer, older):
    assert motor.version_key(newer) > motor.version_key(older)


def test_pypi_drops_the_zeros():
    assert motor.version_key('2026.02.05') == motor.version_key('2026.2.5')


def test_odd_version_is_never_newer():
    assert motor.version_key('2099.1.1.dev0') == motor.version_key('') == motor.version_key(None) == ()


def test_builtin_version_is_read_without_starting_the_engine():
    code = ('import sys; from blokimusic.core import motor; print(motor.builtin_version()); '
            'print("yt_dlp" in sys.modules)')
    out = subprocess.run([sys.executable, '-c', code], cwd=REPO, capture_output=True, text=True, timeout=60)
    assert out.stdout.split() == [BUILTIN, 'False'], out.stderr


# ---------------------------------------------------------------- what PyPI offers

def test_latest_is_the_wheel_with_its_checksum_and_the_matching_scripts(pypi, wheels):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    engine, ejs = motor.latest()
    assert (engine.version, ejs.version) == (NEW, '0.9.0')
    assert engine.url.endswith('.whl') and ejs.url.endswith('.whl') and len(engine.sha256) == 64


def test_python_version_asked_by_the_engine():
    assert motor.runs_here('>=3.11', (3, 12)) and motor.runs_here('', (3, 12)) and motor.runs_here(None, (3, 12))
    assert not motor.runs_here('>=3.13', (3, 12))
    assert motor.runs_here('>=3.10,!=3.11.*', (3, 12)) and not motor.runs_here('>=3.10,<3.12', (3, 12))


def test_engine_for_a_newer_python_is_refused(pypi, wheels, config, no_trial):
    pypi.publish(wheels['good'], NEW, wheels['ejs'], python='>=3.99')
    with pytest.raises(SetupError, match='új BlokiMusic'):
        motor.update()
    assert motor.installed() is None


@pytest.mark.parametrize('change', [
    lambda f: f.update(url='https://example.com/yt_dlp-2099.1.1-py3-none-any.whl'),
    lambda f: f.update(yanked=True),
    lambda f: f.update(digests={}),
    lambda f: f.update(size=10 ** 9),
])
def test_suspicious_answers_are_refused(pypi, wheels, config, no_trial, change):
    change(pypi.publish(wheels['good'], NEW, wheels['ejs'])['urls'][1])
    with pytest.raises(SetupError):
        motor.update()
    assert not (config / 'motor').exists() or os.listdir(config / 'motor') == []


# ---------------------------------------------------------------- the update

def test_update_puts_the_new_engine_in_place(pypi, wheels, config, no_trial):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    steps = []
    res = motor.update(lambda p: steps.append(p.step))
    assert (res.version, res.changed) == (NEW, True)
    root = config / 'motor'
    assert sorted(os.listdir(root)) == [NEW, 'motor.json']
    assert (root / NEW / 'yt_dlp' / 'YoutubeDL.py').is_file()
    assert (root / NEW / 'yt_dlp_ejs' / 'yt' / 'solver' / 'core.min.js').is_file()
    assert motor.installed().version == NEW
    assert steps[0] is Step.DOWNLOAD and steps[-1] is Step.DONE and Step.VERIFY in steps and Step.TEST in steps


def test_the_update_tells_where_it_is(pypi, wheels, config, no_trial):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    told = []
    motor.update(lambda p: told.append(p.text))
    assert told[0] == 'Frissítés: a legújabb motor keresése…'
    assert f'Frissítés: yt-dlp {NEW} kipróbálása…' in told
    parts = [int(m[1]) for t in told if (m := re.fullmatch(rf'Frissítés: yt-dlp {NEW} letöltése… (\d+)%', t))]
    assert parts[-1] == 100 and parts == sorted(parts)          # two packages, one way from 0 to 100


def test_the_newest_engine_is_not_downloaded_again(pypi, wheels, config, no_trial):
    pypi.publish(wheels['good'], BUILTIN, wheels['ejs'])
    res = motor.update()
    assert (res.version, res.changed) == (BUILTIN, False)
    assert not any(p.startswith('/files/') for p in pypi.asked) and motor.installed() is None


def test_pressing_the_button_again_before_a_restart(pypi, wheels, config, no_trial):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    motor.update()
    pypi.asked.clear()
    assert motor.update().changed is True               # still waits for a restart
    assert not any(p.startswith('/files/') for p in pypi.asked)


def test_wrong_checksum_is_never_used(pypi, wheels, config, no_trial):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])['urls'][1]['digests']['sha256'] = 'a' * 64
    with pytest.raises(SetupError, match='ellenőrzőösszeg'):
        motor.update()
    assert os.listdir(config / 'motor') == [] and motor.installed() is None


def test_files_outside_the_packages_are_refused(pypi, wheels, config, no_trial, tmp_path):
    bad = make_wheel(str(tmp_path / 'yt_dlp-2099.3.3-py3-none-any.whl'), 'yt_dlp', '2099.3.3',
                     extra={'../../kint.py': 'x', 'yt_dlp/../../kint.py': 'x', 'mas.py': 'x', 'C:/kint.py': 'x'})
    pypi.publish(bad, '2099.3.3', wheels['ejs'])
    with pytest.raises(SetupError, match='Gyanús'):
        motor.update()
    assert os.listdir(config / 'motor') == [] and not list(tmp_path.rglob('kint.py'))


def test_damaged_wheel(pypi, wheels, config, no_trial, tmp_path):
    p = tmp_path / 'yt_dlp-2099.4.4-py3-none-any.whl'
    p.write_bytes(b'PK nem zip')
    pypi.publish(str(p), '2099.4.4', wheels['ejs'])
    with pytest.raises(SetupError, match='sérült'):
        motor.update()
    assert os.listdir(config / 'motor') == []


def test_no_internet(config, monkeypatch, no_trial):
    monkeypatch.setattr(motor, 'PYPI', 'http://127.0.0.1:9/pypi')
    with pytest.raises(SetupError, match='internetkapcsolat') as e:
        motor.update()
    assert 'GitHub' not in str(e.value) and 'FFmpeg' not in str(e.value)


@pytest.mark.parametrize('half', [False, True], ids=['no-answer', 'half-answer'])
@pytest.mark.parametrize('path', ['/pypi/yt-dlp/json', '/files/'], ids=['page', 'file'])
def test_one_lost_connection_does_not_stop_the_update(pypi, wheels, config, no_trial, path, half):
    """It happened on GitHub: PyPI's file server did not answer once, and was fine a moment later."""
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    path = path if path in pypi.pages else next(p for p in pypi.files if 'ejs' not in p)
    pypi.faults, pypi.half = {path: 1}, half
    assert motor.update().changed is True and motor.installed().version == NEW
    assert pypi.asked.count(path) == 2


@pytest.mark.parametrize('half', [False, True], ids=['no-answer', 'half-answer'])
@pytest.mark.parametrize('path', ['/pypi/yt-dlp/json', '/files/'], ids=['page', 'file'])
def test_a_bad_connection_is_told(pypi, wheels, config, no_trial, path, half):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    path = path if path in pypi.pages else next(p for p in pypi.files if 'ejs' not in p)
    pypi.faults, pypi.half = {path: 9}, half
    with pytest.raises(SetupError, match='Próbáld újra') as e:
        motor.update()
    assert pypi.asked.count(path) == 2 and 'GitHub' not in str(e.value)
    assert motor.installed() is None and (not (config / 'motor').exists() or os.listdir(config / 'motor') == [])


def test_an_answer_of_the_server_is_not_asked_twice(pypi, wheels, config, no_trial):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    del pypi.pages['/pypi/yt-dlp/json']
    with pytest.raises(SetupError, match='404'):
        motor.update()
    assert pypi.asked == ['/pypi/yt-dlp/json']


def test_update_can_be_stopped(pypi, wheels, config, no_trial):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    stop = threading.Event()
    stop.set()
    with pytest.raises(SetupError, match='megszakítottad'):
        motor.update(cancel=stop)
    assert motor.installed() is None and os.listdir(config / 'motor') == []


def test_an_older_update_is_cleaned_up(pypi, wheels, config, no_trial):
    old = config / 'motor' / '2098.1.1' / 'yt_dlp'
    old.mkdir(parents=True)
    (config / 'motor' / 'motor.json').write_text(json.dumps({'version': '2098.1.1'}))
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    motor.update()
    assert sorted(os.listdir(config / 'motor')) == [NEW, 'motor.json']


# ---------------------------------------------------------------- the trial run

def test_a_good_engine_passes_the_trial(pypi, wheels, config):
    pypi.publish(wheels['good'], NEW, wheels['ejs'])
    assert motor.update().changed is True
    assert motor.installed().version == NEW


def test_an_engine_that_does_not_start_is_not_kept(pypi, wheels, config):
    pypi.publish(wheels['broken'], '2099.2.2', wheels['ejs'])
    with pytest.raises(SetupError, match='nem működik') as e:
        motor.update()
    assert 'megmarad' in str(e.value)
    assert motor.installed() is None and os.listdir(config / 'motor') == []


@pytest.mark.parametrize('method', ['_write_ytdl_file', '_prepare_and_start_frag_download',
                                    'download_and_append_fragments'])
def test_trial_finds_a_missing_part(wheels, tmp_path, method):
    """An engine that starts, but lacks what core/fragments.py builds on."""
    folder = tmp_path / 'motor'
    for name in ('good', 'ejs'):
        with zipfile.ZipFile(wheels[name]) as z:
            z.extractall(folder)
    motor.try_out(str(folder))
    for path in (folder / 'yt_dlp' / 'downloader').glob('*.py'):
        path.write_text(path.read_text(encoding='utf-8').replace(method, 'mas_nev'), encoding='utf-8')
    with pytest.raises(SetupError, match='nem működik'):
        motor.try_out(str(folder))


# ---------------------------------------------------------------- starting with it

def _install(config, wheels, engine: str, version: str) -> None:
    folder = config / 'motor' / version
    for name in (engine, 'ejs'):
        with zipfile.ZipFile(wheels[name]) as z:
            z.extractall(folder)
    (config / 'motor' / 'motor.json').write_text(json.dumps({'version': version}))


def _self_test(tmp_path) -> str:
    p = subprocess.run([sys.executable, '-m', 'blokimusic', '--self-test'], cwd=REPO, capture_output=True,
                       text=True, encoding='utf-8', timeout=120,
                       env=os.environ | {'QT_QPA_PLATFORM': 'offscreen', 'PYTHONIOENCODING': 'utf-8'})
    assert p.returncode == 0, p.stdout + p.stderr
    return p.stdout


def test_program_starts_with_the_new_engine(config, wheels, tmp_path):
    _install(config, wheels, 'good', NEW)
    line = _self_test(tmp_path)
    assert f'yt-dlp {NEW}' in line and 'motor frissített' in line and 'engine impersonate' in line


def test_program_starts_with_the_builtin_engine_when_the_new_one_fails(config, wheels, tmp_path):
    _install(config, wheels, 'broken', '2099.2.2')
    line = _self_test(tmp_path)
    assert f'yt-dlp {BUILTIN}' in line and 'motor beépített' in line
    assert re.search(r'2099\.2\.2.* nem indult el', line)
    assert not (config / 'motor' / '2099.2.2').exists()
    line = _self_test(tmp_path)                            # told once
    assert 'nem indult el' not in line and 'motor beépített' in line


def test_the_builtin_engine_wins_when_it_is_newer(config, wheels, tmp_path):
    """After a new BlokiMusic the older download is not needed any more."""
    _install(config, wheels, 'good', '2020.1.1')
    line = _self_test(tmp_path)
    assert f'yt-dlp {BUILTIN}' in line and 'nem indult el' not in line
    assert not (config / 'motor' / '2020.1.1').exists()


@pytest.mark.parametrize('text', ['', 'nem json', '[]', '{"version": "../../masik"}', '{"version": 5}'])
def test_damaged_note_about_the_engine(config, text):
    (config / 'motor').mkdir(parents=True)
    (config / 'motor' / 'motor.json').write_text(text)
    assert motor.installed() is None


def test_state_of_the_running_program():
    s = motor.state()
    assert (s.version, s.updated, s.problem) == (BUILTIN, False, '')
    assert s.label == f'yt-dlp {BUILTIN} (beépített)'
    assert motor.State(NEW, True).label == f'yt-dlp {NEW} (frissített)'


# ---------------------------------------------------------------- the restart

def test_the_program_can_start_itself_again(tmp_path, monkeypatch):
    note = tmp_path / 'elindult.txt'
    code = f"import os; open({str(note)!r}, 'w').write(os.environ['PYINSTALLER_RESET_ENVIRONMENT'] + os.getcwd())"
    monkeypatch.setattr(motor, 'own_command', lambda: ([sys.executable, '-c', code], str(tmp_path)))
    motor.restart()
    for _ in range(100):
        if note.exists() and note.read_text():
            break
        time.sleep(0.1)
    assert note.read_text() == f'1{tmp_path}'


def test_the_built_program_starts_its_exe(monkeypatch):
    assert motor.own_command() == ([sys.executable, '-m', 'blokimusic'], REPO)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', r'C:\Program\BlokiMusic.exe')
    assert motor.own_command() == ([r'C:\Program\BlokiMusic.exe'], None)


def test_a_restart_that_fails_is_only_logged(monkeypatch):
    monkeypatch.setattr(motor, 'own_command', lambda: (['/nincs/ilyen'], None))
    motor.restart()


# ---------------------------------------------------------------- the button and the build

def test_built_program_is_checked_in_ci():
    with open(os.path.join(REPO, '.github', 'workflows', 'release.yml'), encoding='utf-8') as f:
        flow = f.read()
    assert r'python packaging\test_motor.py dist\BlokiMusic\BlokiMusic.exe' in flow
    assert 'tests/test_sprint14_motor.py' in flow


def test_the_program_carries_every_python_module():
    """The hook puts them in, and packaging/test_motor.py proves it on the built program: a later engine may
    use one that nothing in the program uses today, and could not start then."""
    for path in (('.github', 'workflows', 'release.yml'), ('packaging', 'build_windows.bat')):
        with open(os.path.join(REPO, *path), encoding='utf-8') as f:
            assert r'--additional-hooks-dir packaging\hooks' in f.read(), path
    assert os.path.isfile(os.path.join(REPO, 'packaging', 'hooks', 'hook-blokimusic.core.motor.py'))


def test_the_ci_check_itself_works():
    p = subprocess.run([sys.executable, 'packaging/test_motor.py', sys.executable, '-m', 'blokimusic'], cwd=REPO,
                       capture_output=True, text=True, encoding='utf-8', timeout=240,
                       env=os.environ | {'QT_QPA_PLATFORM': 'offscreen', 'PYTHONIOENCODING': 'utf-8'})
    assert p.returncode == 0, p.stdout + p.stderr


def test_privacy_texts_tell_about_the_engine_download():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for name in ('README.md', 'CODE_SIGNING.md'):
        with open(os.path.join(root, name), encoding='utf-8') as f:
            text = f.read()
        assert 'PyPI' in text and 'Motor frissítése' in text, name


def _pypi_reachable() -> bool:
    try:
        urllib.request.urlopen(f'{motor.PYPI}/yt-dlp/json', timeout=10).close()
        return True
    except OSError:
        return False


@pytest.mark.skipif(not _pypi_reachable(), reason='a PyPI nem érhető el')
def test_real_update_from_pypi(config, monkeypatch):
    """The real wheels, checked, unpacked and started: the made-up ones cannot tell when PyPI's differ."""
    monkeypatch.setattr(motor, '_state', motor.State('2026.1.1', builtin='2026.1.1'))
    result = motor.update()
    assert result.changed and motor.version_key(result.version) >= motor.version_key(BUILTIN)
    folder = config / 'motor' / result.version
    assert sorted(os.listdir(folder)) == ['yt_dlp', 'yt_dlp_ejs']
    assert motor.installed().version == result.version
