"""US-23, US-25: polished GUI (icons), one-time taskbar tip, self-test mode."""
import os
import re
import subprocess
import sys

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui.icons import app_icon, svg_pixmap  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from test_sprint4_gui import SHOTS  # noqa: E402


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'))
    w.settings.setup_done = True          # wizard covered elsewhere
    yield w
    w.close()


def test_app_icon_and_window_icon(win):
    assert not app_icon().isNull() and len(app_icon().availableSizes()) >= 2
    assert not win.windowIcon().isNull()


def test_nav_uses_vector_icons_not_glyphs(win):
    for b, text in zip(win.nav_buttons, ('Letöltés', 'Sor', 'Előzmények', 'Beállítások')):
        assert b.text() == text and not b.icon().isNull()
    img = svg_pixmap('download', '#ff0000', 20).toImage()
    reds = sum(1 for x in range(img.width()) for y in range(img.height()) if img.pixelColor(x, y).red() > 200)
    assert reds > 20                       # the stroke really rendered in the requested colour


def test_theme_switch_recolours_icons(win):
    before = win.nav_buttons[0].icon().pixmap(20).toImage()
    win.settings.theme = 'light'
    win.apply_theme()
    after = win.nav_buttons[0].icon().pixmap(20).toImage()
    assert before != after
    win.settings.theme = 'dark'
    win.apply_theme()


def test_taskbar_tip_once_on_windows_only(win, tmp_path):
    win.first_start(is_windows=False)
    assert Settings.load(win.settings_path).taskbar_tip_shown is False
    seen = []
    QTimer.singleShot(100, lambda: (seen.append(win.tip_dialog.windowTitle()),
                                    win.tip_dialog.grab().save(os.path.join(SHOTS, '9_talca_tipp.png')),
                                    win.tip_dialog.ok_btn.click()))
    win.first_start(is_windows=True)
    assert seen == ['BlokiMusic – tipp']
    assert Settings.load(win.settings_path).taskbar_tip_shown is True
    win.first_start(is_windows=True)       # second start: no dialog (would block the test)
    assert win.tip_dialog is None


def test_self_test_mode(tmp_path):
    out = tmp_path / 'st.txt'
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', BLOKIMUSIC_SELFTEST_OUT=str(out),
               XDG_CONFIG_HOME=str(tmp_path / 'cfg'))
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = subprocess.run([sys.executable, '-m', 'blokimusic', '--self-test'], cwd=root, env=env,
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    assert 'icon+window OK' in out.read_text(encoding='utf-8')
    assert re.search(r'\| drive (0|1|2|None) work \S', out.read_text(encoding='utf-8'))      # US-63
