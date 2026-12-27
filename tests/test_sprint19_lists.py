"""US-71: only the new items of a playlist. What is remembered of a downloaded list, and what counts as new."""
import json
import os
import shutil
import threading

import pytest
from range_server import RangeServer, write_feed
from test_sprint18_spotify import net  # noqa: F401 (a fixture)

from blokimusic.core.engine import Engine
from blokimusic.core.errors import BlokiMusicError
from blokimusic.core.info import parse_info
from blokimusic.core.lists import KnownLists, request_for
from blokimusic.core.models import DownloadRequest, ListSeen, Mode, Status
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.saved_queue import SavedQueue
from blokimusic.core.settings import Settings

URL = 'https://www.youtube.com/playlist?list=PLnyar'
NO_TIME = json.dumps([{'key': 'YoutubeTab:PLnyar', 'have': [], 'passed': [], 'time': 'tegnap', 'request': {
    'url': URL, 'output_dir': 'D:', 'mode': 'audio', 'video_format': 'mp4', 'audio_format': 'mp3'}}])


def _info(*ids, key='PLnyar', url=URL):
    return parse_info({'_type': 'playlist', 'extractor_key': 'YoutubeTab', 'id': key, 'title': 'Nyári válogatás', 'entries': [
        i and {'_type': 'url', 'ie_key': 'Youtube', 'id': i, 'url': f'https://www.youtube.com/watch?v={i}', 'title': i}
        for i in ids]}, url)


def _req(**kw):
    return DownloadRequest(**{'url': URL, 'output_dir': 'D:\\Zene', 'mode': Mode.AUDIO, 'playlist': True} | kw)


def _seen(have, passed=(), key='YoutubeTab:PLnyar'):
    return ListSeen(key, 'Nyári válogatás', list(have), list(passed))


@pytest.fixture
def lists(tmp_path):
    return KnownLists(str(tmp_path / 'beallitasok' / 'lists.json'))


# ---------------------------------------------------------------- what is new
def test_new_is_what_was_not_in_the_list_the_last_time(lists):
    info = _info('a', 'b', 'c')
    assert lists.new(info, Mode.AUDIO) is None and lists.have(info, Mode.AUDIO) == []
    lists.remember(_seen('abc'), _req())
    assert lists.new(info, Mode.AUDIO) == [] and lists.have(info, Mode.AUDIO) == [1, 2, 3]
    now = _info('uj1', 'c', 'a', 'uj2', 'b')                  # put in at any place, and the order changed too
    assert lists.new(now, Mode.AUDIO) == [1, 4] and lists.have(now, Mode.AUDIO) == [2, 3, 5]


def test_songs_left_out_on_purpose_do_not_come_back_as_new(lists):
    lists.remember(_seen('ac', passed='bd'), _req(playlist_items=[1, 3]))
    now = _info('a', 'b', 'c', 'd', 'e')
    assert lists.new(now, Mode.AUDIO) == [5] and lists.have(now, Mode.AUDIO) == [1, 3]
    lists.remember(_seen('b', passed='acde'), _req(playlist_items=[2]))       # one of them after all
    assert lists.have(now, Mode.AUDIO) == [1, 2, 3] and lists.new(now, Mode.AUDIO) == []


def test_a_song_that_was_taken_out_and_put_back_is_not_new(lists):
    lists.remember(_seen('abc'), _req())
    lists.remember(_seen('d', passed='ac'), _req(playlist_items=[3]))
    assert lists.new(_info('a', 'b', 'c', 'd'), Mode.AUDIO) == []


def test_music_and_video_are_remembered_apart(lists):
    lists.remember(_seen('ab'), _req())
    assert lists.new(_info('a', 'b'), Mode.VIDEO) is None
    lists.remember(_seen('a', passed='b'), _req(mode=Mode.VIDEO))
    assert lists.have(_info('a', 'b'), Mode.VIDEO) == [1] and lists.have(_info('a', 'b'), Mode.AUDIO) == [1, 2]


def test_the_list_is_known_from_every_form_of_its_link(lists):
    lists.remember(_seen('ab'), _req())
    other = 'https://music.youtube.com/watch?v=a&list=PLnyar&index=1'
    assert lists.new(_info('a', 'b', 'c', url=other), Mode.AUDIO) == [3]
    assert lists.new(_info('a', 'b', 'c', key='PLmasik'), Mode.AUDIO) is None


def test_deleted_items_do_not_move_the_others(lists):
    lists.remember(_seen('ab'), _req())
    assert lists.new(_info('a', None, 'b', 'c'), Mode.AUDIO) == [4]


# ---------------------------------------------------------------- the file
def test_the_same_download_again_only_with_the_new_items(lists):
    lists.remember(_seen('ab'), _req(playlist_items=[1, 2], audio_format='flac', tag_overrides={'genre': 'Pop'}, retries=3))
    last = lists.all()[0].request
    assert last == _req(audio_format='flac', tag_overrides={'genre': 'Pop'}, retries=3)
    again = request_for(last, [4, 7], Settings(retries=5, concurrent_fragments=2, cookies_browser='firefox'))
    assert (again.playlist_items, again.audio_format, again.output_dir) == ([4, 7], 'flac', 'D:\\Zene')
    assert (again.retries, again.concurrent_fragments, again.cookies_browser) == (5, 2, 'firefox')


def test_the_page_gets_the_newest_list_first(lists):
    lists.remember(_seen('ab', passed='c'), _req(), 'YouTube', 'D:\\Zene\\Nyári válogatás')
    lists.remember(_seen('xyz', key='SoundcloudSet:9'), _req(url='https://soundcloud.com/x/sets/y'), 'SoundCloud', 'D:\\Zene\\y')
    lists.remember(_seen('v'), _req(mode=Mode.VIDEO), 'YouTube', 'D:\\Videó')
    shown = [(k.key, k.site, k.folder, k.count, k.request.mode) for k in lists.all()]
    assert shown == [('YoutubeTab:PLnyar', 'YouTube', 'D:\\Videó', 1, Mode.VIDEO),
                     ('SoundcloudSet:9', 'SoundCloud', 'D:\\Zene\\y', 3, Mode.AUDIO),
                     ('YoutubeTab:PLnyar', 'YouTube', 'D:\\Zene\\Nyári válogatás', 2, Mode.AUDIO)]
    lists.remember(_seen('c', passed='ab'), _req(), 'YouTube', 'E:\\')
    assert [(k.key, k.count, k.folder) for k in lists.all()][0] == ('YoutubeTab:PLnyar', 3, 'E:\\') and len(lists.all()) == 3


def test_looking_at_a_list(lists):
    lists.remember(_seen('ab'), _req(audio_format='flac', playlist_items=[1, 2]))
    known, = lists.all()
    now = _info('c', 'a', 'b', 'd')
    info, req = lists.look(known, lambda url, cookies_browser: now, Settings())
    assert info is now and (req.url, req.playlist_items, req.audio_format) == (URL, [1, 4], 'flac')
    assert lists.look(known, lambda url, cookies_browser: _info('b', 'a'), Settings())[1] is None
    with pytest.raises(BlokiMusicError, match='már nem ugyanaz a lista'):
        lists.look(known, lambda url, cookies_browser: _info('b', 'a', key='PLmasik'), Settings())


def test_two_windows_do_not_lose_each_others_lists(lists):
    second = KnownLists(lists.path)
    lists.remember(_seen('ab'), _req())
    second.remember(_seen('x', key='YoutubeTab:PLmasik'), _req(url='https://masik.hu'))
    lists.remember(_seen('c', passed='ab'), _req())
    assert second.have(_info('a', 'b', 'c'), Mode.AUDIO) == [1, 2, 3]
    assert second.have(_info('x', key='PLmasik'), Mode.AUDIO) == [1]


@pytest.mark.parametrize('text', ['', 'nem json', '{}', '[1, null, {}]', '[{"key": "YoutubeTab:PLnyar", "have": 5}]', NO_TIME,
                                  '[{"key": "YoutubeTab:PLnyar", "have": [], "passed": [], "request": {"mode": "x"}}]'])
def test_a_damaged_file_is_like_none(lists, text):
    os.makedirs(os.path.dirname(lists.path))
    with open(lists.path, 'w', encoding='utf-8') as f:
        f.write(text)
    assert lists.new(_info('a'), Mode.AUDIO) is None and lists.all() == []
    lists.remember(_seen('a'), _req())
    assert lists.new(_info('a', 'b'), Mode.AUDIO) == [2]


def test_what_a_newer_version_wrote_does_not_stop_this_one(lists):
    lists.remember(_seen('a'), _req())
    with open(lists.path, encoding='utf-8') as f:
        raw = json.load(f)
    raw[0]['request']['valami_uj'] = 1
    raw[0]['valami_uj'] = 1
    with open(lists.path, 'w', encoding='utf-8') as f:
        json.dump(raw, f)
    assert lists.all()[0].request == _req()


def test_a_full_disk_does_not_stop_the_program(lists, monkeypatch):
    def full(*_):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr('blokimusic.core.lists._atomic_write', full)
    lists.remember(_seen('a'), _req())
    assert lists.new(_info('a'), Mode.AUDIO) is None


# ---------------------------------------------------------------- with real downloads
SONGS = [('Első dal', 's1.m4a'), ('Második dal', 's2.m4a'), ('Harmadik dal', 's3.m4a'), ('Negyedik dal', 's4.m4a')]


@pytest.fixture
def site(media_root, tmp_path):
    www = tmp_path / 'www'
    www.mkdir()
    for _, name in SONGS:
        shutil.copy(os.path.join(media_root, 'song.m4a'), www / name)
    s = RangeServer(www)
    yield s
    s.close()


def _download(eng, req):
    q = DownloadQueue(eng, max_parallel=2)
    task = q.add(req, 'Lista')
    assert q.wait(60) and task.status is Status.DONE, task.error
    return task


def _names(files):
    return [os.path.basename(f) for f in files]


def test_the_next_download_brings_only_what_was_added(site, tmp_path, lists):
    eng, out = Engine(), str(tmp_path / 'ki')
    feed = write_feed(site.root, site.url, SONGS[:3])
    os.rename(os.path.join(site.root, 's2.m4a'), os.path.join(site.root, 'eltunt'))
    first = _download(eng, _req(url=feed, output_dir=out, audio_format='m4a'))
    assert _names(first.files) == ['01 - Első dal.m4a', '03 - Harmadik dal.m4a'] and len(first.skipped) == 1
    lists.remember(first.seen, first.request)

    os.rename(os.path.join(site.root, 'eltunt'), os.path.join(site.root, 's2.m4a'))
    write_feed(site.root, site.url, SONGS)
    info = eng.fetch_info(feed)
    assert lists.new(info, Mode.AUDIO) == [2, 4]              # the added one, and the one that did not work then
    site.log.clear()
    second = _download(eng, lists.look(lists.all()[0], eng.fetch_info, Settings())[1])
    assert _names(second.files) == ['02 - Második dal.m4a', '04 - Negyedik dal.m4a']
    assert site.requests('s1.m4a') == site.requests('s3.m4a') == []
    assert {os.path.dirname(f) for f in second.files} == {os.path.dirname(f) for f in first.files}
    lists.remember(second.seen, second.request)
    assert lists.new(eng.fetch_info(feed), Mode.AUDIO) == []


def test_picked_songs_are_told_apart_from_the_others_however_late_it_starts(site, tmp_path, lists):
    eng = Engine()
    feed = write_feed(site.root, site.url, SONGS)
    info = eng.fetch_info(feed)
    eng.INFO_TTL = 0                                          # the button was pressed much later
    task = _download(eng, _req(url=feed, output_dir=str(tmp_path / 'ki'), audio_format='m4a', playlist_items=[2, 4]))
    lists.remember(task.seen, task.request)
    assert lists.have(info, Mode.AUDIO) == [2, 4] and lists.new(info, Mode.AUDIO) == []


def test_a_list_finished_after_a_restart_is_remembered_whole(site, tmp_path, lists):
    site.rate = 60_000
    feed, path = write_feed(site.root, site.url, SONGS), str(tmp_path / 'queue.json')
    eng = Engine()
    info = eng.fetch_info(feed)
    q, first = DownloadQueue(eng, max_parallel=1), threading.Event()
    q._on_update = lambda t: t.playlist_done and first.set()
    task = q.add(_req(url=feed, output_dir=str(tmp_path / 'ki'), audio_format='m4a', playlist_items=[1, 2, 3]))
    assert first.wait(30) and q.suspend(10) and 0 < len(task.job.finished) < 3
    saved = SavedQueue(path)
    saved.save(q.tasks)
    saved.close()

    site.rate = 0
    back, = SavedQueue(path).load()
    q = DownloadQueue(Engine())
    q.restore([back])
    q.resume(back.id)
    assert q.wait(60) and back.status is Status.DONE, back.error
    lists.remember(back.seen, back.request)
    assert lists.have(info, Mode.AUDIO) == [1, 2, 3] and lists.new(info, Mode.AUDIO) == []


def test_a_spotify_playlist_grows(net, tmp_path, lists):  # noqa: F811
    songs = [net.song(f'Dal {n}', ['Előadó'], length=200 + n) for n in range(1, 4)]
    url, eng = net.list('playlist', 'Kedvencek', songs[:2]), Engine()
    task = _download(eng, _req(url=url, output_dir=str(tmp_path / 'ki'), audio_format='m4a'))
    lists.remember(task.seen, task.request)
    assert lists.new(eng.fetch_info(f'{url}?si=abc'), Mode.AUDIO) == []
    assert net.list('playlist', 'Kedvencek', [songs[2], *songs[:2]]) == url
    assert lists.new(eng.fetch_info(f'{url}?si=abc'), Mode.AUDIO) == [1]
