"""Sprint 8 - BlokiMusic: the new name everywhere, the new colour (RGB 128, 162, 188) and the OLED black theme.

US-37 every name, file, link and picture says BlokiMusic; old user data moves over once
US-38 the steel blue #80A2BC is the accent of the app, the icon and the download page, readable in every theme
US-39 OLED black is a theme of its own: chosen in Settings (applied at once) and on the download page
"""
import json
import os
import re

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import blokimusic  # noqa: E402
from blokimusic.core import settings as st  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui import theme  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from test_sprint4_gui import SHOTS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRAND = '#80A2BC'


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8-sig') as f:
        return f.read()


def lum(hex_colour):
    h = hex_colour.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    x, y = sorted((lum(a), lum(b)))
    return (y + 0.05) / (x + 0.05)


# --- US-37: the name ------------------------------------------------------------------------------

def _text_files():
    skip_dirs = {'.git', '__pycache__', 'screens', 'fonts', '.pytest_cache'}
    for dirpath, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for name in files:
            if name.endswith(('.py', '.html', '.md', '.yml', '.iss', '.bat', '.ps1', '.sh', '.txt', '.xml', '.svg')):
                yield os.path.relpath(os.path.join(dirpath, name), ROOT)


# where an old name may still appear: moving old user data, cleaning up old installs, history, tests
OLD_NAME_ALLOWED = {
    os.path.join('blokimusic', 'core', 'settings.py'),   # OLD_APP_DIRS: moves %APPDATA%\BlokiToki / MediaGrab
    os.path.join('packaging', 'blokimusic.iss'),          # deletes old shortcuts and program folders
    '.github/workflows/release.yml'.replace('/', os.sep), # SignPath project slug stays 'mediagrab'
    os.path.join('packaging', 'test_upgrade.ps1'),        # US-28: installs MediaGrab 1.2.1, then updates it
    'CLAUDE.md',                                          # says where the old names may stay
}


def test_old_names_are_gone_from_everything_users_see():
    hits = []
    for rel in _text_files():
        if rel in OLD_NAME_ALLOWED or rel.startswith('tests' + os.sep):
            continue
        text = read(rel)
        for old in ('BlokiToki', 'blokitoki', 'MediaGrab', 'mediagrab', 'Akosmarozsan/BlokiToki'):
            if old in text:
                hits.append(f'{rel}: {old}')
    assert hits == []


def test_package_files_and_links_use_the_new_name():
    assert os.path.isdir(os.path.join(ROOT, 'blokimusic'))
    assert not os.path.exists(os.path.join(ROOT, 'blokitoki'))
    assert not os.path.exists(os.path.join(ROOT, 'mediagrab'))
    for rel in (('packaging', 'blokimusic.iss'), ('packaging', 'run_blokimusic.py')):
        assert os.path.exists(os.path.join(ROOT, *rel))
    readme, page = read('README.md'), read('docs', 'index.html')
    for text in (readme, page):
        assert 'https://github.com/Akosmarozsan/BlokiMusic/releases/latest/download/BlokiMusic-Setup.exe' in text
    assert 'https://akosmarozsan.github.io/BlokiMusic/' in page


def test_version_is_two_and_matches_the_page():
    assert blokimusic.__version__.startswith('2.')          # 2.0.0 = the first BlokiMusic release
    assert f'"softwareVersion": "{blokimusic.__version__}"' in read('docs', 'index.html')
    assert blokimusic.__version__ in read('packaging', 'release-notes.md')


def test_windows_identity_and_installer_names():
    main = read('blokimusic', '__main__.py')
    assert "SetCurrentProcessExplicitAppUserModelID('BlokiMusic.BlokiMusic')" in main
    iss = read('packaging', 'blokimusic.iss')
    assert '#define AppName "BlokiMusic"' in iss and '#define AppUserModel "BlokiMusic.BlokiMusic"' in iss
    assert re.search(r'^OutputBaseFilename=BlokiMusic-Setup$', iss, re.M)
    assert '{{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}' in iss        # unchanged: updates old installs in place
    for old in (r'{autopf}\BlokiToki"', r'{autoprograms}\BlokiToki.lnk"', r'{autodesktop}\BlokiToki.lnk"',
                r'{autopf}\MediaGrab"', r'{autoprograms}\MediaGrab.lnk"', r'{autodesktop}\MediaGrab.lnk"'):
        assert old in iss
    rel = read('.github', 'workflows', 'release.yml')
    assert '--name BlokiMusic' in rel and 'BlokiMusic-Setup.exe' in rel


def test_blokitoki_folder_moves_to_blokimusic(tmp_path):
    old = tmp_path / 'BlokiToki'
    (old / 'ffmpeg').mkdir(parents=True)
    (old / 'settings.json').write_text('{"theme": "oled"}', encoding='utf-8')
    st.migrate_old_config(str(tmp_path))
    assert not old.exists()
    assert json.loads((tmp_path / 'BlokiMusic' / 'settings.json').read_text(encoding='utf-8')) == {'theme': 'oled'}


def test_newest_old_folder_wins_and_the_other_stays(tmp_path):
    for name, text in (('BlokiToki', 'newer'), ('MediaGrab', 'older')):
        (tmp_path / name).mkdir()
        (tmp_path / name / 'settings.json').write_text(text, encoding='utf-8')
    st.migrate_old_config(str(tmp_path))
    assert (tmp_path / 'BlokiMusic' / 'settings.json').read_text(encoding='utf-8') == 'newer'
    assert (tmp_path / 'MediaGrab' / 'settings.json').read_text(encoding='utf-8') == 'older'
    st.migrate_old_config(str(tmp_path))                        # second start: nothing moves again
    assert (tmp_path / 'MediaGrab').exists()


def test_default_download_folder_is_blokimusic():
    assert st.default_download_dir().endswith(os.path.join('Downloads', 'BlokiMusic'))


# --- US-38: the colour ----------------------------------------------------------------------------

THEMES = ('dark', 'light', 'oled')


def test_brand_colour_is_rgb_128_162_188():
    assert theme.BRAND == BRAND
    assert tuple(int(BRAND[i:i + 2], 16) for i in (1, 3, 5)) == (128, 162, 188)
    for name in THEMES:
        assert theme.palette(name)['accent'] == BRAND            # the main button is the brand colour everywhere
    assert theme.palette('dark')['accent_line'] == BRAND and theme.palette('oled')['accent_line'] == BRAND


@pytest.mark.parametrize('name', THEMES)
def test_every_theme_is_readable(name):
    c = theme.palette(name)
    assert contrast(c['text'], c['bg']) >= 7                     # AAA body text
    assert contrast(c['text'], c['panel']) >= 7
    for fg, bg in (('muted', 'panel'), ('muted', 'bg'), ('nav', 'side'), ('on_accent', 'accent'),
                   ('on_accent', 'accent_hover'), ('err', 'err_bg'), ('warn_text', 'warn_bg'), ('err', 'panel')):
        assert contrast(c[fg], c[bg]) >= 4.5, (name, fg, bg)     # AA text
    for bg in ('bg', 'panel', 'field', 'nav_active'):
        assert contrast(c['accent_line'], c[bg]) >= 3, (name, bg)   # focus rings, ticks, progress (non-text)


@pytest.mark.parametrize('name', THEMES)
def test_style_sheet_is_complete(name):
    css = theme.qss(name)
    assert '{c[' not in css and css.count('{') == css.count('}')
    assert BRAND in css
    assert set(theme.DARK) == set(theme.LIGHT) == set(theme.OLED)   # no theme misses a colour


def test_icons_and_pictures_are_redrawn_in_the_new_colour():
    def near(px, rgb=(128, 162, 188), tol=28):
        return all(abs(a - b) <= tol for a, b in zip(px[:3], rgb))

    icon = Image.open(os.path.join(ROOT, 'blokimusic', 'assets', 'icon-1024.png')).convert('RGBA')
    assert icon.size == (1024, 1024)
    r, g, b, _ = icon.resize((1, 1), Image.BOX).getpixel((0, 0))
    assert b > r and b - r >= 15                                  # steel blue overall, not the old #2F6FE4 cobalt
    assert icon.getpixel((4, 4))[3] == 0                          # rounded corners are transparent
    ico = Image.open(os.path.join(ROOT, 'blokimusic', 'assets', 'icon.ico'))
    assert {16, 24, 32, 48, 64, 128, 256} <= {w for w, _ in ico.info['sizes']}
    assert BRAND.lower() in read('packaging', 'brand_assets.py').lower()
    assert os.path.exists(os.path.join(ROOT, 'blokimusic', 'assets', 'icon.svg'))
    sizes = {('packaging', 'wizard-large-202x386.png'): (202, 386), ('packaging', 'wizard-small-58.png'): (58, 58),
             ('docs', 'assets', 'og.png'): (1200, 630), ('docs', 'assets', 'favicon.png'): (64, 64),
             ('docs', 'assets', 'icon-72.png'): (72, 72), ('docs', 'assets', 'app.webp'): (1280, 820)}
    for rel, size in sizes.items():
        assert Image.open(os.path.join(ROOT, *rel)).size == size, rel
    og = Image.open(os.path.join(ROOT, 'docs', 'assets', 'og.png')).convert('RGB')
    bar = [og.getpixel((x, 345)) for x in range(590, 670)]           # the bar under the wordmark
    assert all(near(px, tol=6) for px in bar)


def test_readme_shows_the_three_themes():
    readme = read('README.md')
    for shot in ('letoltes-video.png', 'tema-vilagos.png', 'tema-oled.png'):
        assert f'docs/screenshots/{shot}' in readme
        assert os.path.exists(os.path.join(ROOT, 'docs', 'screenshots', shot))
    assert 'OLED' in readme


# --- US-39: OLED black theme in the app -----------------------------------------------------------

def test_oled_palette_is_true_black():
    c = theme.palette('oled')
    for key in ('bg', 'side', 'panel', 'field'):
        assert c[key] == '#000000', key
    assert c['border'] != '#000000'                               # cards still have an edge


def test_theme_setting_is_kept_and_checked(tmp_path):
    p = str(tmp_path / 's.json')
    s = Settings()
    assert s.theme == 'dark'
    s.theme = 'oled'
    s.save(p)
    assert Settings.load(p).theme == 'oled'
    (tmp_path / 's.json').write_text('{"theme": "rozsaszin"}', encoding='utf-8')
    assert Settings.load(p).theme == 'dark'                      # unknown value: back to the default
    assert theme.palette('rozsaszin') is theme.DARK


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(str(tmp_path / 'settings.json'), str(tmp_path / 'history.json'))
    w.resize(1280, 820)
    w.show()
    yield w
    w.hide()


def test_settings_offer_the_three_themes(win):
    combo = win.settings_page.theme
    assert [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())] == [
        ('Sötét', 'dark'), ('Világos', 'light'), ('OLED fekete', 'oled')]
    assert 'OLED' in combo.toolTip()


def test_choosing_oled_applies_at_once_and_is_saved(win, app, tmp_path):
    win.go(3)
    combo = win.settings_page.theme
    combo.setCurrentIndex(combo.findData('oled'))               # no Mentés click
    assert win.settings.theme == 'oled'
    assert 'QMainWindow, #root { background: #000000; }' in app.styleSheet()
    saved = json.loads((tmp_path / 'settings.json').read_text(encoding='utf-8'))
    assert saved['theme'] == 'oled'
    os.makedirs(SHOTS, exist_ok=True)
    QApplication.processEvents()
    win.grab().save(os.path.join(SHOTS, '8_oled_beallitasok.png'))
    img = win.grab().toImage()
    assert img.pixelColor(600, 790).name() == '#000000'          # the page itself is black
    combo.setCurrentIndex(combo.findData('light'))
    assert 'QMainWindow, #root { background: #F3F6F9; }' in app.styleSheet()


def test_window_starts_in_the_saved_theme(app, tmp_path):
    p = str(tmp_path / 's.json')
    s = Settings()
    s.theme = 'oled'
    s.save(p)
    w = MainWindow(p, str(tmp_path / 'h.json'))
    try:
        assert w.settings_page.theme.currentData() == 'oled'
        assert 'background: #000000' in app.styleSheet()
        w.set_theme('dark')                                        # set from code: the list follows
        assert w.settings_page.theme.currentData() == 'dark'
        assert Settings.load(p).theme == 'dark'
    finally:
        w.hide()


def test_sidebar_wordmark_uses_the_brand_colour(win):
    win.set_theme('dark')
    assert win.brand.text() == f'Bloki<span style="color:{BRAND}">Music</span>'
    assert win.brand.accessibleName() == 'BlokiMusic'
    assert win.windowTitle() == f'BlokiMusic {blokimusic.__version__}'
