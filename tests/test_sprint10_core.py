"""Sprint 10 – the Qt-free parts of US-29 (update check), US-30 (link on the clipboard), US-31 (subtitles)."""
from __future__ import annotations

import http.server
import json
import os
import shutil
import threading

import pytest

from blokimusic import __version__
from blokimusic.core import updates
from blokimusic.core.engine import Engine
from blokimusic.core.info import parse_info
from blokimusic.core.links import ClipboardOffer, first_link, is_supported, short_link
from blokimusic.core.models import DownloadRequest, Mode
from blokimusic.core.options import SUB_LANGS, build_ydl_opts, subtitle_format, subtitle_plan
from blokimusic.core.settings import Settings
from blokimusic.core.subtitles import (SubtitleLang, available_langs, default_choice, lang_label,
                                       sort_langs)
from blokimusic.core.updates import (LATEST_SETUP_URL, Release, check_due, check_for_update,
                                     is_newer, parse_release, parse_version)

from conftest import ffprobe

FF = shutil.which('ffmpeg')
needs_ffmpeg = pytest.mark.skipif(not FF, reason='ffmpeg missing')

ASSET = 'https://github.com/Akosmarozsan/BlokiMusic/releases/download/v2.0.2/BlokiMusic-Setup.exe'


def release_json(tag='v2.0.2', **extra) -> dict:
    data = {'tag_name': tag, 'name': f'BlokiMusic {tag[1:]}', 'draft': False, 'prerelease': False,
            'html_url': f'https://github.com/Akosmarozsan/BlokiMusic/releases/tag/{tag}',
            'assets': [{'name': 'BlokiMusic-Setup.exe', 'size': 50_000_000,
                        'browser_download_url': ASSET.replace('v2.0.2', tag)}]}
    data.update(extra)
    return data


# ---------------------------------------------------------------- US-29: versions

@pytest.mark.parametrize('text, expected', [
    ('2.0.1', (2, 0, 1)), ('v2.0.1', (2, 0, 1)), ('V10.2.3', (10, 2, 3)), ('2.1', (2, 1, 0)), ('3', (3, 0, 0)),
    (' v2.0.1 ', (2, 0, 1)), ('2.1.0-beta', None), ('2.1.0rc1', None), ('', None), (None, None), ('latest', None),
])
def test_parse_version(text, expected):
    assert parse_version(text) == expected


@pytest.mark.parametrize('candidate, current, newer', [
    ('2.0.2', '2.0.1', True), ('v2.1.0', '2.0.9', True), ('10.0.0', '9.9.9', True), ('2.1', '2.0.1', True),
    ('2.0.1', '2.0.1', False), ('v2.0.1', '2.0.1', False), ('2.0.0', '2.0.1', False), ('1.2.1', '2.0.1', False),
    ('2.0.10', '2.0.9', True), ('2.1.0-beta', '2.0.1', False), ('', '2.0.1', False), ('nonsense', '2.0.1', False),
])
def test_is_newer(candidate, current, newer):
    assert is_newer(candidate, current) is newer


def test_is_newer_uses_the_running_version_by_default():
    assert not is_newer(__version__)
    major, minor, patch = parse_version(__version__)
    assert is_newer(f'{major}.{minor}.{patch + 1}')


def test_parse_release_takes_version_and_installer():
    rel = parse_release(release_json())
    assert rel == Release('2.0.2', ASSET, 'https://github.com/Akosmarozsan/BlokiMusic/releases/tag/v2.0.2')


@pytest.mark.parametrize('data', [
    release_json(draft=True), release_json(prerelease=True), release_json(tag='v2.1.0-beta'),
    {'message': 'API rate limit exceeded'}, [], None, 'text',
])
def test_parse_release_ignores_drafts_prereleases_and_junk(data):
    assert parse_release(data) is None


def test_parse_release_only_trusts_installers_of_this_project():
    other = release_json(assets=[{'name': 'BlokiMusic-Setup.exe',
                                  'browser_download_url': 'https://evil.example.com/BlokiMusic-Setup.exe'}])
    assert parse_release(other).setup_url == LATEST_SETUP_URL
    assert parse_release(release_json(assets=[])).setup_url == LATEST_SETUP_URL
    assert LATEST_SETUP_URL == ('https://github.com/Akosmarozsan/BlokiMusic/releases/latest/download/'
                                'BlokiMusic-Setup.exe')


class _ApiHandler(http.server.BaseHTTPRequestHandler):
    answers: dict[str, tuple[int, bytes]] = {}
    seen: list[dict] = []

    def do_GET(self):
        _ApiHandler.seen.append(dict(self.headers))
        code, body = _ApiHandler.answers.get(self.path, (404, b'{}'))
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture(scope='module')
def api():
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _ApiHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    _ApiHandler.answers = {
        '/ok': (200, json.dumps(release_json()).encode()),
        '/limit': (403, b'{"message": "API rate limit exceeded"}'),
        '/broken': (200, b'<html>not json'),
        '/error': (500, b''),
    }
    yield f'http://127.0.0.1:{httpd.server_address[1]}'
    httpd.shutdown()


def test_fetch_latest_reads_the_github_answer(api):
    _ApiHandler.seen.clear()
    assert updates.fetch_latest(api + '/ok').version == '2.0.2'
    headers = {k.lower(): v for k, v in _ApiHandler.seen[-1].items()}
    assert headers['user-agent'] == f'BlokiMusic/{__version__}'
    assert headers['accept'] == 'application/vnd.github+json'


@pytest.mark.parametrize('path', ['/limit', '/broken', '/error', '/missing'])
def test_fetch_latest_is_silent_on_errors(api, path):
    assert updates.fetch_latest(api + path) is None


def test_fetch_latest_is_silent_without_network():
    import socket
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()   # nothing listens there now
    assert updates.fetch_latest(f'http://127.0.0.1:{port}/', timeout=2) is None


def test_check_due_once_a_day():
    day = 24 * 3600
    assert check_due(0, 1_000_000)
    assert not check_due(1_000_000, 1_000_000 + day - 1)
    assert check_due(1_000_000, 1_000_000 + day)
    assert check_due(1_000_000, 999_000)   # the clock went backwards


class _Fetch:
    def __init__(self, result):
        self.result, self.calls = result, 0

    def __call__(self):
        self.calls += 1
        return self.result


def test_update_check_asks_at_most_once_a_day_and_remembers(tmp_path):
    s = Settings()
    fetch = _Fetch(Release('2.0.2', ASSET))
    t0 = 1_800_000_000.0
    assert check_for_update(s, '2.0.1', t0, fetch) == Release('2.0.2', ASSET)
    assert (fetch.calls, s.last_update_check, s.latest_version, s.latest_setup_url) == (1, t0, '2.0.2', ASSET)
    # the next start on the same day: no request, the banner still comes back
    s.save(str(tmp_path / 's.json'))
    s = Settings.load(str(tmp_path / 's.json'))
    assert check_for_update(s, '2.0.1', t0 + 3600, fetch) == Release('2.0.2', ASSET)
    assert fetch.calls == 1
    # after updating to 2.0.2 the same knowledge shows nothing
    assert check_for_update(s, '2.0.2', t0 + 7200, fetch) is None
    assert fetch.calls == 1
    # a day later it asks again
    fetch.result = Release('2.1.0', LATEST_SETUP_URL)
    assert check_for_update(s, '2.0.2', t0 + 24 * 3600, fetch).version == '2.1.0'
    assert fetch.calls == 2


def test_update_check_failure_is_retried_next_start_and_keeps_old_knowledge():
    s = Settings(last_update_check=0.0, latest_version='2.0.2', latest_setup_url=ASSET)
    fetch = _Fetch(None)
    assert check_for_update(s, '2.0.1', 1_800_000_000.0, fetch) == Release('2.0.2', ASSET)
    assert fetch.calls == 1 and s.last_update_check == 0.0
    check_for_update(s, '2.0.1', 1_800_000_100.0, fetch)
    assert fetch.calls == 2


def test_update_check_can_be_switched_off():
    s = Settings(check_updates=False, latest_version='9.0.0')
    fetch = _Fetch(Release('9.0.0', ASSET))
    assert check_for_update(s, '2.0.1', 1_800_000_000.0, fetch) is None
    assert fetch.calls == 0


def test_update_settings_defaults_and_cleaning(tmp_path):
    p = tmp_path / 'settings.json'
    # a settings file from 2.0.1 has none of the new keys
    p.write_text(json.dumps({'theme': 'light', 'embed_subtitles': True}), encoding='utf-8')
    s = Settings.load(str(p))
    assert (s.check_updates, s.clipboard_links, s.last_update_check, s.latest_version) == (True, True, 0.0, '')
    assert (s.embed_subtitles, s.subtitle_file, s.subtitle_langs) == (True, False, ['hu', 'en'])
    p.write_text(json.dumps({'latest_setup_url': 'https://evil.example.com/x.exe', 'last_update_check': 'x',
                             'subtitle_langs': 'hu', 'latest_version': 5}), encoding='utf-8')
    s = Settings.load(str(p))
    assert (s.latest_setup_url, s.last_update_check, s.subtitle_langs, s.latest_version) == ('', 0.0,
                                                                                            ['hu', 'en'], '5')
    p.write_text(json.dumps({'subtitle_langs': ['de', 'en'], 'clipboard_links': False, 'check_updates': False,
                             'latest_setup_url': ASSET}), encoding='utf-8')
    s = Settings.load(str(p))
    assert (s.subtitle_langs, s.clipboard_links, s.check_updates, s.latest_setup_url) == (['de', 'en'], False,
                                                                                           False, ASSET)


# ---------------------------------------------------------------- US-30: link on the clipboard

@pytest.mark.parametrize('text, url', [
    ('https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'),
    ('  https://youtu.be/abc  \n', 'https://youtu.be/abc'),
    ('Nézd meg: https://vimeo.com/123456, nagyon jó!', 'https://vimeo.com/123456'),
    ('(https://soundcloud.com/a/b)', 'https://soundcloud.com/a/b'),
    ('https://en.wikipedia.org/wiki/Foo_(band).', 'https://en.wikipedia.org/wiki/Foo_(band)'),
    ('„https://example.com/v.mp4”', 'https://example.com/v.mp4'),
    ('első https://a.com/1 második https://b.com/2', 'https://a.com/1'),
    ('HTTP://EXAMPLE.COM/X', 'HTTP://EXAMPLE.COM/X'),
    ('http://localhost:8080/v.mp4', 'http://localhost:8080/v.mp4'),
    ('ftp://example.com/x.mp4', None), ('javascript:alert(1)', None), ('https://intranet/x', None),
    ('csak szöveg', None), ('', None), (None, None),
])
def test_first_link(text, url):
    assert first_link(text) == url


def test_first_link_only_scans_the_start_of_a_huge_clipboard():
    assert first_link('x' * 10_000 + ' https://youtu.be/abc') is None


@pytest.mark.parametrize('url, ok', [
    ('https://www.youtube.com/watch?v=dQw4w9WgXcQ', True), ('https://youtu.be/dQw4w9WgXcQ', True),
    ('https://vimeo.com/123456', True), ('https://soundcloud.com/artist/track', True),
    ('https://example.com/media/clip.MP4', True), ('http://127.0.0.1:8000/hls/master.m3u8', True),
    ('https://docs.google.com/document/d/abc/edit', False), ('https://example.com/', False),
])
def test_is_supported(url, ok):
    assert is_supported(url) is ok


def test_clipboard_offer_offers_each_link_once():
    offer = ClipboardOffer(supported=lambda u: True)
    yt = 'https://youtu.be/abc'
    assert offer.check(yt) == yt
    assert offer.check(yt) is None                 # the same link again: not offered twice in a row
    assert offer.check('másolt szöveg') is None    # no link: nothing changes
    assert offer.check(yt) is None
    assert offer.check('https://vimeo.com/1') == 'https://vimeo.com/1'
    assert offer.check(yt) == yt                   # a different link came in between


def test_clipboard_offer_skips_what_is_in_the_field_unsupported_links_and_when_off():
    offer = ClipboardOffer(supported=lambda u: 'youtu' in u)
    assert offer.check('https://youtu.be/abc', field_text=' https://youtu.be/abc ') is None
    assert offer.check('https://youtu.be/abc') is None   # already counted as offered
    assert offer.check('https://docs.google.com/x') is None
    assert offer.check('https://youtu.be/xyz', enabled=False) is None
    assert offer.check('https://youtu.be/xyz') == 'https://youtu.be/xyz'


def test_short_link():
    assert short_link('https://www.youtube.com/watch?v=dQw4w9WgXcQ') == 'youtube.com/watch?v=dQw4w9WgXcQ'
    assert short_link('https://vimeo.com/') == 'vimeo.com'
    long = short_link('https://example.com/' + 'a' * 100)
    assert len(long) == 48 and long.endswith('…')


# ---------------------------------------------------------------- US-31: subtitle languages

@pytest.mark.parametrize('code, label', [
    ('hu', 'magyar'), ('en', 'angol'), ('en-US', 'angol (US)'), ('en_GB', 'angol (GB)'),
    ('en-orig', 'angol (eredeti)'), ('pt-BR', 'portugál (BR)'), ('xx', 'xx'), ('zz-YY', 'zz-YY'),
])
def test_lang_label(code, label):
    assert lang_label(code) == label


def test_auto_label_says_automatic():
    assert SubtitleLang('hu', auto=True).label == 'magyar (automatikus)'


def _tracks(*codes):
    return {c: [{'ext': 'vtt', 'url': f'https://example.com/{c}.vtt'}] for c in codes}


def test_available_langs_puts_hungarian_and_english_first():
    info = {'subtitles': _tracks('de', 'fr', 'en-US', 'hu', 'en') | {'live_chat': [{'url': 'x', 'ext': 'json'}],
                                                                  'es': []}}
    assert [s.code for s in available_langs(info)] == ['hu', 'en', 'en-US', 'fr', 'de']
    assert [s.label for s in available_langs(info)][:3] == ['magyar', 'angol', 'angol (US)']


def test_available_langs_filters_youtube_machine_translations():
    many = ['af', 'ar', 'de', 'en', 'en-orig', 'es', 'fr', 'hu', 'ja', 'ru', 'zh-Hans']
    info = {'subtitles': {}, 'automatic_captions': _tracks(*many)}
    langs = available_langs(info)
    assert [(s.code, s.auto) for s in langs] == [('hu', True), ('en-orig', True)]
    assert langs[1].label == 'angol (eredeti) (automatikus)'


def test_person_made_subtitles_beat_automatic_ones():
    info = {'subtitles': _tracks('en-GB', 'de'), 'automatic_captions': _tracks('en', 'en-orig', 'hu', 'de-orig')}
    assert [(s.code, s.auto) for s in available_langs(info)] == [('en-GB', False), ('de', False), ('hu', True)]


def test_no_subtitles_at_all():
    assert available_langs({}) == []
    assert available_langs({'subtitles': None, 'automatic_captions': None}) == []


def test_sort_langs_manual_before_auto():
    langs = [SubtitleLang('hu', True), SubtitleLang('de'), SubtitleLang('en')]
    assert [s.code for s in sort_langs(langs)] == ['en', 'de', 'hu']


def test_default_choice_follows_the_users_languages():
    langs = [SubtitleLang('hu'), SubtitleLang('en-US'), SubtitleLang('en-GB'), SubtitleLang('de')]
    assert default_choice(langs, ['hu', 'en']) == ['hu', 'en-US']
    assert default_choice(langs, ['en-GB']) == ['en-GB']
    assert default_choice(langs, ['fr']) == []
    assert default_choice([], ['hu', 'en']) == []


def test_parse_info_lists_subtitles_for_single_videos_only():
    info = {'title': 'x', 'subtitles': _tracks('en', 'hu'), 'formats': []}
    assert [s.code for s in parse_info(info, 'u').subtitles] == ['hu', 'en']
    assert parse_info({'_type': 'playlist', 'title': 'l', 'entries': [], 'subtitles': _tracks('hu')},
                      'u').subtitles == []


# ---------------------------------------------------------------- US-31: yt-dlp options

def _req(**kw) -> DownloadRequest:
    return DownloadRequest(url='https://example.com/v', output_dir='/tmp/o', **kw)


def _pp_keys(req):
    return [p['key'] for p in build_ydl_opts(req, '/tmp/t')['postprocessors']]


def test_subtitles_off_by_default():
    o = build_ydl_opts(_req(), '/tmp/t')
    assert (o['writesubtitles'], o['writeautomaticsub'], o['subtitleslangs']) == (False, False, [])
    assert 'FFmpegSubtitlesConvertor' not in _pp_keys(_req())


def test_embed_with_default_languages_keeps_the_old_behaviour():
    req = _req(embed_subtitles=True)
    o = build_ydl_opts(req, '/tmp/t')
    assert (o['writesubtitles'], o['writeautomaticsub'], o['subtitleslangs']) == (True, False, SUB_LANGS)
    emb = next(p for p in o['postprocessors'] if p['key'] == 'FFmpegEmbedSubtitle')
    assert emb['already_have_subtitle'] is False   # nothing left next to the video
    keys = _pp_keys(req)
    assert keys.index('FFmpegSubtitlesConvertor') < keys.index('FFmpegEmbedSubtitle')


def test_separate_file_only():
    req = _req(subtitle_file=True, subtitle_langs=['hu', 'en-US', 'hu'])
    o = build_ydl_opts(req, '/tmp/t')
    assert (o['writesubtitles'], o['writeautomaticsub'], o['subtitleslangs']) == (True, True, ['hu', 'en-US'])
    conv = next(p for p in o['postprocessors'] if p['key'] == 'FFmpegSubtitlesConvertor')
    assert conv['format'] == 'srt'
    assert 'FFmpegEmbedSubtitle' not in _pp_keys(req)


def test_embed_and_file_keeps_the_files():
    o = build_ydl_opts(_req(embed_subtitles=True, subtitle_file=True), '/tmp/t')
    assert next(p for p in o['postprocessors'] if p['key'] == 'FFmpegEmbedSubtitle')['already_have_subtitle']


@pytest.mark.parametrize('fmt, embed, file, plan, sub_fmt', [
    ('mp4', True, False, (True, False), 'srt'), ('mkv', True, True, (True, True), 'srt'),
    ('webm', True, False, (True, False), 'vtt'), ('webm', False, True, (False, True), 'srt'),
    ('avi', True, False, (False, False), 'srt'), ('avi', True, True, (False, True), 'srt'),
])
def test_subtitle_plan_per_format(fmt, embed, file, plan, sub_fmt):
    req = _req(video_format=fmt, embed_subtitles=embed, subtitle_file=file)
    assert subtitle_plan(req) == plan
    assert subtitle_format(req) == sub_fmt


def test_no_subtitles_for_music():
    req = _req(mode=Mode.AUDIO, embed_subtitles=True, subtitle_file=True, subtitle_langs=['hu'])
    assert subtitle_plan(req) == (False, False)
    assert build_ydl_opts(req, '/tmp/t')['writesubtitles'] is False


# ---------------------------------------------------------------- US-31: real download from a local page

VTT_HU = 'WEBVTT\n\n00:00.000 --> 00:01.500\nSzia, ez egy magyar felirat.\n\n00:01.500 --> 00:03.000\nÁrvíztűrő tükörfúrógép.\n'
VTT_EN = 'WEBVTT\n\n00:00.000 --> 00:02.000\nHello, this is English.\n'


@pytest.fixture(scope='module')
def sub_page(media_root, server):
    """A page with a <video> and two <track> subtitles, like many sites serve them."""
    for name, text in (('feliratok.hu.vtt', VTT_HU), ('feliratok.en.vtt', VTT_EN)):
        with open(os.path.join(media_root, name), 'w', encoding='utf-8') as f:
            f.write(text)
    with open(os.path.join(media_root, 'feliratos.html'), 'w', encoding='utf-8') as f:
        f.write('<!doctype html><html><head><title>Feliratos minta</title></head><body>'
                '<video src="/clip.mp4">'
                '<track kind="subtitles" src="/feliratok.en.vtt" srclang="en" label="English">'
                '<track kind="subtitles" src="/feliratok.hu.vtt" srclang="hu" label="Magyar">'
                '</video></body></html>')
    return server + '/feliratos.html'


def _sub_streams(path):
    return [(s['codec_name'], s.get('tags', {}).get('language')) for s in ffprobe(path)['streams']
            if s['codec_type'] == 'subtitle']


@needs_ffmpeg
def test_info_card_sees_the_subtitle_languages(sub_page):
    info = Engine().fetch_info(sub_page)
    assert [(s.code, s.label) for s in info.subtitles] == [('hu', 'magyar'), ('en', 'angol')]


@needs_ffmpeg
def test_download_separate_srt_files(sub_page, tmp_path):
    res = Engine().download(_req_for(sub_page, tmp_path, subtitle_file=True, subtitle_langs=['hu', 'en']))
    names = [os.path.basename(f) for f in res.files]
    assert names[0].endswith('.mp4')
    assert sorted(names[1:]) == sorted(n for n in os.listdir(tmp_path) if n.endswith('.srt'))
    assert len(names) == 3
    hu = next(f for f in res.files if f.endswith('.hu.srt'))
    assert os.path.splitext(os.path.splitext(hu)[0])[0] == os.path.splitext(res.files[0])[0]
    text = open(hu, encoding='utf-8').read()
    assert '00:00:00,000 --> 00:00:01,500' in text and 'Árvíztűrő tükörfúrógép.' in text
    assert _sub_streams(res.files[0]) == []


@needs_ffmpeg
@pytest.mark.parametrize('fmt, codec', [('mp4', 'mov_text'), ('mkv', 'subrip')])
def test_download_embedded_subtitles(sub_page, tmp_path, fmt, codec):
    res = Engine().download(_req_for(sub_page, tmp_path, video_format=fmt, embed_subtitles=True))
    assert len(res.files) == 1 and res.files[0].endswith('.' + fmt)
    assert sorted(_sub_streams(res.files[0])) == sorted([(codec, 'hun'), (codec, 'eng')])
    assert not [n for n in os.listdir(tmp_path) if n.endswith(('.srt', '.vtt'))]


@needs_ffmpeg
def test_download_one_language_embedded_and_as_file(sub_page, tmp_path):
    res = Engine().download(_req_for(sub_page, tmp_path, embed_subtitles=True, subtitle_file=True,
                                     subtitle_langs=['hu']))
    assert [os.path.basename(f)[-7:] for f in res.files[1:]] == ['.hu.srt']
    assert _sub_streams(res.files[0]) == [('mov_text', 'hun')]


@needs_ffmpeg
def test_download_webm_embeds_webvtt(sub_page, tmp_path):
    res = Engine().download(_req_for(sub_page, tmp_path, video_format='webm', embed_subtitles=True,
                                     subtitle_langs=['en']))
    assert _sub_streams(res.files[0]) == [('webvtt', 'eng')]


def _req_for(url, folder, **kw) -> DownloadRequest:
    return DownloadRequest(url=url, output_dir=str(folder), **kw)


# ---------------------------------------------------------------- docs: what the release says

def _read(*parts) -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, *parts), encoding='utf-8') as f:
        return f.read()


def test_privacy_texts_tell_about_the_update_check():
    """The code signing policy promises what goes over the network: the daily version check must be in it."""
    for text in (_read('README.md'), _read('CODE_SIGNING.md'), _read('docs', 'index.html')):
        assert 'naponta legfeljebb egyszer' in text and 'kikapcsolható' in text.lower()
        assert 'A vágólap tartalma nem hagyja el a gépet' in text or 'nem hagyja el a gépet' in text
    assert 'api.github.com/repos/Akosmarozsan/BlokiMusic/releases/latest' in _read('CODE_SIGNING.md')
    assert updates.LATEST_API == 'https://api.github.com/repos/Akosmarozsan/BlokiMusic/releases/latest'


def test_release_notes_and_readme_for_sprint_10():
    notes = _read('packaging', 'release-notes.md')
    assert notes.index(f'Újdonságok a {__version__} verzióban') < notes.index('A 2.0.2 verzió újdonságai')
    assert parse_version(__version__) >= (2, 1, 0)
    for words in ('Feliratok nyelv szerint', 'Link a vágólapról', 'Frissítés-értesítés'):
        assert words in notes
    readme = _read('README.md')
    assert '💬 **Feliratok**' in readme and '✨ **Kényelem**' in readme
