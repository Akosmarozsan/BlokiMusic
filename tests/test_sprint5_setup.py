"""US-16..US-19: system checks and the FFmpeg installer (download, SHA-256, safe extract, run test)."""
import functools
import hashlib
import http.server
import io
import os
import socket
import tarfile
import threading
import urllib.request
import zipfile

import pytest

from conftest import _Quiet
from blokimusic.core import checks as ck
from blokimusic.core import ffmpeg_setup as fs

TOP = 'ffmpeg-master-latest-linux64-gpl'
LINUX_ASSET = TOP + '.tar.xz'


def _script(version_line: str, code: int = 0) -> bytes:
    return f'#!/bin/sh\necho "{version_line}"\nexit {code}\n'.encode()


def _tar(path, files: dict, extra=None):
    with tarfile.open(path, 'w:xz') as t:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size, ti.mode = len(data), 0o644
            t.addfile(ti, io.BytesIO(data))
        for ti in extra or []:
            t.addfile(ti)


def _good_files(code=0, pad=0):
    files = {f'{TOP}/bin/ffmpeg': _script('ffmpeg version 9.9-test Copyright', code),
             f'{TOP}/bin/ffprobe': _script('ffprobe version 9.9-test Copyright'),
             f'{TOP}/bin/ffplay': _script('ffplay version x'),
             f'{TOP}/doc/readme.txt': b'docs'}
    if pad:
        files[f'{TOP}/doc/pad.bin'] = os.urandom(pad)
    return files


class PkgServer:
    def __init__(self, root):
        self.root = root
        h = functools.partial(_Quiet, directory=root)
        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), h)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}'

    def publish(self, files, bad_sum=False, list_it=True, pad=0):
        p = os.path.join(self.root, LINUX_ASSET)
        _tar(p, files)
        digest = hashlib.sha256(open(p, 'rb').read()).hexdigest()
        if bad_sum:
            digest = '0' * 64
        with open(os.path.join(self.root, 'checksums.sha256'), 'w') as f:
            f.write('abc  other.zip\n')
            if list_it:
                f.write(f'{digest}  {LINUX_ASSET}\n')


@pytest.fixture
def pkg(tmp_path):
    d = tmp_path / 'srv'
    d.mkdir()
    s = PkgServer(str(d))
    yield s
    s.httpd.shutdown()


def _install(pkg, root, **kw):
    return fs.install_ffmpeg(base_url=pkg.url, root=str(root), system='Linux', machine='x86_64', **kw)


def _leftovers(root):
    return [n for n in os.listdir(root) if n.startswith('.setup-')]


# ---------------------------------------------------------------- package choice
@pytest.mark.parametrize('system,machine,asset', [
    ('Windows', 'AMD64', 'ffmpeg-master-latest-win64-gpl-shared.zip'),
    ('Windows', 'ARM64', 'ffmpeg-master-latest-winarm64-gpl-shared.zip'),
    ('Windows', 'x86', 'ffmpeg-master-latest-win32-gpl-shared.zip'),
    ('Linux', 'x86_64', 'ffmpeg-master-latest-linux64-gpl.tar.xz'),
    ('Linux', 'aarch64', 'ffmpeg-master-latest-linuxarm64-gpl.tar.xz'),
    ('Darwin', 'arm64', None),
])
def test_asset_for_platforms(system, machine, asset):
    assert fs.asset_for(system, machine) == asset


def test_manual_hints():
    assert fs.manual_hint('Darwin') == 'brew install ffmpeg'
    assert fs.manual_hint('Windows') == 'winget install ffmpeg'


def test_parse_checksums():
    sums = fs.parse_checksums('a' * 64 + '  x.zip\n' + 'B' * 64 + ' *y.tar.xz\nrossz sor\n')
    assert sums == {'x.zip': 'a' * 64, 'y.tar.xz': 'b' * 64}


# ---------------------------------------------------------------- safe extraction
def test_extract_only_bin_and_skips_player(tmp_path):
    a = tmp_path / LINUX_ASSET
    _tar(str(a), _good_files())
    names = fs.extract_bin(str(a), str(tmp_path / 'out'))
    assert sorted(names) == ['ffmpeg', 'ffprobe']
    assert sorted(os.listdir(tmp_path / 'out')) == ['ffmpeg', 'ffprobe']
    assert os.access(tmp_path / 'out' / 'ffmpeg', os.X_OK)


def test_extract_rejects_traversal_absolute_and_links(tmp_path):
    a = tmp_path / 'evil.tar.xz'
    link = tarfile.TarInfo(f'{TOP}/bin/ffprobe')
    link.type, link.linkname = tarfile.SYMTYPE, '/etc/passwd'
    _tar(str(a), {f'{TOP}/bin/../../evil.sh': b'x', '/abs/bin/ffmpeg': b'x', f'{TOP}/bin/sub/ffmpeg': b'x',
                  f'{TOP}/bin/ffmpeg': b'ok'}, extra=[link])
    out = tmp_path / 'out'
    assert fs.extract_bin(str(a), str(out)) == ['ffmpeg']
    assert not (tmp_path / 'evil.sh').exists() and not os.path.islink(out / 'ffprobe')
    z = tmp_path / 'evil.zip'
    with zipfile.ZipFile(z, 'w') as zf:
        zf.writestr('top/bin/..\\..\\evil.exe', b'x')
        zf.writestr('top/bin/ffmpeg.exe', b'ok')
        zf.writestr('top/bin/avcodec-63.dll', b'ok')
    assert sorted(fs.extract_bin(str(z), str(tmp_path / 'zout'))) == ['avcodec-63.dll', 'ffmpeg.exe']


def test_corrupt_archive_is_friendly(tmp_path):
    a = tmp_path / 'x.zip'
    a.write_bytes(b'not a zip')
    with pytest.raises(fs.SetupError, match='sérült'):
        fs.extract_bin(str(a), str(tmp_path / 'o'))


# ---------------------------------------------------------------- full install
def test_install_success_reports_all_steps(pkg, tmp_path):
    pkg.publish(_good_files())
    steps = []
    res = _install(pkg, tmp_path / 'root', on_progress=lambda p: steps.append(p.step))
    assert res.version.startswith('ffmpeg version 9.9-test')
    assert sorted(os.listdir(res.bin_dir)) == ['ffmpeg', 'ffprobe']
    order = [s for i, s in enumerate(steps) if i == 0 or steps[i - 1] != s]
    assert order == [fs.Step.DOWNLOAD, fs.Step.VERIFY, fs.Step.EXTRACT, fs.Step.TEST, fs.Step.DONE]
    assert _leftovers(tmp_path / 'root') == []


def test_checksum_mismatch_installs_nothing(pkg, tmp_path):
    pkg.publish(_good_files(), bad_sum=True)
    with pytest.raises(fs.SetupError, match='ellenőrzőösszege nem egyezik'):
        _install(pkg, tmp_path / 'root')
    assert os.listdir(tmp_path / 'root') == []


def test_asset_missing_from_checksums(pkg, tmp_path):
    pkg.publish(_good_files(), list_it=False)
    with pytest.raises(fs.SetupError, match='ellenőrzőlista'):
        _install(pkg, tmp_path / 'root')


def test_broken_binary_keeps_previous_install(pkg, tmp_path):
    root = tmp_path / 'root'
    pkg.publish(_good_files())
    first = _install(pkg, root)
    pkg.publish(_good_files(code=3))
    with pytest.raises(fs.SetupError, match='hibásan fut'):
        _install(pkg, root)
    assert fs.verify_bin_dir(first.bin_dir).startswith('ffmpeg version')   # old one still works
    assert _leftovers(root) == []


def test_reinstall_replaces(pkg, tmp_path):
    root = tmp_path / 'root'
    pkg.publish(_good_files())
    _install(pkg, root)
    (root / 'bin' / 'stale.txt').write_text('x')
    _install(pkg, root)
    assert sorted(os.listdir(root / 'bin')) == ['ffmpeg', 'ffprobe']


def test_cancel_during_download_leaves_nothing(pkg, tmp_path):
    pkg.publish(_good_files(), pad=4 * 1024 * 1024)
    cancel = threading.Event()

    def on_p(p):
        if p.step is fs.Step.DOWNLOAD and p.done:
            cancel.set()
    with pytest.raises(fs.SetupError, match='megszakítottad'):
        _install(pkg, tmp_path / 'root', on_progress=on_p, cancel=cancel)
    assert os.listdir(tmp_path / 'root') == []


def test_offline_is_friendly(tmp_path):
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(fs.SetupError, match='Nincs internetkapcsolat'):
        fs.install_ffmpeg(base_url=f'http://127.0.0.1:{port}', root=str(tmp_path / 'r'),
                          system='Linux', machine='x86_64')


def test_macos_gets_manual_hint(tmp_path):
    with pytest.raises(fs.SetupError, match='brew install ffmpeg'):
        fs.install_ffmpeg(root=str(tmp_path), system='Darwin', machine='arm64')


# ---------------------------------------------------------------- checks + discovery
def test_checks_missing_and_present(tmp_path, pkg):
    closed = f'http://127.0.0.1:{pkg.httpd.server_address[1]}/nincs'
    cs = ck.run_checks(str(tmp_path / 'dl'), ffmpeg_dir='', network_url=closed)
    by = {c.key: c for c in cs}
    assert [c.key for c in cs] == ['engine', 'ffmpeg', 'ffprobe', 'folder', 'network']
    assert by['engine'].level is ck.Level.OK and by['folder'].level is ck.Level.OK
    assert by['ffmpeg'].level is ck.Level.ERROR and 'Nem található' in by['ffmpeg'].detail
    assert by['network'].level is ck.Level.WARN
    assert not ck.all_required_ok(cs)
    pkg.publish(_good_files())
    res = _install(pkg, tmp_path / 'root')
    cs = ck.run_checks(str(tmp_path / 'dl'), ffmpeg_dir=res.bin_dir, network_url=f'{pkg.url}/checksums.sha256')
    assert all(c.level is ck.Level.OK for c in cs) and ck.all_required_ok(cs)


def test_folder_check_fails_on_unwritable(tmp_path):
    f = tmp_path / 'file'
    f.write_text('x')
    assert ck.check_folder(str(f / 'sub')).level is ck.Level.ERROR


def test_find_ffmpeg_uses_wizard_install(pkg, tmp_path, monkeypatch):
    from blokimusic.core import system
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'cfg'))
    monkeypatch.setenv('PATH', '/nonexistent')
    assert system.find_ffmpeg() is None
    pkg.publish(_good_files())
    fs.install_ffmpeg(base_url=pkg.url, system='Linux', machine='x86_64')   # default root = config
    assert system.find_ffmpeg() == os.path.join(str(tmp_path / 'cfg'), 'BlokiMusic', 'ffmpeg', 'bin')


# ---------------------------------------------------------------- the real thing
def _github_reachable():
    try:
        urllib.request.urlopen(fs.BASE_URL + '/' + fs.CHECKSUMS, timeout=10).close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _github_reachable(), reason='GitHub nem érhető el')
def test_real_download_from_github(tmp_path):
    seen = []
    res = fs.install_ffmpeg(root=str(tmp_path / 'real'), system='Linux', machine='x86_64',
                            on_progress=lambda p: seen.append(p))
    assert res.asset == LINUX_ASSET
    assert res.version.startswith('ffmpeg version')
    assert max(p.percent for p in seen if p.step is fs.Step.DOWNLOAD) == 100.0
    # the installed copy really works for the downloader too
    cs = ck.run_checks(str(tmp_path / 'dl'), ffmpeg_dir=res.bin_dir)
    assert ck.all_required_ok(cs)
