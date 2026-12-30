"""US-36: the Microsoft Store package: its files, its trial, and what the program does differently in it."""
import ctypes
import hashlib
import importlib.util
import os
import re
import sys
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest
from PIL import Image

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import blokimusic  # noqa: E402
from blokimusic.core import system  # noqa: E402

yaml = pytest.importorskip('yaml')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('store_package', os.path.join(ROOT, 'packaging', 'store_package.py'))
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)

NS = {'m': 'http://schemas.microsoft.com/appx/manifest/foundation/windows10',
      'uap': 'http://schemas.microsoft.com/appx/manifest/uap/windows10'}


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()


# ---------------------------------------------------------------- the package

@pytest.fixture
def program(tmp_path):
    (tmp_path / 'BlokiMusic.exe').write_bytes(b'exe')
    store.add_files(tmp_path)
    return tmp_path


def test_manifest_is_filled_in(program):
    text = (program / 'AppxManifest.xml').read_text(encoding='utf-8')
    assert not re.search(r'\{[A-Z_]+\}', text)
    root = ET.fromstring(text)
    identity = root.find('m:Identity', NS).attrib
    assert identity['Version'] == blokimusic.__version__ + '.0'         # the Store wants the fourth number to be 0
    assert identity['ProcessorArchitecture'] == 'x64'
    assert root.find('m:Properties/m:DisplayName', NS).text == 'BlokiMusic'
    # the family name Partner Center shows ends with 64 bits of the publisher's SHA-256, in letters
    bits = int.from_bytes(hashlib.sha256(identity['Publisher'].encode('utf-16-le')).digest()[:8], 'big') << 1
    code = ''.join('0123456789abcdefghjkmnpqrstvwxyz'[bits >> 5 * i & 31] for i in range(12, -1, -1))
    assert f"{identity['Name']}_{code}" == 'Marozsnkos.BlokiMusic_gcc0ex6y449gy'
    assert [r.get('Language') for r in root.findall('m:Resources/m:Resource', NS)] == ['hu-HU', 'en-US']
    app = root.find('m:Applications/m:Application', NS)
    assert (app.get('Id'), app.get('Executable')) == ('BlokiMusic', 'BlokiMusic.exe')


def test_every_picture_of_the_manifest_is_there_in_its_size(program):
    root = ET.parse(program / 'AppxManifest.xml').getroot()
    look = root.find('.//uap:VisualElements', NS)
    names = {root.find('m:Properties/m:Logo', NS).text: 50, look.get('Square44x44Logo'): 44, look.get('Square150x150Logo'): 150}
    assert len(names) == 3
    for name, size in names.items():
        stem = program / name.replace('\\', '/')
        for k in (1, 2, 4):
            path = stem.with_name(f'{stem.stem}.scale-{k}00.png')
            assert Image.open(path).size == (size * k, size * k)
    for path in (program / 'store').iterdir():
        assert path.stat().st_size < 204800, path.name                  # Microsoft's check refuses bigger ones
    for n in store.TASKBAR:
        for form in ('', '_altform-unplated', '_altform-lightunplated'):
            assert Image.open(program / 'store' / f'Square44x44Logo.targetsize-{n}{form}.png').size == (n, n)


def test_a_wrong_folder_is_refused(tmp_path):
    with pytest.raises(SystemExit):
        store.add_files(tmp_path)
    assert not os.listdir(tmp_path)


def test_workflow_builds_like_the_release_and_sends_nothing():
    wf = yaml.safe_load(read('.github', 'workflows', 'store.yml'))
    assert wf['permissions'] == {'contents': 'read'}
    assert wf['jobs']['trial']['needs'] == wf['jobs']['certification']['needs'] == 'package'
    text = read('.github', 'workflows', 'store.yml')
    assert 'secrets.' not in text
    # the program in the package is the program of the installer
    def command(name):
        run = read('.github', 'workflows', name).split('pyinstaller --noconfirm', 1)[1].split('run_blokimusic.py', 1)[0]
        return run.replace('`', ' ').split()
    assert command('store.yml') == command('release.yml')


def test_windows_powershell_reads_the_scripts():
    """Without a BOM it takes them for ANSI: only plain letters are safe."""
    for name in ('test_store.ps1', 'test_store_cert.ps1'):
        assert read('packaging', name).isascii(), name


# ---------------------------------------------------------------- the program in it

def fake_windows(monkeypatch, full_name):
    """GetCurrentPackageFullName of Windows: 0 and the name, or 15700 (no package)."""
    def answer(size, name):
        if full_name is None:
            return 15700
        name.value = full_name
        return 0
    monkeypatch.setattr(system, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(ctypes, 'windll', SimpleNamespace(
        kernel32=SimpleNamespace(GetCurrentPackageFullName=answer)), raising=False)


@pytest.mark.parametrize('name, expected', [
    ('12345Valaki.BlokiMusic_2.9.0.0_x64__abcdefgh12345', True),
    ('Microsoft.WindowsTerminal_1.21.0.0_x64__8wekyb3d8bbwe', False),       # it only started the program
    (None, False),
])
def test_store_app(monkeypatch, name, expected):
    fake_windows(monkeypatch, name)
    assert system.store_app() is expected


@pytest.mark.skipif(sys.platform == 'win32', reason='the others')
def test_not_a_store_app_elsewhere():
    assert system.store_app() is False


def test_store_version_never_asks_github_for_an_installer(tmp_path, monkeypatch):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from blokimusic.gui import main_window
    app = QApplication.instance() or QApplication([])
    win = main_window.MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'))
    started = []
    monkeypatch.setattr(win, '_start', started.append)
    monkeypatch.setattr(main_window, 'store_app', lambda: True)
    win.settings.latest_version = '99.0.0'                      # learnt earlier by the version of the installer
    for last in (0.0, 9e9):
        win.settings.last_update_check = last
        win.start_update_check()
    assert not started and win.update_bar.isHidden()
    monkeypatch.setattr(main_window, 'store_app', lambda: False)
    win.settings.last_update_check = 0.0
    win.start_update_check()
    assert len(started) == 1
    app.processEvents()


def test_log_is_opened_by_its_real_path(tmp_path, monkeypatch):
    """The Store's package has a private %APPDATA%; the text editor does not see the file under the usual path."""
    pytest.importorskip('PySide6')
    from blokimusic.gui import error_dialog
    real, seen = tmp_path / 'sajat', tmp_path / 'kozos'
    real.mkdir()
    (real / 'naplo.txt').write_text('x', encoding='utf-8')
    try:
        seen.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip('no right to make a link')
    opened = []
    monkeypatch.setattr(error_dialog, 'log_path', lambda: str(seen / 'naplo.txt'))
    monkeypatch.setattr(error_dialog.QDesktopServices, 'openUrl', lambda url: opened.append(url.toLocalFile()))
    error_dialog.open_log()
    assert [os.path.normpath(p) for p in opened] == [os.path.realpath(real / 'naplo.txt')]


@pytest.mark.parametrize('store_version', [True, False])
def test_settings_offer_the_update_check_only_outside_the_store(tmp_path, monkeypatch, store_version):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from blokimusic.gui import main_window, pages
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(pages, 'store_app', lambda: store_version)
    win = main_window.MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'))
    page = win.settings_page
    assert page.updates_chk.isHidden() is store_version
    assert not page.clipboard_chk.isHidden()
    page.save_btn.click()
    assert win.settings.check_updates is True               # kept for the version of the installer
    app.processEvents()
