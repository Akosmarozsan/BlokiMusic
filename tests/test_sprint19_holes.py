"""US-58: a video that comes in pieces is whole, or the program says that something is missing. No FFmpeg needed."""
import copy
import os
import threading
import time

import pytest
from range_server import RangeServer
from test_sprint12_pause_files import _hls, _parts, _req
from yt_dlp.extractor.generic import GenericIE

from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.job import DownloadPaused, Job
from blokimusic.core.models import DownloadResult, Progress, Status
from blokimusic.core.queue import DownloadQueue, Task
from blokimusic.core.saved_queue import SavedQueue

PIECE = 200_000


class Site(RangeServer):
    """`down`: while it is set, every connection breaks without an answer, as when the network is gone."""

    def __init__(self, root):
        super().__init__(root)
        self.down = threading.Event()
        self.broken = 0
        self.pages = {}                      # what yt-dlp finds out about a link: its last part -> the data

    def serve(self, h, body=True):
        if self.down.is_set():
            self.broken += 1
            h.close_connection = True
            return
        super().serve(h, body)


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    (tmp_path / 'www').mkdir()
    s = Site(tmp_path / 'www')
    monkeypatch.setattr(GenericIE, '_real_extract', lambda ie, url: copy.deepcopy(s.pages[url.rpartition('/')[2]]))
    yield s
    s.close()


def _film(site, tmp_path, kind='map', connections=1, retries=2):
    """A request for a stream in 12 pieces, the state of its download, and what the whole of it must be."""
    job, want = _hls(site, kind)
    site.pages['film'] = job.info
    req = _req(site, tmp_path / 'ki')
    req.url, req.concurrent_fragments, req.retries = f'{site.url}/film', connections, retries
    return req, Job(), want


def _read(path):
    with open(path, 'rb') as f:
        return f.read()


def _without(want, piece, kind):
    start = (900 if kind == 'map' else 0) + piece * PIECE
    return want[:start] + want[start + PIECE:]


@pytest.mark.parametrize('connections', [1, 4])
@pytest.mark.parametrize('kind', ['map', 'aes', 'sima'])
def test_a_missing_piece_is_told(site, tmp_path, kind, connections):
    req, job, want = _film(site, tmp_path, kind, connections)
    site.fail['/d05.ts'] = [404] * 1000
    res = Engine().download(req, job=job)
    assert _read(res.files[0]) == _without(want, 5, kind)            # what there is of it is kept, in order
    assert res.incomplete == [('Film', 1)]


@pytest.mark.parametrize('connections', [1, 4])
def test_a_piece_that_comes_later_after_all_leaves_no_hole(site, tmp_path, connections):
    req, job, want = _film(site, tmp_path, connections=connections)
    site.fail['/d05.ts'] = [404] * (req.retries + 1)                 # yt-dlp would have left it out here
    seen = []
    res = Engine().download(req, lambda p: seen.append(p.retry), job=job)
    assert _read(res.files[0]) == want and res.incomplete == []
    assert max(seen) == 1 and len(site.requests('d02.ts')) == 1      # tried again from there, not from the beginning


@pytest.mark.parametrize('connections', [1, 4])
def test_a_short_loss_of_the_network_leaves_no_hole(site, tmp_path, connections):
    req, job, want = _film(site, tmp_path, connections=connections, retries=10)
    site.rate = 1_000_000
    timer = threading.Timer(2.0, site.down.clear)

    def cut(p: Progress):
        if p.status is Status.DOWNLOADING and p.percent > 30 and not timer.ident:
            site.down.set()
            timer.start()
    res = Engine().download(req, cut, job=job)
    assert site.broken and _read(res.files[0]) == want and res.incomplete == []


@pytest.mark.parametrize('connections', [1, 4])
def test_without_network_there_is_an_error_and_no_file_full_of_holes(site, tmp_path, connections):
    req, job, _ = _film(site, tmp_path, connections=connections, retries=1)
    site.rate = 1_000_000

    def cut(p: Progress):
        if p.status is Status.DOWNLOADING and p.percent > 30:
            site.down.set()
    with pytest.raises(BlokiMusicError) as e:
        Engine().download(req, cut, job=job)
    assert 'kapcsolat' in str(e.value) and not _parts(tmp_path / 'ki')


@pytest.mark.parametrize('connections', [1, 4])
def test_pause_does_not_wait_for_the_network(site, tmp_path, connections):
    req, job, want = _film(site, tmp_path, connections=connections, retries=10)
    site.rate = 1_000_000

    def cut(p: Progress):
        if p.percent > 30:
            site.down.set()
    failed = []

    def run():
        try:
            Engine().download(req, cut, job=job)
        except DownloadPaused as e:
            failed.append(e)
    t = threading.Thread(target=run)
    t.start()
    while site.broken < 3:                                           # it is waiting now
        time.sleep(0.02)
    job.pause.set()
    t0 = time.monotonic()
    t.join(10)
    assert failed and time.monotonic() - t0 < 1
    job.pause.clear()
    site.down.clear()
    assert _read(Engine().download(req, job=job).files[0]) == want


def test_what_is_missing_is_not_forgotten_over_a_pause_and_a_restart(site, tmp_path):
    req, job, want = _film(site, tmp_path)
    site.fail['/d03.ts'] = [404] * 1000
    task = Task(req, 'Film', job=job)

    def after_the_hole(p: Progress):
        if job.holes and p.percent > 60:
            job.pause.set()
    with pytest.raises(DownloadPaused):
        Engine().download(req, after_the_hole, job=job)
    task.status = Status.PAUSED
    saved = SavedQueue(str(tmp_path / 'b' / 'queue.json'))
    saved.save([task])
    saved.close()
    back, = SavedQueue(str(tmp_path / 'b' / 'queue.json')).load()
    assert back.job.holes == {0: 1}
    back.job.pause.clear()
    res = Engine().download(back.request, job=back.job)
    assert _read(res.files[0]) == _without(want, 3, 'map') and res.incomplete == [('Film', 1)]


def test_the_items_of_a_list_are_told_one_by_one(site, tmp_path):
    req, job, _ = _film(site, tmp_path)
    for n in (1, 2):
        site.pages[f'film{n}'] = site.pages['film'] | {'id': f'v{n}', 'title': f'Film {n}'}
    site.pages['film'] = {'_type': 'playlist', 'id': 'l', 'title': 'Lista', 'entries': [
        {'_type': 'url', 'url': f'{site.url}/film{n}', 'title': f'Film {n}'} for n in (1, 2)]}
    req.playlist, seen = True, []
    fail, real = [404] * 1000, site.serve

    def second_only(h, body=True):
        if h.path == '/d05.ts' and len(seen) and seen[-1].playlist_done:
            site.fail['/d05.ts'] = fail
        real(h, body)
    site.serve = second_only
    res = Engine().download(req, seen.append, job=job)
    assert [os.path.basename(f) for f in res.files] == ['01 - Film 1.ts', '02 - Film 2.ts']
    assert res.incomplete == [('Film 2', 1)] and res.failed == []


def test_the_row_knows_it():
    class Fake:
        def download(self, req, progress, cancel, job=None):
            return DownloadResult([], 'Film', incomplete=[('Film', 2)])
    q = DownloadQueue(Fake())
    task = q.add(_req(type('S', (), {'url': 'u'}), '.'))
    assert q.wait(10) and task.status is Status.DONE and task.incomplete == [('Film', 2)]
