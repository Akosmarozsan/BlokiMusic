"""US-27, US-28: the MediaGrab -> BlokiMusic rename keeps user data, and the download page carries its SEO basics."""
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET

import blokimusic
from blokimusic.core import settings as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = 'https://akosmarozsan.github.io/BlokiMusic/'


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()


PAGE = read('docs', 'index.html')


# --- US-27: rename without losing settings ---------------------------------------------------

def test_old_config_folder_moves_to_new_name(tmp_path):
    old = tmp_path / 'MediaGrab'
    (old / 'ffmpeg').mkdir(parents=True)
    (old / 'settings.json').write_text('{"theme": "light"}', encoding='utf-8')
    st.migrate_old_config(str(tmp_path))
    assert not old.exists()
    assert json.loads((tmp_path / 'BlokiMusic' / 'settings.json').read_text(encoding='utf-8')) == {'theme': 'light'}
    assert (tmp_path / 'BlokiMusic' / 'ffmpeg').is_dir()


def test_existing_new_folder_is_never_overwritten(tmp_path):
    (tmp_path / 'MediaGrab').mkdir()
    (tmp_path / 'MediaGrab' / 'settings.json').write_text('old', encoding='utf-8')
    (tmp_path / 'BlokiMusic').mkdir()
    (tmp_path / 'BlokiMusic' / 'settings.json').write_text('new', encoding='utf-8')
    st.migrate_old_config(str(tmp_path))
    assert (tmp_path / 'BlokiMusic' / 'settings.json').read_text(encoding='utf-8') == 'new'
    assert (tmp_path / 'MediaGrab').exists()


def test_no_old_folder_is_a_no_op(tmp_path):
    st.migrate_old_config(str(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_config_dir_uses_new_name(monkeypatch, tmp_path):
    monkeypatch.setattr(st, '_config_base', lambda: str(tmp_path))
    assert os.path.basename(st.config_dir()) == 'BlokiMusic'


def test_installer_replaces_old_install():
    iss = read('packaging', 'blokimusic.iss')
    assert '{{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}' in iss  # same AppId as MediaGrab: an update, not a second app
    assert re.search(r'^UsePreviousAppDir=no$', iss, re.M)
    for old in (r'{autopf}\MediaGrab"', r'{autoprograms}\MediaGrab.lnk"', r'{autodesktop}\MediaGrab.lnk"'):
        assert old in iss


def test_no_old_name_left_in_user_facing_text():
    readme = read('README.md')
    assert 'MediaGrab' not in readme and 'MediaGrab' not in read('packaging', 'release-notes.md')
    for p in (('blokimusic', 'gui'), ('docs',)):
        for dirpath, _, files in os.walk(os.path.join(ROOT, *p)):
            for name in files:
                if name.endswith(('.py', '.html')):
                    text = read(dirpath, name)
                    assert 'MediaGrab' not in text, name


# --- US-28: SEO basics on the download page ---------------------------------------------------

def meta(attr, key):
    m = re.search(rf'<meta {attr}="{re.escape(key)}" content="([^"]*)">', PAGE)
    return m.group(1) if m else None


def test_title_and_description_carry_keywords():
    title = re.search(r'<title>(.*?)</title>', PAGE).group(1)
    assert 'BlokiMusic' in title and 'letöltő' in title and len(title) <= 75
    desc = meta('name', 'description')
    assert desc and 120 <= len(desc) <= 200
    for kw in ('YouTube', 'MP3', 'Windows'):
        assert kw in desc
    assert re.findall(r'<h1>(.*?)</h1>', PAGE) == ['Ingyenes videó- és zeneletöltő Windowsra']


def test_canonical_and_social_tags_are_absolute():
    assert f'<link rel="canonical" href="{URL}">' in PAGE
    assert meta('property', 'og:url') == URL
    # Chat apps keep their copy of the picture by its address: a new picture needs a new address, or the old one stays
    with open(os.path.join(ROOT, 'docs', 'assets', 'og.png'), 'rb') as f:
        version = hashlib.sha256(f.read()).hexdigest()[:8]
    for key, attr in (('og:image', 'property'), ('twitter:image', 'name')):
        assert meta(attr, key) == f'{URL}assets/og.png?v={version}'
    assert meta('name', 'twitter:card') == 'summary_large_image'


def test_structured_data_matches_the_program():
    raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', PAGE, re.S).group(1)
    graph = {n['@type']: n for n in json.loads(raw)['@graph']}
    app = graph['SoftwareApplication']
    assert app['name'] == 'BlokiMusic'
    assert app['softwareVersion'] == blokimusic.__version__
    assert app['offers']['price'] == '0'
    assert app['downloadUrl'].endswith('/releases/latest/download/BlokiMusic-Setup.exe')
    for key in ('image', 'screenshot'):
        assert os.path.exists(os.path.join(ROOT, 'docs', app[key][len(URL):]))
    assert graph['WebSite']['url'] == URL


def test_robots_and_sitemap():
    robots = read('docs', 'robots.txt')
    assert f'Sitemap: {URL}sitemap.xml' in robots and 'Disallow: /\n' not in robots
    ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    locs = [e.text for e in ET.parse(os.path.join(ROOT, 'docs', 'sitemap.xml')).getroot().findall('s:url/s:loc', ns)]
    assert locs == [URL, URL + 'en/']
