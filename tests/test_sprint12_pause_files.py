"""Sprint 12, US-53: what a pause or a cancel leaves on the disk. No FFmpeg and no network needed, so the
release build runs these on Windows too, where an open file can be neither deleted nor continued safely."""
import json
import os
import threading
import time

import pytest
from Cryptodome.Cipher import AES
from Cryptodome.Util.Padding import pad
from yt_dlp.utils import DownloadCancelled

from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.fragments import cut_into_pieces
from blokimusic.core.job import DownloadPaused, Job
from blokimusic.core.models import DownloadRequest, DownloadResult, Progress, Status
from blokimusic.core.queue import DownloadQueue, Task
from range_server import RangeServer

SIZE = 3_000_000


@pytest.fixture
def site(tmp_path):
    (tmp_path / 'www').mkdir()
    (tmp_path / 'www' / 'nagy.mp4').write_bytes(os.urandom(SIZE))
    s = RangeServer(tmp_path / 'www', rate=2_000_000)
    yield s
    s.close()


def _parts(folder) -> dict[str, int]:
    return {n: os.path.getsize(os.path.join(d, n)) for d, _, names in os.walk(folder) for n in names}


def _stop_at(percent: float, event: threading.Event):
    def on_progress(p: Progress):
        if p.status is Status.DOWNLOADING and p.percent >= percent:
            event.set()
    return on_progress


def _req(site, folder) -> DownloadRequest:
    return DownloadRequest(url=f'{site.url}/nagy.mp4', output_dir=str(folder), embed_thumbnail=False)


def test_pause_keeps_the_half_file_written_out_and_closed(site, tmp_path):
    out, job = tmp_path / 'ki', Job()
    with pytest.raises(DownloadPaused):
        Engine().download(_req(site, out), _stop_at(30, job.pause), job=job)
    (name, size), = _parts(out).items()
    assert name.endswith('.part') and 0.3 * SIZE <= size < SIZE
    path = os.path.join(job.folder, name)
    with open(path, 'rb') as f, open(os.path.join(site.root, 'nagy.mp4'), 'rb') as g:
        assert f.read() == g.read(size)                    # exactly the beginning of the file
    os.replace(path, path + '2')                           # fails on Windows while the file is open
    job.discard()
    assert os.listdir(out) == [] and job.folder is None


def test_cancel_leaves_nothing_behind(site, tmp_path):
    out, cancel = tmp_path / 'ki', threading.Event()
    with pytest.raises(DownloadCancelled):
        Engine().download(_req(site, out), _stop_at(30, cancel), cancel)
    assert os.listdir(out) == []


def test_cancelling_a_paused_download_deletes_its_half_file(site, tmp_path):
    out = tmp_path / 'ki'
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(_req(site, out))
    end = time.time() + 20
    while task.percent < 20 and time.time() < end:
        time.sleep(0.01)
    assert q.pause(task.id) and q.wait(20)
    assert task.status is Status.PAUSED and task.percent >= 20 and _parts(out)
    q.cancel(task.id)
    assert task.status is Status.CANCELLED and os.listdir(out) == []


# ---- the queue with a stand-in engine: only the order of things matters here
class ScriptedEngine(Engine):
    """Each download runs until it is let go, paused or cancelled; records the order of the starts."""

    def __init__(self):
        super().__init__()
        self.started: list[str] = []
        self.go: dict[str, threading.Event] = {}

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        self.started.append(req.url)
        go = self.go.setdefault(req.url, threading.Event())
        while not go.wait(0.005):
            if cancel.is_set():
                raise DownloadCancelled('cancelled')
            if job.pause.is_set():
                raise DownloadPaused
            on_progress(Progress(Status.DOWNLOADING, 50.0, speed=1000.0, eta=3))
        return DownloadResult([], req.url)


def _until(cond, timeout=5.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


@pytest.fixture
def scripted(tmp_path):
    eng = ScriptedEngine()
    q = DownloadQueue(eng, max_parallel=1)

    def add(name: str) -> Task:
        eng.go[name] = threading.Event()
        return q.add(DownloadRequest(url=name, output_dir=str(tmp_path)), name)
    yield q, eng, add
    q.cancel_all()
    q.wait(5)


def test_a_paused_download_makes_room_and_continues_at_its_place(scripted):
    q, eng, add = scripted
    a, b, c = add('a'), add('b'), add('c')
    assert _until(lambda: a.percent == 50.0)
    assert q.pause(a.id) and _until(lambda: a.status is Status.PAUSED and b.running)
    assert a.percent == 50.0 and a.speed is None and not a.finished     # what it had stays visible
    assert q.pause(a.id) is False                                       # already paused
    assert q.resume(a.id) and a.status is Status.QUEUED                 # b still has the only place
    eng.go['b'].set()
    assert _until(lambda: a.running)                                    # a comes before c
    assert c.status is Status.QUEUED and eng.started == ['a', 'b', 'a']


def test_pause_and_continue_a_waiting_download(scripted):
    q, eng, add = scripted
    a, b, c = add('a'), add('b'), add('c')
    assert q.pause(b.id) and b.status is Status.PAUSED
    eng.go['a'].set()
    assert _until(lambda: c.running) and b.status is Status.PAUSED      # the paused one is passed over
    assert q.resume(b.id) and b.status is Status.QUEUED
    assert q.resume(b.id) is False


def test_pause_all_and_resume_all(scripted):
    q, eng, add = scripted
    tasks = [add(n) for n in 'abc']
    assert _until(lambda: tasks[0].percent == 50.0)
    q.pause_all()
    assert _until(lambda: all(t.status is Status.PAUSED for t in tasks))
    time.sleep(0.05)
    assert eng.started == ['a']                                         # none slipped through
    q.resume_all()
    assert _until(lambda: tasks[0].running)
    assert [t.status for t in tasks[1:]] == [Status.QUEUED] * 2


def test_resume_before_the_pause_took_effect(tmp_path):
    q = DownloadQueue(ScriptedEngine(), max_parallel=1)
    hold, seen = threading.Event(), threading.Event()

    class Slow(ScriptedEngine):
        def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
            self.started.append(req.url)
            if len(self.started) == 1:
                seen.set()
                hold.wait(5)                    # still busy when the user already continues
                raise DownloadPaused
            return DownloadResult([], '')
    q.engine = eng = Slow()
    t = q.add(DownloadRequest(url='x', output_dir=str(tmp_path)))
    assert seen.wait(5)
    assert q.pause(t.id) and t.pausing
    assert q.resume(t.id) and not t.pausing
    hold.set()
    assert q.wait(5) and t.status is Status.DONE and len(eng.started) == 2


def test_cancel_while_pausing(scripted):
    q, eng, add = scripted
    a = add('a')
    assert _until(lambda: a.percent == 50.0)
    q.pause(a.id)
    q.cancel(a.id)
    assert _until(lambda: a.status is Status.CANCELLED)


def test_move_changes_who_comes_next(scripted):
    q, eng, add = scripted
    a, b, c, d = (add(n) for n in 'abcd')
    assert q.move(d.id, b.id) and [t.title for t in q.tasks] == ['a', 'd', 'b', 'c']
    assert q.move(b.id, None) and [t.title for t in q.tasks] == ['a', 'd', 'c', 'b']
    assert q.move(b.id, None) is False                                  # already the last one
    assert q.move(b.id, b.id) is False and q.move(999, a.id) is False and q.move(b.id, 999) is False
    for n in 'adcb':
        assert _until(lambda n=n: eng.started[-1:] == [n]), (n, eng.started)
        eng.go[n].set()
    assert q.wait(5) and eng.started == ['a', 'd', 'c', 'b']


def test_free_places_go_to_waiting_downloads_first(scripted):
    q, eng, add = scripted
    a = add('a')
    assert _until(lambda: a.job.slots)
    places = a.job.slots
    q.set_max_parallel(3)
    assert places.borrow() and places.borrow() and not places.borrow()                 # 1 running + 2 lent = 3
    assert not places.wanted()
    b = add('b')
    assert b.status is Status.QUEUED and places.wanted() and not places.borrow()
    places.give_back()
    assert _until(lambda: b.running) and not places.wanted()
    q.set_max_parallel(1)
    assert places.wanted()                                                   # fewer places: hand it back
    places.give_back()
    assert a.running


def test_running_rows_are_not_redrawn_for_every_block(tmp_path):
    class Chatty(Engine):
        def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
            for i in range(5000):
                on_progress(Progress(Status.DOWNLOADING, i / 50))
            on_progress(Progress(Status.PROCESSING, 100.0))
            return DownloadResult([], '')
    seen = []
    q = DownloadQueue(Chatty(), 1, lambda t: seen.append(t.status))
    t = q.add(DownloadRequest(url='x', output_dir=str(tmp_path)))
    assert q.wait(20) and t.status is Status.DONE
    assert len(seen) < 100 and Status.PROCESSING in seen and seen[-1] is Status.DONE


# ---- US-52: a YouTube file in pieces
def _yt(size, **kw):
    return {'url': 'https://x.test/v?itag=137', 'protocol': 'https', 'filesize': size,
            'downloader_options': {'http_chunk_size': 10 << 20}, **kw}


@pytest.mark.parametrize('size, connections', [(200 << 20, 4), ((40 << 20) + 1, 4), (4_100_000, 4), (3 << 20, 8)])
def test_pieces_cover_the_file_exactly(size, connections):
    f = _yt(size)
    assert cut_into_pieces(f, connections) is True
    ranges = [tuple(map(int, p['url'].split('range=')[1].split('-'))) for p in f['fragments']]
    assert ranges[0][0] == 0 and ranges[-1][1] == size - 1
    assert all(b[0] == a[1] + 1 for a, b in zip(ranges, ranges[1:]))
    assert max(b - a + 1 for a, b in ranges) <= 10 << 20                # never more than yt-dlp's own chunk
    assert f['protocol'] == 'http_dash_segments' and 'downloader_options' not in f


@pytest.mark.parametrize('fmt, connections', [
    (_yt(50 << 20), 1), (_yt(None), 4), (_yt(500_000), 4), (_yt(50 << 20, protocol='m3u8_native'), 4),
    (_yt(50 << 20, downloader_options={}), 4)])
def test_what_is_left_alone(fmt, connections):
    before = dict(fmt)
    assert cut_into_pieces(fmt, connections) is False and fmt == before


def _youtube_job(site) -> Job:
    """The analysis of a YouTube video whose only stream is the file of the local server."""
    job = Job()
    job.info = {'_type': 'video', 'id': 'v1', 'title': 'Nagy videó', 'extractor': 'youtube', 'extractor_key': 'Youtube',
                'webpage_url': f'{site.url}/nagy.mp4', 'formats': [{
                    'format_id': '137', 'ext': 'mp4', 'protocol': 'http', 'url': f'{site.url}/nagy.mp4?itag=137',
                    'vcodec': 'avc1', 'acodec': 'mp4a', 'height': 720, 'filesize': 4 * SIZE,
                    'downloader_options': {'http_chunk_size': 10 << 20}}]}
    return job


@pytest.mark.parametrize('connections', [(4, 2), (2, 4), (4, 1), (1, 4), (4, 1, 4), (1, 4, 2)])
def test_the_number_of_connections_may_change_while_paused(site, tmp_path, monkeypatch, connections):
    """The automatic retry uses one connection, and a playlist's share depends on the settings: the pieces
    are of another size after the pause than before it. The file used to come out damaged."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    data = os.urandom(4 * SIZE)
    with open(os.path.join(site.root, 'nagy.mp4'), 'wb') as f:
        f.write(data)
    site.rate = 6_000_000
    job, res, kept = _youtube_job(site), None, 0
    for n, number in enumerate(connections, start=1):
        req = _req(site, tmp_path / 'ki')
        req.concurrent_fragments = number
        job.pause.clear()
        site.log.clear()
        if n < len(connections):
            with pytest.raises(DownloadPaused):
                Engine().download(req, _stop_at(30 * n, job.pause), job=job)
            kept = _parts(tmp_path / 'ki').get('Nagy videó.mp4.part', 0)
        else:
            res = Engine().download(req, job=job)
    with open(res.files[0], 'rb') as f:
        same = f.read() == data
    assert same and min(site.requests('nagy.mp4')) >= kept             # it went on, it did not start again


def _ranges(fmt) -> list[tuple[int, int]]:
    return [tuple(map(int, p['url'].split('range=')[1].split('-'))) for p in fmt['fragments']]


def _half_file(path, have: int, index: int | None = None) -> None:
    with open(f'{path}.part', 'wb') as f:
        f.truncate(have)
    if index is not None:
        with open(f'{path}.ytdl', 'w') as f:
            f.write('{"downloader": {"current_fragment": {"index": %d}}}' % index)


def _index(path) -> int:
    with open(f'{path}.ytdl') as f:
        return json.load(f)['downloader']['current_fragment']['index']


MB = 1 << 20


def test_a_half_finished_file_keeps_its_pieces(tmp_path):
    path = str(tmp_path / 'a[1].f137.mp4')
    first, later = _yt(40 * MB), _yt(40 * MB)
    assert cut_into_pieces(first, 4, path) and _ranges(first)[0] == (0, 5 * MB - 1)
    later_piece = tmp_path / 'a[1].f137.mp4.part-Frag3'       # here already, the ones before it are not
    later_piece.write_bytes(b'x')
    assert cut_into_pieces(later, 2, path) and _ranges(later) == _ranges(first) and later_piece.exists()
    _half_file(path, 10 * MB, index=2)
    later = _yt(40 * MB)
    assert cut_into_pieces(later, 8, path) and _ranges(later) == _ranges(first) and _index(path) == 2


@pytest.mark.parametrize('index', [None, 1])
def test_what_came_in_one_go_counts_as_one_piece(tmp_path, index):
    """Also when the program was stopped between writing a piece and noting it down (index 1, 7 MB there)."""
    path = str(tmp_path / 'a.mp4')
    if index:
        cut_into_pieces(_yt(40 * MB), 4, path)
    _half_file(path, 7 * MB, index)
    (tmp_path / 'a.mp4.part-Frag3').write_bytes(b'x')
    fmt = _yt(40 * MB)
    assert cut_into_pieces(fmt, 4, path) and _index(path) == 1
    assert _ranges(fmt)[:2] == [(0, 7 * MB - 1), (7 * MB, 12 * MB - 1)] and _ranges(fmt)[-1][1] == 40 * MB - 1
    assert not (tmp_path / 'a.mp4.part-Frag3').exists()       # that was another piece


@pytest.mark.parametrize('size', [30 * MB, 50 * MB])
def test_the_beginning_of_another_file_is_not_continued(tmp_path, size):
    path = str(tmp_path / 'a.mp4')
    cut_into_pieces(_yt(40 * MB), 4, path)
    _half_file(path, 10 * MB, index=2)
    fmt = _yt(size)
    assert cut_into_pieces(fmt, 4, path) and _ranges(fmt)[0][0] == 0
    assert not os.path.exists(path + '.part') and not os.path.exists(path + '.ytdl')


# ---- streams that come in pieces from the site itself (HLS)
SEGMENTS = 12


def _hls(site, kind: str) -> tuple[Job, bytes]:
    """A stream in 12 pieces and what the whole of it must be. `kind`:
    'map': with a first piece that describes the others (fMP4, like YouTube's best 1080p);
    'aes': encrypted, the key in the open and each piece's number as its IV; 'range': all in one file."""
    www, plain = site.root, [os.urandom(200_000) for _ in range(SEGMENTS)]
    lines, first = ['#EXTM3U', '#EXT-X-VERSION:7', '#EXT-X-TARGETDURATION:5', '#EXT-X-MEDIA-SEQUENCE:0'], b''

    def write(name: str, data: bytes) -> None:
        with open(os.path.join(www, name), 'wb') as f:
            f.write(data)
    if kind == 'map':
        first = os.urandom(900)
        write('init.mp4', first)
        lines.append('#EXT-X-MAP:URI="init.mp4"')
    elif kind == 'aes':
        key = os.urandom(16)
        write('kulcs.bin', key)
        lines.append('#EXT-X-KEY:METHOD=AES-128,URI="kulcs.bin"')
    elif kind == 'range':
        write('egyben.ts', b''.join(plain))
    for n, data in enumerate(plain):
        lines.append('#EXTINF:5,')
        if kind == 'range':
            lines += [f'#EXT-X-BYTERANGE:{len(data)}' + ('@0' if n == 0 else ''), 'egyben.ts']
            continue
        if kind == 'aes':
            data = AES.new(key, AES.MODE_CBC, n.to_bytes(16, 'big')).encrypt(pad(data, 16))
        write(f'd{n:02}.ts', data)
        lines.append(f'd{n:02}.ts')
    write('film.m3u8', '\n'.join([*lines, '#EXT-X-ENDLIST', '']).encode())
    job = Job()
    job.info = {'_type': 'video', 'id': 'v1', 'title': 'Film', 'extractor': 'valami', 'extractor_key': 'Valami',
                'webpage_url': f'{site.url}/film.m3u8', 'formats': [{
                    'format_id': '616', 'ext': 'ts', 'protocol': 'm3u8_native', 'url': f'{site.url}/film.m3u8',
                    'vcodec': 'vp9', 'acodec': 'mp4a', 'height': 720}]}
    return job, first + b''.join(plain)


@pytest.mark.parametrize('connections', [1, 4])
@pytest.mark.parametrize('kind', ['map', 'aes', 'range'])
def test_a_stream_in_pieces_is_whole_after_two_quick_pauses(site, tmp_path, monkeypatch, kind, connections):
    """yt-dlp read the list of pieces differently when continuing: the first piece came again and set the
    count back (a second pause then doubled what was there), and the pieces before the pause were left out
    of the counting that gives the others their key and their place."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    site.rate = 1_000_000
    job, want = _hls(site, kind)
    req = _req(site, tmp_path / 'ki')
    req.concurrent_fragments = connections
    with pytest.raises(DownloadPaused):
        Engine().download(req, _stop_at(40, job.pause), job=job)
    kept = _parts(tmp_path / 'ki')['Film.ts.part']
    assert kept >= 3 * 200_000
    job.pause.clear()
    asked = len(site.log)

    def stop_in_the_next_piece(p: Progress):
        if any('/d' in path or path == '/egyben.ts' for path, _ in site.log[asked:]):
            job.pause.set()
    with pytest.raises(DownloadPaused):
        Engine().download(req, stop_in_the_next_piece, job=job)
    assert _parts(tmp_path / 'ki')['Film.ts.part'] < len(want)
    job.pause.clear()
    site.log.clear()
    res = Engine().download(req, job=job)
    with open(res.files[0], 'rb') as f:
        assert f.read() == want
    assert len([p for p, _ in site.log if p in ('/d00.ts', '/init.mp4')]) == 0      # what is here is not asked again


@pytest.mark.parametrize('connections', [1, 4])
def test_a_youtube_stream_with_a_refused_piece_is_not_called_ready(site, tmp_path, monkeypatch, connections):
    """yt-dlp leaves out what it cannot get, so a refused stream (US-57) would be a video full of holes."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    job, _ = _hls(site, 'map')
    job.info |= {'extractor': 'youtube', 'extractor_key': 'Youtube', 'webpage_url': f'{site.url}/nincs'}
    site.fail['/d05.ts'] = [403] * 1000
    req = _req(site, tmp_path / 'ki')
    req.url, req.concurrent_fragments, req.retries = f'{site.url}/nincs', connections, 1
    with pytest.raises(BlokiMusicError):
        Engine().download(req, job=job)
    assert os.listdir(tmp_path / 'ki') == []
