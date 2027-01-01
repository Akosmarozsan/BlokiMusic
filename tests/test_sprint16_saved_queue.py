"""US-35: the queue is still there after the program was closed, or was stopped from outside. No network and,
except for one test, no FFmpeg needed, so the release build runs these on Windows too."""
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from contextlib import contextmanager

import pytest
from conftest import FF, run
from range_server import RangeServer, write_feed
from test_sprint12_pause_files import _hls
from test_sprint13_core import _id, _list_job, _song, youtube  # noqa: F401 (a fixture)

from blokimusic.core.engine import Engine
from blokimusic.core.job import RUNNING, DownloadPaused
from blokimusic.core.models import AudioSource, DownloadRequest, DownloadResult, Mode, Progress, Status
from blokimusic.core.queue import DownloadQueue, Task
from blokimusic.core.saved_queue import SavedQueue

SIZE = 3_000_000
SONGS = [(f'{n}. dal', f's{n}.mp4') for n in range(1, 7)]


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A slow server; what it gives is not converted, so the result can be compared byte by byte."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    (tmp_path / 'www').mkdir()
    for name in ('nagy.mp4', *(f for _, f in SONGS)):
        (tmp_path / 'www' / name).write_bytes(os.urandom(SIZE if name == 'nagy.mp4' else SIZE // 6))
    s = RangeServer(tmp_path / 'www', rate=2_000_000)
    yield s
    s.close()


@pytest.fixture
def path(tmp_path) -> str:
    return str(tmp_path / 'beallitasok' / 'queue.json')


def _until(cond, timeout=20.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def _req(url: str, folder, **kw) -> DownloadRequest:
    return DownloadRequest(url=url, output_dir=str(folder), embed_thumbnail=False, **kw)


def _same(path: str, original: str) -> bool:
    with open(path, 'rb') as f, open(original, 'rb') as g:
        return f.read() == g.read()


def _after_restart(path: str) -> list[Task]:
    saved = SavedQueue(path)
    try:
        return saved.load()
    finally:
        saved.close()


class Idle(Engine):
    """Downloads until it is paused or cancelled; 'kesz' and 'rossz' end at once."""

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        if req.url == 'kesz':
            return DownloadResult([], '')
        if req.url == 'rossz':
            raise ValueError('rossz')
        while True:
            if cancel.is_set() or job.pause.is_set():
                raise DownloadPaused
            on_progress(Progress(Status.DOWNLOADING, 50.0))
            time.sleep(0.005)


# ---------------------------------------------------------------- what is kept
def test_what_is_not_finished_comes_back_in_order(tmp_path, path):
    q = DownloadQueue(Idle(), max_parallel=1)
    ready, bad = q.add(_req('kesz', tmp_path)), q.add(_req('rossz', tmp_path))
    assert q.wait(5)
    running = q.add(_req('https://x.test/1', tmp_path), 'Első', site='YouTube')
    waiting = q.add(_req('https://x.test/2', tmp_path, mode=Mode.AUDIO, audio_format='flac', playlist=True,
                         playlist_items=[3, 5], tag_overrides={'album': 'Új „album”'}), 'Második', count=2)
    paused, dropped = q.add(_req('https://x.test/3', tmp_path), 'Harmadik'), q.add(_req('https://x.test/4', tmp_path))
    q.cancel(dropped.id)
    q.move(paused.id, waiting.id)
    assert _until(lambda: running.percent == 50.0)
    assert q.suspend(5)

    saved = SavedQueue(path)
    saved.save(q.tasks)
    saved.close()
    failed, *back = _after_restart(path)
    assert failed.status is Status.ERROR and failed.title == 'rossz'         # kept since US-104
    assert [t.title for t in back] == ['Első', 'Harmadik', 'Második']
    assert [t.request for t in back] == [running.request, paused.request, waiting.request]
    assert back[0].site == 'YouTube' and back[2].playlist_count == 2
    assert all(t.status is Status.PAUSED and t.job.pause.is_set() for t in back)
    assert not {t.id for t in back} & {t.id for t in q.tasks}
    assert ready.finished and bad.finished


def test_the_sound_of_the_source_is_still_known(tmp_path, path):
    """US-48: else a copied sound of 130 kbps would be shown with the chosen 320 until it is continued."""
    q = DownloadQueue(Idle(), max_parallel=1)
    sounds = [AudioSource('opus', 130), AudioSource('flac'), None]
    for n, sound in enumerate(sounds):
        q.add(_req(f'v{n}', tmp_path, mode=Mode.AUDIO, audio_format='opus'), source=sound)
    saved = SavedQueue(path)
    assert q.suspend(5)
    assert saved.save(q.tasks)
    saved.close()
    assert [t.source for t in _after_restart(path)] == sounds


@pytest.mark.parametrize('sound', ['opus', ['opus', 130], {'kbps': 130}, {'codec': None, 'kbps': 130}, {'codec': 'opus', 'kbps': 'sok'}])
def test_a_damaged_sound_does_not_cost_the_download(tmp_path, path, sound):
    os.makedirs(os.path.dirname(path))
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'version': 1, 'tasks': [{'title': 'Dal', 'source': sound, 'request': {'url': 'v', 'output_dir': str(tmp_path)}}]}, f)
    assert [(t.title, t.source) for t in _after_restart(path)] == [('Dal', None)]


def test_nothing_is_kept_of_an_empty_queue(tmp_path, path):
    saved = SavedQueue(path)
    saved.save([Task(_req('x', tmp_path), 'Dal')])
    assert os.path.exists(path)
    saved.save([Task(_req('x', tmp_path), 'Dal', status=Status.DONE)])
    assert not os.path.exists(path) and saved.load() == []
    saved.close()


@pytest.mark.parametrize('text', ['', '{', '[]', '{"version": 1}', '{"version": 1, "tasks": [1, {}, null]}',
                                  '{"tasks": 5}', '{"tasks": [], "leftover": 5}'])
def test_a_damaged_file_is_an_empty_queue(path, text):
    os.makedirs(os.path.dirname(path))
    with open(path, 'w') as f:
        f.write(text)
    assert _after_restart(path) == []


def test_what_another_version_wrote(tmp_path, path):
    """Unknown settings are left out, an entry with an unknown format is; the rest comes back."""
    saved = SavedQueue(path)
    saved.save([Task(_req(u, tmp_path), u) for u in ('a', 'b', 'c')])
    saved.close()
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    data['tasks'][0]['request']['jovo'] = 1
    data['tasks'][0]['uj'] = True
    data['tasks'][1]['request']['video_format'] = 'av2'
    del data['tasks'][2]['request']['retries']
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    assert [t.title for t in _after_restart(path)] == ['a', 'c']


def test_only_our_own_files_can_be_deleted_later(tmp_path, path):
    """Cancelling a download deletes its folder and its files: the saved file must not name anything else."""
    foreign = tmp_path / 'fontos'
    foreign.mkdir()
    (foreign / 'level.txt').write_text('x')
    out = tmp_path / 'ki'
    t = Task(_req('x', out, playlist=True), 'Lista')
    t.job.folder, t.job.finished = str(foreign), {1: [str(foreign / 'level.txt')], 2: [str(out / 'a.mp3')]}
    saved = SavedQueue(path)
    saved.save([t])
    back, = saved.load()
    saved.close()
    assert back.job.folder is None and back.job.finished == {2: [str(out / 'a.mp3')]}
    q = DownloadQueue(Idle(), max_parallel=1)
    q.restore([back])
    q.cancel(back.id)
    assert (foreign / 'level.txt').exists()


# ---------------------------------------------------------------- going on after a normal exit
def test_a_half_finished_file_goes_on_after_a_restart(site, tmp_path, path):
    out = tmp_path / 'ki'
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(_req(f'{site.url}/nagy.mp4', out), 'Nagy')
    assert _until(lambda: task.percent > 30)
    assert q.suspend(10)
    saved = SavedQueue(path)
    saved.save(q.tasks)
    saved.close()

    back, = _after_restart(path)
    assert back.percent == task.percent and back.job.folder == task.job.folder
    site.log.clear()
    q = DownloadQueue(Engine(), max_parallel=1)
    q.restore([back])
    assert back.status is Status.PAUSED and site.log == []       # nothing starts by itself
    q.resume(back.id)
    assert q.wait(20) and back.status is Status.DONE
    assert _same(back.files[0], os.path.join(site.root, 'nagy.mp4'))
    assert max(site.requests('nagy.mp4')) > 0.3 * SIZE - 2048
    assert os.listdir(out) == [os.path.basename(back.files[0])]


@pytest.mark.parametrize('kind', ['map', 'aes', 'range'])
def test_a_stream_in_pieces_is_whole_after_two_restarts(site, tmp_path, path, kind):
    job, want = _hls(site, kind)
    site.rate, task = 1_000_000, Task(_req(f'{site.url}/film.m3u8', tmp_path / 'ki'), 'Film')
    for percent in (30, 55, None):
        saved = SavedQueue(path)
        saved.save([task])
        saved.close()
        task, = _after_restart(path)
        task.job.info = job.info                                   # what the page says when it is asked again
        q = DownloadQueue(Engine(), max_parallel=1)
        q.restore([task])
        q.resume(task.id)
        if percent:
            assert _until(lambda t=task, p=percent: t.percent > p) and q.suspend(10) and not task.finished
    assert q.wait(30) and task.status is Status.DONE
    with open(task.files[0], 'rb') as f:
        assert f.read() == want


def _restarted(q: DownloadQueue, path: str) -> tuple[DownloadQueue, Task]:
    """The program is closed and started again."""
    assert q.suspend(10)
    saved = SavedQueue(path)
    saved.save(q.tasks)
    saved.close()
    back, = _after_restart(path)
    q = DownloadQueue(Engine(), max_parallel=1)
    q.restore([back])
    return q, back


def _as_it_came(monkeypatch) -> None:
    """No conversion and no tags, so the result can be compared byte by byte."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    monkeypatch.setattr('blokimusic.core.engine.finish_file', lambda *a: None)


@pytest.mark.parametrize('begun', ['teljes', 'gyors'])
def test_a_youtube_file_goes_on_in_the_way_it_was_begun(youtube, tmp_path, path, monkeypatch, begun):  # noqa: F811
    """The quick and the complete lookup may choose different streams; what is here is of use for one of them only."""
    _as_it_came(monkeypatch)
    youtube.other.add(_id(1))
    youtube.site.rate = 1_000_000
    eng, req = Engine(), _song(_id(1), tmp_path / 'ki', embed_thumbnail=False)
    if begun == 'teljes':                        # the info card was there for a while
        eng.fetch_info(req.url)
        assert _until(lambda: not eng._looking)
    q = DownloadQueue(eng, max_parallel=1)
    task = q.add(req, 'Dal')
    assert _until(lambda: task.percent > 40)
    q, back = _restarted(q, path)
    youtube.asked.clear()
    youtube.site.log.clear()
    q.resume(back.id)
    assert q.wait(30) and back.status is Status.DONE, back.error
    assert youtube.names() == [(_id(1), begun)] and youtube.ways == {begun}
    name = 'dal.m4a' if begun == 'teljes' else 'masik.m4a'
    assert min(youtube.site.requests(name)) > 0
    assert _same(back.files[0], os.path.join(youtube.site.root, name))


@pytest.mark.parametrize('restart', [False, True])
def test_a_song_of_a_list_goes_on_in_the_way_it_was_begun(youtube, tmp_path, path, monkeypatch, restart):  # noqa: F811
    _as_it_came(monkeypatch)
    youtube.other.add(_id(1))
    youtube.refused.add(_id(1))                  # so it comes in the complete way
    youtube.site.rate = 1_000_000
    q = DownloadQueue(Engine(), max_parallel=1)
    monkeypatch.setattr(q.engine, 'picked_list', lambda req: _list_job([_id(1)]).info)
    task = q.add(_song('lista', tmp_path / 'ki', playlist=True, playlist_items=[1], embed_thumbnail=False), 'Lista')
    assert _until(lambda: 'teljes' in youtube.ways and task.percent > 40)
    if restart:
        q, task = _restarted(q, path)
    else:
        q.pause(task.id)
        assert q.wait(10) and task.status is Status.PAUSED
    youtube.asked.clear()
    q.resume(task.id)
    assert q.wait(30) and task.status is Status.DONE, task.error
    assert youtube.names() == [(_id(1), 'teljes')]
    assert _same(task.files[0], os.path.join(youtube.site.root, 'dal.m4a'))


def test_the_percentage_of_a_file_in_pieces_is_what_is_here_of_it(youtube, tmp_path, monkeypatch):  # noqa: F811
    _as_it_came(monkeypatch)
    youtube.site.rate = rate = 150_000
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(_song(_id(1), tmp_path / 'ki', embed_thumbnail=False, concurrent_fragments=4), 'Dal')
    size = os.path.getsize(os.path.join(youtube.site.root, 'dal.m4a'))

    def here() -> float:
        folder, _, names = next(iter(os.walk(task.job.folder)))
        return 100.0 * sum(os.path.getsize(os.path.join(folder, n)) for n in names if '.part' in n) / size
    for goal in (15, 45, 95):                    # none of the first pieces is ready, some are, all are
        assert _until(lambda: task.percent > goal)
        q.pause(task.id)
        assert q.wait(10) and task.status is Status.PAUSED
        # each connection wrote about a second's worth that it could not report any more
        assert here() - 100 * 4 * 1.5 * rate / size < task.percent < here() + 1
        q.resume(task.id)
    assert q.wait(30) and task.status is Status.DONE, task.error
    assert _same(task.files[0], os.path.join(youtube.site.root, 'dal.m4a'))


@pytest.mark.parametrize('restart', [False, True])
def test_the_percentage_does_not_step_back_when_it_goes_on(youtube, tmp_path, path, monkeypatch, restart):  # noqa: F811
    _as_it_came(monkeypatch)
    youtube.site.rate = 400_000
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(_song(_id(1), tmp_path / 'ki', embed_thumbnail=False, concurrent_fragments=4), 'Dal')
    assert _until(lambda: task.percent > 20)
    if restart:
        q, task = _restarted(q, path)
    else:
        q.pause(task.id)
        assert q.wait(10) and task.status is Status.PAUSED
    before, seen = task.percent, []
    youtube.site.rate = 1_500_000
    show = q._progress

    def progress(t, p):
        show(t, p)
        seen.append(t.percent)
    q._progress = progress
    q.resume(task.id)
    assert q.wait(30) and task.status is Status.DONE, task.error
    assert before > 20 and min(seen) >= before
    assert len(set(seen)) > 5                    # it does not stand still either


def test_a_playlist_goes_on_with_the_songs_it_was_started_with(site, tmp_path, path):
    """Its finished songs are known by their place in the list, and that can change in the meantime."""
    feed, out = write_feed(site.root, site.url, SONGS), tmp_path / 'ki'
    q = DownloadQueue(Engine(), max_parallel=1, list_parallel=2)
    task = q.add(_req(feed, out, playlist=True), 'Lista')
    assert _until(lambda: task.playlist_done >= 2)
    assert q.suspend(10) and 2 <= len(task.job.finished) < 6
    saved = SavedQueue(path)
    saved.save(q.tasks)
    saved.close()

    write_feed(site.root, site.url, [('Új dal', 'nagy.mp4'), *SONGS])
    back, = _after_restart(path)
    done = len(task.job.finished)
    assert back.playlist_done == done and back.playlist_count == 6
    assert back.percent >= 100 * done / 6 and back.job.finished == task.job.finished
    site.log.clear()
    q = DownloadQueue(Engine(), max_parallel=1, list_parallel=8)
    q.restore([back])
    q.resume(back.id)
    assert q.wait(30) and back.status is Status.DONE
    assert [os.path.basename(f) for f in back.files] == [f'{n:02d} - {n}. dal.mp4' for n in range(1, 7)]
    assert all(_same(f, os.path.join(site.root, f's{n}.mp4')) for n, f in enumerate(back.files, 1))
    assert site.requests('nagy.mp4') == [] and site.requests('s1.mp4') == []
    assert [n for n in os.listdir(out) if n.startswith('.')] == []


def test_the_picked_songs_stay_the_same_while_they_wait(site, tmp_path, path):
    feed, eng = write_feed(site.root, site.url, SONGS), Engine()
    eng.fetch_info(feed)
    q = DownloadQueue(eng, max_parallel=1)
    q.pause_all()
    first = q.add(_req(f'{site.url}/nagy.mp4', tmp_path / 'a'))
    picked = q.add(_req(feed, tmp_path / 'ki', playlist=True, playlist_items=[2, 5]), 'Lista', count=2)
    assert picked.status is Status.QUEUED and q.suspend(10)
    saved = SavedQueue(path)
    saved.save(q.tasks)
    saved.close()
    write_feed(site.root, site.url, [('Új dal', 'nagy.mp4'), *SONGS])
    back = _after_restart(path)[1]
    q = DownloadQueue(Engine(), max_parallel=1)
    q.restore([back])
    q.resume(back.id)
    assert q.wait(20) and [os.path.basename(f) for f in back.files] == ['02 - 2. dal.mp4', '05 - 5. dal.mp4']
    assert first.status is Status.PAUSED


@pytest.mark.skipif(not FF, reason='ffmpeg missing')
def test_a_long_conversion_does_not_hold_up_the_exit(tmp_path, path):
    """It is cut off, and what it left behind is not taken for a finished file. Finished songs stay."""
    (tmp_path / 'www').mkdir()
    clip = str(tmp_path / 'www' / 'clip.mp4')
    run([FF, '-y', '-f', 'lavfi', '-i', 'testsrc2=size=1920x1080:rate=50:duration=20', '-c:v', 'libx264',
         '-preset', 'ultrafast', clip])
    site, out = RangeServer(tmp_path / 'www'), tmp_path / 'ki'
    try:
        q = DownloadQueue(Engine(), max_parallel=1)
        task = q.add(_req(f'{site.url}/clip.mp4', out, video_format='webm'))
        assert _until(lambda: task.status is Status.PROCESSING)
        time.sleep(0.6)
        finished = out / 'kesz.webm'
        finished.write_bytes(b'x')
        task.job.finished[1] = [str(finished)]
        t = time.monotonic()
        assert q.suspend(0.5) and time.monotonic() - t < 4
        assert task.status is Status.PAUSED and os.listdir(out) == ['kesz.webm']
        saved = SavedQueue(path)
        saved.save(q.tasks)
        saved.close()
        assert _after_restart(path)[0].percent == 0.0
    finally:
        site.close()


# ---------------------------------------------------------------- stopped from outside
def test_a_killed_program_loses_only_the_half_finished_file(site, tmp_path, path):
    """Power cut, Windows restart, Task Manager: the queue was written down while it was changing."""
    site.rate = 400_000                      # neither may end before it is stopped, on a busy computer either
    feed, out = write_feed(site.root, site.url, SONGS), tmp_path / 'ki'
    script = textwrap.dedent('''
        import sys, time
        from blokimusic.core import options
        from blokimusic.core.engine import Engine
        from blokimusic.core.models import DownloadRequest
        from blokimusic.core.queue import DownloadQueue
        from blokimusic.core.saved_queue import SavedQueue
        options.postprocessors = lambda req: []
        path, out, feed, single = sys.argv[1:]
        saved = SavedQueue(path)
        q = DownloadQueue(Engine(), 2, list_parallel=2, on_change=saved.changed)
        saved.follow(lambda: q.tasks)
        q.add(DownloadRequest(url=single, output_dir=out, embed_thumbnail=False), 'Nagy')
        q.add(DownloadRequest(url=feed, output_dir=out, embed_thumbnail=False, playlist=True), 'Lista')
        time.sleep(60)
    ''')
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = subprocess.Popen([sys.executable, '-c', script, path, str(out), feed, f'{site.url}/nagy.mp4'], cwd=root)

    def finished_songs() -> int:
        try:
            with open(path, encoding='utf-8') as f:
                return max(len(t['finished']) for t in json.load(f)['tasks'])
        except (OSError, ValueError):
            return 0
    try:
        assert _until(lambda: finished_songs() >= 2, 30)
    finally:
        p.kill()
        p.wait(10)
    site.rate = 2_000_000
    single, songs = _after_restart(path)
    assert (single.title, songs.title) == ('nagy', 'Lista')     # what its site calls it (B17)
    assert single.job.folder is None and single.percent == 0.0 and len(songs.job.finished) >= 2
    assert [n for n in os.listdir(out) if n.startswith('.')] == []       # the half-finished files are gone
    q = DownloadQueue(Engine(), max_parallel=2, list_parallel=2)
    q.restore([single, songs])
    q.resume_all()
    assert q.wait(30) and [t.status for t in q.tasks] == [Status.DONE] * 2
    assert _same(single.files[0], os.path.join(site.root, 'nagy.mp4')) and len(songs.files) == 6
    assert all(_same(f, os.path.join(site.root, f's{n}.mp4')) for n, f in enumerate(songs.files, 1))


@contextmanager
def _still_written(file: str, monkeypatch):
    """An FFmpeg goes on for some seconds after the program was stopped from outside. Windows does not delete
    a file that something is writing; elsewhere that refusal is played."""
    real = os.unlink

    def unlink(name, *a, **kw):
        if os.path.basename(name) == os.path.basename(file):
            raise PermissionError(13, 'The process cannot access the file', name)
        return real(name, *a, **kw)
    with open(file, 'ab'), monkeypatch.context() as m:
        if os.name != 'nt':
            m.setattr(os, 'unlink', unlink)
        yield


def _stopped_while_converting(tmp_path, path: str) -> str:
    """A queue whose program was stopped from outside; -> the file that FFmpeg was making."""
    task = Task(_req('a', tmp_path / 'ki'), 'a')
    song = os.path.join(task.job.open_folder(str(tmp_path / 'ki')), '0002', 'dal.mp3')
    os.makedirs(os.path.dirname(song))
    with open(song, 'wb') as f:
        f.write(b'x' * 100)
    saved = SavedQueue(path)
    assert saved.save([task])
    saved.close()
    return song


def _temp_folders(tmp_path) -> list[str]:
    return [n for n in os.listdir(tmp_path / 'ki') if n.startswith('.')]


def test_a_temp_folder_that_is_still_written_is_deleted_a_moment_later(tmp_path, path, monkeypatch):
    song = _stopped_while_converting(tmp_path, path)
    saved = SavedQueue(path)
    saved.EVERY = 0.05
    with _still_written(song, monkeypatch):
        tasks = saved.load()
        assert [t.title for t in tasks] == ['a'] and tasks[0].job.folder is None
        saved.follow(lambda: tasks)
        time.sleep(0.3)
        assert os.path.exists(song)
    assert _until(lambda: not _temp_folders(tmp_path), 5)
    tasks.clear()                                # nothing is left to be kept
    saved.changed()
    assert _until(lambda: not os.path.exists(path), 5)
    saved.close()


def test_a_temp_folder_that_could_not_be_deleted_is_deleted_at_the_next_start(tmp_path, path, monkeypatch):
    song = _stopped_while_converting(tmp_path, path)
    saved = SavedQueue(path)
    with _still_written(song, monkeypatch):
        saved.load()
        saved.follow(lambda: [])                 # its download was cancelled in the meantime
        saved.close()
        assert os.path.exists(song)
    assert _after_restart(path) == [] and _temp_folders(tmp_path) == []


def test_only_our_own_temp_folders_are_deleted_later(tmp_path, path):
    os.makedirs(os.path.dirname(path))
    (tmp_path / 'fontos').mkdir()
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'version': 1, 'tasks': [], 'leftover': [str(tmp_path / 'fontos'), 5, None, '']}, f)
    assert _after_restart(path) == [] and (tmp_path / 'fontos').is_dir()


def test_what_was_finished_in_the_last_second_does_not_come_again(site, tmp_path, path):
    """queue.json is written at most once a second (here: not again), but at once when a download ends."""
    site.rate, out = 400_000, tmp_path / 'ki'
    feed = write_feed(site.root, site.url, SONGS)
    script = textwrap.dedent('''
        import sys, time
        from blokimusic.core import options
        from blokimusic.core.engine import Engine
        from blokimusic.core.models import DownloadRequest
        from blokimusic.core.queue import DownloadQueue
        from blokimusic.core.saved_queue import SavedQueue
        options.postprocessors = lambda req: []
        path, out, feed, single = sys.argv[1:]
        saved = SavedQueue(path)
        saved.EVERY = 0.05
        q = DownloadQueue(Engine(), 2, list_parallel=2, on_change=saved.changed)
        saved.follow(lambda: q.tasks)
        q.add(DownloadRequest(url=single, output_dir=out, embed_thumbnail=False), 'Egyedi')
        q.add(DownloadRequest(url=feed, output_dir=out, embed_thumbnail=False, playlist=True), 'Lista')
        while not all(t.job.folder for t in q.tasks):
            time.sleep(0.01)
        time.sleep(0.2)
        saved.EVERY = 60
        saved.changed()
        time.sleep(60)
    ''')
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = subprocess.Popen([sys.executable, '-c', script, path, str(out), feed, f'{site.url}/s6.mp4'], cwd=root)

    def ready() -> list[str]:
        return sorted(os.path.relpath(f, out) for f in out.rglob('*.mp4') if '.blokimusic-' not in str(f))
    try:
        assert _until(lambda: 's6.mp4' in ready(), 30)
        time.sleep(0.2)
        songs_then = len(ready())
        assert _until(lambda: len(ready()) > songs_then, 30)
        time.sleep(0.1)                                            # the last one is moved there and noted
    finally:
        p.kill()
        p.wait(10)
    with open(path, encoding='utf-8') as f:
        written, = json.load(f)['tasks']
    before = ready()
    assert written['title'] == 'Lista' and len(written['finished']) < len(before) - 1
    songs, = _after_restart(path)
    assert len(songs.job.finished) == len(before) - 1 == songs.playlist_done
    assert [n for n in os.listdir(out) if n.startswith('.')] == []
    q = DownloadQueue(Engine(), max_parallel=2)
    q.restore([songs])
    q.resume_all()
    assert q.wait(30) and songs.status is Status.DONE and len(songs.files) == 6
    assert len(ready()) == 7 and not [f for f in ready() if '(2)' in f]


def test_a_damaged_note_costs_only_what_it_says(tmp_path, path):
    """A power cut can leave anything in the file that was being written."""
    out = tmp_path / 'ki'
    t = Task(_req('x', out, playlist=True), 'Lista', playlist_count=5)
    t.job.open_folder(str(out))
    saved = SavedQueue(path)
    saved.save([t])
    t.job.finish(1, [str(out / 'a.mp3')])
    with open(os.path.join(t.job.folder, RUNNING), 'ab') as f:
        f.write(b'[2, 5]\n\xff\xfe\x00\n[3, ["' + str(out).encode())
    back, = saved.load()
    saved.close()
    assert back.job.finished == {1: [str(out / 'a.mp3')]} and back.playlist_done == 1 and back.job.folder is None


def test_the_temp_folder_is_written_down_too(site, tmp_path, path):
    """It is made a moment after the download started; unknown, a power cut would leave it there for ever."""
    saved = SavedQueue(path)
    saved.EVERY = 0.05
    q = DownloadQueue(Engine(), max_parallel=1, on_change=saved.changed)
    saved.follow(lambda: q.tasks)
    real = q.engine.download

    def slowly(*a, **kw):
        time.sleep(0.5)
        return real(*a, **kw)
    q.engine.download = slowly
    task = q.add(_req(f'{site.url}/nagy.mp4', tmp_path / 'ki'))

    def folder():
        with open(path, encoding='utf-8') as f:
            return json.load(f)['tasks'][0]['folder']
    assert _until(lambda: os.path.exists(path) and task.job.folder and folder() == task.job.folder, 5)
    q.cancel_all()
    assert q.wait(10)
    saved.close()


def test_the_mark_of_a_running_download(site, tmp_path):
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(_req(f'{site.url}/nagy.mp4', tmp_path / 'ki'))
    assert _until(lambda: task.percent > 10) and os.path.exists(os.path.join(task.job.folder, RUNNING))
    q.pause(task.id)
    assert q.wait(10) and not os.path.exists(os.path.join(task.job.folder, RUNNING))
    q.cancel(task.id)


# ---------------------------------------------------------------- when it is written
def test_only_real_changes_are_written_down(tmp_path):
    changes = []
    q = DownloadQueue(Idle(), max_parallel=1, on_change=lambda: changes.append(1))

    def changed(action) -> bool:
        changes.clear()
        action()
        return bool(changes)
    a = q.add(_req('a', tmp_path))
    assert _until(lambda: a.percent == 50.0) and changes
    assert not changed(lambda: time.sleep(0.3))                    # progress alone is not a change
    tasks = []
    assert changed(lambda: tasks.append(q.add(_req('b', tmp_path)))) and changed(lambda: q.add(_req('c', tmp_path)))
    b = tasks[0]
    assert changed(lambda: q.move(b.id, None)) and changed(lambda: q.pause(b.id)) and changed(lambda: q.resume(b.id))
    assert changed(lambda: q.cancel(b.id)) and changed(lambda: q.retry(b.id))
    q._progress(a, Progress(Status.DOWNLOADING, 60.0, playlist_done=1))
    assert changed(lambda: q._progress(a, Progress(Status.DOWNLOADING, 60.0, playlist_done=2)))
    q.cancel_all()
    assert q.wait(5) and changed(q.clear_finished)


def test_many_changes_are_written_together(tmp_path, path, monkeypatch):
    saved, tasks, writes = SavedQueue(path), [], []
    saved.EVERY = 0.2
    real = saved.save
    monkeypatch.setattr(saved, 'save', lambda t: writes.append(1) or real(t))
    saved.follow(lambda: list(tasks))
    for i in range(300):
        tasks.append(Task(_req(str(i), tmp_path), str(i)))
        saved.changed()
        time.sleep(0.002)
    assert _until(lambda: os.path.exists(path) and len(json.load(open(path, encoding='utf-8'))['tasks']) == 300, 5)
    assert len(writes) < 20
    tasks.clear()
    saved.close()                                                  # the last state, without waiting
    assert not os.path.exists(path)


def test_an_older_state_is_not_written_over_the_last_one(tmp_path, path, monkeypatch):
    """The program is closed while the background save is still busy."""
    from blokimusic.core import saved_queue
    saved, tasks, busy, go = SavedQueue(path), [Task(_req('x', tmp_path), 'x')], threading.Event(), threading.Event()
    real = saved_queue._to_dict
    monkeypatch.setattr(saved_queue, '_to_dict', lambda t: busy.set() or go.wait(5) and real(t))
    saved.follow(lambda: list(tasks))
    saved.changed()
    assert busy.wait(5)
    tasks.clear()
    threading.Timer(0.3, go.set).start()
    saved.close()
    time.sleep(0.5)
    assert not os.path.exists(path)


def _saved_titles(path: str) -> list[str]:
    try:
        with open(path, encoding='utf-8') as f:
            return [t['title'] for t in json.load(f)['tasks']]
    except OSError:
        return []


def test_a_file_that_is_being_read_is_written_a_moment_later(tmp_path, path):
    """Windows does not let a file be replaced while a virus scanner or a backup reads it."""
    saved, tasks = SavedQueue(path), [Task(_req('a', tmp_path), 'a')]
    saved.EVERY = 0.05
    assert saved.save(tasks)
    saved.follow(lambda: list(tasks))
    with open(path, encoding='utf-8'):
        tasks.append(Task(_req('b', tmp_path), 'b'))
        assert saved.save(tasks) is (os.name != 'nt')
        saved.changed()
        time.sleep(0.3)
    assert _until(lambda: _saved_titles(path) == ['a', 'b'], 5)
    saved.close()


@pytest.fixture
def busy_file(monkeypatch):
    """The next writes that the file refuses, as Windows does while something reads it."""
    from blokimusic.core import saved_queue
    refused, real = [], saved_queue._atomic_write

    def write(*a):
        if refused:
            raise refused.pop()
        real(*a)
    monkeypatch.setattr(saved_queue, '_atomic_write', write)
    return refused


def test_a_refused_write_is_tried_again_without_another_change(tmp_path, path, busy_file):
    saved = SavedQueue(path)
    saved.EVERY = 0.05
    busy_file += [PermissionError(13, 'Access is denied')] * 3
    saved.follow(lambda: [Task(_req('a', tmp_path), 'a')])
    saved.changed()
    assert _until(lambda: _saved_titles(path) == ['a'], 5)
    saved.close()


def test_the_last_save_is_tried_again_too(tmp_path, path, busy_file):
    saved, tasks = SavedQueue(path), [Task(_req('a', tmp_path), 'a')]
    assert saved.save(tasks)
    saved.follow(lambda: list(tasks))
    tasks.append(Task(_req('b', tmp_path), 'b'))
    busy_file += [PermissionError(13, 'Access is denied')] * 3
    saved.close()
    assert _saved_titles(path) == ['a', 'b']


def test_a_refused_write_leaves_nothing_behind(tmp_path, path, monkeypatch):
    def refuse(*a):
        raise PermissionError(13, 'Access is denied')
    saved = SavedQueue(path)
    monkeypatch.setattr('blokimusic.core.settings.os.replace', refuse)
    assert saved.save([Task(_req('x', tmp_path), 'x')]) is False
    assert os.listdir(os.path.dirname(path)) == ['queue.lock']
    monkeypatch.undo()
    saved.close()


def test_a_full_disk_does_not_stop_the_downloads(tmp_path, path, monkeypatch):
    def full(*a):
        raise OSError(28, 'No space left on device')
    saved = SavedQueue(path)
    monkeypatch.setattr('blokimusic.core.saved_queue._atomic_write', full)
    assert saved.save([Task(_req('x', tmp_path), 'x')]) is False
    saved.close()


# ---------------------------------------------------------------- two windows
def test_a_second_program_leaves_the_queue_of_the_first_alone(tmp_path, path):
    """Both would go on with the same half-finished files."""
    first = SavedQueue(path)
    first.save([Task(_req('x', tmp_path), 'Dal')])
    second = SavedQueue(path)
    assert first.ours and not second.ours
    assert second.load() == [] and second.save([]) is False and os.path.exists(path)
    assert not second.take_over()
    first.close()
    assert second.take_over() and [t.title for t in second.load()] == ['Dal']
    second.close()
    assert not second.take_over()                                  # closed for good


def test_the_file_is_next_to_the_settings(tmp_path, monkeypatch):
    monkeypatch.setattr('blokimusic.core.saved_queue.config_dir', lambda: str(tmp_path / 'BlokiMusic'))
    saved = SavedQueue()
    assert saved.path == str(tmp_path / 'BlokiMusic' / 'queue.json') and saved.ours
    saved.close()


def test_a_long_playlist_stays_a_small_file(tmp_path, path):
    t = Task(_req('x', tmp_path, playlist=True), 'Lista')
    t.job.info = {'_type': 'playlist', 'id': 'PL1', 'title': 'Lista', 'description': 'x' * 5000, 'entries': [
        {'_type': 'url', 'ie_key': 'Youtube', 'id': f'{n:011d}', 'url': f'https://www.youtube.com/watch?v={n:011d}',
         'title': f'{n}. dal', 'thumbnails': [{'url': 'https://x.test/' + 'k' * 150}] * 4} for n in range(5000)]}
    saved = SavedQueue(path)
    saved.save([t])
    assert os.path.getsize(path) < 1_500_000
    back, = saved.load()
    saved.close()
    assert len(back.job.info['entries']) == 5000 and back.job.info['title'] == 'Lista'
    assert back.job.info['entries'][7]['title'] == '7. dal' and back.job.info['entries'][7]['ie_key'] == 'Youtube'
