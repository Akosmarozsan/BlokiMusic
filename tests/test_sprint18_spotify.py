"""Sprint 18: US-66 a song from a Spotify link, US-67 its recording on YouTube, US-68 albums and playlists."""
import json
import os
import threading
import time
from http.cookiejar import Cookie

import pytest
from fake_spotify import NBSP, FakeSpotify
from mutagen.mp4 import MP4
from yt_dlp.extractor.youtube import YoutubeMusicSearchURLIE

from blokimusic import __version__
from blokimusic.core import spotify
from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.info import suggested_tags, tags_from_info
from blokimusic.core.job import DownloadPaused, Job
from blokimusic.core.links import ClipboardOffer
from blokimusic.core.matching import Candidate, Song
from blokimusic.core.models import DownloadRequest, Mode, Status
from blokimusic.core.songsearch import SongSearchIE, find
from blokimusic.core.spotify import Known, is_spotify, open_ydl
from blokimusic.core.youtube import QuickLookup


@pytest.fixture
def net(media_root, tmp_path, monkeypatch):
    fake = FakeSpotify(tmp_path / 'www', media_root, monkeypatch)
    yield fake
    fake.close()


def _req(url, folder, **kw):
    return DownloadRequest(**({'url': url, 'output_dir': str(folder), 'mode': Mode.AUDIO, 'audio_format': 'm4a'} | kw))


def _tags(path):
    t = MP4(path).tags
    return {k: str(v[0]) for k, v in t.items() if k != 'covr'} | {'cover': bool(t.get('covr'))}


def _names(folder):
    return sorted(os.path.relpath(os.path.join(d, f), folder).replace(os.sep, '/') for d, _, fs in os.walk(folder) for f in fs)


# ---------------------------------------------------------------- the links
ID = '4uLU6hMCjMI75M1A2tKUQC'
TRACK, LIST, SHORT, OTHER = 'Spotify', 'SpotifyList', 'SpotifyShort', 'SpotifyOther'


@pytest.mark.parametrize('url, by, kind', [
    (f'https://open.spotify.com/track/{ID}', TRACK, 'track'),
    (f'https://open.spotify.com/track/{ID}?si=0123456789abcdef', TRACK, 'track'),
    (f'https://open.spotify.com/intl-hu/track/{ID}?si=01', TRACK, 'track'),
    (f'https://open.spotify.com/embed/track/{ID}', TRACK, 'track'),
    (f'https://play.spotify.com/track/{ID}', TRACK, 'track'),
    (f'http://open.spotify.com/track/{ID}#0:30', TRACK, 'track'),
    (f'spotify:track:{ID}', TRACK, 'track'),
    (f'https://open.spotify.com/album/{ID}?si=01', LIST, 'album'),
    (f'https://open.spotify.com/playlist/{ID}', LIST, 'playlist'),
    (f'https://open.spotify.com/user/valaki/playlist/{ID}', LIST, 'playlist'),
    (f'spotify:user:valaki:playlist:{ID}', LIST, 'playlist'),
    (f'https://open.spotify.com/intl-de/artist/{ID}', LIST, 'artist'),
    ('https://spotify.link/AbCdEf123', SHORT, None),
    ('https://spotify.app.link/AbCdEf123?_p=x', SHORT, None),
    (f'https://open.spotify.com/episode/{ID}', OTHER, None),
    ('https://open.spotify.com/collection/tracks', OTHER, None),
    ('https://open.spotify.com/track/rovid', OTHER, None),
])
def test_every_kind_of_link_is_known(url, by, kind):
    ydl = open_ydl({'quiet': True}, Known())
    first = next(ie for ie in ydl._ies.values() if ie.suitable(url))
    assert first.ie_key() == by and is_spotify(url)
    assert kind is None or first._kind_and_id(url) == (kind, ID)


@pytest.mark.parametrize('url', ['https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'https://example.com/open.spotify.com/track/',
                                 'https://soundcloud.com/spotify', ''])
def test_other_sites_stay_with_ytdlp(url):
    ydl = open_ydl({'quiet': True}, Known())
    first = next((ie for ie in ydl._ies.values() if ie.suitable(url)), None)
    assert not is_spotify(url) and not (first and first.ie_key().startswith(('Spotify', 'SongSearch')))


@pytest.mark.parametrize('url, offered', [
    (f'https://open.spotify.com/track/{ID}?si=01', True), (f'https://open.spotify.com/album/{ID}', True),
    ('https://spotify.link/AbCdEf123', True), (f'https://open.spotify.com/episode/{ID}', False),
    ('https://open.spotify.com/collection/tracks', False), ('https://www.disneyplus.com/video/abc', False)])
def test_only_what_can_be_downloaded_is_offered_from_the_clipboard(url, offered):
    assert bool(ClipboardOffer().check(f'hallgasd meg: {url}')) == offered


# ---------------------------------------------------------------- the texts of the pages
def test_a_comma_in_a_name_does_not_make_two_artists():
    assert spotify._people(f'Earth, Wind & Fire,{NBSP}Dave') == ['Earth, Wind & Fire', 'Dave']
    assert spotify._people('Tyler, The Creator') == ['Tyler, The Creator']
    assert spotify._people(None) == spotify._people('') == []


@pytest.mark.parametrize('text, out', [
    ('1987-11-12', {'release_date': '19871112', 'release_year': 1987}), ('1987-11-12T00:00:00Z', {'release_date': '19871112', 'release_year': 1987}),
    ('1987-11', {'release_year': 1987}), ('1987', {'release_year': 1987}), ('0000', {'release_year': 0}), ('', {}), (None, {})])
def test_dates(text, out):
    assert spotify._date(text) == out


# ---------------------------------------------------------------- US-66: a song
def test_the_info_card_of_a_song(net):
    url = net.song('Bohém rapszódia', ['Queenek', 'Másik'], 354.3, 'Este az operában', '1975-11-21', 11)
    info = Engine().fetch_info(url)
    assert (info.title, info.artist, info.album, info.track_number) == ('Bohém rapszódia', 'Queenek, Másik', 'Este az operában', 11)
    assert (info.site, info.sound_from, info.has_video, info.heights, info.missing) == ('Spotify', 'YouTube', False, [], 0)
    assert info.thumbnail.endswith('/image/ab67616d0000b2730123456789') and info.audio.codec == 'aac'
    assert suggested_tags(info) == {'title': 'Bohém rapszódia', 'artist': 'Queenek, Másik', 'album': 'Este az operában',
                                    'album_artist': 'Queenek, Másik', 'year': '1975', 'genre': '', 'track': '11'}


def test_the_day_of_the_upload_is_not_the_songs(net):
    """The found video may be years younger than the song. Its own year of release is a year, the upload's is not."""
    info = Engine().fetch_info(net.song('Dal', 'Előadó', year=''))
    assert info.tag_source['upload_date'] == '20200102' and not info.upload_date and suggested_tags(info)['year'] == '1999'
    assert tags_from_info(info.tag_source | {'release_year': None})['year'] == ''


def test_a_song_becomes_a_file_with_spotifys_tags(net, tmp_path):
    url = net.song('Bad Company - 2015 Remaster', 'Bad Company', 287.9, 'Bad Company (Deluxe)', '1974-06-26', 7)
    eng, out = Engine(), tmp_path / 'ki'
    eng.fetch_info(url)
    result = eng.download(_req(url, out))
    assert _names(out) == ['Bad Company - 2015 Remaster.m4a'] and result.title == 'Bad Company - 2015 Remaster'
    tags = _tags(result.files[0])
    assert (tags['©nam'], tags['©ART'], tags['©alb'], tags['©day']) == (
        'Bad Company - 2015 Remaster', 'Bad Company', 'Bad Company (Deluxe)', '1974')      # nothing 'tidied'
    assert MP4(result.files[0]).tags['trkn'][0][0] == 7 and tags['cover']
    assert tags['©cmt'].startswith('https://www.youtube.com/watch?v=')                     # where the sound is from
    assert net.asked.count('/embed/track/' + url[-22:]) == 1                               # the info card's data are used


def test_what_the_user_typed_is_stronger(net, tmp_path):
    url = net.song('Dal', 'Előadó')
    files = Engine().download(_req(url, tmp_path / 'ki', tag_overrides={'artist': 'Én', 'album': ''})).files
    tags = _tags(files[0])
    assert tags['©ART'] == 'Én' and '©alb' not in tags and tags['©nam'] == 'Dal'


def test_the_program_calls_itself_by_its_own_name(net):
    """Found with real links: who says 'browser' gets a page without the album, the track number and the number of songs."""
    Engine().fetch_info(net.list('album', 'Lemez', [net.song('Dal', 'Előadó')], date='2001-02-03'))
    assert net.names == {spotify.NAME} and spotify.NAME.startswith(f'BlokiMusic/{__version__} ')


def test_no_cookies_go_to_spotify(net, monkeypatch):
    """Not even when the user lets the program use the browser's: nothing here needs an account."""
    url = net.song('Dal', 'Előadó')
    ydl = open_ydl({'quiet': True, 'http_headers': {}}, Known())
    jar = ydl.cookiejar
    jar.set_cookie(Cookie(0, 'sp_dc', 'titok', None, False, '127.0.0.1', True, False, '/', True, False, None, False, None, None, {}))
    assert jar.get_cookie_header(net.url + '/embed/track/x') == 'sp_dc=titok'
    ydl.extract_info(url, download=False)
    assert net.asked and set(net.cookies) == {None}


def test_the_songs_page_is_not_needed(net, tmp_path):
    """Its album comes from YouTube Music then; and when Spotify has had enough, it is not asked again."""
    net.no_descriptions = 429
    links = [net.song(f'Dal {w}', 'Előadó', album='Lemez') for w in ('egy', 'kettő', 'három')]
    eng = Engine()
    infos = [eng.fetch_info(u) for u in links]
    assert [i.album for i in infos] == ['Lemez'] * 3 and [i.title for i in infos] == ['Dal egy', 'Dal kettő', 'Dal három']
    assert infos[0].track_number is None and suggested_tags(infos[0])['year'] == '2011'
    assert len([p for p in net.asked if p.startswith('/track/')]) == 1


def test_a_missing_page_of_one_song_does_not_stop_asking_for_the_others(net):
    net.no_descriptions = 404
    links = [net.song(f'Dal {w}', 'Előadó') for w in ('egy', 'kettő')]
    eng = Engine()
    for u in links:
        eng.fetch_info(u)
    assert len([p for p in net.asked if p.startswith('/track/')]) == 2


@pytest.mark.parametrize('url, sentence', [
    (f'https://open.spotify.com/track/{ID}', 'jó-e a link'),
    (f'https://open.spotify.com/album/{ID}', 'jó-e a link'),
    (f'https://open.spotify.com/playlist/{ID}', 'belépés nélkül'),                         # does not exist, or private
    ('https://open.spotify.com/collection/tracks', 'belépés nélkül'),
    (f'https://open.spotify.com/episode/{ID}', 'dal, album és lejátszási lista'),
    (f'https://open.spotify.com/show/{ID}', 'dal, album és lejátszási lista'),
])
def test_what_cannot_be_read_is_said_in_a_sentence(net, url, sentence):
    with pytest.raises(BlokiMusicError, match=sentence):
        Engine().fetch_info(url)


@pytest.mark.parametrize('kind', ['track', 'album', 'playlist'])
@pytest.mark.parametrize('entity', [{'type': 'track'}, {'name': 'Dal'}, {'title': '', 'artists': [], 'trackList': []}])
def test_a_changed_page_is_said_too(net, monkeypatch, kind, entity):
    monkeypatch.setattr(net, '_embed', lambda *a: entity)
    with pytest.raises(BlokiMusicError, match='megváltozott'):
        Engine().fetch_info(f'https://open.spotify.com/{kind}/{ID}')


def test_a_page_without_data_is_said_too(monkeypatch):
    monkeypatch.setattr(spotify._SpotifyBase, '_page', lambda ie, url, *a: ('<html><body>Hamarosan</body></html>', url))
    with pytest.raises(BlokiMusicError, match='megváltozott'):
        Engine().fetch_info(f'https://open.spotify.com/track/{ID}')


@pytest.mark.parametrize('page', [
    '<script>window.top.location = "https://open.spotify.com/track/{id}?si=x"</script>',
    '<script>var u = "https:\\/\\/open.spotify.com\\/track\\/{id}";</script>',
    '<a href="https://spotify.app.link/x?%24fallback_url=https%3A%2F%2Fopen.spotify.com%2Ftrack%2F{id}">',
])
def test_a_link_from_a_phone(net, monkeypatch, page):
    url = net.song('Dal', 'Előadó')
    monkeypatch.setattr(spotify.SpotifyShortIE, '_page', lambda ie, u, *a: (page.replace('{id}', url[-22:]), u))
    assert Engine().fetch_info('https://spotify.link/AbC').title == 'Dal'


# ---------------------------------------------------------------- US-67: the recording
def test_the_same_recording_is_chosen(net):
    net.recording('Dal (Live)', ['Előadó'], 200, vid='koncertfelv')
    net.recording('Dal', ['Más Valaki'], 200, vid='masvalaki00')
    net.recording('Dal', ['Előadó'], 254, vid='hosszabb000', album='Másik lemez')
    net.recording('Dal', ['Előadó'], 200, vid='szurke00000', grey=True)
    url = net.song('Dal', 'Előadó', 200.4, vid='ezazegy0000')
    Engine().fetch_info(url)
    assert net.opened[0] == ('ezazegy0000', 'gyors')
    assert net.searched == [('web_music', 'Előadó Dal')]


def test_the_censored_version_only_when_there_is_no_other(net):
    net.recording('Dal', ['Előadó'], 200, vid='cenzurazott')
    url = net.song('Dal', 'Előadó', explicit=True, youtube=False)
    net.recording('Dal', ['Előadó'], 200, vid='eredeti0000', explicit=True)
    Engine().fetch_info(url)
    assert net.opened[0][0] == 'eredeti0000'


def test_ordinary_videos_come_after_youtube_music(net):
    net.recording('Egészen más', ['Előadó'], 200)
    net.videos += [{'id': 'reakcio0000', 'title': 'Előadó - Dal REACTION', 'channel': 'Valaki', 'length': 200},
                   {'id': 'adasban0000', 'title': 'Előadó - Dal', 'channel': 'Előadó', 'length': 200,
                    'more': {'badges': [{'metadataBadgeRenderer': {'style': 'BADGE_STYLE_TYPE_LIVE_NOW', 'label': 'LIVE'}}]}},
                   {'id': 'klip0000000', 'title': 'Előadó - Dal (Official Video)', 'channel': 'ElőadóVEVO', 'length': 201}]
    Engine().fetch_info(net.song('Dal (feat. Vendég)', ['Előadó', 'Vendég'], youtube=False))
    assert net.opened[0][0] == 'klip0000000'
    assert net.searched == [('web_music', 'Előadó Dal'), ('web', 'Előadó Dal')]


@pytest.mark.parametrize('gone', ['_SECTIONS', '_music_reponsive_list_entry'])
def test_a_newer_engine_with_other_insides_still_finds_the_videos(net, monkeypatch, gone):
    """The engine can be newer than the program (US-42), and the search of the songs uses its insides."""
    if gone == '_SECTIONS':
        monkeypatch.delattr(YoutubeMusicSearchURLIE, gone)
    else:                                                    # yt-dlp corrects the spelling: ours is not called any more
        monkeypatch.delattr(SongSearchIE, gone)
    net.videos.append({'id': 'klip0000000', 'title': 'Előadó - Dal', 'channel': 'Előadó', 'length': 200})
    Engine().fetch_info(net.song('Dal', 'Előadó'))
    assert net.opened[0][0] == 'klip0000000'


def test_nothing_is_downloaded_instead_of_a_wrong_song(net, tmp_path):
    net.recording('Dal (Karaoke)', ['Előadó'], 200)
    url = net.song('Dal', 'Előadó', youtube=False)
    with pytest.raises(BlokiMusicError, match='nem találtunk biztosan ugyanolyan felvételt'):
        Engine().download(_req(url, tmp_path / 'ki'))
    assert net.opened == [] and _names(tmp_path / 'ki') == []


def test_unlinked_artists_are_read_too(net):
    net.recording('Dal', ['Ismeretlen Együttes'], 200, vid='nincslinkje', unlinked=True)
    ydl = open_ydl({'quiet': True}, Known())
    found = find(ydl, Song('Dal', ('Ismeretlen Együttes',), 200.0))
    assert found == Candidate('nincslinkje', 'Dal', ('Ismeretlen Együttes',), 200, 'Album', False, official=True)


def test_the_page_before_a_search_is_asked_for_once(monkeypatch):
    from yt_dlp.extractor.youtube._tab import YoutubeTabBaseInfoExtractor
    asked = []
    monkeypatch.setattr(YoutubeTabBaseInfoExtractor, '_download_ytcfg', lambda ie, client, vid: asked.append(client) or {})
    monkeypatch.setattr(YoutubeTabBaseInfoExtractor, '_extract_response', lambda ie, **kw: {})
    ydl = open_ydl({'quiet': True}, Known())
    for _ in range(3):
        assert find(ydl, Song('Dal', ('Előadó',), 200.0)) is None
    assert asked.count('web_music') == 1


# ---------------------------------------------------------------- US-68: albums and playlists
def _album(net, count=4):
    links = [net.song(f'Dal {n}', ['Előadó', 'Vendég'] if n == 2 else 'Előadó', 180 + n, 'Lemez', number=n)
             for n in range(1, count + 1)]
    return net.list('album', 'Lemez', links, by='Előadó', date='2004-05-06')


def test_an_album(net, tmp_path):
    url, eng, out = _album(net), Engine(), tmp_path / 'ki'
    info = eng.fetch_info(url)
    assert (info.title, info.uploader, info.entry_count, info.missing) == ('Lemez', 'Előadó', 4, 0)
    assert (info.site, info.sound_from, info.is_playlist, info.has_video) == ('Spotify', 'YouTube', True, False)
    assert [(e.title, e.uploader, e.duration) for e in info.entries][:2] == [('Dal 1', 'Előadó', 181), ('Dal 2', 'Előadó, Vendég', 182)]
    assert suggested_tags(info) == {'album': 'Lemez'} and net.searched == []               # the songs are looked for later
    result = eng.download(_req(url, out, playlist=True))
    assert _names(out) == [f'Lemez/0{n} - Dal {n}.m4a' for n in range(1, 5)] and not result.failed
    tags = _tags(out / 'Lemez' / '02 - Dal 2.m4a')
    assert (tags['©ART'], tags['aART'], tags['©alb'], tags['©day']) == ('Előadó, Vendég', 'Előadó', 'Lemez', '2004')
    assert MP4(out / 'Lemez' / '02 - Dal 2.m4a').tags['trkn'][0][0] == 2 and tags['cover']
    assert [p for p in net.asked if '/track/' in p] == []                                  # the album's page told everything


def test_a_playlist(net, tmp_path):
    one = net.song('Első', 'Egyik', album='Egyik lemeze', year='1999-01-01', number=9)
    two = net.song('Második', 'Másik', album='Másik lemeze', year='2020-02-02', number=1)
    url = net.list('playlist', 'Kedvencek', [one, 'E' * 22, two], total=3)
    eng, out = Engine(), tmp_path / 'ki'
    info = eng.fetch_info(url)
    assert [(e.index, e.title) for e in info.entries] == [(1, 'Első'), (2, 'Második')]     # a podcast is not a song
    assert info.missing == 0 and suggested_tags(info) == {'album': ''}                     # not the album of its songs
    assert not eng.download(_req(url, out, playlist=True)).failed
    assert _names(out) == ['Kedvencek/01 - Első.m4a', 'Kedvencek/02 - Második.m4a']
    tags = _tags(out / 'Kedvencek' / '01 - Első.m4a')
    assert (tags['©alb'], tags['©day'], tags['©ART']) == ('Egyik lemeze', '1999', 'Egyik')
    assert MP4(out / 'Kedvencek' / '01 - Első.m4a').tags['trkn'][0][0] == 9


def test_the_songs_spotify_does_not_show_are_counted(net):
    links = [net.song(f'Dal {n}', 'Előadó') for n in range(5)]
    assert Engine().fetch_info(net.list('playlist', 'Hosszú', links, total=230)).missing == 225
    assert Engine().fetch_info(net.list('album', 'Nagylemez', links, total=6, date='2001-01-01')).missing == 1


def test_only_the_chosen_songs(net, tmp_path):
    url = _album(net)
    Engine().download(_req(url, tmp_path / 'ki', playlist=True, playlist_items=[2, 4]))
    assert _names(tmp_path / 'ki') == ['Lemez/02 - Dal 2.m4a', 'Lemez/04 - Dal 4.m4a']
    assert sorted(q for _, q in net.searched) == ['Előadó Dal 2', 'Előadó Dal 4']


def test_an_artists_popular_songs(net):
    links = [net.song(f'Sláger {n}', 'Előadó') for n in range(3)]
    info = Engine().fetch_info(net.list('artist', 'Előadó', links, by='Top tracks'))
    assert info.title == 'Előadó – legnépszerűbb dalok' and info.entry_count == 3 and not info.uploader


def test_a_song_without_a_recording_is_left_out_of_the_list(net, tmp_path):
    links = [net.song('Megvan', 'Előadó'), net.song('Sehol', 'Ismeretlen', youtube=False), net.song('Ez is', 'Előadó')]
    result = Engine().download(_req(net.list('playlist', 'Lista', links), tmp_path / 'ki', playlist=True))
    assert len(result.files) == 2 and [(x.title, x.index) for x in result.failed] == [('Ismeretlen – Sehol', 2)]
    assert 'nem találtunk biztosan' in result.failed[0].why
    assert result.failed[0].url == links[1].split('#')[0]              # the song's own page, without what the program put behind it


def test_the_names_hold_every_sign(net, tmp_path):
    """What a list tells of a song travels inside its link."""
    title = 'Őrült & "jó" #1 100% | ez/az? (feat. Ü)'
    url = net.list('playlist', 'L', [net.song(title, ['A+B', 'C & D'])])
    files = Engine().download(_req(url, tmp_path / 'ki', playlist=True)).files
    assert (_tags(files[0])['©nam'], _tags(files[0])['©ART']) == (title, 'A+B, C & D')


# ---------------------------------------------------------------- the quick lookup, pause, continue
def test_the_sound_is_looked_up_in_the_quick_way(net, tmp_path):
    url = net.song('Dal', 'Előadó', vid='lassu000000')
    net.quick_fails.add('lassu000000')
    assert QuickLookup().wanted(url) and not QuickLookup().wanted(url, 'firefox')
    assert Engine().download(_req(url, tmp_path / 'ki')).files
    assert net.opened == [('lassu000000', 'gyors'), ('lassu000000', 'teljes')]
    assert len(net.searched) == 1                                                          # not looked for again


def test_asking_again_gives_the_same_recording(net, tmp_path):
    url = net.song('Dal', 'Előadó', vid='elsonek0000')
    eng = Engine()
    eng.fetch_info(url)
    net.music.insert(0, dict(net.music[0], id='masodiknak0'))                              # YouTube's order has changed
    eng._infos.clear()
    eng.download(_req(url, tmp_path / 'ki'))
    assert {v for v, _ in net.opened} == {'elsonek0000'}


def test_a_song_goes_on_after_a_pause(net, tmp_path):
    url, eng, out = net.song('Dal', 'Előadó'), Engine(), tmp_path / 'ki'
    job, seen = Job(), []

    def stop(p):
        seen.append(p.status)
        if p.status is Status.DOWNLOADING and not job.pause.is_set() and len(seen) < 3:
            job.pause.set()
    with pytest.raises(DownloadPaused):
        eng.download(_req(url, out), stop, job=job)
    job.pause.clear()
    assert eng.download(_req(url, out), job=job).files and _names(out) == ['Dal.m4a']


def test_the_half_file_of_another_recording_is_not_continued(net, tmp_path):
    """After a restart the search may find another one. Each recording has its own folder."""
    url, out, job = net.song('Dal', 'Előadó', vid='regi0000000'), tmp_path / 'ki', Job()
    folders = []

    def stop(p):
        if p.status is Status.DOWNLOADING:
            job.pause.set()
    with pytest.raises(DownloadPaused):
        Engine().download(_req(url, out), stop, job=job)
    for d, names, _ in os.walk(job.open_folder(str(out))):
        folders += names
    assert 'regi0000000' in folders
    net.music[0]['id'], job.info = 'uj000000000', None
    job.pause.clear()
    assert Engine().download(_req(url, out), job=job).files
    assert ('uj000000000', 'gyors') in net.opened and _names(out) == ['Dal.m4a']


def test_two_downloads_at_once_agree(net):
    known, go, got = Known(), threading.Barrier(2), []

    def work(n):
        go.wait()
        got.append(known.keep('x', {'id': n, 'thumbnails': [{'url': 'a'}]}))
    threads = [threading.Thread(target=work, args=(n,)) for n in range(2)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert got[0] == got[1] == known.get('x')
    got[0]['thumbnails'][0]['id'] = '0'                                                    # yt-dlp does this
    assert known.get('x')['thumbnails'] == [{'url': 'a'}]


def test_what_is_known_does_not_grow_for_ever():
    known = Known()
    for n in range(Known.KEEP + 10):
        known.keep(str(n), {'n': n})
    assert len(known._songs) == Known.KEEP and known.get('5') is None and known.get(str(Known.KEEP + 9)) == {'n': Known.KEEP + 9}


def test_the_analysis_of_a_long_list_is_small_and_plain(net):
    """It is kept in memory, and the saved queue writes it to the disk."""
    links = [net.song(f'Dal {n}', 'Előadó', youtube=False) for n in range(100)]
    eng = Engine()
    t0 = time.monotonic()
    eng.fetch_info(net.list('playlist', 'Száz', links))
    info = next(iter(eng._infos.values()))[1]
    assert time.monotonic() - t0 < 3 and len(json.dumps(info)) < 150_000 and len(info['entries']) == 100
    assert {e['_type'] for e in info['entries']} == {'url'}
