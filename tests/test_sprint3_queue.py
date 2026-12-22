"""US-08..US-11: queue, parallelism, cancel, error handling, playlists."""
import os
import threading
import time

import pytest
from yt_dlp.utils import DownloadCancelled

from blokimusic.core.engine import Engine
from blokimusic.core.models import DownloadRequest, Mode, Status
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.tagger import read_tags


@pytest.fixture(scope='module')
def playlist_page(media_root, server):
    with open(os.path.join(media_root, 'album.html'), 'w', encoding='utf-8') as f:
        f.write('<!doctype html><html><head><title>Teszt Album</title>'
                f'<meta property="og:image" content="{server}/cover.jpg"></head><body>'
                '<video src="/song.m4a"></video><video src="/clip.mp4"></video></body></html>')
    return f'{server}/album.html'


class SlowEngine(Engine):
    """Wraps the real engine but records how many downloads run at once."""

    def __init__(self):
        super().__init__()
        self.active = 0
        self.peak = 0
        self._l = threading.Lock()

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        with self._l:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(0.4)
            return super().download(req, on_progress, cancel, on_file, job)
        finally:
            with self._l:
                self.active -= 1


def test_queue_runs_in_parallel_up_to_limit(server, tmp_path):
    eng = SlowEngine()
    updates = []
    q = DownloadQueue(eng, max_parallel=2, on_update=lambda t: updates.append((t.id, t.status)))
    tasks = [q.add(DownloadRequest(url=f'{server}/clip.mp4', output_dir=str(tmp_path / str(i))), f'T{i}')
             for i in range(4)]
    assert q.wait(120)
    assert eng.peak == 2
    assert all(t.status is Status.DONE and len(t.files) == 1 for t in tasks)
    assert {s for _, s in updates} >= {Status.QUEUED, Status.DOWNLOADING, Status.DONE}


def test_cancel_running_leaves_no_files(server, tmp_path):
    cancel = threading.Event()
    seen = []

    def on_p(p):
        seen.append(p.status)
        if p.status is Status.DOWNLOADING:
            cancel.set()

    req = DownloadRequest(url=f'{server}/hls/master.m3u8', output_dir=str(tmp_path))
    with pytest.raises(DownloadCancelled):
        Engine().download(req, on_p, cancel)
    assert seen[-1] is Status.CANCELLED
    assert os.listdir(tmp_path) == []          # no partial file, temp folder removed


def test_queue_cancel_queued_and_running(server, tmp_path):
    q = DownloadQueue(SlowEngine(), max_parallel=1)
    t1 = q.add(DownloadRequest(url=f'{server}/hls/master.m3u8', output_dir=str(tmp_path / 'a')))
    t2 = q.add(DownloadRequest(url=f'{server}/clip.mp4', output_dir=str(tmp_path / 'b')))
    q.cancel(t2.id)
    assert t2.status is Status.CANCELLED
    q.cancel(t1.id)
    assert q.wait(60)
    assert t1.status is Status.CANCELLED and t2.status is Status.CANCELLED
    assert not os.path.exists(tmp_path / 'b') or os.listdir(tmp_path / 'b') == []


def test_error_is_reported_and_others_continue(server, tmp_path):
    q = DownloadQueue(max_parallel=2)
    bad = q.add(DownloadRequest(url=f'{server}/nincs-ilyen.mp4', output_dir=str(tmp_path / 'x')))
    good = q.add(DownloadRequest(url=f'{server}/clip.mp4', output_dir=str(tmp_path / 'y')))
    assert q.wait(60)
    assert bad.status is Status.ERROR and bad.error
    assert '404' in bad.error or 'nem' in bad.error.lower()
    assert good.status is Status.DONE


def test_unsupported_url_message(tmp_path):
    q = DownloadQueue()
    t = q.add(DownloadRequest(url='nem-link', output_dir=str(tmp_path)))
    assert q.wait(30)
    assert t.status is Status.ERROR and t.error


def test_playlist_info_and_download_with_track_numbers(playlist_page, tmp_path):
    mi = Engine().fetch_info(playlist_page)
    assert mi.is_playlist and mi.entry_count == 2
    req = DownloadRequest(url=playlist_page, output_dir=str(tmp_path), mode=Mode.AUDIO,
                          audio_format='mp3', playlist=True)
    res = Engine().download(req)
    assert len(res.files) == 2
    files = sorted(res.files)
    assert os.path.basename(os.path.dirname(files[0])) == 'Teszt Album'
    assert os.path.basename(files[0]).startswith('01 - ') and os.path.basename(files[1]).startswith('02 - ')
    tracks = sorted(read_tags(f)[0]['track'] for f in files)
    albums = {read_tags(f)[0]['album'] for f in files}
    assert tracks == ['1', '2'] and albums == {'Teszt Album'}


def test_playlist_off_downloads_single(playlist_page, tmp_path):
    req = DownloadRequest(url=playlist_page, output_dir=str(tmp_path), mode=Mode.AUDIO, playlist=False)
    res = Engine().download(req)
    assert len(res.files) >= 1
