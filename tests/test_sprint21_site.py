"""US-32: the download page in English, and the way between the two languages."""
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET

import pytest

import blokimusic
from blokimusic.core.english import EN

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs')
URL = 'https://akosmarozsan.github.io/BlokiMusic/'


def _read(*path: str) -> str:
    with open(os.path.join(DOCS, *path), encoding='utf-8') as f:
        return f.read()


HU, EN_PAGE = _read('index.html'), _read('en', 'index.html')


def _all(pattern: str, page: str) -> list[str]:
    return re.findall(pattern, page, re.S)


# -------------------------------------------------------------- the same page, in English

def test_the_two_pages_differ_only_in_their_texts():
    """The same design and the same parts in the same order: what changes on one page has to change on the other too."""
    assert _all('<style>.*?</style>', HU) == _all('<style>.*?</style>', EN_PAGE.replace('../assets/', 'assets/'))
    tags = [_all(r'<(/?[a-z][a-z0-9]*)', re.sub(r'<head>.*?</head>', '', page, flags=re.S)) for page in (HU, EN_PAGE)]
    assert tags[0] == tags[1]
    scripts = [_all(r'<script>(.*?)</script>', page) for page in (HU, EN_PAGE)]
    texts = r"document\.getElementById\('meta'\)\.textContent = .*?;\n"
    assert [re.sub(texts, '', s) for s in scripts[0]] == [re.sub(texts, '', s) for s in scripts[1]]


def test_nothing_is_left_in_hungarian():
    assert '<html lang="en">' in EN_PAGE and '<html lang="hu">' in HU
    accented = set(_all(r'[^\s<>"]*[áéíóöőúüűÁÉÍÓÖŐÚÜŰ][^\s<>"]*', EN_PAGE))
    assert accented == {'https://github.com/Akosmarozsan/BlokiMusic#telepítés'}        # a chapter of the README
    body = [set(_all(r'>([^<>{}]*[a-z]{3}[^<>{}]*)<', re.sub(r'<(head|script)\b.*?</\1>', '', page, flags=re.S))) for page in (HU, EN_PAGE)]
    same = {text.strip() for text in body[0] & body[1]}
    assert same == {'Bloki', 'Music', 'SignPath.io', 'SignPath Foundation', 'Akosmarozsan', 'Code signing policy',
                    'Free code signing provided by', ', certificate by'}


def test_the_program_is_english_too():
    """The page waited for the English program: it must not say any more that the program is in Hungarian."""
    assert 'in Hungarian for now' not in EN_PAGE and 'id="hungarian"' not in EN_PAGE
    assert 'In English and Hungarian' in EN_PAGE and 'Magyarul és angolul' in HU
    assert 'assets/app-en.webp' in EN_PAGE and 'assets/app.webp' not in EN_PAGE
    assert 'Dark, light and OLED black themes' in EN_PAGE and EN['OLED fekete'] == 'OLED black'      # the program's own words


# -------------------------------------------------------------- what search engines and chats read

def test_each_page_names_the_other_for_search_engines():
    pairs = [('hu', URL), ('en', URL + 'en/'), ('x-default', URL + 'en/')]
    for page, own in ((HU, URL), (EN_PAGE, URL + 'en/')):
        assert _all(r'<link rel="canonical" href="([^"]+)">', page) == [own]
        assert _all(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', page) == pairs
    root = ET.parse(os.path.join(DOCS, 'sitemap.xml')).getroot()
    ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9', 'x': 'http://www.w3.org/1999/xhtml'}
    assert [e.text for e in root.findall('s:url/s:loc', ns)] == [URL, URL + 'en/']
    for url in root.findall('s:url', ns):
        assert [(e.get('hreflang'), e.get('href')) for e in url.findall('x:link', ns)] == pairs


def test_the_english_page_has_its_own_title_picture_and_data():
    title, description = _all('<title>(.*?)</title>', EN_PAGE)[0], _all('<meta name="description" content="([^"]*)">', EN_PAGE)[0]
    assert 'BlokiMusic' in title and 'downloader' in title and len(title) <= 75
    assert 120 <= len(description) <= 200 and all(word in description for word in ('YouTube', 'MP3', 'Windows'))
    with open(os.path.join(DOCS, 'assets', 'og-en.png'), 'rb') as f:
        version = hashlib.sha256(f.read()).hexdigest()[:8]                       # a new picture needs a new address
    assert _all(r'(?:og|twitter):image" content="([^"]+)"', EN_PAGE) == [f'{URL}assets/og-en.png?v={version}'] * 2
    data = json.loads(_all(r'<script type="application/ld\+json">(.*?)</script>', EN_PAGE)[0])
    app, site = data['@graph']
    assert app['softwareVersion'] == blokimusic.__version__ and app['url'] == site['url'] == URL + 'en/'
    assert app['inLanguage'] == ['hu', 'en'] and site['inLanguage'] == 'en'
    for key in ('image', 'screenshot'):
        assert os.path.exists(os.path.join(DOCS, app[key][len(URL):]))


# -------------------------------------------------------------- in a real browser

pw = pytest.importorskip('playwright.sync_api')
from test_sprint6_site import CHROME, MAC_UA, RELEASE, browser, open_page, shot, site  # noqa: E402,F401
in_browser = pytest.mark.skipif(not CHROME, reason='nincs Chrome')


@in_browser
def test_the_language_link_leads_there_and_back(browser, site):  # noqa: F811
    ctx, page, errors = open_page(browser, site)
    page.get_by_role('radio', name='OLED fekete téma').click()
    page.get_by_role('link', name='English').click()
    page.wait_for_url(site + 'en/')
    page.wait_for_load_state('networkidle')
    assert page.locator('h1').inner_text() == 'Free video and music downloader for Windows'
    assert page.locator('html').get_attribute('data-theme') == 'oled'                     # the choice comes along
    page.get_by_role('link', name='Magyar').click()
    page.wait_for_url(site)
    assert errors == []
    ctx.close()


@in_browser
def test_the_english_button_shows_the_version_and_the_pictures_load(browser, site):  # noqa: F811
    ctx, page, errors = open_page(browser, site + 'en/')
    button = page.get_by_role('link', name='Download for Windows')
    assert button.get_attribute('href') == RELEASE['assets'][0]['browser_download_url']
    assert page.locator('#meta').inner_text() == 'Version 1.2.0, 61 MB. Windows 10 and 11, free.'
    page.locator('.features img').scroll_into_view_if_needed()
    page.wait_for_load_state('networkidle')
    assert page.evaluate('[...document.images].filter(i => !i.complete || !i.naturalWidth).length') == 0
    assert page.evaluate("document.fonts.check('800 40px \"Schibsted Grotesk\"')")
    assert errors == []
    shot(page, 'web_angol.png')
    ctx.close()


@in_browser
def test_other_systems_get_the_note_in_english(browser, site):  # noqa: F811
    ctx, page, _ = open_page(browser, site + 'en/', ua=MAC_UA)
    assert page.locator('#not-windows').is_visible() and 'source code' in page.locator('#not-windows').inner_text()
    ctx.close()


@in_browser
@pytest.mark.parametrize('path', ['', 'en/'])
@pytest.mark.parametrize('width', [360, 375])
def test_the_phone_header_fits_in_one_line(browser, site, path, width):  # noqa: F811
    ctx, page, _ = open_page(browser, site + path, width=width)
    assert page.evaluate('document.documentElement.scrollWidth') <= width
    parts = [page.locator(s).bounding_box() for s in ('.brand', '.lang', '.themes')]
    assert all(a['x'] + a['width'] <= b['x'] for a, b in zip(parts, parts[1:]))                # one line, nothing on top of another
    assert max(p['y'] for p in parts) < min(p['y'] + p['height'] for p in parts)
    assert all(min(r.bounding_box()['width'], r.bounding_box()['height']) >= 40 for r in page.get_by_role('radio').all())
    assert parts[1]['height'] >= 44 and page.locator('.lang').inner_text() == ('HU' if path else 'EN')
    assert page.locator('.download').evaluate('e => e.scrollWidth <= e.clientWidth')
    shot(page, f'web_mobil_{"en" if path else "hu"}_{width}.png')
    ctx.close()


@in_browser
@pytest.mark.parametrize('scheme', ['light', 'dark'])
def test_the_language_link_can_be_read(browser, site, scheme):  # noqa: F811
    from test_sprint6_site import _contrast
    ctx, page, _ = open_page(browser, site + 'en/', scheme=scheme)
    assert _contrast(page, '.lang') >= 4.5
    ctx.close()
