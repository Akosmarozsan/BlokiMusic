"""Sprint 15: what the trial on the owner's PC found in the data of single sites (US-48, US-50)."""
import os

import pytest
from yt_dlp.extractor.soundcloud import SoundcloudSetIE
from yt_dlp.utils import ExtractorError

from blokimusic.core.engine import Engine
from blokimusic.core.info import parse_info, tags_from_info
from blokimusic.core.models import AudioSource, DownloadRequest, DownloadResult, Mode, Progress, Status
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.sites import site_name
from blokimusic.core.tagger import read_tags

SET = 'https://soundcloud.com/ncs/sets/lista'


@pytest.fixture
def soundcloud(monkeypatch):
    """SoundCloud's own answers: only the first songs of a list come with their names."""
    names = {i: {'id': i, 'title': f'Előadó - {i}. dal', 'duration': 61000 + i, 'user': {'username': 'NCS'}} for i in range(1, 121)}
    del names[7]                                             # taken down: the site says nothing about it
    asked = []

    def call(self, url, video_id, *args, query=None, fatal=True, **kw):
        if '/resolve' in url:
            tracks = [names[1] | {'permalink_url': 'https://soundcloud.com/ncs/egy'}, *({'id': i} for i in range(2, 121))]
            return {'id': 99, 'title': 'Lista', 'user': {'username': 'NCS'}, 'tracks': tracks}
        asked.append(query)
        if soundcloud_down:
            raise ExtractorError('HTTP Error 429: Too Many Requests')
        return [names[i] for i in map(int, query['ids'].split(',')) if i in names]
    soundcloud_down = []
    monkeypatch.setattr(SoundcloudSetIE, '_call_api', call)
    monkeypatch.setattr(SoundcloudSetIE, '_initialize_pre_login', lambda self: None)
    return asked, soundcloud_down


def test_a_soundcloud_list_shows_the_names_of_the_songs(soundcloud):
    asked, _ = soundcloud
    media = Engine().fetch_info(SET)
    assert [e.title for e in media.entries[:3]] == ['Előadó - 1. dal', 'Előadó - 2. dal', 'Előadó - 3. dal']
    assert media.entries[119].title == 'Előadó - 120. dal' and media.entries[1].duration == 61
    assert media.entries[1].uploader == 'NCS'
    assert media.entries[6].title == '7. elem'               # no name: its place in the list says more than '7'
    assert len(media.entries) == 120 and len(asked) == 3     # 50 at a time, not one by one


def test_a_soundcloud_list_works_without_the_names_too(soundcloud):
    asked, down = soundcloud
    down.append(True)
    media = Engine().fetch_info(SET)
    assert [e.title for e in media.entries[:2]] == ['1. elem', '2. elem'] and len(asked) == 1


def test_a_private_soundcloud_list_is_asked_with_its_key(soundcloud):
    asked, _ = soundcloud
    Engine().fetch_info(SET + '/s-TITOK')
    assert asked and all(q.get('playlistSecretToken') == 's-TITOK' and q['playlistId'] == '99' for q in asked)


# ---- an address is no artist ----------------------------------------------------------------------------
@pytest.mark.parametrize('info, artist', [
    ({'title': 'Teszt', 'uploader': 'valaki.nev@example.com'}, ''),
    ({'title': 'Teszt', 'uploader': 'valaki@example.com', 'creator': 'Zenekar'}, 'Zenekar'),
    ({'title': 'Teszt', 'uploader': '@valaki'}, '@valaki'),
    ({'title': 'Teszt', 'uploader': 'Zene @ Pince'}, 'Zene @ Pince'),
])
def test_an_email_address_is_not_the_artist(info, artist):
    assert tags_from_info(info)['artist'] == tags_from_info(info)['album_artist'] == artist
    assert parse_info(info, 'u').uploader == artist


# ---- the only media of a page is not 'number 1' ----------------------------------------------------------
@pytest.fixture
def pages(server, media_root):
    page = '<!doctype html><html><head><title>{0}</title><meta property="og:title" content="{0}"></head><body>{1}</body></html>'
    for name, title, media in (
            ('egy', 'Egy Oldal - Dal', '<audio src="/song.m4a"></audio>'),
            ('ketto', 'Két Dal', '<audio src="/song.m4a"></audio><audio src="/song.m4a?2"></audio>'),
            ('film', 'Egy film', '<video src="/clip.mp4"></video>')):
        with open(os.path.join(media_root, name + '.html'), 'w', encoding='utf-8') as f:
            f.write(page.format(title, media))
    return server


def test_the_only_song_of_a_page_has_no_number_in_its_title(pages, tmp_path):
    engine, url = Engine(), f'{pages}/egy.html'
    assert engine.fetch_info(url).title == 'Egy Oldal - Dal'
    req = DownloadRequest(url=url, output_dir=str(tmp_path), mode=Mode.AUDIO, audio_format='m4a')
    for e in (engine, Engine()):                             # with the analysis of the info card, and without it
        path = e.download(req).files[0]
        assert read_tags(path)[0]['title'] == 'Dal' and '(1)' not in os.path.basename(path)
        os.remove(path)


def test_the_songs_of_a_page_keep_their_numbers(pages):
    assert [e.title for e in Engine().fetch_info(f'{pages}/ketto.html').entries] == ['Két Dal (1)', 'Két Dal (2)']


# ---- a video whose kind the site does not tell ------------------------------------------------------------
@pytest.mark.parametrize('formats, video', [
    ([{'ext': 'mp4'}], True),
    ([{'ext': 'mp3'}], False),
    ([{'ext': 'mp4', 'vcodec': 'none'}], False),
    ([{'ext': 'm4a'}, {'ext': 'mp4', 'vcodec': 'h264'}], True),
])
def test_what_counts_as_a_video(formats, video):
    assert parse_info({'title': 'x', 'formats': formats}, 'u').has_video is video


def test_a_video_in_a_page_is_a_video(pages):
    assert Engine().fetch_info(f'{pages}/film.html').has_video
    assert not Engine().fetch_info(f'{pages}/egy.html').has_video


# ---- names of the sites ----------------------------------------------------------------------------------
@pytest.mark.parametrize('key, name', [
    ('Soundcloud', 'SoundCloud'), ('SoundcloudSet', 'SoundCloud'), ('YoutubeTab', 'YouTube'), ('BandcampAlbum', 'Bandcamp'),
    ('TwitchVod', 'Twitch'), ('TwitchClips', 'Twitch'), ('HTML5MediaEmbed', 'Weboldal'), ('Generic', 'Weboldal'), ('', 'Weboldal'),
    ('ArchiveOrg', 'archive.org'), ('Rumble', 'Rumble'),
])
def test_site_names(key, name):
    assert site_name(key) == name


# ---- the bitrate in the queue -----------------------------------------------------------------------------
def test_the_queue_knows_the_sound_from_the_analysis():
    """SoundCloud's AAC goes into the M4A as it is: the row said 320 kbps until the download began."""
    class Fake:
        def download(self, req, progress, cancel, job=None):
            progress(Progress(Status.DOWNLOADING, 10.0))
            return DownloadResult([], 'x')
    q, sound = DownloadQueue(Fake()), AudioSource('aac', 160)
    task = q.add(DownloadRequest('u', 'd', mode=Mode.AUDIO, audio_format='m4a'), 'x', source=sound)
    assert task.source == sound and q.wait(10) and task.source == sound
