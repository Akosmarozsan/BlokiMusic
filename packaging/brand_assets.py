"""Draw every BlokiMusic brand picture from the owner's logo.

    python packaging/brand_assets.py

The master is packaging/brand/BlokiMusic-banner.svg (1080x1080: the owner's tile, a 48x48 steel-blue
pixel mosaic of a cartoon block head, the "BlokiMusic" wordmark and a short brand-colour bar). It is
never edited; everything below is cut from it. Needs Pillow and Playwright (Chrome or
Chromium; the tests use the same). Writes:

  blokimusic/assets/  icon.svg (the tile), icon-1024.png, icon.png (256), icon-<n>.png, icon.ico
  packaging/          setup-icon.ico, wizard-large-<w>x<h>.png and wizard-small-<n>.png (one per DPI step),
                      github-card.png (1280x640, the repo's link card; it has to be uploaded by hand on
                      GitHub: Settings, General, Social preview)
  packaging/store/    the icons only the Microsoft Store's package needs
  docs/assets/        icon.png (256), icon-72.png, icon-36.png, favicon.png (64), favicon-32.png,
                      favicon-16.png, apple-touch-icon.png (180), og.png, og-en.png (1200x630)

Small sizes: the mosaic has 48 cells a side, so below 160 px a cell is under 3.3 px and the thin
gaps between cells turn into a blurry grid (moire). There every cell becomes plain pixels instead
(the same colours, no gaps), which stays sharp down to 16 px. From 160 px up the tile is the
original vector, gaps and all.

The app screenshots (docs/screenshots, docs/assets/app*.webp) come from packaging/screenshots.py.
"""
from __future__ import annotations

import base64
import io
import os
import re
import shutil
import sys
from dataclasses import dataclass

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MASTER = os.path.join(ROOT, 'packaging', 'brand', 'BlokiMusic-banner.svg')

BRAND = '#80A2BC'        # RGB(128, 162, 188), the bar under the wordmark
BRAND_LIGHT = '#9DBAD0'
INK = '#0D1620'          # the installer badge
TEXT_MUTED = '#AEB9C5'   # tagline on the banner background (8.9:1)

GRID = 48                # cells a side
PIXEL_BELOW = 160        # below this many pixels the tile is drawn as plain pixels

ICON_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]          # icon.ico; Windows picks per DPI
APP_PNGS = [16, 20, 24, 32, 40, 48, 64, 128]                  # icon-<n>.png for Qt's QIcon
# Inno Setup's image area at 100, 125, 150, 175, 200, 225 and 250 % DPI (Inno docs); Setup picks
# the closest file, so the wizard pictures are never stretched.
WIZARD_LARGE = [(202, 386), (269, 515), (336, 643), (403, 772), (430, 824), (498, 953), (551, 1055)]
WIZARD_SMALL = [58, 77, 97, 116, 124, 143, 159]
# Microsoft Store package: name -> its size and the logo's in it, at 100 % DPI (the tile has room around the logo)
STORE = {'StoreLogo': (50, 50), 'Square44x44Logo': (44, 44), 'Square150x150Logo': (150, 100)}


@dataclass
class Logo:
    background: str          # the banner's page colour
    tile: str                # the rounded tile (frame and gaps)
    size: float              # tile edge in master units (600)
    radius: float            # outer corner radius (56)
    inset: float             # frame width (10)
    inner_radius: float      # corner radius of the mosaic area (46)
    cell: float              # cell edge (10.58)
    cell_radius: float       # cell corner radius (2)
    offset: float            # first cell's distance from the mosaic edge (0.75)
    cells: list[list[str]]   # GRID x GRID colours, row by row
    word_path: str           # the wordmark, as one path
    word_fill: str
    word_box: tuple[float, float, float, float]      # x, y, w, h of the wordmark
    bar: tuple[float, float, float, float, float]    # x, y, w, h, rx of the bar under it
    bar_fill: str


def _attrs(tag: str) -> dict[str, str]:
    return dict(re.findall(r'([\w:-]+)="([^"]*)"', tag))


def _path_box(d: str) -> tuple[float, float, float, float]:
    """Bounding box of an absolute M/L/H/V/Q/Z path (the wordmark is drawn that way)."""
    xs, ys, buf, cmd = [], [], [], ''
    for tok in re.findall(r'[A-Za-z]|-?\d+(?:\.\d+)?', d):
        if tok.isalpha():
            if tok not in 'MLHVQZ':
                raise ValueError(f'unexpected path command {tok}')
            cmd, buf = tok, []
        elif cmd == 'H':
            xs.append(float(tok))
        elif cmd == 'V':
            ys.append(float(tok))
        else:
            buf.append(float(tok))
            if len(buf) == 2:
                xs.append(buf[0])
                ys.append(buf[1])
                buf = []
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def read_master(path: str = MASTER) -> Logo:
    with open(path, encoding='utf-8') as f:
        svg = f.read()
    rects = [_attrs(t) for t in re.findall(r'<rect\b[^>]*>', svg)]
    page = next(r for r in rects if 'x' not in r and 'fill' in r)
    tile = next(r for r in rects if r.get('rx') and float(r.get('width', 0)) > 300 and 'fill' in r)
    clip = _attrs(re.search(r'<clipPath\b[^>]*>\s*(<rect\b[^>]*>)', svg).group(1))
    cells = [r for r in rects if r.get('width') == r.get('height') and 'fill' in r
             and float(r['width']) < 50 and float(r.get('height', 0)) == float(r['width'])]
    xs = sorted({float(r['x']) for r in cells})
    ys = sorted({float(r['y']) for r in cells})
    if len(xs) != GRID or len(ys) != GRID or len(cells) != GRID * GRID:
        raise ValueError(f'the mosaic is not {GRID}x{GRID}: {len(xs)}x{len(ys)}, {len(cells)} cells')
    grid = [[''] * GRID for _ in range(GRID)]
    for r in cells:
        grid[ys.index(float(r['y']))][xs.index(float(r['x']))] = r['fill'].upper()
    word = _attrs(re.search(r'<path\b[^>]*>', svg).group(0))
    bar = next(r for r in rects if r.get('fill', '').upper() == BRAND)
    tx, ty = float(tile['x']), float(tile['y'])
    return Logo(
        background=page['fill'].upper(), tile=tile['fill'].upper(), size=float(tile['width']),
        radius=float(tile['rx']), inset=float(clip['x']) - tx, inner_radius=float(clip['rx']),
        cell=float(cells[0]['width']), cell_radius=float(cells[0].get('rx', 0)),
        offset=xs[0] - float(clip['x']), cells=grid, word_path=word['d'],
        word_fill=word.get('fill', '#F4F5F7').upper(), word_box=_path_box(word['d']),
        bar=(float(bar['x']), float(bar['y']), float(bar['width']), float(bar['height']), float(bar.get('rx', 0))),
        bar_fill=bar['fill'].upper())


def tile_svg(logo: Logo) -> str:
    """The rounded mosaic tile alone, in master units (viewBox 0 0 600 600), one <use> per cell."""
    pitch = (logo.size - 2 * logo.inset) / GRID
    by_colour: dict[str, list[str]] = {}
    for j, row in enumerate(logo.cells):
        for i, colour in enumerate(row):
            x = logo.inset + logo.offset + i * pitch
            y = logo.inset + logo.offset + j * pitch
            by_colour.setdefault(colour, []).append(f'<use href="#c" x="{x:.2f}" y="{y:.2f}"/>')
    inner = logo.size - 2 * logo.inset
    groups = '\n'.join(f'<g fill="{c}">{"".join(u)}</g>' for c, u in sorted(by_colour.items()))
    s = f'{logo.size:g}'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s} {s}" width="{s}" height="{s}">\n'
            f'<title>BlokiMusic</title>\n<defs>\n'
            f'<rect id="c" width="{logo.cell:g}" height="{logo.cell:g}" rx="{logo.cell_radius:g}"/>\n'
            f'<clipPath id="m"><rect x="{logo.inset:g}" y="{logo.inset:g}" width="{inner:g}" height="{inner:g}" '
            f'rx="{logo.inner_radius:g}"/></clipPath>\n</defs>\n'
            f'<rect width="{s}" height="{s}" rx="{logo.radius:g}" fill="{logo.tile}"/>\n'
            f'<g clip-path="url(#m)">\n{groups}\n</g>\n</svg>\n')


def wordmark_svg(logo: Logo, with_bar: bool = False) -> str:
    """The wordmark (and the bar under it) cut from the master, tight viewBox."""
    x, y, w, h = logo.word_box
    bx, by, bw, bh, br = logo.bar
    bottom = by + bh if with_bar else y + h
    bar = (f'<rect x="{bx:g}" y="{by:g}" width="{bw:g}" height="{bh:g}" rx="{br:g}" fill="{logo.bar_fill}"/>'
           if with_bar else '')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x:g} {y:g} {w:g} {bottom - y:g}">'
            f'<path d="{logo.word_path}" fill="{logo.word_fill}"/>{bar}</svg>')


def _hex(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _round_mask(n: int, radius: float, ss: int = 8) -> Image.Image:
    m = Image.new('L', (n * ss, n * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, n * ss - 1, n * ss - 1), radius * ss, fill=255)
    return m.resize((n, n), Image.BOX)       # BOX: no ringing, the corners stay fully clear


def cell_image(logo: Logo) -> Image.Image:
    im = Image.new('RGB', (GRID, GRID))
    im.putdata([_hex(c) for row in logo.cells for c in row])
    return im


def pixel_tile(logo: Logo, n: int) -> Image.Image:
    """The tile at n px with plain pixels for cells: no gaps, no moire, sharp at 16 px."""
    k = n / logo.size
    frame = max(1, round(logo.inset * k))
    radius = max(2.0, logo.radius * k)
    inner = n - 2 * frame
    mosaic = cell_image(logo).resize((inner, inner), Image.BOX).convert('RGBA')
    mosaic.putalpha(_round_mask(inner, max(1.0, logo.inner_radius * k)))
    im = Image.new('RGBA', (n, n), _hex(logo.tile) + (255,))
    im.alpha_composite(mosaic, (frame, frame))
    im.putalpha(_round_mask(n, radius))
    return im


def _chrome() -> str | None:
    for p in ('/usr/bin/google-chrome', '/opt/pw-browsers/chromium'):
        if os.path.exists(p):
            return p
    return shutil.which('chromium') or shutil.which('google-chrome')


def _uri(data: bytes, mime: str) -> str:
    return f'data:{mime};base64,' + base64.b64encode(data).decode()


def _png_bytes(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return buf.getvalue()


def _font_face(family: str, weight: int, file: str) -> str:
    with open(os.path.join(ROOT, 'docs', 'assets', 'fonts', file), 'rb') as f:
        data = base64.b64encode(f.read()).decode()
    return (f"@font-face {{ font-family: '{family}'; font-weight: {weight}; "
            f"src: url(data:font/woff2;base64,{data}) format('woff2'); }}")


def _fonts() -> str:
    return '\n'.join(_font_face('Atkinson Hyperlegible', 400, f'atkinson-hyperlegible-{sub}-400-normal.woff2')
                     for sub in ('latin', 'latin-ext'))


# the installer's icon: the app tile with a small "install" arrow badge
BADGE_SVG = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">
  <circle cx="790" cy="790" r="214" fill="{INK}"/>
  <circle cx="790" cy="790" r="214" fill="none" stroke="{BRAND_LIGHT}" stroke-width="22"/>
  <path d="M790 676 v170 M716 774 l74 74 74-74" fill="none" stroke="#FFFFFF" stroke-width="44"
        stroke-linecap="round" stroke-linejoin="round"/>
</svg>
'''

# Social card: the owner's lockup (tile, white wordmark, brand bar) on the banner's background.
OG_HTML = '''<!doctype html><html><head><meta charset="utf-8"><style>
{fonts}
html, body {{ margin: 0; }}
body {{ width: 1200px; height: 630px; background: {bg}; position: relative; overflow: hidden;
       font-family: 'Atkinson Hyperlegible', sans-serif; }}
.tile {{ position: absolute; left: 96px; top: 105px; width: 420px; height: 420px; }}
.word {{ position: absolute; left: 588px; top: 236px; width: 520px; }}
.bar {{ position: absolute; left: 590px; top: 342px; width: 80px; height: 7px; border-radius: 4px; background: {brand}; }}
p {{ position: absolute; left: 588px; top: 374px; width: 600px; margin: 0; font-size: {size}px; line-height: 1.3;
     color: {muted}; }}
</style></head><body>
<img class="tile" src="{tile}" alt="">
<img class="word" src="{word}" alt="BlokiMusic">
<div class="bar"></div>
<p>{text}</p>
</body></html>'''
# file, text, letter size: each text fits in one line
OG_CARDS = (('og.png', 'Ingyenes videó- és zeneletöltő Windowsra', 32),
            ('og-en.png', 'Free video and music downloader for Windows', 26))

# The GitHub repo's link card: the lockup, and the real program on the brand colour. The sidebar of the
# screenshot (232 of its 1280 px) is cropped off, because the logo is already on the card.
GITHUB_HTML = '''<!doctype html><html><head><meta charset="utf-8"><style>
{fonts}
html, body {{ margin: 0; }}
body {{ width: 1280px; height: 640px; background: {bg}; position: relative; overflow: hidden;
       font-family: 'Atkinson Hyperlegible', sans-serif; }}
.tile {{ position: absolute; left: 72px; top: 64px; width: 224px; height: 224px; }}
.word {{ position: absolute; left: 72px; top: 336px; width: 440px; }}
.bar {{ position: absolute; left: 74px; top: 430px; width: 72px; height: 7px; border-radius: 4px; background: {brand}; }}
p {{ position: absolute; left: 72px; top: 460px; width: 500px; margin: 0; font-size: 39px; line-height: 1.28;
     color: {muted}; }}
.side {{ position: absolute; left: 584px; top: 0; width: 696px; height: 640px; background: {brand}; }}
.app {{ position: absolute; left: 648px; top: 72px; width: 700px; height: 600px; border-radius: 14px;
       overflow: hidden; box-shadow: 0 24px 60px #0B141C80; }}
.app img {{ position: absolute; left: -214px; top: 0; width: 1180px; }}
</style></head><body>
<div class="side"></div>
<div class="app"><img src="{shot}" alt=""></div>
<img class="tile" src="{tile}" alt="">
<img class="word" src="{word}" alt="BlokiMusic">
<div class="bar"></div>
<p>Videó és zene letöltése<br>egyetlen linkből</p>
</body></html>'''

# Installer side picture (Welcome and Finished pages): the banner's lockup, scaled to the area.
WIZARD_HTML = '''<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; }}
body {{ width: {w}px; height: {h}px; background: {bg}; position: relative; overflow: hidden; }}
.tile {{ position: absolute; left: {tile_x}px; top: {tile_y}px; width: {tile}px; height: {tile}px; }}
.word {{ position: absolute; left: {word_x}px; top: {word_y}px; width: {word_w}px; }}
</style></head><body>
<img class="tile" src="{tile_src}" alt="">
<img class="word" src="{word_src}" alt="BlokiMusic">
</body></html>'''


def render_all() -> None:
    from playwright.sync_api import sync_playwright

    logo = read_master()
    assets = os.path.join(ROOT, 'blokimusic', 'assets')
    pack = os.path.join(ROOT, 'packaging')
    docs = os.path.join(ROOT, 'docs', 'assets')
    tile_vector = tile_svg(logo)
    with open(os.path.join(assets, 'icon.svg'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(tile_vector)
    for old in ('wizard-large.bmp', 'wizard-small.bmp'):          # replaced by the per-DPI PNGs
        if os.path.exists(os.path.join(pack, old)):
            os.remove(os.path.join(pack, old))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=_chrome(), args=['--no-sandbox'])
        page = browser.new_page(device_scale_factor=1)

        def svg_png(svg: str, w: int, h: int | None = None) -> Image.Image:
            h = h or w
            page.set_viewport_size({'width': w, 'height': h})
            page.set_content(f'<html><body style="margin:0;background:transparent">'
                             f'<img src="{_uri(svg.encode(), "image/svg+xml")}" width="{w}" height="{h}" '
                             f'style="display:block"></body></html>')
            page.wait_for_load_state('load')
            return Image.open(io.BytesIO(page.screenshot(omit_background=True))).convert('RGBA')

        def html_png(html: str, w: int, h: int) -> Image.Image:
            page.set_viewport_size({'width': w, 'height': h})
            page.set_content(html)
            page.evaluate('document.fonts.ready')
            page.wait_for_load_state('load')
            return Image.open(io.BytesIO(page.screenshot())).convert('RGB')

        big = svg_png(tile_vector, 2048)

        def tile(n: int) -> Image.Image:
            return pixel_tile(logo, n) if n < PIXEL_BELOW else big.resize((n, n), Image.LANCZOS)

        # the program
        icons = {n: tile(n) for n in sorted(set(ICON_SIZES + APP_PNGS + [36, 72, 180, 1024]))}
        icons[1024].save(os.path.join(assets, 'icon-1024.png'))
        icons[256].save(os.path.join(assets, 'icon.png'))
        for n in APP_PNGS:
            icons[n].save(os.path.join(assets, f'icon-{n}.png'))
        icons[256].save(os.path.join(assets, 'icon.ico'), sizes=[(n, n) for n in ICON_SIZES],
                        append_images=[icons[n] for n in ICON_SIZES[:-1]])

        # the installer
        setup = {}
        for n in ICON_SIZES:
            im = icons[n].copy()
            im.alpha_composite(svg_png(BADGE_SVG, n))
            setup[n] = im
        setup[256].save(os.path.join(pack, 'setup-icon.ico'), sizes=[(n, n) for n in ICON_SIZES],
                        append_images=[setup[n] for n in ICON_SIZES[:-1]])
        for n in WIZARD_SMALL:
            tile(n).save(os.path.join(pack, f'wizard-small-{n}.png'))
        word_uri = _uri(wordmark_svg(logo, with_bar=True).encode(), 'image/svg+xml')
        wx, wy, ww, wh = logo.word_box
        for w, h in WIZARD_LARGE:
            k = w / 202
            t = round(124 * k)
            word_w = round(150 * k)
            html = WIZARD_HTML.format(
                w=w, h=h, bg=logo.background, tile=t, tile_x=(w - t) // 2, tile_y=round(96 * k),
                tile_src=_uri(_png_bytes(tile(t)), 'image/png'), word_src=word_uri,
                word_w=word_w, word_x=(w - word_w) // 2, word_y=round(96 * k) + t + round(26 * k))
            html_png(html, w, h).save(os.path.join(pack, f'wizard-large-{w}x{h}.png'))

        # the Microsoft Store
        for name, (size, inner) in STORE.items():
            for k in (1, 2, 4):
                im = Image.new('RGBA', (size * k, size * k))
                im.alpha_composite(tile(inner * k), ((size - inner) * k // 2,) * 2)
                im.save(os.path.join(pack, 'store', f'{name}.scale-{k}00.png'))

        # the download page
        icons[256].save(os.path.join(docs, 'icon.png'))
        icons[72].save(os.path.join(docs, 'icon-72.png'))
        icons[36].save(os.path.join(docs, 'icon-36.png'))
        icons[64].save(os.path.join(docs, 'favicon.png'))
        icons[32].save(os.path.join(docs, 'favicon-32.png'))
        icons[16].save(os.path.join(docs, 'favicon-16.png'))
        touch = Image.new('RGBA', (180, 180), _hex(logo.tile) + (255,))   # iOS rounds the corners itself
        touch.alpha_composite(icons[180])
        touch.convert('RGB').save(os.path.join(docs, 'apple-touch-icon.png'))
        for name, text, size in OG_CARDS:
            og = OG_HTML.format(fonts=_fonts(), bg=logo.background, brand=logo.bar_fill, muted=TEXT_MUTED, text=text, size=size,
                                tile=_uri(_png_bytes(tile(420)), 'image/png'),
                                word=_uri(wordmark_svg(logo).encode(), 'image/svg+xml'))
            html_png(og, 1200, 630).save(os.path.join(docs, name))

        # the GitHub repo
        with open(os.path.join(ROOT, 'docs', 'screenshots', 'letoltes-video.png'), 'rb') as f:
            shot = _uri(f.read(), 'image/png')
        card = GITHUB_HTML.format(fonts=_fonts(), bg=logo.background, brand=logo.bar_fill, muted=TEXT_MUTED,
                                  tile=_uri(_png_bytes(tile(224)), 'image/png'), shot=shot,
                                  word=_uri(wordmark_svg(logo).encode(), 'image/svg+xml'))
        html_png(card, 1280, 640).save(os.path.join(pack, 'github-card.png'))
        browser.close()


if __name__ == '__main__':
    render_all()
    sys.exit(0)
