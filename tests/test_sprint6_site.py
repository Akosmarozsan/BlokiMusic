"""US-20, US-21: the download page in a real browser (Chrome via Playwright), light + dark, desktop + phone."""
import functools
import http.server
import json
import os
import shutil
import threading

import pytest

pw = pytest.importorskip('playwright.sync_api')
CHROME = shutil.which('google-chrome') or shutil.which('chromium')
pytestmark = pytest.mark.skipif(not CHROME, reason='nincs Chrome')

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs')
SHOTS = os.path.join(os.path.dirname(DOCS), 'screens')
API = 'https://api.github.com/repos/Akosmarozsan/BlokiMusic/releases/latest'
WIN_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
MAC_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
RELEASE = {'tag_name': 'v1.2.0', 'assets': [{'name': 'BlokiMusic-Setup.exe', 'size': 61 * 1048576,
           'browser_download_url': 'https://github.com/Akosmarozsan/BlokiMusic/releases/download/v1.2.0/BlokiMusic-Setup.exe'}]}


class _Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope='module')
def site():
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Q, directory=DOCS))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{httpd.server_address[1]}/'
    httpd.shutdown()


@pytest.fixture(scope='module')
def browser():
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        yield b
        b.close()


def open_page(browser, site, ua=WIN_UA, scheme='light', width=1280, release=RELEASE, reduced=True):
    ctx = browser.new_context(user_agent=ua, color_scheme=scheme, viewport={'width': width, 'height': 900},
                              reduced_motion='reduce' if reduced else 'no-preference')
    page = ctx.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: m.type == 'error' and errors.append(m.text))
    # no internet in tests: fonts are skipped, the GitHub API is answered with a fixed release
    page.route('https://fonts.googleapis.com/**', lambda r: r.fulfill(status=200, body='', content_type='text/css'))
    page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
    if release is None:
        page.route(API, lambda r: r.fulfill(status=404, body='{}'))
    else:
        page.route(API, lambda r: r.fulfill(status=200, body=json.dumps(release), content_type='application/json'))
    page.goto(site)
    page.wait_for_load_state('networkidle')
    return ctx, page, errors


def shot(page, name, full=True):
    os.makedirs(SHOTS, exist_ok=True)
    page.screenshot(path=os.path.join(SHOTS, name), full_page=full)


def test_download_button_points_to_installer_and_shows_version(browser, site):
    ctx, page, errors = open_page(browser, site)
    btn = page.get_by_role('link', name='Letöltés Windowsra')
    assert btn.is_visible()
    assert btn.get_attribute('href') == RELEASE['assets'][0]['browser_download_url']
    assert page.locator('#meta').inner_text() == '1.2.0 verzió, 61 MB. Windows 10 és 11, ingyenes.'
    assert page.locator('#not-windows').is_hidden()
    assert errors == []
    shot(page, 'web_vilagos.png')
    ctx.close()


def test_without_release_info_button_still_works(browser, site):
    ctx, page, errors = open_page(browser, site, release=None)
    href = page.get_by_role('link', name='Letöltés Windowsra').get_attribute('href')
    assert href == 'https://github.com/Akosmarozsan/BlokiMusic/releases/latest/download/BlokiMusic-Setup.exe'
    assert page.locator('#meta').inner_text() == 'Windows 10 és 11, ingyenes.'
    ctx.close()


def test_non_windows_visitor_gets_a_note(browser, site):
    ctx, page, _ = open_page(browser, site, ua=MAC_UA)
    assert page.locator('#not-windows').is_visible()
    ctx.close()


def test_dark_mode_follows_system_and_toggle_is_remembered(browser, site):
    ctx, page, errors = open_page(browser, site, scheme='dark')
    root = page.locator('html')
    assert root.get_attribute('data-theme') == 'dark'
    bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
    assert bg == 'rgb(13, 17, 22)'                 # the app's dark background (BlokiMusic, v2.0.0)
    shot(page, 'web_sotet.png')
    dark = page.get_by_role('radio', name='Sötét téma')
    light = page.get_by_role('radio', name='Világos téma')
    assert dark.get_attribute('aria-checked') == 'true'
    light.click()
    assert root.get_attribute('data-theme') == 'light' and dark.get_attribute('aria-checked') == 'false'
    assert light.get_attribute('aria-checked') == 'true'
    page.reload()
    page.wait_for_load_state('networkidle')
    assert page.locator('html').get_attribute('data-theme') == 'light'   # choice kept over the system
    assert errors == []
    ctx.close()


def _contrast(page, selector):
    return page.evaluate("""sel => {
      const el = document.querySelector(sel);
      const parse = c => c.match(/\\d+(\\.\\d+)?/g).slice(0, 3).map(Number);
      const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
                                   return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
      let bgEl = el, bg = 'rgba(0, 0, 0, 0)';
      while (bgEl && (bg = getComputedStyle(bgEl).backgroundColor).endsWith(', 0)')) bgEl = bgEl.parentElement;
      const a = lum(parse(getComputedStyle(el).color)), b = lum(parse(bg));
      return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    }""", selector)


@pytest.mark.parametrize('scheme', ['light', 'dark'])
def test_text_contrast_meets_wcag_aa(browser, site, scheme):
    ctx, page, _ = open_page(browser, site, scheme=scheme)
    for sel in ('.hero h1', '.lead', '#meta', '.download', '.steps p', 'details p', 'footer span', '.top a.plain'):
        assert _contrast(page, sel) >= 4.5, (scheme, sel)
    ctx.close()


def test_phone_layout_has_no_sideways_scroll(browser, site):
    ctx, page, _ = open_page(browser, site, width=375)
    assert page.evaluate('document.documentElement.scrollWidth') <= 375
    box = page.get_by_role('link', name='Letöltés Windowsra').bounding_box()
    assert box['width'] > 300 and box['height'] >= 44                    # big, easy tap target
    shot(page, 'web_mobil.png')
    ctx.close()


def test_keyboard_reaches_download_with_visible_focus(browser, site):
    ctx, page, _ = open_page(browser, site)
    for _ in range(6):
        page.keyboard.press('Tab')
        if page.evaluate('document.activeElement.id') == 'download':
            break
    assert page.evaluate('document.activeElement.id') == 'download'
    outline = page.evaluate("getComputedStyle(document.activeElement).outlineStyle")
    assert outline == 'solid'
    ctx.close()


def test_structure_images_and_faq(browser, site):
    ctx, page, _ = open_page(browser, site)
    assert page.locator('h1').count() == 1
    assert page.locator('img:not([alt])').count() == 0
    assert page.locator('.steps li').count() == 3
    faqs = page.locator('details summary').all_inner_texts()
    assert any('megvédte' in q for q in faqs) and any('tálcára' in q for q in faqs)
    broken = page.evaluate("[...document.images].filter(i => !i.complete || i.naturalWidth === 0).length")
    page.locator('.features img').scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    broken = page.evaluate("[...document.images].filter(i => !i.complete || i.naturalWidth === 0).length")
    assert broken == 0
    ctx.close()


def test_hero_animation_runs_once_and_respects_reduced_motion(browser, site):
    ctx, page, _ = open_page(browser, site, reduced=False)
    names = page.evaluate("getComputedStyle(document.querySelector('.demo .bar span')).animationName")
    assert names == 'fill'
    assert page.evaluate("getComputedStyle(document.querySelector('.demo .bar span')).animationIterationCount") == '1'
    page.wait_for_timeout(3800)
    shot(page, 'web_animacio_vege.png', full=False)
    ctx.close()
    ctx, page, _ = open_page(browser, site, reduced=True)
    assert page.evaluate("getComputedStyle(document.querySelector('.demo .bar span')).animationName") == 'none'
    assert page.locator('.demo .file').is_visible()                      # final state shown at once
    ctx.close()


def test_fonts_are_self_hosted_and_load(browser, site):
    """Lighthouse: no render-blocking third-party font CSS; the page's own woff2 files are used."""
    ctx = browser.new_context(user_agent=WIN_UA, viewport={'width': 1280, 'height': 900})
    page = ctx.new_page()
    hosts = set()
    page.on('request', lambda r: hosts.add(r.url.split('/')[2]))
    page.route(API, lambda r: r.fulfill(status=200, body=json.dumps(RELEASE), content_type='application/json'))
    page.goto(site)
    page.wait_for_load_state('networkidle')
    page.evaluate('document.fonts.ready')
    assert page.evaluate("document.fonts.check('800 40px \"Schibsted Grotesk\"')")
    assert page.evaluate("document.fonts.check('400 18px \"Atkinson Hyperlegible\"', 'őű')")   # Hungarian letters
    assert not any('google' in h for h in hosts)
    assert hosts <= {site.split('/')[2], 'api.github.com'}
    shot(page, 'web_betukkel.png', full=False)
    ctx.close()
