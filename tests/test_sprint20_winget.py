"""US-34: the winget package matches the installer, and every release checks it and sends it in."""
import hashlib
import os
import re
import subprocess
import sys

import pytest

yaml = pytest.importorskip('yaml')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'packaging', 'winget_manifest.py')
ID = 'BlokiMusic.BlokiMusic'


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()


def make(tmp_path, version='9.8.7', date='2027-01-02'):
    setup = tmp_path / 'BlokiMusic-Setup.exe'
    setup.write_bytes(b'setup')
    out = tmp_path / 'winget'
    r = subprocess.run([sys.executable, SCRIPT, version, str(setup), date, str(out)], capture_output=True, text=True)
    return r, out


@pytest.fixture
def files(tmp_path):
    r, out = make(tmp_path)
    assert r.returncode == 0, r.stderr
    return {n: (out / n).read_text(encoding='utf-8') for n in os.listdir(out)}


@pytest.fixture
def docs(files):
    # BaseLoader: every value stays the text that is in the file (a date too)
    return {n: yaml.load(t, yaml.BaseLoader) for n, t in files.items()}


def test_the_four_files_winget_wants(files, docs):
    assert sorted(files) == [f'{ID}.installer.yaml', f'{ID}.locale.en-US.yaml', f'{ID}.locale.hu-HU.yaml', f'{ID}.yaml']
    for name, text in files.items():
        d = docs[name]
        assert (d['PackageIdentifier'], d['PackageVersion']) == (ID, '9.8.7')
        kind = d['ManifestType']
        assert text.startswith(f'# yaml-language-server: $schema=https://aka.ms/winget-manifest.{kind}.{d["ManifestVersion"]}.schema.json\n')
        assert '{' not in re.sub(r'\{7B3C2E51-[0-9A-F-]+\}_is1', '', text)          # nothing left unfilled
    assert len({d['ManifestVersion'] for d in docs.values()}) == 1
    assert docs[f'{ID}.yaml']['DefaultLocale'] == docs[f'{ID}.locale.en-US.yaml']['PackageLocale'] == 'en-US'


def test_installer_is_the_published_file_of_that_version(docs):
    d = docs[f'{ID}.installer.yaml']
    [i] = d['Installers']
    assert i['InstallerUrl'] == 'https://github.com/Akosmarozsan/BlokiMusic/releases/download/v9.8.7/BlokiMusic-Setup.exe'
    assert i['InstallerSha256'] == hashlib.sha256(b'setup').hexdigest().upper()
    assert d['ReleaseDate'] == '2027-01-02'
    assert i['Architecture'] == 'x64'


def test_matches_what_the_installer_writes_into_windows(docs):
    """winget finds an installed BlokiMusic (also one installed by hand) by these."""
    iss = read('packaging', 'blokimusic.iss')
    d = docs[f'{ID}.installer.yaml']
    assert d['ProductCode'] == re.search(r'^AppId=\{(\{[0-9A-F-]+\})$', iss, re.M).group(1) + '_is1'
    assert (d['InstallerType'], d['Scope']) == ('inno', 'user') and 'PrivilegesRequired=lowest' in iss
    for loc in ('en-US', 'hu-HU'):
        t = docs[f'{ID}.locale.{loc}.yaml']
        assert t['Publisher'] == re.search(r'^AppPublisher=(.+)$', iss, re.M).group(1)
        assert t['PackageName'] == re.search(r'^#define AppName "(.+)"$', iss, re.M).group(1)
        assert t['ReleaseNotesUrl'].endswith('/releases/tag/v9.8.7')
        assert len(t['ShortDescription']) <= 256


@pytest.mark.parametrize('version, date', [('v9.8.7', '2027-01-02'), ('9.8.7', '2027.01.02'), ('9.8.7\nX: y', '2027-01-02')])
def test_bad_input_makes_no_files(tmp_path, version, date):
    r, out = make(tmp_path, version, date)
    assert r.returncode != 0 and not out.exists()


def test_release_hands_the_new_version_over():
    wf = yaml.safe_load(read('.github', 'workflows', 'release.yml'))
    job = wf['jobs']['winget']
    assert job['needs'] == 'windows' and job['uses'] == './.github/workflows/winget.yml'
    assert job['if'] == "needs.windows.outputs.released == 'true'"       # only after a new release
    assert wf['jobs']['windows']['outputs'] == {'released': '${{ steps.release.outputs.released }}'}
    step = next(s for s in wf['jobs']['windows']['steps'] if s.get('id') == 'release')
    run = step['run']
    assert run.index('exit 0') < run.index('gh release create') < run.index('released=true')


def test_sent_in_only_on_request_and_after_the_trial():
    wf = yaml.safe_load(read('.github', 'workflows', 'winget.yml'))
    on = wf.get('on', wf.get(True))
    assert on['workflow_dispatch']['inputs']['submit']['default'] is False
    assert wf['permissions'] == {'contents': 'read'}
    steps = wf['jobs']['winget']['steps']
    names = [s.get('name') for s in steps]
    send = steps[names.index('Beküldés a winget közös csomagtárába')]
    assert names.index('Próba wingettel') < names.index(send['name'])
    assert send['if'] == 'inputs.submit'                                    # a pull request never sends anything
    assert [s for s in steps if 'WINGET_TOKEN' in str(s)] == [send]         # nothing else sees the key
    assert re.search(r"/releases/download/v[\d.]+/wingetcreate\.exe", send['run'])
    assert re.search(r"'[0-9A-F]{64}'", send['run'])                        # a pinned tool gets the key
