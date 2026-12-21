"""US-33 (előkészítés): kódaláírás SignPath-tal – a program és a telepítő is aláírva, a SignPath
Foundation feltételei szerinti termékadatokkal. Linuxon és a Windows-CI-ban is fut."""
import os
import re
import subprocess
import sys
import types
import xml.etree.ElementTree as ET

import pytest

import blokimusic

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'packaging'))
import version_info  # noqa: E402

NS = {'sp': 'http://signpath.io/artifact-configuration/v1'}
VERSION = blokimusic.__version__
INSTALLER_TEST = 'Telepítő tesztje (csendes telepítés, parancsikonok, indítás, eltávolítás)'


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8-sig') as f:
        return f.read()


@pytest.fixture(scope='module')
def steps():
    yaml = pytest.importorskip('yaml')
    return yaml.safe_load(read('.github', 'workflows', 'release.yml'))['jobs']['windows']['steps']


def step(steps, name):
    found = [s for s in steps if s.get('name') == name]
    assert len(found) == 1, name
    return found[0]


def names(steps):
    return [s.get('name', '') for s in steps]


def iss_value(key):
    m = re.search(rf'^{key}=(.+)$', read('packaging', 'blokimusic.iss'), re.M)
    return m.group(1).strip() if m else None


# --- a program verzióadatai (packaging/version_info.py) -------------------------------------------

def test_version_tuple():
    assert version_info.version_tuple('2.0.0') == (2, 0, 0, 0)
    assert version_info.version_tuple('2.1') == (2, 1, 0, 0)
    assert version_info.version_tuple('1.2.3.4') == (1, 2, 3, 4)
    for bad in ('', '2.0.0-beta', 'v2.0.0', '1.2.3.4.5', '2..0'):
        with pytest.raises(ValueError):
            version_info.version_tuple(bad)


def test_program_strings_match_the_installer():
    s = version_info.strings(VERSION)
    assert re.search(r'^#define AppName "BlokiMusic"$', read('packaging', 'blokimusic.iss'), re.M)
    assert s['ProductName'] == 'BlokiMusic'
    assert s['ProductVersion'] == s['FileVersion'] == VERSION
    assert s['OriginalFilename'] == 'BlokiMusic.exe'
    assert s['LegalCopyright'] == iss_value('AppCopyright')
    assert s['CompanyName'] == iss_value('AppPublisher')


def test_pyinstaller_reads_the_version_file(tmp_path, monkeypatch):
    pytest.importorskip('pefile')
    compat = pytest.importorskip('PyInstaller.compat')
    if not hasattr(compat, 'win32api'):          # Linux: loading the file only needs eval + struct
        monkeypatch.setattr(compat, 'win32api', types.SimpleNamespace(), raising=False)
    from PyInstaller.utils.win32 import versioninfo as vi
    out = tmp_path / 'build' / 'version_info.txt'
    assert version_info.main([str(out)]) == 0
    info = vi.load_version_info_from_text_file(str(out))
    major, minor, patch, build = version_info.version_tuple(VERSION)
    assert info.ffi.fileVersionMS == info.ffi.productVersionMS == (major << 16) | minor
    assert info.ffi.fileVersionLS == info.ffi.productVersionLS == (patch << 16) | build
    table = info.kids[0].kids[0]
    assert table.name == '040E04B0'
    assert {s.name: s.val for s in table.kids} == version_info.strings(VERSION)
    raw = info.toRaw()                                                   # what lands in the exe
    for key, val in (('ProductName', 'BlokiMusic'), ('ProductVersion', VERSION)):
        u16 = lambda t: re.escape(t.encode('utf-16-le'))  # noqa: E731
        assert re.search(u16(key + '\0') + b'(\0\0)?' + u16(val + '\0'), raw)   # 32-bit padding


def test_version_file_command_line(tmp_path):
    # A piped child writes in the locale code page on Windows (cp1252), so the accented
    # usage text would not decode as UTF-8 there: pin the child's output encoding.
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    out = tmp_path / 'a' / 'b' / 'version_info.txt'
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'packaging', 'version_info.py'), str(out)],
                       capture_output=True, text=True, encoding='utf-8', env=env)
    assert r.returncode == 0, r.stderr
    assert out.read_text(encoding='utf-8') == version_info.render()
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'packaging', 'version_info.py')],
                       capture_output=True, text=True, encoding='utf-8', env=env)
    assert r.returncode == 2 and 'Használat' in r.stderr


def test_installer_carries_the_same_name_and_version():
    assert iss_value('VersionInfoVersion') == '{#AppVersion}'
    assert iss_value('VersionInfoProductName') == '{#AppName}'
    assert iss_value('VersionInfoProductTextVersion') == '{#AppVersion}'
    assert iss_value('VersionInfoProductVersion') is None   # else Inno would not use AppVersion's text


def test_build_uses_the_version_file(steps):
    gen = step(steps, 'Verzióadatok az exe-hez')
    assert gen['run'] == r'python packaging\version_info.py build\version_info.txt'
    build = step(steps, 'Program építése (PyInstaller)')['run']
    assert r'--version-file build\version_info.txt' in build
    n = names(steps)
    assert n.index('Verzió') < n.index('Verzióadatok az exe-hez') < n.index('Program építése (PyInstaller)')
    bat = read('packaging', 'build_windows.bat')
    assert r'python packaging\version_info.py build\version_info.txt' in bat
    assert r'--version-file build\version_info.txt' in bat
    assert bat.index('version_info.py') < bat.index('pyinstaller --noconfirm')


def test_ci_checks_the_file_properties_of_both_exes(steps):
    for name, exe in (('Program verzióadatai', r'dist\BlokiMusic\BlokiMusic.exe'),
                      ('Telepítő verzióadatai', r'dist\installer\BlokiMusic-Setup.exe')):
        run = step(steps, name)['run']
        assert exe in run and 'VersionInfo' in run and 'throw' in run
    # PyInstaller writes the program's strings exactly: compare them as they are.
    run = step(steps, 'Program verzióadatai')['run']
    assert "$vi.ProductName -ne 'BlokiMusic'" in run
    assert "$vi.ProductVersion -ne '${{ steps.ver.outputs.version }}'" in run
    # Inno Setup pads the installer's version strings with spaces ('BlokiMusic      ...'),
    # so the installer check compares the trimmed values (failed on Windows CI otherwise).
    run = step(steps, 'Telepítő verzióadatai')['run']
    assert '$name = "$($vi.ProductName)".Trim()' in run
    assert '$ver = "$($vi.ProductVersion)".Trim()' in run
    assert "$name -ne 'BlokiMusic'" in run
    assert "$ver -ne '${{ steps.ver.outputs.version }}'" in run
    n = names(steps)
    assert n.index('Program építése (PyInstaller)') < n.index('Program verzióadatai') \
        < n.index('Aláíratlan program feltöltése')
    assert n.index('Telepítő építése') < n.index('Telepítő verzióadatai') < n.index(INSTALLER_TEST)


# --- SignPath artifact configuration ---------------------------------------------------------------

def signpath_match(name, pattern):
    """SignPath path wildcards: '*' is any run of characters except a directory separator."""
    rx = ''.join('[^/\\\\]*' if c == '*' else re.escape(c) for c in pattern)
    return re.fullmatch(rx, name) is not None


def test_signpath_match_helper():
    assert signpath_match('a.exe', '*.exe') and not signpath_match('dir/a.exe', '*.exe')
    assert not signpath_match('a.dll', '*.exe')


def test_artifact_configuration_signs_one_exe_with_name_and_version():
    root = ET.fromstring(read('.signpath', 'artifact-configuration.xml').encode('utf-8'))
    assert root.tag == f"{{{NS['sp']}}}artifact-configuration"
    params = root.findall('sp:parameters/sp:parameter', NS)
    assert [(p.get('name'), p.get('required')) for p in params] == [('version', 'true')]
    zips = root.findall('sp:zip-file', NS)
    assert len(zips) == 1                                    # the GitHub artifact is a ZIP
    pe = zips[0].findall('sp:pe-file', NS)
    assert len(pe) == 1 and list(zips[0]) == pe
    pe = pe[0]
    assert pe.get('product-name') == 'BlokiMusic'
    assert pe.get('product-version') == '${version}'
    assert pe.get('min-matches') is None and pe.get('max-matches') is None   # exactly one file
    assert [c.tag for c in pe] == [f"{{{NS['sp']}}}authenticode-sign"]
    pattern = pe.get('path')
    for name in ('BlokiMusic.exe', 'BlokiMusic-Setup.exe'):
        assert signpath_match(name, pattern)
    for name in ('python312.dll', 'Qt6Core.dll', '_internal/BlokiMusic.exe', 'BlokiMusic.zip'):
        assert not signpath_match(name, pattern)


# --- a munkafolyamat: két aláírási kérés --------------------------------------------------------

SIGN_IF = "vars.SIGNPATH_ORGANIZATION_ID != ''"
REQUESTS = (
    # upload step, its id, signing step, check step, signed file
    ('Aláíratlan program feltöltése', 'unsigned-program', 'Program aláírása (SignPath)',
     'Aláírt program ellenőrzése', r'dist\signed-program\BlokiMusic.exe'),
    ('Aláíratlan telepítő feltöltése', 'unsigned', 'Kódaláírás (SignPath)',
     'Aláírás ellenőrzése', r'dist\signed\BlokiMusic-Setup.exe'),
)


def test_both_signing_requests_are_alike(steps):
    signs = [step(steps, r[2]) for r in REQUESTS]
    for sign in signs:
        assert sign['uses'] == 'signpath/github-action-submit-signing-request@v3'
        assert sign['if'] == SIGN_IF
        w = sign['with']
        assert w['api-token'] == '${{ secrets.SIGNPATH_API_TOKEN }}'
        assert w['organization-id'] == '${{ vars.SIGNPATH_ORGANIZATION_ID }}'
        assert w['wait-for-completion'] is True
        assert w['parameters'].strip() == 'version: "${{ steps.ver.outputs.version }}"'
        assert int(w['wait-for-completion-timeout-in-seconds']) >= 1800   # time to approve by hand
    keys = ('project-slug', 'signing-policy-slug', 'api-token', 'organization-id', 'parameters',
            'wait-for-completion-timeout-in-seconds')
    assert [signs[0]['with'][k] for k in keys] == [signs[1]['with'][k] for k in keys]


def test_each_request_signs_its_own_upload(steps):
    outs = set()
    for upload_name, upload_id, sign_name, check_name, signed in REQUESTS:
        upload, sign, check = step(steps, upload_name), step(steps, sign_name), step(steps, check_name)
        assert upload['id'] == upload_id and upload['uses'].startswith('actions/upload-artifact@')
        assert sign['with']['github-artifact-id'] == f'${{{{ steps.{upload_id}.outputs.artifact-id }}}}'
        out = sign['with']['output-artifact-directory']
        assert signed.replace('\\', '/').startswith(out + '/')
        outs.add(out)
        assert check['if'] == SIGN_IF
        assert f'Get-AuthenticodeSignature {signed}' in check['run']
        assert "$sig.Status -ne 'Valid'" in check['run']
    assert len(outs) == 2                                            # no overwriting each other
    assert step(steps, 'Aláíratlan program feltöltése')['with']['path'] == 'dist/BlokiMusic/BlokiMusic.exe'
    assert step(steps, 'Aláíratlan program feltöltése')['if'] == SIGN_IF   # no upload when unsigned


def test_signed_program_goes_into_the_installer_after_a_self_test(steps):
    run = step(steps, 'Aláírt program ellenőrzése')['run']
    copy = r'Copy-Item dist\signed-program\BlokiMusic.exe dist\BlokiMusic\BlokiMusic.exe -Force'
    assert copy in run
    assert run.index('Valid') < run.index(copy) < run.index('--self-test')
    assert 'ExitCode -ne 0' in run
    n = names(steps)
    order = ['Program építése (PyInstaller)', 'Program önellenőrzése', 'Program verzióadatai',
             'Aláíratlan program feltöltése', 'Program aláírása (SignPath)', 'Aláírt program ellenőrzése',
             'Telepítő építése', 'Telepítő verzióadatai', INSTALLER_TEST, 'Aláíratlan telepítő feltöltése',
             'Kódaláírás (SignPath)', 'Aláírás ellenőrzése', 'GitHub-kiadás']
    idx = [n.index(x) for x in order]
    assert idx == sorted(idx)


def test_job_waits_long_enough_and_may_read_artifacts(steps):
    yaml = pytest.importorskip('yaml')
    wf = yaml.safe_load(read('.github', 'workflows', 'release.yml'))
    assert wf['permissions'] == {'contents': 'write', 'actions': 'read'}
    waits = sum(int(s['with']['wait-for-completion-timeout-in-seconds'])
                for s in steps if 'signpath' in s.get('uses', ''))
    assert wf['jobs']['windows']['timeout-minutes'] * 60 >= waits + 40 * 60   # + the old build time
    assert 'tests/test_sprint9_signing.py' in step(steps, 'Gyors tesztek Windowson (hálózat nélkül)')['run']


def test_unsigned_release_still_works(steps):
    """Until the SignPath variables exist, every signing step is skipped and nothing else is."""
    gated = [s.get('name') for s in steps if s.get('if') == SIGN_IF]
    assert sorted(gated) == sorted(['Aláíratlan program feltöltése', 'Program aláírása (SignPath)',
                                    'Aláírt program ellenőrzése', 'Kódaláírás (SignPath)',
                                    'Aláírás ellenőrzése'])
    for s in steps:
        assert 'SIGNPATH' not in str(s.get('run', '')), s.get('name')


# --- dokumentáció ---------------------------------------------------------------------------------

def test_policy_lists_both_files_and_the_setup_steps():
    policy = read('CODE_SIGNING.md')
    for must in ('BlokiMusic.exe', 'BlokiMusic-Setup.exe', 'SignPath Foundation', 'kettőt',
                 'https://github.com/Akosmarozsan/BlokiMusic', 'SignPath GitHub App',
                 'SIGNPATH_ORGANIZATION_ID', 'SIGNPATH_API_TOKEN', 'SIGNPATH_PROJECT_SLUG',
                 '.signpath/artifact-configuration.xml', 'Python- és Qt-könyvtárakat'):
        assert must in policy, must
