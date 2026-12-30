"""Sprint 9 - a stable 2.0: updating the old MediaGrab 1.2.1 install (US-28).

US-28 the 2.0 setup updates a MediaGrab 1.2.1 install: old shortcuts go, new ones come with the BlokiMusic
      name, settings and history move over once (not again on the second start), and the CI tests this on
      Windows with the released 1.2.1 setup. Found while testing it: after the update the downloads still
      went to the old default folder (Downloads\\MediaGrab), now they follow the new name.
"""
import json
import os
import re
import subprocess
import sys

import pytest

import blokimusic
from blokimusic.core import settings as st
from blokimusic.core.settings import History, Settings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD = 'MediaGrab'   # the program's name up to v1.2.1


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8-sig') as f:
        return f.read()


def old_1_2_1_settings(home):
    """settings.json exactly as MediaGrab 1.2.1 saved it (every field of its Settings dataclass)."""
    return {
        'output_dir': os.path.join(home, 'Downloads', OLD), 'filename_template': '%(artist)s - %(title)s',
        'max_parallel': 2, 'theme': 'light', 'video_format': 'mkv', 'max_height': 1080,
        'audio_format': 'flac', 'audio_bitrate': 256, 'embed_subtitles': True, 'embed_thumbnail': True,
        'square_cover': False, 'save_cover_jpg': True, 'split_artist_title': True, 'retries': 7,
        'concurrent_fragments': 4, 'cookies_browser': 'firefox', 'last_mode': 'audio', 'setup_done': True,
        'taskbar_tip_shown': True,
    }


OLD_HISTORY = [{'title': 'Régi letöltés', 'url': 'https://example.com/zene', 'site': 'Example', 'format': 'FLAC',
                'files': ['C:\\Zene\\regi.flac'], 'size': 1234, 'time': 1766000000.0}]


@pytest.fixture
def old_install(tmp_path, monkeypatch):
    """A user folder as MediaGrab 1.2.1 left it: home, config base with MediaGrab\\ settings, history, FFmpeg."""
    home, base = tmp_path / 'home', tmp_path / 'config'
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))
    monkeypatch.setenv('APPDATA', str(base))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(base))
    monkeypatch.setattr(st, '_config_base', lambda: str(base))
    old = base / OLD
    (old / 'ffmpeg' / 'bin').mkdir(parents=True)
    (old / 'ffmpeg' / 'bin' / 'ffmpeg.exe').write_bytes(b'MZ')
    (old / 'settings.json').write_text(json.dumps(old_1_2_1_settings(str(home)), indent=2), encoding='utf-8')
    (old / 'history.json').write_text(json.dumps(OLD_HISTORY, ensure_ascii=False), encoding='utf-8')
    return home, base


# --- settings and history after the update ---------------------------------------------------------

def test_first_start_moves_settings_history_and_ffmpeg(old_install):
    home, base = old_install
    s = Settings.load()
    assert not (base / OLD).exists()
    assert (base / 'BlokiMusic' / 'ffmpeg' / 'bin' / 'ffmpeg.exe').read_bytes() == b'MZ'
    want = old_1_2_1_settings(str(home)) | {'concurrent_fragments': 8}       # 4 was the default until 2.3
    for key, value in want.items():
        if key != 'output_dir':
            assert getattr(s, key) == value, key
    items = History().items
    assert items == OLD_HISTORY and items[0]['title'] == 'Régi letöltés'


def test_old_default_download_folder_follows_the_new_name(old_install):
    home, _ = old_install
    s = Settings.load()
    assert s.output_dir == os.path.join(str(home), 'Downloads', 'BlokiMusic') == st.default_download_dir()
    s.save()                                                    # the next save writes the new folder
    assert Settings.load().output_dir == st.default_download_dir()


def test_a_download_folder_the_user_picked_stays(old_install):
    home, base = old_install
    path = base / OLD / 'settings.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    for picked in (os.path.join(str(home), 'Zene'), os.path.join(str(home), 'Downloads', OLD, 'Rock'),
                   os.path.join(str(home), 'Downloads')):
        data['output_dir'] = picked
        path.write_text(json.dumps(data), encoding='utf-8')
        assert Settings.load(str(path)).output_dir == picked


@pytest.mark.parametrize('spelling', ['{home}/Downloads/MediaGrab/', '{home}/Downloads/./MediaGrab',
                                      '~/Downloads/MediaGrab', '{home}/Downloads/BlokiToki'])
def test_old_default_folder_is_recognised_in_any_spelling(old_install, spelling):
    home, _ = old_install
    assert st.is_old_default_download_dir(spelling.format(home=str(home)))
    assert not st.is_old_default_download_dir(os.path.join(str(home), 'Downloads', 'MediaGrab2'))
    assert not st.is_old_default_download_dir('')
    assert not st.is_old_default_download_dir(None)


def test_second_start_does_not_move_again(old_install):
    home, base = old_install
    assert Settings.load().theme == 'light'                     # first start: moved
    (base / OLD).mkdir()                                        # an old folder shows up again later
    (base / OLD / 'settings.json').write_text('{"theme": "oled"}', encoding='utf-8')
    assert Settings.load().theme == 'light'                     # second start: nothing moves
    assert (base / OLD / 'settings.json').exists()
    assert json.loads((base / 'BlokiMusic' / 'settings.json').read_text(encoding='utf-8'))['theme'] == 'light'


def test_self_test_reads_the_real_settings_after_the_update(tmp_path):
    """The installed exe's --self-test is how the Windows update test sees the moved settings."""
    home, cfg = tmp_path / 'home', tmp_path / 'cfg'
    (cfg / OLD).mkdir(parents=True)
    (cfg / OLD / 'settings.json').write_text(json.dumps(old_1_2_1_settings(str(home))), encoding='utf-8')
    (cfg / OLD / 'history.json').write_text(json.dumps(OLD_HISTORY), encoding='utf-8')
    out = tmp_path / 'st.txt'
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', BLOKIMUSIC_SELFTEST_OUT=str(out),
               XDG_CONFIG_HOME=str(cfg), APPDATA=str(cfg), HOME=str(home), USERPROFILE=str(home))
    p = subprocess.run([sys.executable, '-m', 'blokimusic', '--self-test'], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    line = out.read_text(encoding='utf-8')
    assert 'icon+window OK' in line and f'BlokiMusic {blokimusic.__version__}' in line
    for want in ('theme light', 'language hu', 'history 1', f'settings {cfg / "BlokiMusic"}',
                 f'output {os.path.join(str(home), "Downloads", "BlokiMusic")}'):
        assert want in line
    assert not (cfg / OLD).exists() and (cfg / 'BlokiMusic' / 'settings.json').exists()


# --- the installer side ---------------------------------------------------------------------------

def test_installer_keeps_the_app_id_and_removes_every_old_leftover():
    iss = read('packaging', 'blokimusic.iss')
    assert 'AppId={{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}' in iss      # same id: an update, not a 2nd app
    assert re.search(r'^UsePreviousAppDir=no$', iss, re.M)             # into ...\Programs\BlokiMusic
    for old in (r'{autopf}\MediaGrab', r'{autoprograms}\MediaGrab.lnk', r'{autodesktop}\MediaGrab.lnk'):
        assert f'Name: "{old}"' in iss
    # settings and history are never touched by the uninstaller, only the downloaded FFmpeg and the work folder
    deletes = re.findall(r'^Type: \w+; Name: "(.+)"$', iss.split('[UninstallDelete]')[1], re.M)
    assert deletes == [r'{userappdata}\BlokiMusic\ffmpeg', r'{localappdata}\BlokiMusic\munka',
                       r'{localappdata}\BlokiMusic']
    assert r'Type: dirifempty; Name: "{localappdata}\BlokiMusic"' in iss


PS = read('packaging', 'test_upgrade.ps1')


def test_upgrade_test_installs_the_old_version_then_updates_it():
    order = ["Run-Setup $OldSetup @('/TASKS=desktopicon')", "DisplayVersion -ne '1.2.1'",
             "Write-Json (Join-Path $OldCfg 'settings.json')", 'Run-Setup $Setup @()',
             "Self-Test $exe 'upgrade-first'", "Self-Test $exe 'upgrade-second'", 'UninstallString']
    idx = [PS.index(s) for s in order]
    assert idx == sorted(idx)
    assert '{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}_is1' in PS


def test_upgrade_test_checks_every_acceptance_criterion():
    for must in (
        "'MediaGrab.lnk'", "'BlokiMusic.lnk'", 'a regi parancsikon megmaradt',      # old shortcuts go
        'Check-Link $NewDesktop $exe', 'Check-Link $NewStart $exe',                 # new ones come
        'a regi programmappa megmaradt', 'bejegyzes az Alkalmazasok listajaban',     # one app, new folder
        "DisplayName -ne 'BlokiMusic'", 'DisplayVersion -ne $Version',
        'elveszett beallitas', 'elveszett elozmeny', 'az FFmpeg-mappa nem koltozott at',   # data moved
        'a masodik inditas is koltoztetett', 'a masodik inditas felulirta',               # only once
        "'Downloads\\BlokiMusic'", 'az eltavolitas torolte a beallitasokat',              # folder, uninstall
    ):
        assert must in PS, must
    # every field the 1.2.1 Settings had is written, so a lost one shows up
    for key in old_1_2_1_settings('x'):
        assert f'{key} = ' in PS, key


def test_upgrade_test_writes_json_without_bom_and_runs_only_in_ci():
    assert 'UTF8Encoding($false)' in PS                     # Python's json.load refuses a BOM
    assert "$env:GITHUB_ACTIONS -ne 'true'" in PS             # it deletes the settings of the user it runs as


def test_release_workflow_runs_the_upgrade_test_before_the_release():
    yaml = pytest.importorskip('yaml')
    steps = yaml.safe_load(read('.github', 'workflows', 'release.yml'))['jobs']['windows']['steps']
    names = [s.get('name', '') for s in steps]
    fetch = names.index('A régi MediaGrab 1.2.1 telepítő letöltése')
    test = next(i for i, n in enumerate(names) if n.startswith('Frissítés tesztje'))
    assert names.index('Telepítő tesztje (csendes telepítés, parancsikonok, indítás, eltávolítás)') \
        < fetch < test < names.index('Kódaláírás (SignPath)') < names.index('GitHub-kiadás')
    fetch_run = steps[fetch]['run']
    assert 'releases/download/v1.2.1/MediaGrab-Setup.exe' in fetch_run
    # pinned to the released file: a changed download stops the release instead of testing something else
    sha = re.search(r"\$sha = '([0-9A-F]{64})'", fetch_run).group(1)
    assert sha == 'A0D8BD6C7469D10A410ACB770570569EAAB50438BD92AB1F6E4A31592818E1BB'
    assert '$got -ne $sha' in fetch_run and 'throw' in fetch_run
    run = steps[test]['run']
    assert 'packaging\\test_upgrade.ps1' in run and '-Version ${{ steps.ver.outputs.version }}' in run
    assert steps[test]['shell'] == 'pwsh'


def test_version_release_notes_and_page_agree():
    v = blokimusic.__version__
    assert tuple(map(int, v.split('.'))) >= (2, 0, 1)                    # 2.0.1 brought this fix
    assert f'"softwareVersion": "{v}"' in read('docs', 'index.html')
    notes = read('packaging', 'release-notes.md')
    assert f'Újdonságok a {v} verzióban' in notes and 'Letöltések\\BlokiMusic' in notes
    assert 'teszteli a frissítést' in read('README.md')
