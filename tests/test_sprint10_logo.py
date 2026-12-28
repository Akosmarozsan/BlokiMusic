"""US-40, US-69: the owner's logo everywhere (app icon, installer, download page, social card, README).

The master is packaging/brand/BlokiMusic-banner.svg (the owner's tile and wordmark); every picture is
cut from it by packaging/brand_assets.py. These tests check that the master is unchanged, that every
picture (the screenshots too) is up to date with it, that small sizes stay sharp, and that the app,
the installer and the page use the new files.
"""
import hashlib
import importlib.util
import os
import re
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest  # noqa: E402
from PIL import Image, ImageChops, ImageStat  # noqa: E402

import blokimusic  # noqa: E402
from test_sprint6_site import browser, open_page, site  # noqa: E402,F401  (fixtures)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MASTER_SHA256 = 'c8fb14bc5cbd0424220b61f690eab15a2e1868961110fc16bae4cae40faa6c4c'   # the owner's tile of 2026-12-27

spec = importlib.util.spec_from_file_location('brand_assets', os.path.join(ROOT, 'packaging', 'brand_assets.py'))
ba = importlib.util.module_from_spec(spec)
sys.modules['brand_assets'] = ba
spec.loader.exec_module(ba)
LOGO = ba.read_master()


def path(*p):
    return os.path.join(ROOT, *p)


def read(*p):
    with open(path(*p), encoding='utf-8-sig') as f:
        return f.read()


def rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def close(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a[:3], b[:3]))


def iss_value(key):
    m = re.search(rf'^{key}=(.*)$', read('packaging', 'blokimusic.iss'), re.M)
    return m.group(1).strip() if m else None


# --- the master --------------------------------------------------------------------------------

def test_master_is_the_owners_file_unchanged():
    with open(path('packaging', 'brand', 'BlokiMusic-banner.svg'), 'rb') as f:
        assert hashlib.sha256(f.read()).hexdigest() == MASTER_SHA256


def test_master_is_read_completely():
    assert len(LOGO.cells) == ba.GRID == 48 and all(len(row) == 48 for row in LOGO.cells)
    assert all(re.fullmatch(r'#[0-9A-F]{6}', c) for row in LOGO.cells for c in row)
    assert (LOGO.size, LOGO.radius, LOGO.inset, LOGO.inner_radius) == (600, 56, 10, 46)
    assert LOGO.background == '#111318' and LOGO.tile == '#1C1F27'
    assert LOGO.bar_fill == '#80A2BC' == ba.BRAND                     # the brand colour stays
    x, y, w, h = LOGO.word_box
    assert 500 < w < 520 and 70 < h < 80 and abs(x + w / 2 - 540) < 2  # the centred wordmark
    assert LOGO.word_fill == '#F4F5F7'


def test_icon_svg_is_the_tile_with_every_cell():
    svg = read('blokimusic', 'assets', 'icon.svg')
    assert svg == ba.tile_svg(LOGO)                                  # regenerated after the last change
    assert svg.count('<use ') == 48 * 48
    assert {c for row in LOGO.cells for c in row} == set(re.findall(r'<g fill="(#[0-9A-F]{6})"', svg))
    assert 'hangjegy' not in read('packaging', 'brand_assets.py') and 'GLYPH' not in read('packaging', 'brand_assets.py')


# --- app icon ----------------------------------------------------------------------------------

def cell_centre(i, j, n):
    pitch = (LOGO.size - 2 * LOGO.inset) / 48
    k = n / LOGO.size
    return (round((LOGO.inset + LOGO.offset + i * pitch + LOGO.cell / 2) * k),
            round((LOGO.inset + LOGO.offset + j * pitch + LOGO.cell / 2) * k))


@pytest.mark.parametrize('name, n', [('icon-1024.png', 1024), ('icon.png', 256)])
def test_large_icons_show_the_original_mosaic(name, n):
    im = Image.open(path('blokimusic', 'assets', name)).convert('RGBA')
    assert im.size == (n, n)
    bad = []
    for j in range(4, 44, 3):                      # inner cells (the corners are rounded off)
        for i in range(4, 44, 3):
            want = rgb(LOGO.cells[j][i])
            got = im.getpixel(cell_centre(i, j, n))
            if not close(got, want, 6 if n == 1024 else 40):
                bad.append((i, j, got, want))
    assert not bad, bad[:5]
    assert im.getpixel((2, 2))[3] == 0 and im.getpixel((n // 2, n // 2))[3] == 255   # rounded tile
    edge = im.getpixel((n // 2, max(1, n // 300)))
    assert close(edge, rgb(LOGO.tile), 12)                           # the dark frame of the tile


@pytest.mark.parametrize('n', ba.APP_PNGS)
def test_small_icons_are_sharp_pixels_and_up_to_date(n):
    im = Image.open(path('blokimusic', 'assets', f'icon-{n}.png')).convert('RGBA')
    assert im.size == (n, n)
    if n < ba.PIXEL_BELOW:
        assert im.tobytes() == ba.pixel_tile(LOGO, n).tobytes()         # plain pixels from the master
        # same picture as the mosaic: the average colour matches the cells' average
        inner = im.crop((2, 2, n - 2, n - 2)).convert('RGB').resize((1, 1), Image.BOX).getpixel((0, 0))
        cells = ba.cell_image(LOGO).crop((1, 1, 47, 47)).resize((1, 1), Image.BOX).getpixel((0, 0))
        assert close(inner, cells, 14)


def test_ico_has_every_windows_size_and_the_same_pixels():
    ico = Image.open(path('blokimusic', 'assets', 'icon.ico'))
    assert {w for w, _ in ico.info['sizes']} == set(ba.ICON_SIZES)
    for n in (16, 32, 48):
        ico.size = (n, n)
        frame = ico.convert('RGBA')
        assert frame.tobytes() == Image.open(path('blokimusic', 'assets', f'icon-{n}.png')).convert('RGBA').tobytes()


def test_setup_icon_is_the_logo_with_an_install_badge():
    setup = Image.open(path('packaging', 'setup-icon.ico'))
    assert {w for w, _ in setup.info['sizes']} == set(ba.ICON_SIZES)
    setup.size = (256, 256)
    im = setup.convert('RGBA')
    app = Image.open(path('blokimusic', 'assets', 'icon.png')).convert('RGBA')
    assert im.getpixel((60, 60)) == app.getpixel((60, 60))           # the logo, top left
    assert close(im.getpixel((165, 198)), rgb(ba.INK), 4)            # the badge, bottom right
    assert im.getpixel((198, 200))[:3] == (255, 255, 255)              # its white arrow


# --- installer ---------------------------------------------------------------------------------

def test_installer_pictures_fit_every_dpi_step():
    large = iss_value('WizardImageFile').split(',')
    small = iss_value('WizardSmallImageFile').split(',')
    assert large == [f'wizard-large-{w}x{h}.png' for w, h in ba.WIZARD_LARGE]
    assert small == [f'wizard-small-{n}.png' for n in ba.WIZARD_SMALL]
    for (w, h), f in zip(ba.WIZARD_LARGE, large):
        im = Image.open(path('packaging', f)).convert('RGB')
        assert im.size == (w, h)
        assert abs(w / h - 164 / 314) < 0.01                            # Inno keeps 164:314
        assert close(im.getpixel((3, 3)), rgb(LOGO.background), 2)      # the banner's background
        colours = im.getcolors(w * h)
        assert any(close(c, rgb(ba.BRAND), 6) for _, c in colours)      # the bar under the wordmark
        assert any(close(c, rgb('#F4F5F7'), 6) for _, c in colours)     # the white wordmark
    for n, f in zip(ba.WIZARD_SMALL, small):
        im = Image.open(path('packaging', f)).convert('RGBA')
        assert im.size == (n, n) and im.getpixel((0, 0))[3] == 0         # rounded tile, clear corners
    for old in ('wizard-large.bmp', 'wizard-small.bmp'):
        assert not os.path.exists(path('packaging', old))


def test_update_makes_windows_drop_the_cached_icons():
    assert iss_value('ChangesAssociations') == 'yes'


def test_installer_needs_inno_that_reads_png():
    assert 'Inno Setup 6.6+' in read('packaging', 'blokimusic.iss')     # PNG wizard images: 6.5.2 and later


# --- download page -----------------------------------------------------------------------------

def test_page_links_every_icon_size():
    html = read('docs', 'index.html')
    for rel, size in (('favicon-16.png', 16), ('favicon-32.png', 32), ('favicon.png', 64)):
        assert f'sizes="{size}x{size}" href="assets/{rel}"' in html
        assert Image.open(path('docs', 'assets', rel)).size == (size, size)
    assert '<link rel="apple-touch-icon" href="assets/apple-touch-icon.png">' in html
    touch = Image.open(path('docs', 'assets', 'apple-touch-icon.png'))
    assert touch.size == (180, 180) and touch.mode == 'RGB'               # opaque: iOS rounds it itself
    assert 'srcset="assets/icon-36.png 1x, assets/icon-72.png 2x"' in html
    assert Image.open(path('docs', 'assets', 'icon-36.png')).size == (36, 36)
    assert 'hangjegy' not in html and 'pixelmozaik' in html               # og:image:alt describes the logo


def test_social_card_is_the_owners_lockup():
    og = Image.open(path('docs', 'assets', 'og.png')).convert('RGB')
    assert og.size == (1200, 630)
    assert close(og.getpixel((10, 10)), rgb(LOGO.background), 2)
    tile = og.crop((96, 105, 516, 525))                                   # the tile, 420 px
    bad = [(i, j) for j in range(6, 42, 5) for i in range(6, 42, 5)
           if not close(tile.getpixel(cell_centre(i, j, 420)), rgb(LOGO.cells[j][i]), 40)]
    assert not bad, bad
    word = og.crop((588, 230, 1110, 320)).getcolors(522 * 90)
    assert any(close(c, rgb(LOGO.word_fill), 8) for _, c in word)         # the white wordmark


def test_github_card_is_the_owners_lockup_and_fits_githubs_limits():
    file = path('packaging', 'github-card.png')                           # uploaded by hand: Settings, Social preview
    assert os.path.getsize(file) < 1_000_000                              # GitHub refuses 1 MB and more
    card = Image.open(file).convert('RGB')
    assert card.size == (1280, 640)                                       # the size GitHub recommends
    tile = card.crop((72, 64, 296, 288))                                  # the tile, 224 px
    bad = [(i, j) for j in range(6, 42, 5) for i in range(6, 42, 5)
           if not close(tile.getpixel(cell_centre(i, j, 224)), rgb(LOGO.cells[j][i]), 40)]
    assert not bad, bad
    word = card.crop((72, 336, 512, 400)).getcolors(440 * 64)
    assert any(close(c, rgb(LOGO.word_fill), 8) for _, c in word)         # the white wordmark
    assert close(card.getpixel((110, 433)), rgb(LOGO.bar_fill), 6)        # the bar under it


@pytest.mark.parametrize('dpr, want', [(1, 'icon-36.png'), (2, 'icon-72.png')])
def test_header_logo_is_crisp_on_every_screen(browser, site, dpr, want):  # noqa: F811
    ctx = browser.new_context(device_scale_factor=dpr, viewport={'width': 1280, 'height': 800})
    page = ctx.new_page()
    page.route('https://api.github.com/**', lambda r: r.fulfill(status=404, body='{}'))
    page.goto(site)
    page.wait_for_load_state('load')
    img = page.locator('.brand img')
    assert img.evaluate('i => i.currentSrc').endswith('/assets/' + want)
    assert img.evaluate('i => i.complete && i.naturalWidth') == 36   # density-corrected: 72 px file at 2x
    box = img.bounding_box()
    assert (box['width'], box['height']) == (36, 36)
    for rel in ('favicon-16.png', 'favicon-32.png', 'favicon.png', 'apple-touch-icon.png', 'og.png'):
        assert page.request.get(site + 'assets/' + rel).status == 200
    ctx.close()


@pytest.mark.parametrize('name, n', [
    ('beallitasok.png', 32), ('letoltes-video.png', 32), ('letoltes-zene.png', 32), ('sor.png', 32), ('listak.png', 32),
    ('tema-oled.png', 32), ('tema-vilagos.png', 32), ('beallito-varazslo.png', 40)])
def test_screenshots_show_the_current_logo(name, n):
    shot = Image.open(path('docs', 'screenshots', name)).convert('RGB').tobytes()
    icon = Image.open(path('blokimusic', 'assets', f'icon-{n}.png')).convert('RGB')
    for y in (n // 4, n // 2, n * 3 // 4):                                # whole pixel rows of the icon
        assert icon.crop((2, y, n - 2, y + 1)).tobytes() in shot, f'{name}: run packaging/screenshots.py'


def test_page_picture_is_the_current_screenshot():
    shot = Image.open(path('docs', 'screenshots', 'letoltes-video.png')).convert('RGB')
    row = Image.open(path('blokimusic', 'assets', 'icon-32.png')).convert('RGB').crop((2, 16, 30, 17)).tobytes()
    y, x = divmod(shot.tobytes().index(row) // 3, shot.width)              # the logo's place in the sidebar
    for name in ('app.webp', 'app-800.webp'):
        im = Image.open(path('docs', 'assets', name)).convert('RGB')
        k = im.width / shot.width
        box = tuple(round(v * k) for v in (x, y - 14, x + 28, y + 14))
        want = shot.resize(im.size, Image.LANCZOS).crop(box)
        diff = ImageStat.Stat(ImageChops.difference(im.crop(box), want)).mean
        assert max(diff) < 12, (name, diff)                              # WebP is lossy; another logo is ~36 off


def test_readme_and_notes_show_the_new_logo():
    readme = read('README.md')
    assert '<img src="blokimusic/assets/icon.png" alt="BlokiMusic logó" width="128">' in readme
    assert 'packaging/brand/BlokiMusic-banner.svg' in readme
    assert 'packaging/brand/BlokiMusic-banner.svg' in read('CLAUDE.md')
    assert 'két összekötött hangjegy' not in read('CLAUDE.md')
    v = blokimusic.__version__
    assert tuple(map(int, v.split('.'))) >= (2, 0, 2)          # 2.0.2 brought the new logo
    notes = read('packaging', 'release-notes.md')
    assert notes.index(f'Újdonságok a {v} verzióban') < notes.index('A 2.0.1 verzió újdonságai')
    assert 'Új logó' in notes
    assert f'"softwareVersion": "{v}"' in read('docs', 'index.html')


# --- in the program ----------------------------------------------------------------------------

@pytest.fixture(scope='module')
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_program_loads_every_icon_size(app):
    from PySide6.QtCore import QSize
    from blokimusic.gui.icons import ICON_FILES, app_icon, asset_path
    for name in ICON_FILES:
        assert os.path.exists(asset_path(name)), name
    sizes = {(s.width(), s.height()) for s in app_icon().availableSizes()}
    assert {(n, n) for n in ba.APP_PNGS + [256, 1024]} <= sizes
    pm = app_icon().pixmap(QSize(32, 32))
    assert pm.toImage().pixelColor(16, 16).alpha() == 255


def test_sidebar_and_wizard_show_the_logo(app, tmp_path):
    from PySide6.QtWidgets import QLabel
    from blokimusic.gui.main_window import MainWindow
    from blokimusic.gui.setup_dialog import SetupDialog

    def logo_widths(widget):
        return {lb.pixmap().deviceIndependentSize().toSize().width() for lb in widget.findChildren(QLabel)
                if not lb.pixmap().isNull()}

    w = MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'))
    assert 32 in logo_widths(w)                                        # an exact icon size: sharp pixels
    assert not w.windowIcon().isNull()
    w.hide()
    d = SetupDialog(str(tmp_path), checker=lambda _d: [], asset=None)
    assert 40 in logo_widths(d) and not d.windowIcon().isNull()
    d.hide()
