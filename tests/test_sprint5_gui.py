"""US-15..US-19 in the GUI: wizard flow, failure, cancel, macOS hint, first-run + Settings entry."""
import functools
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from blokimusic.core import ffmpeg_setup as fs  # noqa: E402
from blokimusic.core.checks import run_checks  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.setup_dialog import SetupDialog  # noqa: E402
from blokimusic.gui.theme import qss  # noqa: E402
from test_sprint4_gui import SHOTS, wait_until  # noqa: E402
from test_sprint5_setup import PkgServer, _good_files  # noqa: E402


@pytest.fixture(scope='module')
def app():
    a = QApplication.instance() or QApplication([])
    a.setStyleSheet(qss('dark'))
    return a


@pytest.fixture
def pkg(tmp_path):
    d = tmp_path / 'srv'
    d.mkdir()
    s = PkgServer(str(d))
    yield s
    s.httpd.shutdown()


def make_dialog(pkg, tmp_path, asset=fs.asset_for('Linux', 'x86_64')):
    state = {'bin': ''}
    installer = functools.partial(fs.install_ffmpeg, base_url=pkg.url, root=str(tmp_path / 'ff'),
                                  system='Linux', machine='x86_64')
    checker = lambda out: run_checks(out, ffmpeg_dir=state['bin'], network_url=f'{pkg.url}/checksums.sha256')
    dlg = SetupDialog(str(tmp_path / 'dl'), installer=installer, checker=checker, asset=asset)
    dlg.ffmpeg_installed.connect(lambda d: state.__setitem__('bin', d))
    dlg.resize(720, 680)
    dlg.show()
    return dlg, state


def shot(w, name):
    os.makedirs(SHOTS, exist_ok=True)
    QApplication.processEvents()
    w.grab().save(os.path.join(SHOTS, name))


def details(dlg):
    from PySide6.QtWidgets import QLabel
    return {lb.property('check'): lb.text() for lb in dlg.list_frame.findChildren(QLabel) if lb.property('check')}


def test_wizard_full_install_flow(app, pkg, tmp_path):
    pkg.publish(_good_files(), pad=2 * 1024 * 1024)
    dlg, state = make_dialog(pkg, tmp_path)
    assert wait_until(lambda: dlg.checks, 30)
    assert dlg.ffmpeg_missing() and dlg.offer.isVisible()
    assert dlg.primary.text() == 'FFmpeg letöltése' and dlg.primary.isEnabled()
    assert 'Nem található' in details(dlg)['ffmpeg']
    assert dlg.step_lbls[0].property('state') == 'now'
    shot(dlg, '6_setup_ellenorzes.png')

    dlg.primary.click()
    assert dlg.pages.currentIndex() == 1 and dlg.step_lbls[1].property('state') == 'now'
    assert wait_until(lambda: dlg.done_btn.isEnabled(), 60), dlg.err_lbl.text()
    assert state['bin'].endswith(os.path.join('ff', 'bin'))
    assert all(lb.property('state') == 'done' for lb in dlg.step_rows.values())
    assert dlg.bar.value() == 1000 and 'Telepítve' in dlg.size_lbl.text()
    shot(dlg, '7_setup_telepitve.png')

    # back to the checklist: everything green now, primary closes the wizard
    dlg.cancel_btn.click()
    assert wait_until(lambda: not dlg.ffmpeg_missing() and dlg.primary.isEnabled(), 30)
    assert dlg.primary.text() == 'Kész – indulhat' and dlg.offer_title.text() == 'Minden rendben!'
    shot(dlg, '8_setup_minden_rendben.png')
    dlg.primary.click()
    assert dlg.result() == SetupDialog.Accepted


def test_wizard_bad_checksum_shows_error_and_recovers(app, pkg, tmp_path):
    pkg.publish(_good_files(), bad_sum=True)
    dlg, state = make_dialog(pkg, tmp_path)
    assert wait_until(lambda: dlg.checks, 30)
    dlg.primary.click()
    assert wait_until(lambda: dlg.err_lbl.isVisible(), 60)
    assert 'nem egyezik' in dlg.err_lbl.text() and state['bin'] == ''
    assert dlg.cancel_btn.isEnabled() and not dlg.done_btn.isEnabled()
    shot(dlg, '7b_setup_hiba.png')
    dlg.cancel_btn.click()
    assert dlg.pages.currentIndex() == 0
    dlg.reject()


def test_wizard_cancel_download(app, pkg, tmp_path):
    pkg.publish(_good_files(), pad=24 * 1024 * 1024)
    dlg, _ = make_dialog(pkg, tmp_path)
    assert wait_until(lambda: dlg.checks, 30)
    install = dlg.installer

    def installer(on_progress, cancel):                      # the small test package would be ready before the click
        assert cancel.wait(30)
        return install(on_progress=on_progress, cancel=cancel)
    dlg.installer = installer
    dlg.primary.click()
    dlg.cancel_btn.click()                                   # cancel right away
    assert wait_until(lambda: dlg.err_lbl.isVisible(), 60)
    assert 'megszakítottad' in dlg.err_lbl.text()
    assert dlg.cancel_btn.isEnabled()
    assert not os.path.exists(tmp_path / 'ff' / 'bin')
    dlg.reject()


def test_wizard_without_official_package_shows_manual_hint(app, pkg, tmp_path):
    dlg, _ = make_dialog(pkg, tmp_path, asset=None)
    assert wait_until(lambda: dlg.checks, 30)
    assert dlg.offer_title.text() == 'FFmpeg kézi telepítése szükséges'
    assert fs.manual_hint() in dlg.offer_text.text() and not dlg.primary.isEnabled()
    dlg.reject()


def test_first_run_and_settings_entry(app, pkg, tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'cfg'))
    monkeypatch.setenv('PATH', '/nonexistent')
    pkg.publish(_good_files())
    sp = str(tmp_path / 'settings.json')
    win = MainWindow(sp, str(tmp_path / 'h.json'))
    win.show()
    assert win.settings.setup_done is False                  # -> __main__ opens the wizard
    assert win.banner.isVisible() and win.banner_btn.text() == 'Telepítés most'
    win.setup_installer = functools.partial(fs.install_ffmpeg, base_url=pkg.url, system='Linux',
                                            machine='x86_64')   # default root = the config folder

    def drive():
        dlg = win.setup_dialog
        if dlg is None or not dlg.checks:
            QTimer.singleShot(50, drive)
            return
        if dlg.pages.currentIndex() == 0 and dlg.ffmpeg_missing():
            dlg.primary.click()
            QTimer.singleShot(50, drive)
        elif dlg.done_btn.isEnabled():
            dlg.done_btn.click()
        else:
            QTimer.singleShot(50, drive)
    QTimer.singleShot(50, drive)
    win.settings_page.check_btn.click()                      # Settings > Rendszerellenőrzés
    assert Settings.load(sp).setup_done is True
    assert win.engine.ffmpeg_dir and win.ffmpeg_ok()        # wizard install is picked up
    QApplication.processEvents()
    assert not win.banner.isVisible()
    assert 'rendben' in win.engine_info.text()
    win.close()


def test_skip_also_marks_setup_done(app, tmp_path):
    sp = str(tmp_path / 's.json')
    win = MainWindow(sp, str(tmp_path / 'h.json'))
    win.setup_checker = lambda out: []
    QTimer.singleShot(100, lambda: win.setup_dialog.skip_btn.click())
    win.run_setup()
    assert Settings.load(sp).setup_done is True
    win.close()
