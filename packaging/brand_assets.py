"""Draw every BlokiMusic brand picture from one vector master.

    python packaging/brand_assets.py

Needs Pillow and Playwright (Chrome or Chromium; the tests use the same). Writes:

  blokimusic/assets/  icon.svg (master), icon-1024.png, icon.png (256), icon-64.png, icon.ico
  packaging/          setup-icon.ico, wizard-large.bmp (164x314), wizard-small.bmp (55x55)
  docs/assets/        icon.png (256), icon-72.png, favicon.png (64), og.png (1200x630)

The app screenshots (docs/screenshots, docs/assets/app*.webp) come from packaging/screenshots.py.
"""
from __future__ import annotations

import base64
import io
import os
import shutil
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BRAND = '#80A2BC'        # RGB(128, 162, 188)
BRAND_LIGHT = '#9DBAD0'
BRAND_DARK = '#6A8EAA'
INK = '#0D1620'          # the glyph and the dark backgrounds
NIGHT = '#0D1116'        # app background (dark theme)
TEXT = '#E6ECF2'

# Two beamed notes whose heads are rounded blocks: "Bloki" + "Music".
GLYPH = f'''
  <g fill="{INK}">
    <rect x="250" y="604" width="220" height="214" rx="54"/>
    <rect x="560" y="544" width="220" height="214" rx="54"/>
    <rect x="400" y="300" width="70" height="420" rx="18"/>
    <rect x="710" y="240" width="70" height="420" rx="18"/>
    <path d="M418 292 L762 237 Q780 234 780 252 L780 338 Q780 356 762 359 L418 414 Q400 417 400 399 L400 310 Q400 295 418 292 Z"/>
  </g>'''

TILE = f'''
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{BRAND_LIGHT}"/>
      <stop offset="1" stop-color="{BRAND_DARK}"/>
    </linearGradient>
  </defs>
  <rect x="40" y="40" width="944" height="944" rx="212" fill="url(#g)"/>
  <rect x="40" y="40" width="944" height="944" rx="212" fill="none" stroke="#FFFFFF" stroke-opacity="0.18" stroke-width="6"/>'''

ICON_SVG = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">{TILE}{GLYPH}\n</svg>\n'

# the installer's icon: the app tile with a small "install" arrow badge
SETUP_SVG = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">{TILE}{GLYPH}
  <circle cx="790" cy="790" r="214" fill="{INK}"/>
  <circle cx="790" cy="790" r="214" fill="none" stroke="{BRAND_LIGHT}" stroke-width="22"/>
  <path d="M790 676 v170 M716 774 l74 74 74-74" fill="none" stroke="#FFFFFF" stroke-width="44"
        stroke-linecap="round" stroke-linejoin="round"/>
</svg>
'''

# full-bleed square (no transparency: BMP), for the installer's small page image
SQUARE_SVG = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="40 40 944 944">
  <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{BRAND_LIGHT}"/><stop offset="1" stop-color="{BRAND_DARK}"/></linearGradient></defs>
  <rect x="40" y="40" width="944" height="944" fill="url(#g)"/>{GLYPH}
</svg>
'''


def _font_face(family: str, weight: int, file: str) -> str:
    with open(os.path.join(ROOT, 'docs', 'assets', 'fonts', file), 'rb') as f:
        data = base64.b64encode(f.read()).decode()
    return (f"@font-face {{ font-family: '{family}'; font-weight: {weight}; "
            f"src: url(data:font/woff2;base64,{data}) format('woff2'); }}")


def _fonts() -> str:
    faces = []
    for sub in ('latin', 'latin-ext'):
        faces.append(_font_face('Schibsted Grotesk', 800, f'schibsted-grotesk-{sub}-800-normal.woff2'))
        faces.append(_font_face('Atkinson Hyperlegible', 400, f'atkinson-hyperlegible-{sub}-400-normal.woff2'))
        faces.append(_font_face('Atkinson Hyperlegible', 700, f'atkinson-hyperlegible-{sub}-700-normal.woff2'))
    return '\n'.join(faces)


def _icon_uri(svg: str = ICON_SVG) -> str:
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode()


OG_HTML = '''<!doctype html><html><head><meta charset="utf-8"><style>
{fonts}
html, body {{ margin: 0; }}
body {{ width: 1200px; height: 630px; background: {night}; color: {text}; position: relative; overflow: hidden;
       font-family: 'Atkinson Hyperlegible', sans-serif; }}
.blocks {{ position: absolute; right: 64px; bottom: 0; display: flex; gap: 14px; align-items: flex-end; }}
.blocks i {{ display: block; width: 46px; border-radius: 12px 12px 0 0; background: {brand}; }}
.main {{ position: absolute; left: 88px; top: 120px; }}
.main img {{ width: 168px; height: 168px; display: block; }}
h1 {{ margin: 40px 0 0; font: 800 104px/1 'Schibsted Grotesk', sans-serif; letter-spacing: -0.02em; }}
h1 span {{ color: {brand}; }}
p {{ margin: 22px 0 0; font-size: 36px; color: #B9C6D3; }}
</style></head><body>
<div class="blocks">{bars}</div>
<div class="main">
  <img src="{icon}" alt="">
  <h1>Bloki<span>Music</span></h1>
  <p>Ingyenes videó- és zeneletöltő Windowsra</p>
</div>
</body></html>'''

WIZARD_HTML = '''<!doctype html><html><head><meta charset="utf-8"><style>
{fonts}
html, body {{ margin: 0; }}
body {{ width: 164px; height: 314px; background: {night}; color: {text}; position: relative; overflow: hidden;
       font-family: 'Atkinson Hyperlegible', sans-serif; }}
img {{ position: absolute; left: 34px; top: 78px; width: 96px; height: 96px; }}
h1 {{ position: absolute; left: 0; right: 0; top: 188px; margin: 0; text-align: center;
      font: 800 24px/1 'Schibsted Grotesk', sans-serif; letter-spacing: -0.01em; }}
h1 span {{ color: {brand}; }}
.blocks {{ position: absolute; left: 22px; right: 22px; bottom: 0; display: flex; gap: 6px; align-items: flex-end; }}
.blocks i {{ flex: 1; border-radius: 4px 4px 0 0; background: {brand}; }}
</style></head><body>
<img src="{icon}" alt="">
<h1>Bloki<span>Music</span></h1>
<div class="blocks">{bars}</div>
</body></html>'''


def _bars(heights: list[int], opacity: list[float]) -> str:
    return ''.join(f'<i style="height:{h}px;opacity:{o}"></i>' for h, o in zip(heights, opacity))


def _chrome() -> str | None:
    for p in ('/usr/bin/google-chrome', '/opt/pw-browsers/chromium-1243/chrome-linux64/chrome'):
        if os.path.exists(p):
            return p
    return shutil.which('chromium') or shutil.which('google-chrome')


def render_all() -> None:
    from playwright.sync_api import sync_playwright

    assets = os.path.join(ROOT, 'blokimusic', 'assets')
    pack = os.path.join(ROOT, 'packaging')
    docs = os.path.join(ROOT, 'docs', 'assets')
    with open(os.path.join(assets, 'icon.svg'), 'w', encoding='utf-8') as f:
        f.write(ICON_SVG)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=_chrome(), args=['--no-sandbox'])
        page = browser.new_page(device_scale_factor=1)

        def svg_png(svg: str, size: int) -> Image.Image:
            page.set_viewport_size({'width': size, 'height': size})
            page.set_content(f'<html><body style="margin:0;background:transparent">'
                             f'<img src="{_icon_uri(svg)}" width="{size}" height="{size}" style="display:block">'
                             f'</body></html>')
            page.wait_for_load_state('load')
            return Image.open(io.BytesIO(page.screenshot(omit_background=True))).convert('RGBA')

        def html_png(html: str, w: int, h: int) -> Image.Image:
            page.set_viewport_size({'width': w, 'height': h})
            page.set_content(html)
            page.evaluate('document.fonts.ready')
            page.wait_for_load_state('load')
            return Image.open(io.BytesIO(page.screenshot())).convert('RGB')

        ico_sizes = [16, 24, 32, 48, 64, 128, 256]
        icons = {s: svg_png(ICON_SVG, s) for s in ico_sizes + [72, 1024]}
        icons[1024].save(os.path.join(assets, 'icon-1024.png'))
        icons[256].save(os.path.join(assets, 'icon.png'))
        icons[64].save(os.path.join(assets, 'icon-64.png'))
        icons[256].save(os.path.join(assets, 'icon.ico'), sizes=[(s, s) for s in ico_sizes],
                        append_images=[icons[s] for s in ico_sizes[:-1]])
        icons[256].save(os.path.join(docs, 'icon.png'))
        icons[72].save(os.path.join(docs, 'icon-72.png'))
        icons[64].save(os.path.join(docs, 'favicon.png'))

        setup = {s: svg_png(SETUP_SVG, s) for s in ico_sizes}
        setup[256].save(os.path.join(pack, 'setup-icon.ico'), sizes=[(s, s) for s in ico_sizes],
                        append_images=[setup[s] for s in ico_sizes[:-1]])

        svg_png(SQUARE_SVG, 55).convert('RGB').save(os.path.join(pack, 'wizard-small.bmp'))

        fonts, icon = _fonts(), _icon_uri()
        wizard = WIZARD_HTML.format(fonts=fonts, night=NIGHT, text=TEXT, brand=BRAND, icon=icon,
                                    bars=_bars([34, 58, 42, 72, 50, 28], [0.35, 0.55, 0.4, 0.8, 0.5, 0.3]))
        html_png(wizard, 164, 314).save(os.path.join(pack, 'wizard-large.bmp'))

        og = OG_HTML.format(fonts=fonts, night=NIGHT, text=TEXT, brand=BRAND, icon=icon,
                            bars=_bars([150, 250, 190, 330, 210, 130],
                                       [0.2, 0.32, 0.24, 0.5, 0.3, 0.18]))
        html_png(og, 1200, 630).save(os.path.join(docs, 'og.png'))
        browser.close()


if __name__ == '__main__':
    render_all()
    sys.exit(0)
