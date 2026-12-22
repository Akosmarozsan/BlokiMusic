"""Sprint 13: US-55 a playlist's own limit in the queue, US-57 the quick YouTube lookup with its fallback."""
import json
import threading
import time

import pytest

from blokimusic.core.models import DownloadRequest, DownloadResult, Status
from blokimusic.core.playlist import Item, run_items
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.settings import Settings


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
