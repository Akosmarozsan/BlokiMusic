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

from blokimusic.core import engine, pace
from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.fragments import pieces_per_item
from blokimusic.core.job import DownloadPaused, Job
from blokimusic.core.models import DownloadRequest, DownloadResult, Mode, Status
from blokimusic.core.playlist import Item, run_items
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.settings import Settings
from blokimusic.core.youtube import QUICK, QUICK_PIECE_RETRIES, QuickLookup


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
def test_saved_limits(tmp_path, saved, rows, items):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps(saved))
    s = Settings.load(str(path))
    assert (s.max_parallel, s.list_parallel) == (rows, items)
    s.save(str(path))
    again = Settings.load(str(path))
    assert (again.max_parallel, again.list_parallel) == (rows, items)


@pytest.mark.parametrize('saved, pieces', [
    ({}, 8), ({'concurrent_fragments': 4}, 8),           # the old default becomes the new one, once
    ({'concurrent_fragments': 1}, 1), ({'concurrent_fragments': 6}, 6),
    ({'concurrent_fragments': 4, 'list_parallel': 8}, 4),                # chosen in 2.3
])
def test_saved_number_of_pieces(tmp_path, saved, pieces):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps(saved))
    assert Settings.load(str(path)).concurrent_fragments == pieces


# ---------------------------------------------------------------- US-57: the quick YouTube lookup
@pytest.fixture
def youtube(media_root, tmp_path, monkeypatch):
    """yt-dlp's YouTube extractor with the answers made up here; the files come from a local server."""
    www = tmp_path / 'www'
    www.mkdir()
    with open(os.path.join(media_root, 'song.m4a'), 'rb') as f:
        data, pad = f.read(), 4_500_000              # long enough for several pieces
    (www / 'dal.m4a').write_bytes(data + pad.to_bytes(4, 'big') + b'free' + os.urandom(pad - 8))
    (www / 'masik.m4a').write_bytes(os.urandom(4_700_000))
    site = RangeServer(www)
    real = site.serve

    def serve(h, body=True):
        if '.m4a' in h.path:
            tube.ways.add('gyors' if '&quick=1' in h.path else 'teljes')
        first = 'range=0-' in h.path or h.headers.get('Range', '').startswith('bytes=0-')
        if '&refuse=1' in h.path and not first:
            tube.refusals += 1                       # like YouTube: the first piece comes, the rest is a 403
            h.send_response(403)
            h.send_header('Content-Length', '0')
            h.end_headers()
            return
        real(h, body)
    site.serve = serve

    class Tube:
        asked: list[tuple[str, bool]] = []       # (video, in the quick way)
        quick_fails: set[str] = set()            # videos the quick way does not know
        gone: set[str] = set()                   # videos nobody finds
        refused: set[str] = set()                # videos whose quick stream answers 403 after the first piece
        busy: dict[str, int] = {}                # videos that are refused in every way, this many times
        bot_check = False                        # ... with the question whether this is a bot
        other: set[str] = set()                  # videos whose quick stream is another recording, a bit longer
        took = 0.0                               # s: the complete way's lookup
        ways: set[str] = set()                   # in which way the streams were found that were downloaded
        wait = 0                                 # s: how long its streams have to wait then
        refusals = 0                             # number of 403 answers

        def names(self):
            return [(v, 'gyors' if q else 'teljes') for v, q in self.asked]

    tube = Tube()
    tube.site = site
    tube.asked, tube.quick_fails, tube.gone, tube.refused, tube.busy = [], set(), set(), set(), {}
    tube.ways, tube.other = set(), set()

    def extract(ie, url):
        vid = url.split('v=')[1]
        quick = 'visionos' in ie._configuration_arg('player_client')
        tube.asked.append((vid, quick))
        if vid in tube.gone or (quick and vid in tube.quick_fails):
            raise ExtractorError('This video is not available', expected=True, video_id=vid)
        if tube.busy.get(vid, 0) > 0:
            tube.busy[vid] -= 1
            raise ExtractorError('Sign in to confirm you’re not a bot.' if tube.bot_check else
                                 'HTTP Error 429: Too Many Requests', expected=True, video_id=vid)
        if not quick:
            time.sleep(tube.took)
        refuse = '&refuse=1' if quick and vid in tube.refused else ''
        name = 'masik.m4a' if quick and vid in tube.other else 'dal.m4a'
        return {'id': vid, 'title': f'Dal {vid}', 'webpage_url': url, 'formats': [
            {'format_id': '140', 'ext': 'm4a', 'url': f'{site.url}/{name}?itag=140{"&quick=1" if quick else ""}{refuse}', 'vcodec': 'none',
             'acodec': 'mp4a.40.2', 'abr': 129, 'filesize': os.path.getsize(www / name),
             'downloader_options': {'http_chunk_size': 2 << 20},
             **({} if quick else {'available_at': int(time.time()) + tube.wait})}]}
    monkeypatch.setattr(YoutubeIE, '_real_extract', extract)
    yield tube
    site.close()


@pytest.fixture
def site_page(media_root, tmp_path):
    root = tmp_path / 'lap'
    root.mkdir()
    for name in ('page.html', 'song.m4a'):
        shutil.copy(os.path.join(media_root, name), root)
    site = RangeServer(root)
    yield f'{site.url}/page.html'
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
    assert Engine().download(_song(_id(1), tmp_path / 'ki')).files
    assert youtube.names() == [(_id(1), 'gyors')]                                    # and only once


BOTH = [(_id(1), 'gyors'), (_id(1), 'teljes')]


def test_the_complete_analysis_is_made_while_the_info_card_is_shown(youtube, tmp_path):
    youtube.took = 0.6
    eng, req = Engine(), _song(_id(1), tmp_path / 'ki')
    t0 = time.monotonic()
    assert eng.fetch_info(req.url).title == f'Dal {_id(1)}'
    assert time.monotonic() - t0 < 0.5                                               # the card does not wait for it
    assert _until(lambda: youtube.names() == BOTH and not eng._looking)
    eng.fetch_info(f'{req.url}&masik=1')
    assert eng.download(req).files and youtube.ways == {'teljes'}
    assert youtube.names()[:2] == BOTH and youtube.names().count((_id(1), 'teljes')) == 1


@pytest.mark.parametrize('took, wait', [(3, 0), (0, 5)])        # not known yet; known, but YouTube makes it wait
def test_a_click_at_once_does_not_wait_for_the_complete_analysis(youtube, tmp_path, took, wait):
    youtube.took, youtube.wait = took, wait
    eng, req = Engine(), _song(_id(1), tmp_path / 'ki')
    eng.fetch_info(req.url)
    assert _until(lambda: took or not eng._looking)
    t0 = time.monotonic()
    assert eng.download(req).files and time.monotonic() - t0 < 2.5
    assert youtube.ways == {'gyors'}


def test_a_refused_stream_goes_on_with_the_analysis_being_made(youtube, tmp_path):
    youtube.took = 1.5
    youtube.refused.add(_id(1))
    eng, req = Engine(), _song(_id(1), tmp_path / 'ki')
    eng.fetch_info(req.url)
    assert eng.download(req).files and youtube.names() == BOTH                       # not a third time
    assert youtube.ways == {'gyors', 'teljes'}


def test_the_complete_analysis_may_fail_in_the_background(youtube, tmp_path, monkeypatch):
    eng, req = Engine(), _song(_id(1), tmp_path / 'ki')
    real = eng._analyse

    def analyse(*a, quick=None, **k):
        if quick is False:
            raise BlokiMusicError('nem megy')
        return real(*a, **k)
    monkeypatch.setattr(eng, '_analyse', analyse)
    eng.fetch_info(req.url)
    assert _until(lambda: not eng._looking)
    assert eng.download(req).files and youtube.names() == [(_id(1), 'gyors')]


def _robot(youtube, *vids):
    youtube.bot_check = True
    youtube.busy.update(dict.fromkeys(vids, 1))
    eng, told = Engine(), []
    eng.on_robot = lambda: told.append(True)
    return eng, told


def test_a_robot_check_in_the_background_is_told_and_no_more_is_asked_there(youtube, tmp_path, monkeypatch):
    """US-64, seen on the owner's PC: the quick lookup answered, then the complete one was asked whether this is
    a robot. The queue has to know, and the next links are not looked up twice for a while."""
    eng, told = _robot(youtube)
    real = eng._keep_info

    def keep(key, info):                         # the quick one is there: now YouTube loses its patience
        youtube.busy[_id(1)] = 1
        return real(key, info)
    monkeypatch.setattr(eng, '_keep_info', keep)
    eng.fetch_info(_song(_id(1), tmp_path).url)
    assert _until(lambda: not eng._looking) and told == [True] and youtube.names() == BOTH
    eng.fetch_info(_song(_id(2), tmp_path).url)
    assert not eng._looking and youtube.names()[2:] == [(_id(2), 'gyors')]
    assert eng.download(_song(_id(2), tmp_path / 'ki')).files
    monkeypatch.setattr(pace, 'REMEMBER', 0)
    eng.fetch_info(_song(_id(3), tmp_path).url)
    assert _until(lambda: (_id(3), 'teljes') in youtube.names())


def test_a_robot_check_for_the_quick_lookup_is_told_too(youtube, tmp_path):
    eng, told = _robot(youtube, _id(1))
    assert eng.fetch_info(_song(_id(1), tmp_path).url).title and told == [True]      # the complete one answered


@pytest.mark.parametrize('as_list', [False, True])
def test_a_robot_check_is_told_although_the_other_way_helped(youtube, tmp_path, as_list):
    eng, _ = _robot(youtube, _id(1))
    job, seen = _list_job([_id(1), _id(2)]) if as_list else Job(), []
    job.trouble = lambda position, robot: seen.append((position, robot))
    req = _song(_id(1), tmp_path / 'ki', playlist=as_list)
    assert eng.download(req, job=job).files and seen == [(int(as_list), True)]
    eng.fetch_info(_song(_id(3), tmp_path).url)
    assert not eng._looking                      # nothing extra is asked now


def test_a_list_or_another_site_is_not_analysed_twice(youtube, site_page, tmp_path):
    eng = Engine()
    assert eng.fetch_info(site_page).title and not eng._looking and youtube.asked == []
    youtube.quick_fails.add(_id(1))
    eng.fetch_info(_song(_id(1), tmp_path).url)                                      # that was the complete way
    assert not eng._looking and youtube.names() == BOTH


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
    seen = []
    eng = Engine()
    assert eng.download(_song(_id(1), tmp_path / 'ki'), seen.append).files
    assert youtube.names() == [(_id(1), 'gyors'), (_id(1), 'teljes')]
    assert youtube.refusals <= 4 * (QUICK_PIECE_RETRIES + 1)       # not asked again and again
    assert not any(p.retry for p in seen)


@pytest.mark.parametrize('pieces', [1, 4])
@pytest.mark.parametrize('as_list', [False, True])
def test_two_recordings_are_never_mixed_in_one_file(youtube, tmp_path, monkeypatch, pieces, as_list):
    """The quick and the complete way may offer another stream under the same file name."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    youtube.refused.add(_id(1))
    youtube.other.add(_id(1))
    req = _song('lista' if as_list else _id(1), tmp_path / 'ki', playlist=as_list, concurrent_fragments=pieces)
    res = Engine().download(req, on_file=lambda *a: None, job=_list_job([_id(1)]) if as_list else None)
    assert youtube.ways == {'gyors', 'teljes'}
    with open(res.files[0], 'rb') as got, open(tmp_path / 'www' / 'dal.m4a', 'rb') as want:
        assert got.read() == want.read()


def test_a_video_nobody_finds_gives_the_usual_message(youtube, tmp_path):
    youtube.gone.add(_id(1))
    eng = Engine()
    with pytest.raises(BlokiMusicError, match='nem érhető el') as e:
        eng.fetch_info(f'https://www.youtube.com/watch?v={_id(1)}')
    assert 'not available' in e.value.detail
    with pytest.raises(BlokiMusicError, match='nem érhető el'):
        eng.download(_song(_id(1), tmp_path / 'ki'))
    assert youtube.names() == [(_id(1), 'gyors'), (_id(1), 'teljes')] * 2
    assert os.listdir(tmp_path / 'ki') == []


def test_items_of_a_list_fall_back_one_by_one(youtube, tmp_path):
    vids = [_id(n) for n in range(1, 7)]
    youtube.quick_fails.add(vids[1])
    youtube.refused.add(vids[3])
    youtube.gone.add(vids[4])
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True), job=_list_job(vids))
    assert len(res.files) == 5, res.failed
    assert [x.title for x in res.failed] == [vids[4]]
    asked = youtube.names()
    for v in vids:
        ways = [w for x, w in asked if x == v]
        assert ways == (['gyors'] if v in (vids[0], vids[2], vids[5]) else ['gyors', 'teljes']), v


def test_the_quick_way_is_given_up_when_youtube_stops_answering_it(youtube, tmp_path):
    vids = [_id(n) for n in range(1, 8)]
    youtube.quick_fails |= set(vids)
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True), job=_list_job(vids))
    assert len(res.files) == 7
    assert [v for v, w in youtube.names() if w == 'gyors'] == vids[:QuickLookup.GIVE_UP]
    assert [v for v, w in youtube.names() if w == 'teljes'] == vids


def test_dead_videos_do_not_switch_the_quick_way_off(youtube, tmp_path):
    vids = [_id(n) for n in range(1, 8)]
    youtube.gone |= set(vids[:5])
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True), job=_list_job(vids))
    assert len(res.files) == 2 and youtube.names()[-2:] == [(vids[5], 'gyors'), (vids[6], 'gyors')]


LINK = 'https://www.youtube.com/watch?v=video000001'


@pytest.mark.parametrize('url, youtube_link', [
    (LINK, True), ('https://youtu.be/video000001', True), ('https://music.youtube.com/playlist?list=PL1', True),
    ('http://m.youtube.com/shorts/video000001', True), ('youtube.com/watch?v=video000001', True), ('https://www.youtube-nocookie.com/embed/video000001', True),
    ('https://vimeo.com/1', False), ('https://notyoutube.com/x', False), ('', False),
    ('https://pelda.hu/?u=https://www.youtube.com/watch?v=1', False)])
def test_only_youtube_links_go_the_quick_way(url, youtube_link):
    assert QuickLookup().wanted(url) is youtube_link


def test_now_and_then_a_refusal_does_not_switch_the_quick_way_off():
    q = QuickLookup()
    for quick in [True, True, False] * 40:                          # one in three, as measured on YouTube
        q.learn(quick, {'extractor_key': 'Youtube'})
        assert q.wanted(LINK)


def test_a_song_youtube_was_too_busy_for_gets_another_chance_at_the_end(youtube, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, 'LATER_WAIT', 0.2)
    vids = [_id(n) for n in range(1, 6)]
    youtube.busy[vids[1]] = 3                                       # nothing works the first time
    job, seen = _list_job(vids), []
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True), seen.append, job=job)
    assert len(res.files) == 5 and res.failed == [] and job.failed == {}
    assert [v for v, _ in youtube.names()][-1] == vids[1]
    assert [os.path.basename(f)[:2] for f in res.files] == ['01', '02', '03', '04', '05']
    counts = [(p.playlist_done, p.playlist_failed) for p in seen if p.playlist_count]
    assert (5, 1) in counts and counts[-1] == (5, 0) and max(d for d, _ in counts) == 5


def test_the_second_round_stops_when_youtube_still_refuses(youtube, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, 'LATER_WAIT', 0.2)
    vids = [_id(n) for n in range(1, 8)]
    for v in vids[2:]:
        youtube.busy[v] = 99
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True), job=_list_job(vids))
    assert len(res.files) == 2 and [x.title for x in res.failed] == vids[2:]
    tries = [v for v, _ in youtube.names()]
    assert tries.count(vids[2]) > tries.count(vids[3]) == tries.count(vids[6])      # only the first one was tried again


def test_no_second_round_after_a_bot_check(youtube, tmp_path):
    vids = [_id(n) for n in range(1, 4)]
    youtube.bot_check, youtube.busy = True, {vids[1]: 2}            # it would work the third time
    t0 = time.monotonic()
    res = Engine().download(_song('lista', tmp_path / 'ki', playlist=True), job=_list_job(vids))
    assert len(res.files) == 2 and time.monotonic() - t0 < engine.LATER_WAIT
    left_out, = res.failed
    title, why = left_out.title, left_out.why
    assert title == vids[1] and 'YouTube' in why and 'percet' in why


def test_a_pause_before_the_second_round_keeps_the_song_for_later(youtube, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, 'LATER_WAIT', 30)
    vids = [_id(n) for n in range(1, 4)]
    youtube.busy[vids[0]] = 3
    job, eng, req = _list_job(vids), Engine(), _song('lista', tmp_path / 'ki', playlist=True)
    threading.Timer(1.5, job.pause.set).start()
    t0 = time.monotonic()
    with pytest.raises(DownloadPaused):
        eng.download(req, job=job)
    assert time.monotonic() - t0 < 10
    job.pause.clear()
    assert len(eng.download(req, job=job).files) == 3


@pytest.mark.parametrize('items, chosen, pieces', [
    (8, 4, 2), (8, 1, 1), (3, 8, 5), (1, 8, 8), (16, 8, 1), (40, 4, 1), (2, 16, 8)])
def test_a_list_does_not_open_too_many_connections(items, chosen, pieces):
    assert pieces_per_item(items, chosen) == pieces


def test_no_quick_way_with_the_cookies_of_a_browser():
    q = QuickLookup()
    assert q.wanted(LINK, '') and q.wanted(LINK, None) and not q.wanted(LINK, 'firefox')
    for _ in range(5):
        q.learn(False, {'extractor_key': 'Youtube'}, 'firefox')      # that was not a miss of the quick way
        q.learn(False, {'extractor_key': 'Vimeo'})
    assert q.wanted(LINK)


def test_the_quick_player_exists_in_this_yt_dlp():
    """When yt-dlp drops or renames it, this has to be looked at again (it would only log a warning)."""
    quick, *without = QUICK['youtube']['player_client']
    assert INNERTUBE_CLIENTS[quick]['REQUIRE_JS_PLAYER'] is False
    assert all(name.startswith('-') and name[1:] in INNERTUBE_CLIENTS for name in without)


# ---------------------------------------------------------------- continuing: the same stream, the true percentage
def _as_it_came(monkeypatch) -> None:
    """No conversion and no tags, so the result can be compared byte by byte."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    monkeypatch.setattr('blokimusic.core.engine.finish_file', lambda *a: None)


def _same(path, original):
    with open(path, 'rb') as f, open(original, 'rb') as g:
        return f.read() == g.read()


def test_a_paused_song_of_a_list_goes_on_in_the_way_it_was_begun(youtube, tmp_path, monkeypatch):
    """The two ways may choose different streams; what is here is of use for one of them only."""
    _as_it_came(monkeypatch)
    youtube.other.add(_id(1))
    youtube.refused.add(_id(1))                  # so it comes in the complete way
    youtube.site.rate = 1_000_000
    job, req = _list_job([_id(1)]), _song('lista', tmp_path / 'ki', playlist=True, embed_thumbnail=False)

    def stop(p):
        if 'teljes' in youtube.ways and p.percent > 40:
            job.pause.set()
    with pytest.raises(DownloadPaused):
        Engine().download(req, stop, job=job, on_file=lambda *a: None)
    job.pause.clear()
    youtube.asked.clear()
    res = Engine().download(req, job=job, on_file=lambda *a: None)
    assert youtube.names() == [(_id(1), 'teljes')]
    assert _same(res.files[0], tmp_path / 'www' / 'dal.m4a')


def test_the_percentage_of_a_file_in_pieces_is_what_is_here_of_it(youtube, tmp_path, monkeypatch):
    """yt-dlp showed 15% when 82% was here."""
    _as_it_came(monkeypatch)
    youtube.site.rate = rate = 150_000
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(_song(_id(1), tmp_path / 'ki', embed_thumbnail=False, concurrent_fragments=4))
    size = os.path.getsize(tmp_path / 'www' / 'dal.m4a')

    def here():
        folder, _, names = next(iter(os.walk(task.job.folder)))
        return 100.0 * sum(os.path.getsize(os.path.join(folder, n)) for n in names if '.part' in n) / size
    for goal in (15, 45, 95):                    # none of the first pieces is ready, some are, all are
        assert _until(lambda: task.percent > goal, 20)
        q.pause(task.id)
        assert q.wait(10) and task.status is Status.PAUSED
        # each connection wrote about a second's worth that it could not report any more
        assert here() - 100 * 4 * 1.5 * rate / size < task.percent < here() + 1
        q.resume(task.id)
    assert q.wait(30) and task.status is Status.DONE, task.error
    assert _same(task.files[0], tmp_path / 'www' / 'dal.m4a')


def test_the_percentage_does_not_step_back_after_a_pause(youtube, tmp_path, monkeypatch):
    _as_it_came(monkeypatch)
    youtube.site.rate = 400_000
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(_song(_id(1), tmp_path / 'ki', embed_thumbnail=False, concurrent_fragments=4))
    assert _until(lambda: task.percent > 20, 20)
    q.pause(task.id)
    assert q.wait(10) and task.status is Status.PAUSED
    before, seen, show = task.percent, [], q._progress
    youtube.site.rate = 1_500_000

    def progress(t, p):
        show(t, p)
        seen.append(t.percent)
    q._progress = progress
    q.resume(task.id)
    assert q.wait(30) and task.status is Status.DONE, task.error
    assert before > 20 and min(seen) >= before
    assert len(set(seen)) > 5                    # it does not stand still either
