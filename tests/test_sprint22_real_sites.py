"""Sprint 22: what a trial with real sites found (2026-12-30)."""
import copy
import os
import shutil
import time

import pytest
from conftest import FF, ffprobe, run
from range_server import RangeServer, write_feed
from yt_dlp import YoutubeDL
from yt_dlp.extractor.youtube import YoutubeTabIE
from yt_dlp.utils import DownloadError, ExtractorError

from blokimusic.core.engine import Engine
from blokimusic.core.errors import friendly_error
from blokimusic.core.info import parse_info, tags_from_info
from blokimusic.core.job import PREVIEW, DownloadPaused, Job
from blokimusic.core.lists import KnownLists
from blokimusic.core.models import DownloadRequest, Mode, Status
from blokimusic.core.queue import Task
from blokimusic.core.saved_queue import SavedQueue
from blokimusic.core.settings import Settings
from blokimusic.core.sites import TidyPP
from blokimusic.core.tagger import read_tags
from blokimusic.core.youtube import channel_videos

needs_ffmpeg = pytest.mark.skipif(not FF, reason='ffmpeg missing')


def _until(cond, timeout=10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def _names(files) -> list[str]:
    return sorted(os.path.basename(f) for f in files)


# ---------------------------------------------------------------- US-74: the saved queue
@needs_ffmpeg
def test_starting_an_item_does_not_change_the_list_that_is_being_saved(server, tmp_path):
    """Instagram and archive.org give lists of ready items, without links to pages of their own."""
    info = {'_type': 'playlist', 'id': 'p', 'title': 'Lista', 'extractor_key': 'Instagram', 'extractor': 'Instagram', 'webpage_url': server,
            'entries': [{'id': str(n), 'title': f'{n}. kép', 'url': f'{server}/clip.mp4', 'ext': 'mp4'} for n in (1, 2)]}
    before = copy.deepcopy(info)
    eng = Engine()
    eng._analyse = lambda *a, **k: info
    res = eng.download(DownloadRequest(url=server, output_dir=str(tmp_path), playlist=True))
    assert len(res.files) == 2 and info == before


def test_the_queue_is_saved_again_when_something_changed_while_it_was_written(tmp_path, monkeypatch):
    monkeypatch.setattr(SavedQueue, 'EVERY', 0.05)

    class Changing(dict):
        """Gets a new key in the middle of the first writing, as json saw it on a real PC."""
        def items(self):
            for n, pair in enumerate(super().items()):
                if n == 1:
                    self.setdefault('epoch', 1)
                yield pair
    first, second = (Task(DownloadRequest(url=f'https://x.test/{n}', output_dir=str(tmp_path)), f'{n}. letöltés') for n in (1, 2))
    first.job.info = {'_type': 'playlist', 'id': 'p', 'entries': [Changing(id='a', title='A', url='https://x.test/a.mp4')]}
    path, tasks = str(tmp_path / 'be' / 'queue.json'), [first]
    saved = SavedQueue(path)
    saved.follow(lambda: tasks)
    assert _until(lambda: os.path.exists(path))
    tasks.append(second)
    saved.changed()
    assert _until(lambda: '2. letöltés' in open(path, encoding='utf-8').read())
    saved.close()
    again = SavedQueue(path)
    assert [t.title for t in again.load()] == ['1. letöltés', '2. letöltés']
    again.close()


# ---------------------------------------------------------------- US-75: a bad cover does not cost the download
@pytest.fixture(scope='module')
def covers(media_root):
    """What sites really give as a picture; the name is what the address says, the inside is something else."""
    jpg = os.path.join(media_root, 'cover.jpg')
    shutil.copy(jpg, os.path.join(media_root, '1.4.1.3'))                          # Videa
    run([FF, '-y', '-i', jpg, '-vf', 'scale=1:1', '-f', 'gif', os.path.join(media_root, 'pont.jpg')])        # Netflix
    run([FF, '-y', '-i', jpg, '-f', 'gif', os.path.join(media_root, 'gif.jpg')])
    run([FF, '-y', '-i', jpg, os.path.join(media_root, 'kep.png')])
    run([FF, '-y', '-i', jpg, '-f', 'webp', os.path.join(media_root, 'webp.jpg')])
    with open(os.path.join(media_root, 'hiba.jpg'), 'w') as f:
        f.write('<html>Nincs ilyen kép</html>')
    open(os.path.join(media_root, 'ures.jpg'), 'w').close()
    return media_root


def _with_cover(server, name: str) -> Job:
    job = Job()
    job.info = {'_type': 'video', 'id': 'v', 'title': 'Cím', 'extractor': 'videa', 'extractor_key': 'Videa', 'webpage_url': f'{server}/v',
                'thumbnail': f'{server}/{name}', 'formats': [{'format_id': '240p', 'url': f'{server}/clip.mp4', 'ext': 'mp4', 'height': 240}]}
    return job


GOOD, BAD = ['1.4.1.3', 'gif.jpg', 'kep.png', 'webp.jpg', 'cover.jpg'], ['pont.jpg', 'hiba.jpg', 'ures.jpg', 'nincs.jpg']


@needs_ffmpeg
@pytest.mark.parametrize('name', GOOD + BAD)
@pytest.mark.parametrize('fmt', ['mp4', 'mkv', 'mov'])
def test_a_video_is_ready_whatever_its_cover_is(server, covers, tmp_path, name, fmt):
    req = DownloadRequest(url=f'{server}/v', output_dir=str(tmp_path), video_format=fmt)
    res = Engine().download(req, job=_with_cover(server, name))
    assert _names(res.files) == [f'Cím.{fmt}'] == os.listdir(tmp_path)
    streams = ffprobe(res.files[0])['streams']
    assert any(s['codec_name'] == 'mjpeg' for s in streams) is (name in GOOD)
    assert {'h264', 'aac'} <= {s['codec_name'] for s in streams}


@needs_ffmpeg
@pytest.mark.parametrize('name', GOOD + BAD)
def test_a_song_is_ready_whatever_its_cover_is(server, covers, tmp_path, name):
    req = DownloadRequest(url=f'{server}/v', output_dir=str(tmp_path), mode=Mode.AUDIO, audio_format='mp3')
    res = Engine().download(req, job=_with_cover(server, name))
    assert _names(res.files) == ['Cím.mp3'] == os.listdir(tmp_path)
    assert bool(read_tags(res.files[0])[1]) is (name in GOOD)


# ---------------------------------------------------------------- US-76: a YouTube channel
CHANNEL = 'https://www.youtube.com/@Bloki'


@pytest.fixture
def channel(server, monkeypatch):
    """Answers as yt-dlp does: a channel's own link gives a list of its tabs, each of them a list."""
    tabs = {'videos': ['v1', 'v2', 'v3'], 'streams': ['e1'], 'shorts': ['r1', 'r2']}
    asked = []

    def extract(self, url):
        asked.append(url)
        tab = url.rpartition('/')[2]

        def one(tab):
            return self.playlist_result([{'_type': 'url', 'url': f'{server}/clip.mp4#{v}', 'id': v, 'title': f'Videó {v}'} for v in tabs[tab]],
                                        'UCbloki', f'Bloki - {tab}', webpage_url=f'{CHANNEL}/{tab}',
                                        extractor='youtube:tab', extractor_key='YoutubeTab')
        if tab in ('videos', 'streams', 'shorts'):
            if tab not in tabs:
                raise ExtractorError(f'This channel does not have a {tab} tab', expected=True)
            return one(tab)
        lists = [one(t) for t in tabs]
        return lists[0] if len(lists) == 1 else self.playlist_result(lists, 'UCbloki', 'Bloki')
    monkeypatch.setattr(YoutubeTabIE, '_real_extract', extract)
    extract.tabs, extract.asked = tabs, asked
    return extract


def test_the_link_of_a_channel_lists_its_videos(channel):
    info = Engine().fetch_info(CHANNEL)
    assert [e.title for e in info.entries] == ['Videó v1', 'Videó v2', 'Videó v3'] and info.entry_count == 3
    assert info.list_key == Engine().fetch_info(f'{CHANNEL}/videos').list_key
    assert channel.asked == [f'{CHANNEL}/videos'] * 2


@pytest.mark.parametrize('tabs, found', [(['shorts'], ['r1', 'r2']), (['streams', 'shorts'], ['e1', 'r1', 'r2'])])
def test_a_channel_without_videos_lists_what_it_has(channel, tabs, found):
    for tab in {'videos', 'streams', 'shorts'} - set(tabs):
        del channel.tabs[tab]
    info = Engine().fetch_info(CHANNEL)
    assert [e.key for e in info.entries] == found and [e.index for e in info.entries] == list(range(1, len(found) + 1))
    assert info.entry_count == len(found)


@needs_ffmpeg
def test_picked_videos_of_a_channel_arrive_and_the_new_ones_later(channel, tmp_path):
    lists, eng = KnownLists(str(tmp_path / 'lists.json')), Engine()
    req = DownloadRequest(url=CHANNEL, output_dir=str(tmp_path / 'ki'), playlist=True, playlist_items=[3], embed_thumbnail=False)
    res = eng.download(req)                                  # nothing is known of it yet, as after a restart
    assert _names(res.files) == ['03 - clip.mp4']
    lists.remember(res.seen, req)
    channel.tabs['videos'].insert(0, 'v4')
    info, new = lists.look(lists.all()[0], Engine().fetch_info, Settings())
    assert [e.key for e in info.entries if e.index in new.playlist_items] == ['v4', 'v1', 'v2']


@pytest.mark.parametrize('url, videos', [
    ('https://www.youtube.com/@Bloki', 'https://www.youtube.com/@Bloki/videos'),
    ('youtube.com/@Bloki/?si=abc', 'youtube.com/@Bloki/videos'),
    ('https://m.youtube.com/channel/UC123/featured', 'https://m.youtube.com/channel/UC123/videos'),
    ('https://www.youtube.com/c/Bloki', 'https://www.youtube.com/c/Bloki/videos'),
    ('https://www.youtube.com/user/Bloki#x', 'https://www.youtube.com/user/Bloki/videos'),
    ('https://www.youtube.com/@Bloki/shorts', None), ('https://www.youtube.com/watch?v=dQw4w9WgXcQ', None),
    ('https://www.youtube.com/@Bloki/search?query=dal', None), ('https://www.youtube.com/playlist?list=PL1', None),
    ('https://youtu.be/dQw4w9WgXcQ', None), ('https://example.com/youtube.com/@Bloki', None)])
def test_which_links_are_a_whole_channel(url, videos):
    assert channel_videos(url) == videos


# ---------------------------------------------------------------- US-77: the tags
@pytest.mark.parametrize('info, artist, title', [
    ({'title': '1 Laying Plans - 2 Waging War', 'creators': ['Sun Tzu'], 'uploader': 'valaki@example.com'}, 'Sun Tzu', '1 Laying Plans - 2 Waging War'),
    ({'title': 'Sun Tzu - Laying Plans', 'creators': ['Sun Tzu']}, 'Sun Tzu', 'Laying Plans'),
    ({'title': 'Dal', 'creators': ['Első', 'Második']}, 'Első, Második', 'Dal'),
    ({'title': 'Előadó - Dal', 'creators': ['valaki@example.com'], 'uploader': 'Csatorna'}, 'Előadó', 'Dal'),
    ({'title': 'Előadó - Dal', 'uploader': 'Csatorna'}, 'Előadó', 'Dal')])
def test_the_artist_is_the_one_the_site_names(info, artist, title):
    tags = tags_from_info(info)
    assert (tags['artist'], tags['title']) == (artist, title) and tags['album_artist'] == artist


@pytest.mark.parametrize('track, title', [
    ('original sound - NASA', 'Egy történelmi nap'), ('Original Sound', 'Egy történelmi nap'), ('Original Soundtrack', 'Original Soundtrack'),
    ('watching the stars', 'watching the stars')])
def test_the_title_is_not_the_name_tiktok_gives_to_every_sound(track, title):
    info = {'extractor_key': 'TikTok', 'title': 'Egy történelmi nap', 'track': track, 'artists': ['NASA'], 'uploader': 'nasa'}
    with YoutubeDL({'quiet': True}) as ydl:
        _, info = TidyPP(ydl).run(info)
    assert tags_from_info(info)['title'] == title and tags_from_info(info)['artist'] == 'NASA'


@pytest.fixture(scope='module')
def own_tags(media_root):
    song = os.path.join(media_root, 'song.m4a')
    run([FF, '-y', '-i', song, '-metadata', 'title=Dal - Élőben (HD)', '-metadata', 'artist=Zenekar', '-metadata', 'album=Lemez',
         '-metadata', 'track=3', '-metadata', 'date=2006', '-metadata', 'comment=teszt', os.path.join(media_root, 'sajat.mp3')])
    run([FF, '-y', '-i', song, '-map_metadata', '-1', '-id3v2_version', '0', '-write_xing', '0', os.path.join(media_root, 'csupasz.mp3')])
    return media_root


@needs_ffmpeg
@pytest.mark.parametrize('fmt', ['mp3', 'm4a', 'flac', 'opus', 'ogg', 'wav'])
def test_a_file_linked_directly_keeps_its_own_tags(server, own_tags, tmp_path, fmt):
    url = f'{server}/sajat.mp3'
    res = Engine().download(DownloadRequest(url=url, output_dir=str(tmp_path), mode=Mode.AUDIO, audio_format=fmt, tag_overrides={'album': 'Átírt'}))
    tags = read_tags(res.files[0])[0]
    assert {k: tags.get(k) for k in ('title', 'artist', 'album_artist', 'album', 'track', 'year', 'comment')} == {
        'title': 'Dal - Élőben (HD)', 'artist': 'Zenekar', 'album_artist': 'Zenekar', 'album': 'Átírt', 'track': '3', 'year': '2006', 'comment': url}


@needs_ffmpeg
@pytest.mark.parametrize('fmt', ['mp3', 'wav'])
def test_a_file_without_tags_is_named_after_its_link(server, own_tags, tmp_path, fmt):
    res = Engine().download(DownloadRequest(url=f'{server}/csupasz.mp3', output_dir=str(tmp_path), mode=Mode.AUDIO, audio_format=fmt))
    assert read_tags(res.files[0])[0]['title'] == 'csupasz'


@needs_ffmpeg
def test_a_podcast_is_named_as_in_its_feed(server, own_tags, tmp_path):
    feed = write_feed(own_tags, server, [('A 12. adás', 'sajat.mp3')])
    res = Engine().download(DownloadRequest(url=feed, output_dir=str(tmp_path), mode=Mode.AUDIO, audio_format='mp3', playlist=True))
    tags = read_tags(res.files[0])[0]
    assert tags['title'] == 'A 12. adás' and tags['album'] == 'Teszt Lista'


# ---------------------------------------------------------------- US-79: one way from 0 to 100%
@pytest.fixture(scope='module')
def apart(tmp_path_factory):
    """Picture and sound in two files, as most big sites have them, and slow enough to be watched."""
    root = tmp_path_factory.mktemp('kulon')
    run([FF, '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=25', '-t', '4', '-c:v', 'libx264', '-b:v', '1200k', '-pix_fmt', 'yuv420p',
         str(root / 'kep.mp4')])
    run([FF, '-f', 'lavfi', '-i', 'anoisesrc=r=44100', '-t', '4', '-c:a', 'aac', '-b:a', '192k', str(root / 'hang.m4a')])
    site = RangeServer(root, rate=500_000)
    yield site
    site.close()


def _apart(site, known: bool) -> Job:
    kinds = ({'format_id': 'kep', 'ext': 'mp4', 'vcodec': 'avc1', 'acodec': 'none', 'height': 360, 'width': 640},
             {'format_id': 'hang', 'ext': 'm4a', 'vcodec': 'none', 'acodec': 'mp4a.40.2'})
    formats = [k | {'url': f'{site.url}/{name}'} | ({'filesize': os.path.getsize(os.path.join(site.root, name))} if known else {})
               for k, name in zip(kinds, ('kep.mp4', 'hang.m4a'))]
    job = Job()
    job.info = {'id': 'x', 'title': 'Külön', 'webpage_url': site.url, 'extractor': 'x', 'extractor_key': 'X', 'formats': formats}
    return job


def _watched(job, site, out, seen, stop=lambda p: None):
    def show(p):
        seen.append((p.status, p.percent))
        stop(p)
    return Engine().download(DownloadRequest(url=site.url, output_dir=str(out)), show, job=job)


@needs_ffmpeg
@pytest.mark.parametrize('known', [True, False])
def test_the_percentage_goes_from_0_to_100_once(apart, tmp_path, known):
    seen, asked = [], len(apart.log)
    res = _watched(_apart(apart, known), apart, tmp_path, seen)
    assert {s['codec_type'] for s in ffprobe(res.files[0])['streams']} >= {'video', 'audio'}
    assert [path for path, _ in apart.log[asked:]] == ['/kep.mp4', '/hang.m4a']
    percents = [p for _, p in seen]
    assert percents == sorted(percents) and percents[0] < 20 and percents[-1] == 100
    loading = [s is Status.DOWNLOADING for s, _ in seen]
    assert loading == sorted(loading, reverse=True)              # nothing says "processing" between the two
    picture, sound = (os.path.getsize(os.path.join(apart.root, n)) for n in ('kep.mp4', 'hang.m4a'))
    share = 100 * picture / (picture + sound) if known else 90
    assert len({p for p in percents if share < p < 100}) > 3     # the sound moves it too


@needs_ffmpeg
def test_the_percentage_does_not_step_back_when_the_sound_goes_on_after_a_pause(apart, tmp_path):
    job, first, then = _apart(apart, True), [], []

    def stop(p):
        if p.status is Status.DOWNLOADING and p.percent > 88:
            job.pause.set()
    with pytest.raises(DownloadPaused):
        _watched(job, apart, tmp_path, first, stop)
    job.pause.clear()
    _watched(job, apart, tmp_path, then)
    percents = [p for s, p in first + then if s is not Status.PAUSED]
    assert percents == sorted(percents) and then[0][1] < 100


# ---------------------------------------------------------------- US-80: two errors that were "unknown"
@pytest.mark.parametrize('raw, start', [
    ('ERROR: [TikTok] 7139980461132074283: Your IP address is blocked from accessing this post', 'Az oldal nem engedi megnyitni ezt a tartalmat'),
    ('ERROR: There are no entries', 'Ezen a linken nem találtam'),
])
def test_the_reason_is_told(raw, start):
    assert friendly_error(DownloadError(raw)).startswith(start)


# ---------------------------------------------------------------- US-78: SoundCloud gives a sample of some songs only
def _song_of(server, n: int, *formats: str) -> dict:
    return {'id': str(n), 'title': f'{n}. dal', 'webpage_url': f'{server}/{n}', 'extractor': 'soundcloud', 'extractor_key': 'Soundcloud',
            'formats': [{'format_id': f, 'url': f'{server}/song.m4a', 'ext': 'm4a', 'acodec': 'mp4a.40.2', 'vcodec': 'none',
                         'preference': -10 if f.endswith('_preview') else None} for f in formats]}


@pytest.mark.parametrize('formats, preview', [
    (['http_mp3_1_0_preview', 'hls_opus_0_0_preview'], True), (['http_mp3_1_0'], False),
    (['http_mp3_1_0_preview', 'http_aac_160k'], False), ([], False)])
def test_the_analysis_knows_that_only_a_sample_is_on_offer(formats, preview):
    assert parse_info(_song_of('https://x.test', 1, *formats), 'https://x.test').preview is preview


@needs_ffmpeg
def test_a_sample_is_not_a_whole_song(server, tmp_path):
    def get(*formats):
        job = Job()
        job.info = _song_of(server, 1, *formats)
        return Engine().download(DownloadRequest(url=server, output_dir=str(tmp_path), mode=Mode.AUDIO), job=job)
    res = get('http_mp3_1_0_preview')
    assert len(res.files) == 1 and res.incomplete == [('1. dal', PREVIEW)]
    assert get('http_mp3_1_0_preview', 'http_aac_160k').incomplete == []


@needs_ffmpeg
def test_the_samples_of_a_list_are_told(server, tmp_path):
    eng = Engine()
    eng._analyse = lambda *a, **k: {
        '_type': 'playlist', 'id': 'p', 'title': 'Lista', 'extractor_key': 'SoundcloudSet', 'extractor': 'soundcloud:set',
        'webpage_url': server, 'entries': [_song_of(server, 1, 'http_aac_160k'), _song_of(server, 2, 'http_aac_160k_preview')]}
    res = eng.download(DownloadRequest(url=server, output_dir=str(tmp_path), mode=Mode.AUDIO, playlist=True))
    assert len(res.files) == 2 and res.incomplete == [('2. dal', PREVIEW)]
