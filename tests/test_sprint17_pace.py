"""US-64: more downloads at once while that makes them faster, fewer when a site cannot take so many."""
import os
import shutil
import threading
import time

import pytest
from range_server import RangeServer, write_feed

from blokimusic.core import conversion, engine, pace, queue
from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.job import Job
from blokimusic.core.models import DownloadRequest, DownloadResult, Mode, Status
from blokimusic.core.pace import Pace
from blokimusic.core.playlist import Item, run_items
from blokimusic.core.queue import DownloadQueue

MB = 1_000_000


# ---------------------------------------------------------------- the rule itself, on a clock of its own
class Line:
    """A pretended internet connection: every download gets `each` MB/s, all of them together at most `whole`."""

    def __init__(self, rows=3, items=8, each=1.0, whole=100.0):
        self.now = 1000.0
        self.pace = Pace(rows, items, lambda: self.now)
        self.each, self.whole = each, whole
        self.seen = []

    def run(self, seconds, more=True):
        for _ in range(seconds):
            self.now += 1
            self.pace.arrived(int(MB * min(self.whole, self.each * self.pace.rows)))
            self.pace.tick(more)
            self.seen.append(self.pace.rows)
        return self.pace.rows


def test_it_goes_up_while_that_is_faster():
    line = Line()
    assert line.run(120) == 15 and line.pace.items == pace.TOP       # two at a time from 3
    assert line.seen == sorted(line.seen) and line.seen[10] > 3


def test_it_stops_where_the_connection_is_full():
    line = Line(whole=7.0)
    line.run(300)
    assert max(line.seen) == 9                           # tried once in a while...
    assert sum(r == 7 for r in line.seen[60:]) > 200     # ...but 7 is where it stays


def test_a_line_that_is_full_already_stays_at_the_settings():
    line = Line(whole=2.0)
    line.run(300)
    assert set(line.seen) == {3, 5} and line.seen.count(5) < 60


def test_nothing_changes_while_nothing_waits():
    line = Line()
    assert line.run(100, more=False) == 3


def test_what_came_before_a_break_is_not_compared():
    line = Line()
    line.run(6)                                          # one step made, on trial
    assert line.pace.rows == 5
    line.run(20, more=False)
    line.each = 0.1                                      # the next downloads are from a slow site
    line.run(8)
    assert line.pace.rows >= 5


def test_two_downloads_in_trouble_halve_it_and_it_comes_back_slowly():
    line = Line()
    line.run(120)
    assert not line.pace.trouble(16, 'a')                # one alone may be its own fault
    line.now += 2
    assert line.pace.trouble(16, 'b')
    assert line.pace.rows == 7
    assert not line.pace.trouble(16, 'c') and not line.pace.trouble(16, 'd')     # begun before that
    line.seen.clear()
    line.run(20)
    assert set(line.seen) == {7}
    line.run(500)
    assert max(line.seen) == 13                          # what led to trouble is not tried again so soon
    line.run(400)
    assert line.pace.rows == 15                          # but later it is


def test_the_same_download_failing_again_and_again_slows_nothing_down():
    line = Line()
    for _ in range(10):
        line.now += 1
        assert not line.pace.trouble(8, 'bad')
    line.now += 100
    assert not line.pace.trouble(8, 'other')             # long after
    assert line.pace.rows == 3


def test_it_can_go_below_the_settings_and_back_to_them():
    line = Line()
    line.pace.trouble(8, 'a')
    assert line.pace.trouble(8, 'b')
    assert (line.pace.rows, line.pace.items) == (1, 4)
    line.run(29)
    assert line.pace.items == 4
    line.run(61)
    assert (line.pace.rows, line.pace.items) == (3, 8)


def test_taken_for_a_robot_one_from_youtube_is_left_for_ten_minutes():
    line = Line()
    line.run(60)
    rows = line.pace.rows
    assert rows > 3 and line.pace.youtube == pace.YOUTUBE
    assert line.pace.trouble(8, 'a', robot=True)
    assert line.pace.youtube == 1 and line.pace.rows == rows     # the other sites have nothing to do with it
    line.pace.idle()                                     # also for the downloads added after these
    line.run(590)
    assert line.pace.youtube == 1
    line.run(20)
    assert line.pace.youtube == 3                        # and back in steps
    line.run(30)
    assert line.pace.youtube == 5
    line.run(200)
    assert line.pace.youtube == pace.YOUTUBE


def test_more_from_youtube_only_by_the_users_choice():
    assert Pace(3, 3).youtube == pace.YOUTUBE and Pace(12, 3).youtube == 12


def test_an_empty_queue_forgets_how_far_it_went():
    line = Line()
    line.run(60)
    line.pace.idle()
    assert line.pace.rows == 3


# ---------------------------------------------------------------- in the queue
@pytest.fixture()
def quickly(monkeypatch):
    """The same in a tenth of the time."""
    monkeypatch.setattr(queue, 'BEAT', 0.05)
    monkeypatch.setattr(queue, 'WAIT_AGAIN', 0.3)
    for name in ('SETTLE', 'LOOK', 'REST', 'CALM', 'REMEMBER', 'TOGETHER', 'DEAF'):
        monkeypatch.setattr(pace, name, getattr(pace, name) / 20)


class Site:
    """An engine whose downloads bring `each` bytes/s each; a site that takes `most` at once refuses more."""

    def __init__(self, took=0.6, most=99, robot=False, whole=99):
        self.took, self.most, self.robot, self.whole = took, most, robot, whole
        self.lock = threading.Lock()
        self.now, self.peak, self.refused, self.pieces = 0, 0, 0, []

    def one(self, job, position, cancel):
        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)
            ok = self.now <= self.most
            self.refused += not ok
        try:
            if not ok:
                time.sleep(0.05)
                job.trouble(position, self.robot)
                return False
            end = time.monotonic() + self.took
            while time.monotonic() < end and not cancel.is_set():
                time.sleep(0.02)
                job.arrived(int(20_000 * min(1.0, self.whole / max(1, self.now))))
            return True
        finally:
            with self.lock:
                self.now -= 1

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        self.pieces.append(job.pieces)
        if ':' in req.url and req.url.startswith('lista'):
            def worker(next_item):
                while (item := next_item()) is not None:
                    self.one(job, item.index, cancel)
            run_items([Item(i, i, {}) for i in range(1, int(req.url.split(':')[1]) + 1)], worker, job.slots,
                      cancel.is_set)
        elif not self.one(job, 0, cancel):
            error = BlokiMusicError('A szerver elutasította a letöltést.')
            error.busy = not self.robot
            raise error
        return DownloadResult(['x'], '')


def _fill_one(q, url):
    return q.add(DownloadRequest(url=url, output_dir='.'))


def _fill(q, n, url='https://pelda.hu/{}'):
    return [q.add(DownloadRequest(url=url.format(i), output_dir='.')) for i in range(n)]


def test_more_rows_run_when_that_helps(quickly):
    site = Site()
    q = DownloadQueue(site, max_parallel=3, list_parallel=3, auto=True)
    tasks = _fill(q, 80)
    assert q.wait(40) and all(t.status is Status.DONE for t in tasks)
    assert 9 <= site.peak <= pace.TOP
    assert q._running == q._rows == 0
    assert min(site.pieces) < 8 and max(site.pieces) * 3 <= pace.CONNECTIONS     # fewer connections for each then


def test_without_it_the_settings_are_the_limit(quickly):
    site = Site(took=0.2)
    q = DownloadQueue(site, max_parallel=3)
    _fill(q, 30)
    assert q.wait(20) and site.peak == 3 and site.pieces == [None] * 30


def test_a_list_gets_more_places_too(quickly):
    site = Site(took=0.3)
    q = DownloadQueue(site, max_parallel=1, list_parallel=4, auto=True)
    task = _fill(q, 1, 'lista:120')[0]
    assert q.wait(40) and task.status is Status.DONE
    assert 8 <= site.peak <= pace.TOP and q._running == 0


TUBE = 'https://www.youtube.com/watch?v={}'
SPOTIFY = 'https://open.spotify.com/track/{:022d}'       # its sound comes from YouTube too (US-67)


@pytest.mark.parametrize('links', [[TUBE], [SPOTIFY], [TUBE, SPOTIFY]])
def test_youtube_keeps_to_its_own_limit(quickly, links):
    site = Site(took=0.3)
    q = DownloadQueue(site, max_parallel=3, list_parallel=3, auto=True)
    for i in range(70):
        _fill_one(q, links[i % len(links)].format(i))
    assert q.wait(40) and 5 <= site.peak <= pace.YOUTUBE


def test_other_sites_go_on_beside_a_full_youtube(quickly):
    site = Site(took=0.4)
    q = DownloadQueue(site, max_parallel=8, auto=True)
    _fill(q, 20, 'https://youtu.be/{}')
    other = _fill(q, 1)[0]
    q._pace._level = 4                                   # 12 may run, 8 of them from YouTube
    q._pump()
    assert other.running
    q.cancel_all()
    assert q.wait(10)


def test_a_site_that_takes_only_a_few_gets_a_few_and_no_row_is_lost(quickly):
    site = Site(took=0.4, most=6)
    q = DownloadQueue(site, max_parallel=3, list_parallel=3, auto=True)
    tasks = _fill(q, 70)
    assert q.wait(60)
    assert site.peak > 6 and site.refused                # it found out how many are too many...
    assert [t.status for t in tasks] == [Status.DONE] * 70       # ...and those came again
    assert site.refused < 20


def test_a_row_does_not_come_again_for_ever(quickly):
    site = Site(took=1.5, most=1)
    q = DownloadQueue(site, max_parallel=2, auto=True)
    first, second = _fill(q, 2)
    assert q.wait(20)
    assert first.status is Status.DONE
    assert second.status is Status.ERROR and second.again == queue.TIMES_AGAIN and second.error


def test_alone_it_is_not_the_number_that_is_wrong(quickly):
    site = Site(most=0)
    q = DownloadQueue(site, max_parallel=3, auto=True)
    task = _fill(q, 1)[0]
    assert q.wait(5) and task.status is Status.ERROR and task.again == 0


def test_a_row_waiting_to_come_again_can_be_paused_cancelled_and_retried(quickly, monkeypatch):
    monkeypatch.setattr(queue, 'WAIT_AGAIN', 60)
    site = Site(took=2, most=1)
    q = DownloadQueue(site, max_parallel=2, auto=True)
    first, second = _fill(q, 2)
    end = time.time() + 5
    while second.status is not Status.QUEUED and time.time() < end:
        time.sleep(0.01)
    assert second.status is Status.QUEUED and second.again == 1 and not second.error and second.held_back
    assert q.pause(second.id) and second.status is Status.PAUSED
    assert q.resume(second.id) and second.status is Status.QUEUED
    q.cancel(second.id)
    assert second.status is Status.CANCELLED
    q.cancel(first.id)
    assert q.wait(5)
    site.most = 9
    assert q.retry(second.id) and q.wait(5) and second.status is Status.DONE     # at once
    assert not second.held_back


def test_taken_for_a_robot_the_row_does_not_ask_again(quickly):
    site = Site(took=0.5, most=2, robot=True)
    q = DownloadQueue(site, max_parallel=3, auto=True)
    tasks = _fill(q, 8, TUBE)
    assert q.wait(30)
    assert site.refused == 1 and sum(t.status is Status.ERROR for t in tasks) == 1


def _running(tasks):
    return sum(t.running for t in tasks)


@pytest.mark.parametrize('link', [TUBE, SPOTIFY])
def test_a_robot_check_while_a_link_is_looked_up_leaves_one_from_youtube(quickly, monkeypatch, link):
    """On the owner's PC the question came in the complete lookup in the background; nobody told the queue."""
    monkeypatch.setattr(pace, 'REMEMBER', 60)
    site = Site(took=0.3)
    q = DownloadQueue(site, max_parallel=3, auto=True)
    site.on_robot()                                      # nothing is running yet
    tube, other = _fill(q, 5, link), _fill(q, 30)
    most = both = 0
    while not all(t.finished for t in tube):
        most, both = max(most, _running(tube)), max(both, _running(other))
        time.sleep(0.01)
    assert most == 1 and both >= 3                       # the other sites go on as before
    assert q.wait(20) and all(t.status is Status.DONE for t in tube + other)


def test_a_list_from_youtube_gives_its_places_back_then(quickly, monkeypatch):
    monkeypatch.setattr(pace, 'REMEMBER', 60)
    site = Site(took=0.3)
    q = DownloadQueue(site, max_parallel=1, list_parallel=4, auto=True)
    monkeypatch.setattr(queue, 'sound_from_youtube', lambda url: True)
    task = _fill(q, 1, 'lista:60')[0]
    end = time.monotonic() + 5
    while site.now < 4 and time.monotonic() < end:
        time.sleep(0.01)
    assert site.now >= 4
    site.on_robot()
    time.sleep(0.8)
    assert site.now == 1 and task.running
    q.cancel_all()
    assert q.wait(5)


def test_with_a_fixed_number_the_robot_check_changes_nothing(quickly):
    site = Site(took=0.3)
    q = DownloadQueue(site, max_parallel=3)
    site.on_robot()
    _fill(q, 6, TUBE)
    assert q.wait(10) and site.peak == 3


def test_the_setting_can_be_changed_while_downloading(quickly):
    site = Site(took=0.3)
    q = DownloadQueue(site, max_parallel=2, auto=False)
    _fill(q, 60)
    time.sleep(0.5)
    assert site.peak == 2
    q.set_max_parallel(2, 2, auto=True)
    time.sleep(0.1)
    assert q._pace._bytes                                # also from those that were running already
    time.sleep(2.4)
    assert site.peak > 4
    q.set_max_parallel(1, 1, auto=False)
    time.sleep(0.8)
    assert site.now <= 1
    q.cancel_all()
    assert q.wait(10)


def test_no_more_while_every_processor_is_converting(quickly, monkeypatch):
    monkeypatch.setattr(conversion.os, 'cpu_count', lambda: 2)
    conversion._running.update({-1, -2})
    try:
        site = Site(took=0.2)
        q = DownloadQueue(site, max_parallel=2, auto=True)
        _fill(q, 30)
        assert q.wait(20) and site.peak == 2
    finally:
        conversion._running.difference_update({-1, -2})


# ---------------------------------------------------------------- with the real engine
@pytest.fixture()
def site(media_root, tmp_path):
    root = tmp_path / 'oldal'
    root.mkdir()
    for i in range(24):
        shutil.copy(os.path.join(media_root, 'song.m4a'), root / f'd{i}.m4a')
    s = RangeServer(str(root), rate=60_000)
    yield s
    s.close()


def _song(url, out):
    return DownloadRequest(url=url, output_dir=str(out), mode=Mode.AUDIO, audio_format='m4a',
                           embed_thumbnail=False, retries=0)


def test_the_bytes_that_arrive_are_counted_once(site, tmp_path):
    job, got = Job(), []
    job.arrived = got.append
    Engine().download(_song(f'{site.url}/d0.m4a', tmp_path / 'ki'), job=job)
    size = os.path.getsize(os.path.join(site.root, 'd0.m4a'))
    assert 0.6 * size < sum(got) <= size


def test_real_downloads_find_the_most_a_site_takes(site, tmp_path, quickly, monkeypatch):
    """It answers 503 when more than five songs are loading."""
    monkeypatch.setattr(engine, 'LATER_WAIT', 0.2)
    serve = site.serve

    def limited(h, body=True):
        if body and len(site.active) >= 5:
            site.fail.setdefault(h.path, []).append(503)
        serve(h, body)

    site.serve = limited
    q = DownloadQueue(Engine(), max_parallel=2, list_parallel=2, auto=True)
    tasks = [q.add(_song(f'{site.url}/d{i}.m4a', tmp_path / 'ki')) for i in range(24)]
    assert q.wait(90)
    assert [t.error for t in tasks] == [''] * 24
    assert len(os.listdir(tmp_path / 'ki')) == 24
    assert site.peak >= 4


def test_a_refused_song_of_a_list_is_told_to_the_queue(site, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, 'LATER_WAIT', 0.1)
    site.rate = 0
    url = write_feed(site.root, site.url, [(f'Dal {i}', f'd{i}.m4a') for i in range(3)])
    site.fail['/d1.m4a'] = [503] * 40
    job, told = Job(), []
    job.trouble = lambda position, robot: told.append((position, robot))
    req = _song(url, tmp_path / 'ki')
    req.playlist = True
    result = Engine().download(req, job=job)
    assert len(result.files) == 2 and set(told) == {(2, False)}


@pytest.mark.parametrize('text, told', [
    ('HTTP Error 429: Too Many Requests', [(0, False)]), ('HTTP Error 503: Service Unavailable', [(0, False)]),
    ('The read operation timed out', [(0, False)]), ('Sign in to confirm you’re not a bot', [(0, True)]),
    ('HTTP Error 404: Not Found', []), ('Unsupported URL', []), ('Postprocessing: Conversion failed!', []),
])
def test_what_counts_as_trouble(text, told):
    job, seen = Job(), []
    job.trouble = lambda position, robot: seen.append((position, robot))
    Engine()._tell_trouble(job, 0, text)
    assert seen == told
