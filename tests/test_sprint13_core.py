"""Sprint 13: US-55 a playlist's own limit in the queue, US-57 the quick YouTube lookup with its fallback."""
import json
import os
import shutil
import threading
import time

import pytest
from range_server import RangeServer
from yt_dlp.extractor.youtube import YoutubeIE
from yt_dlp.extractor.youtube._base import INNERTUBE_CLIENTS
from yt_dlp.utils import ExtractorError

from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.job import Job
from blokimusic.core.models import DownloadRequest, DownloadResult, Mode, Status
from blokimusic.core.playlist import Item, run_items
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.settings import Settings
from blokimusic.core.youtube import QUICK, QuickLookup


# ---------------------------------------------------------------- US-55: several items of a playlist
class FakeEngine:
    """'Downloads' a list of N short items the way the real engine does: with run_items and job.slots."""

    def __init__(self, took=0.03):
        self.took, self.lock = took, threading.Lock()
        self.now, self.peak = {}, {}
        self.total_peak = 0

    def _use(self, url, by):
        with self.lock:
            self.now[url] = self.now.get(url, 0) + by
            self.peak[url] = max(self.peak.get(url, 0), self.now[url])
            self.total_peak = max(self.total_peak, sum(self.now.values()))

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        def worker(next_item):
            while next_item() is not None:
                self._use(req.url, 1)
                time.sleep(self.took)
                self._use(req.url, -1)
        run_items([Item(i, i, {}) for i in range(1, int(req.url.split(':')[1]) + 1)], worker, job.slots,
                  cancel.is_set)
        return DownloadResult(['x'], '')


def _until(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


def _add(q, url):
    return q.add(DownloadRequest(url=url, output_dir='.'))


def test_a_list_loads_more_items_than_the_number_of_rows():
    eng = FakeEngine()
    q = DownloadQueue(eng, max_parallel=3, list_parallel=8)
    t = _add(q, 'lista:40')
    assert q.wait(20) and t.status is Status.DONE
    assert eng.peak['lista:40'] == 8
    assert q._running == q._rows == 0


def test_a_list_can_be_kept_to_fewer_items_than_the_rows():
    eng = FakeEngine()
    q = DownloadQueue(eng, max_parallel=4, list_parallel=2)
    _add(q, 'a:12'), _add(q, 'b:12')
    assert q.wait(20)
    assert eng.peak == {'a:12': 2, 'b:12': 2}


@pytest.mark.parametrize('rows, items', [(3, 8), (1, 8), (8, 2), (1, 1), (2, 5)])
def test_places_are_never_exceeded_and_always_come_back(rows, items):
    eng = FakeEngine(took=0.01)
    q = DownloadQueue(eng, max_parallel=rows, list_parallel=items)
    peak = []
    tasks = [_add(q, u) for u in ('a:20', 'b:1', 'c:15', 'd:1', 'e:9')]
    while not q.wait(0.002):
        peak.append(sum(t.running for t in q.tasks))
    assert all(t.status is Status.DONE for t in tasks)
    assert eng.total_peak <= max(rows, items) and max(peak) <= rows
    assert all(n <= items for n in eng.peak.values())
    assert q._running == q._rows == 0


def test_another_download_does_not_wait_for_the_whole_list():
    eng = FakeEngine()
    q = DownloadQueue(eng, max_parallel=3, list_parallel=8)
    big = _add(q, 'lista:200')
    assert _until(lambda: eng.now.get('lista:200') == 8)
    one = _add(q, 'video:1')
    assert _until(lambda: one.finished) and big.running
    assert eng.total_peak <= 8
    q.cancel_all()
    assert q.wait(5)


def test_with_one_row_the_second_list_waits_for_the_first():
    eng = FakeEngine()
    q = DownloadQueue(eng, max_parallel=1, list_parallel=8)
    first, second = _add(q, 'a:30'), _add(q, 'b:30')
    assert _until(lambda: eng.now.get('a:30') == 8) and second.status is Status.QUEUED
    assert q.wait(20) and eng.peak == {'a:30': 8, 'b:30': 8} and eng.total_peak == 8
    assert first.status is second.status is Status.DONE


def test_the_limit_can_change_while_a_list_is_running():
    eng = FakeEngine()
    q = DownloadQueue(eng, max_parallel=3, list_parallel=8)
    _add(q, 'lista:300')
    assert _until(lambda: eng.now.get('lista:300') == 8)
    q.set_max_parallel(3, 2)
    assert q.list_parallel == 2 and _until(lambda: eng.now['lista:300'] <= 2)
    time.sleep(0.1)
    assert eng.now['lista:300'] <= 2
    q.set_max_parallel(3, 6)
    assert _until(lambda: eng.now['lista:300'] == 6)
    q.cancel_all()
    assert q.wait(5)


def test_the_places_fill_up_at_once():
    """Eight workers must not start one by one with a wait between them."""
    eng = FakeEngine(took=1.0)
    q = DownloadQueue(eng, max_parallel=3, list_parallel=8)
    t0 = time.monotonic()
    _add(q, 'lista:8')
    assert _until(lambda: eng.now.get('lista:8') == 8, 0.9), eng.now
    assert time.monotonic() - t0 < 0.5
    assert q.wait(5)


@pytest.mark.parametrize('saved, rows, items', [
    ({}, 3, 8),                                          # untouched settings: the new default
    ({'max_parallel': 3}, 3, 8),
    ({'max_parallel': 1}, 1, 1),                         # a number chosen before 2.3 stays for both
    ({'max_parallel': 6}, 6, 6),
    ({'max_parallel': 1, 'list_parallel': 8}, 1, 8),
    ({'max_parallel': 3, 'list_parallel': 99}, 3, 8),
    ({'max_parallel': 3, 'list_parallel': 0}, 3, 1),
])
def test_saved_settings(tmp_path, saved, rows, items):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps(saved))
    s = Settings.load(str(path))
    assert (s.max_parallel, s.list_parallel) == (rows, items)
    s.save(str(path))
    again = Settings.load(str(path))
    assert (again.max_parallel, again.list_parallel) == (rows, items)


# ---------------------------------------------------------------- US-57: the quick YouTube lookup
@pytest.fixture
def youtube(media_root, tmp_path, monkeypatch):
    """yt-dlp's YouTube extractor with the answers made up here; the files come from a local server."""
    www = tmp_path / 'www'
    www.mkdir()
    shutil.copy(os.path.join(media_root, 'song.m4a'), www / 'dal.m4a')
    site = RangeServer(www)

    class Tube:
        asked: list[tuple[str, bool]] = []       # (video, in the quick way)
        quick_fails: set[str] = set()            # videos the quick way does not know
        gone: set[str] = set()                   # videos nobody finds
        refused: set[str] = set()                # videos whose quick stream answers 403

        def names(self):
            return [(v, 'gyors' if q else 'teljes') for v, q in self.asked]

    tube = Tube()
    tube.asked, tube.quick_fails, tube.gone, tube.refused = [], set(), set(), set()

    def extract(ie, url):
        vid = url.split('v=')[1]
        quick = ie._configuration_arg('player_client') == ['visionos']
        tube.asked.append((vid, quick))
        if vid in tube.gone or (quick and vid in tube.quick_fails):
            raise ExtractorError('This video is not available', expected=True, video_id=vid)
        name = 'nincs.m4a' if quick and vid in tube.refused else 'dal.m4a'
        if name == 'nincs.m4a':
            site.fail['/nincs.m4a'] = [403] * 50
        return {'id': vid, 'title': f'Dal {vid}', 'webpage_url': url, 'formats': [
            {'format_id': '140', 'ext': 'm4a', 'url': f'{site.url}/{name}', 'vcodec': 'none', 'acodec': 'mp4a.40.2',
             'abr': 129}]}
    monkeypatch.setattr(YoutubeIE, '_real_extract', extract)
    yield tube
    site.close()


def _id(n):
    return f'video{n:06d}'


def _song(vid, folder, **kw):
    return DownloadRequest(url=f'https://www.youtube.com/watch?v={vid}', output_dir=str(folder), mode=Mode.AUDIO,
                           audio_format='m4a', **kw)


def _list_job(vids):
    job = Job()
    job.info = {'_type': 'playlist', 'id': 'L', 'title': 'Lista', 'entries': [
        {'_type': 'url', 'ie_key': 'Youtube', 'id': v, 'url': f'https://www.youtube.com/watch?v={v}', 'title': v}
        for v in vids]}
    return job


def test_youtube_is_asked_in_the_quick_way(youtube, tmp_path):
    eng = Engine()
    req = _song(_id(1), tmp_path / 'ki')
    assert eng.fetch_info(req.url).title == f'Dal {_id(1)}'
    assert eng.download(req).files and youtube.names() == [(_id(1), 'gyors')]        # and only once
    assert eng.download(_song(_id(2), tmp_path / 'ki')).files
    assert youtube.names()[1:] == [(_id(2), 'gyors')]


def test_what_the_quick_way_does_not_know_is_asked_completely(youtube, tmp_path):
    youtube.quick_fails |= {_id(1), _id(2)}
    eng = Engine()
    assert eng.fetch_info(f'https://www.youtube.com/watch?v={_id(1)}').title
    assert youtube.names() == [(_id(1), 'gyors'), (_id(1), 'teljes')]
    youtube.asked.clear()
    seen = []
    assert eng.download(_song(_id(2), tmp_path / 'ki'), seen.append).files
    assert youtube.names() == [(_id(2), 'gyors'), (_id(2), 'teljes')]
    assert not any(p.retry for p in seen)                 # not an error the user has to know about


def test_a_refused_quick_stream_is_fetched_in_the_complete_way(youtube, tmp_path):
    youtube.refused.add(_id(1))
    assert Engine().download(_song(_id(1), tmp_path / 'ki', retries=0)).files
    assert youtube.names() == [(_id(1), 'gyors'), (_id(1), 'teljes')]


def test_a_video_nobody_finds_gives_the_usual_message(youtube, tmp_path):
    youtube.gone.add(_id(1))
    eng = Engine()
    with pytest.raises(BlokiMusicError, match='not available'):
        eng.fetch_info(f'https://www.youtube.com/watch?v={_id(1)}')
    with pytest.raises(BlokiMusicError, match='not available'):
        eng.download(_song(_id(1), tmp_path / 'ki'))
    assert youtube.names() == [(_id(1), 'gyors'), (_id(1), 'teljes')] * 2
    assert os.listdir(tmp_path / 'ki') == []


def test_items_of_a_list_fall_back_one_by_one(youtube, tmp_path):
    vids = [_id(n) for n in range(1, 7)]
    youtube.quick_fails.add(vids[1])
    youtube.refused.add(vids[3])
    youtube.gone.add(vids[4])
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True, retries=0), job=_list_job(vids))
    assert len(res.files) == 5 and [t for t, _ in res.failed] == [vids[4]]
    asked = youtube.names()
    for v in vids:
        ways = [w for x, w in asked if x == v]
        assert ways == (['gyors'] if v in (vids[0], vids[2], vids[5]) else ['gyors', 'teljes']), v


def test_the_quick_way_is_given_up_when_youtube_stops_answering_it(youtube, tmp_path):
    vids = [_id(n) for n in range(1, 8)]
    youtube.quick_fails |= set(vids)
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True), job=_list_job(vids))
    assert len(res.files) == 7
    assert [v for v, w in youtube.names() if w == 'gyors'] == vids[:3]
    assert [v for v, w in youtube.names() if w == 'teljes'] == vids


def test_dead_videos_do_not_switch_the_quick_way_off(youtube, tmp_path):
    vids = [_id(n) for n in range(1, 8)]
    youtube.gone |= set(vids[:5])
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True), job=_list_job(vids))
    assert len(res.files) == 2 and youtube.names()[-2:] == [(vids[5], 'gyors'), (vids[6], 'gyors')]


def test_no_quick_way_with_the_cookies_of_a_browser():
    q = QuickLookup()
    assert q.wanted('') and q.wanted(None) and not q.wanted('firefox')
    for _ in range(5):
        q.learn(False, {'extractor_key': 'Youtube'}, 'firefox')      # that was not a miss of the quick way
        q.learn(False, {'extractor_key': 'Vimeo'})
    assert q.wanted('')


def test_the_quick_player_exists_in_this_yt_dlp():
    """When yt-dlp drops or renames it, this has to be looked at again (it would only log a warning)."""
    client = INNERTUBE_CLIENTS[QUICK['youtube']['player_client'][0]]
    assert client['REQUIRE_JS_PLAYER'] is False
