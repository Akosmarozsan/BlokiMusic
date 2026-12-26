"""US-22..US-25: installer script, CI workflow and icon are consistent (runs on Linux and in Windows CI)."""
import os
import re

import pytest
from PIL import Image

import blokimusic

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()


ISS = read('packaging', 'blokimusic.iss')


def iss_value(key):
    m = re.search(rf'^{key}=(.+)$', ISS, re.M)
    return m.group(1).strip() if m else None


def test_version_is_semver():
    assert re.fullmatch(r'\d+\.\d+\.\d+', blokimusic.__version__)


def test_icon_has_all_windows_sizes():
    ico = Image.open(os.path.join(ROOT, 'blokimusic', 'assets', 'icon.ico'))
    assert {16, 24, 32, 48, 256} <= {w for w, _ in ico.info['sizes']}
    for name in ('icon.png', 'icon-64.png', 'icon-1024.png'):
        assert os.path.exists(os.path.join(ROOT, 'blokimusic', 'assets', name))


def test_installer_is_per_user_hungarian_and_follows_dark_mode():
    assert iss_value('PrivilegesRequired') == 'lowest'                 # no admin rights
    assert iss_value('DefaultDirName') == r'{autopf}\{#AppName}'       # -> user's Programs folder
    assert iss_value('WizardStyle') == 'modern dynamic'                # Windows light / dark mode
    assert 'compiler:Languages\\Hungarian.isl' in ISS
    assert iss_value('OutputBaseFilename') == 'BlokiMusic-Setup'        # name the website links to
    for key in ('DisableDirPage', 'DisableProgramGroupPage', 'DisableReadyPage'):
        assert iss_value(key) == 'yes'                                 # fewest possible clicks
    for key in ('WizardImageFile', 'WizardSmallImageFile'):          # one picture per DPI step (US-40)
        for f in iss_value(key).split(','):
            assert os.path.exists(os.path.join(ROOT, 'packaging', f)), f


def test_installer_shortcuts_and_uninstall():
    assert re.search(r'Name: "desktopicon".*Ikon létrehozása az asztalon', ISS)
    assert 'Flags: unchecked' not in ISS                               # desktop icon on by default
    assert re.search(r'^Name: "\{autoprograms\}', ISS, re.M)          # Start menu always
    assert re.search(r'^Name: "\{autodesktop\}.*Tasks: desktopicon', ISS, re.M)
    assert re.search(r'postinstall', ISS) and 'BlokiMusic indítása' in ISS
    assert '{userappdata}\\BlokiMusic\\ffmpeg' in ISS                   # downloaded FFmpeg removed too


def test_taskbar_identity_matches_app():
    iss_id = re.search(r'#define AppUserModel "([^"]+)"', ISS).group(1)
    assert f"SetCurrentProcessExplicitAppUserModelID('{iss_id}')" in read('blokimusic', '__main__.py')
    assert ISS.count('AppUserModelID: "{#AppUserModel}"') == 2


def test_installer_test_checks_registry_shortcuts_and_selftest():
    ps = read('packaging', 'test_installer.ps1')
    app_id = re.search(r'AppId=\{(\{[0-9A-F-]+\})', ISS).group(1)
    assert app_id in ps
    for must in ('/VERYSILENT', 'desktopicon', 'CreateShortcut', '--self-test', 'UninstallString',
                 "Install ''", 'asztali ikon keszult, pedig nem kertuk'):
        assert must in ps


def test_workflow_builds_tests_then_releases():
    yaml = pytest.importorskip('yaml')
    wf = yaml.safe_load(read('.github', 'workflows', 'release.yml'))
    on = wf.get('on', wf.get(True))
    assert on['push']['tags'] == ['v*'] and 'workflow_dispatch' in on
    assert wf['permissions']['contents'] == 'write'
    steps = wf['jobs']['windows']['steps']
    names = [s.get('name', s.get('uses', '')) for s in steps]
    order = ['Program építése (PyInstaller)', 'Program önellenőrzése', 'Telepítő építése',
             'Telepítő tesztje (csendes telepítés, parancsikonok, indítás, eltávolítás)', 'GitHub-kiadás']
    idx = [names.index(n) for n in order]
    assert idx == sorted(idx)                                        # release only after every test
    build = next(s for s in steps if s.get('name') == order[0])['run']
    bat = read('packaging', 'build_windows.bat')
    for opt in ('--icon blokimusic\\assets\\icon.ico', 'blokimusic\\assets;blokimusic\\assets',
                '--collect-submodules yt_dlp', 'packaging\\run_blokimusic.py'):
        assert opt in build and opt in bat


def test_site_links_to_the_installer_name():
    html = read('docs', 'index.html')
    assert 'releases/latest/download/BlokiMusic-Setup.exe' in html
    assert os.path.exists(os.path.join(ROOT, 'docs', '.nojekyll'))


def test_installer_has_its_own_icon():
    assert iss_value('SetupIconFile') == 'setup-icon.ico'
    setup = Image.open(os.path.join(ROOT, 'packaging', 'setup-icon.ico'))
    assert {16, 32, 48, 256} <= {w for w, _ in setup.info['sizes']}
    app = Image.open(os.path.join(ROOT, 'blokimusic', 'assets', 'icon.ico'))
    setup.size = app.size = (256, 256)
    assert setup.convert('RGBA').tobytes() != app.convert('RGBA').tobytes()   # visibly different
    assert iss_value('LicenseFile') is None                                    # no extra click


def test_mit_license_and_signing_policy():
    lic = read('LICENSE')
    assert lic.startswith('MIT License') and 'Akosmarozsan' in lic
    policy = read('CODE_SIGNING.md')
    assert 'Free code signing provided by [SignPath.io]' in policy and 'MFA' in policy
    assert 'CODE_SIGNING.md' in read('README.md')
    assert '<authenticode-sign />' in read('.signpath', 'artifact-configuration.xml')


def test_signing_is_optional_verified_and_before_release():
    yaml = pytest.importorskip('yaml')
    steps = yaml.safe_load(read('.github', 'workflows', 'release.yml'))['jobs']['windows']['steps']
    names = [s.get('name', '') for s in steps]
    sign = steps[names.index('Kódaláírás (SignPath)')]
    assert sign['uses'].startswith('signpath/github-action-submit-signing-request@')
    assert sign['if'] == "vars.SIGNPATH_ORGANIZATION_ID != ''"            # unsigned build still works
    assert sign['with']['github-artifact-id'] == '${{ steps.unsigned.outputs.artifact-id }}'
    check = steps[names.index('Aláírás ellenőrzése')]
    assert "Status -ne 'Valid'" in check['run'] and check['if'] == sign['if']
    assert names.index('Telepítő tesztje (csendes telepítés, parancsikonok, indítás, eltávolítás)') \
        < names.index('Kódaláírás (SignPath)') < names.index('GitHub-kiadás')


def test_signpath_required_wording_on_site_and_readme():
    line = 'Free code signing provided by'
    for text in (read('docs', 'index.html'), read('README.md')):
        assert 'Code signing policy' in text and line in text and 'SignPath Foundation' in text
        assert 'Akosmarozsan' in text and ('Adatvédelem' in text)


def test_full_suite_runs_on_every_push_and_gates_the_release():
    yaml = pytest.importorskip('yaml')
    tests = yaml.safe_load(read('.github', 'workflows', 'tests.yml'))
    on = tests.get('on', tests.get(True))
    assert {'push', 'pull_request', 'workflow_call'} <= set(on)
    assert on['push'].get('branches-ignore') == ['main']                 # main runs it via release.yml
    job = tests['jobs']['pytest']
    assert job['env']['QT_QPA_PLATFORM'] == 'offscreen'
    runs = ' '.join(s.get('run', '') for s in job['steps'])
    assert 'python -m pytest -rs' in runs                                 # whole suite, no file list
    for need in ('ffmpeg', 'libegl1', 'pyyaml', 'playwright', 'google-chrome --version'):
        assert need in runs
    rel = yaml.safe_load(read('.github', 'workflows', 'release.yml'))['jobs']
    assert rel['tests']['uses'] == './.github/workflows/tests.yml'
    assert rel['windows']['needs'] == 'tests'                            # no build/release without green tests


def test_program_folder_is_kept_only_for_a_trial_run_by_hand():
    """A trial on a PC where BlokiMusic is installed: the installer would replace that one, the folder does not."""
    yaml = pytest.importorskip('yaml')
    steps = yaml.safe_load(read('.github', 'workflows', 'release.yml'))['jobs']['windows']['steps']
    names = [s.get('name', '') for s in steps]
    step = steps[names.index('Programmappa feltöltése a próbához')]
    assert step['if'] == "github.event_name == 'workflow_dispatch'"
    assert step['with'] == {'name': 'BlokiMusic-mappa', 'path': 'dist/BlokiMusic', 'retention-days': 7}
    assert names.index('Program önellenőrzése') < names.index(step['name'])
    assert names.index('Motorfrissítés a kész programban') < names.index(step['name'])
