"""US-63: a download folder on a slow drive. The work is done on the faster one, the finished file is copied.
No network, and except where it says so no FFmpeg, so the release build runs these on Windows too."""
import errno
import os
import threading
import time

import pytest
from conftest import FF, ffprobe
from fake_spotify import FakeSpotify
from mutagen.mp4 import MP4
from range_server import RangeServer, write_feed

from blokimusic.core import drive, files
from blokimusic.core.engine import COPYING, BlokiMusicError, Engine, expected_size
from blokimusic.core.job import FOLDER_PREFIX, RUNNING, DownloadPaused, Job, traces
from blokimusic.core.models import DownloadRequest, Mode, Status
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.saved_queue import SavedQueue

GB = 1 << 30
SIZE = 3_000_000
SONGS = [(f'{n}. dal', f's{n}.mp4') for n in range(1, 6)]


class Drives:
    """Two drives made of two folders: 'gyors' (the program's own) and 'lassu' (the download folder)."""

    def __init__(self, root, monkeypatch):
        self.fast, self.slow = root / 'gyors', root / 'lassu'
        self.kinds = {'gyors': drive.FAST, 'lassu': drive.SLOW}
        self.free = {'gyors': 100 * GB, 'lassu': 100 * GB}
        self.fast.mkdir()
        self.slow.mkdir()
        self.work = self.fast / 'munka'

        def which(path) -> str:
            path = os.path.abspath(path)
            return 'lassu' if path.startswith(str(self.slow)) else 'gyors'
        usage = files.shutil.disk_usage

        def disk_usage(path):
            os.stat(path)
            return usage(root)._replace(free=self.free[which(path)])
        monkeypatch.setattr(files, 'drive_of', lambda folder: os.stat(folder) and hash(which(folder)))
        monkeypatch.setattr(files.shutil, 'disk_usage', disk_usage)
        monkeypatch.setattr(drive, 'drive_kind', lambda folder: self.kinds[which(folder)])
        monkeypatch.setattr(drive, 'work_root', lambda: str(self.work))
        monkeypatch.setattr('blokimusic.core.engine.default_download_dir', lambda: str(self.fast / 'Letöltések'))

    def left(self) -> list[str]:
        """Temp files of any kind that are still there."""
        found = [os.path.join(at, n) for base in (self.fast, self.slow) for at, folders, names in os.walk(base)
                 for n in (*folders, *names) if n.startswith(FOLDER_PREFIX)]
        return sorted(found)


@pytest.fixture
def drives(tmp_path, monkeypatch):
    monkeypatch.setattr(drive, 'MAX_PATH', 4000)         # pytest's folders have long names
    return Drives(tmp_path, monkeypatch)


@pytest.fixture
def small_steps(monkeypatch):
    """The copy reports often, also for a small file."""
    monkeypatch.setattr(files, 'BLOCK', 64 << 10)
    monkeypatch.setattr(files, 'SYNC_EVERY', 128 << 10)


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])
    www = tmp_path / 'www'
    www.mkdir()
    for name in ('nagy.mp4', *(f for _, f in SONGS)):
        (www / name).write_bytes(os.urandom(SIZE if name == 'nagy.mp4' else SIZE // 6))
    s = RangeServer(www)
    yield s
    s.close()


def _req(site, drives, name='nagy.mp4', **kw):
    return DownloadRequest(url=f'{site.url}/{name}', output_dir=str(drives.slow / 'Zene'), embed_thumbnail=False, **kw)


def _same(path, original) -> bool:
    with open(path, 'rb') as f, open(original, 'rb') as g:
        return f.read() == g.read()


def _names(folder) -> list[str]:
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


# ---------------------------------------------------------------- what kind of drive
@pytest.mark.parametrize('kind, bus, seeks, judged', [
    (3, 17, False, drive.FAST),          # NVMe
    (3, 11, False, drive.FAST),          # SATA SSD
    (3, 11, True, drive.DISK),           # a hard disk
    (3, 7, True, drive.DISK),            # an external hard disk
    (3, 7, False, drive.FAST),           # an external SSD
    (3, 7, None, drive.DISK),            # an adapter that does not know the question
    (3, 13, False, drive.DISK),          # eMMC
    (3, 11, None, None),                 # does not say: nothing changes
    (3, None, None, None),
    (2, None, None, drive.SLOW),         # USB stick, memory card
    (4, None, None, drive.SLOW),         # network
    (6, None, None, drive.FAST),         # memory
    (1, None, None, None),               # no such drive
])
def test_the_kind_of_a_windows_drive(kind, bus, seeks, judged):
    assert drive._judge(kind, bus, seeks) == judged


@pytest.mark.parametrize('bus, seeks, trims, judged', [
    (10, None, True, drive.FAST),        # GitHub's Windows: does not know the first question, only the second
    (11, True, True, drive.DISK),        # some hard disks trim too
    (7, None, True, drive.DISK),
    (8, None, False, None),
])
def test_a_drive_that_does_not_say_whether_it_seeks(bus, seeks, trims, judged):
    assert drive._judge(3, bus, seeks, trims) == judged


def test_asking_this_computer_works(tmp_path):
    assert drive.drive_kind(str(tmp_path)) in (drive.FAST, drive.DISK, drive.SLOW, None)
    assert drive.drive_kind(str(tmp_path / 'nincs' / 'ilyen')) is None or os.name == 'nt'


@pytest.mark.skipif(os.name != 'nt', reason='csak Windowson')
def test_windows_tells_the_kind_of_its_own_drive(tmp_path):
    """The numbers in drive.py are right only if the answer is not empty: a kind of `None` would go unnoticed."""
    assert drive.drive_kind(str(tmp_path)) in (drive.FAST, drive.DISK)
    assert drive.drive_kind(os.environ['SystemRoot']) in (drive.FAST, drive.DISK)
    assert drive.drive_kind('Q:\\nincs ilyen') is None


def test_an_odd_driver_changes_nothing(monkeypatch, tmp_path):
    def broken(folder):
        raise ValueError('?')
    monkeypatch.setattr(drive, '_windows_kind', broken)
    monkeypatch.setattr(drive, '_linux_kind', broken)
    assert drive.drive_kind(str(tmp_path)) is None


# ---------------------------------------------------------------- where to work
def test_the_faster_drive_is_chosen_only_when_it_helps(drives):
    slow = str(drives.slow)
    assert drive.faster_place(slow, GB) == str(drives.work)
    assert drive.faster_place(str(drives.fast), GB) is None              # it is there already
    for here, there in [(0, 0), (1, 1), (2, 2), (1, 0), (None, 1), (0, None), (None, None)]:
        drives.kinds = {'gyors': here, 'lassu': there}
        assert drive.faster_place(slow, GB) is None
    for here in (drive.DISK, None):                                      # the computer's own is never that slow
        drives.kinds = {'gyors': here, 'lassu': drive.SLOW}
        assert drive.faster_place(slow, GB) == str(drives.work)


def test_windows_keeps_its_free_space(drives):
    slow = str(drives.slow)
    drives.free['gyors'] = 5 * GB + drive.need(GB) + 1
    assert drive.faster_place(slow, GB)
    assert not drive.faster_place(slow, 2 * GB)
    with drive.promised('masik', GB):                                    # another download counts on it
        assert not drive.faster_place(slow, GB)
    assert drive.faster_place(slow, GB)


def test_a_path_too_long_for_windows_is_not_made(drives, monkeypatch):
    monkeypatch.setattr(drive, 'MAX_PATH', len(str(drives.work)) + drive.NAMES + 100)
    assert drive.faster_place(str(drives.slow), GB, 100)
    assert not drive.faster_place(str(drives.slow), GB, 101)


def test_the_size_that_is_expected():
    info = {'formats': [{'height': 2160, 'vcodec': 'av01', 'filesize': 9 * GB},
                        {'height': 720, 'vcodec': 'avc1', 'filesize_approx': GB},
                        {'vcodec': 'none', 'acodec': 'opus', 'filesize': 5_000_000}]}
    video, small = DownloadRequest('x', 'd'), DownloadRequest('x', 'd', max_height=1080)
    song = DownloadRequest('x', 'd', mode=Mode.AUDIO)
    assert [expected_size(info, r) for r in (video, small, song)] == [9 * GB, GB, 5_000_000]
    assert [expected_size(None, r) for r in (video, song)] == [4 * GB, GB // 2]
    short = {'formats': [{'height': 1920, 'width': 1080, 'vcodec': 'avc1', 'filesize': GB}]}     # upright: also 1080p
    assert expected_size(short, small) == GB


# ---------------------------------------------------------------- the download
def test_only_the_finished_file_reaches_the_slow_drive(site, drives, small_steps):
    seen, copying = set(), []

    def on_progress(p):
        if p.status is not Status.DONE:
            seen.update(_names(drives.slow / 'Zene'))
        if p.message == COPYING:
            copying.append(p.percent)
            assert p.status is Status.PROCESSING and not (drives.slow / 'Zene' / 'nagy.mp4').exists()
    site.rate = 6_000_000
    res = Engine().download(_req(site, drives), on_progress)
    assert res.files == [str(drives.slow / 'Zene' / 'nagy.mp4')] and _same(res.files[0], site.root + '/nagy.mp4')
    assert len(seen) == 1 and seen.pop().endswith('-0.part')             # the copy on its way, nothing else
    assert copying == sorted(copying) and len(copying) > 5 and copying[-1] == 100
    assert not drives.left() and _names(drives.slow / 'Zene') == ['nagy.mp4']


def test_a_fast_drive_works_as_before(site, drives):
    drives.kinds['lassu'] = drive.FAST
    seen = set()
    site.rate = 6_000_000
    Engine().download(_req(site, drives), lambda p: seen.update(_names(drives.slow / 'Zene')))
    assert any(n.startswith(FOLDER_PREFIX) and not n.endswith('.part') for n in seen)
    assert not drives.work.exists() or not _names(drives.work)
    assert _names(drives.slow / 'Zene') == ['nagy.mp4']


def test_a_taken_name_gets_a_number(site, drives):
    first = Engine().download(_req(site, drives)).files[0]
    second = Engine().download(_req(site, drives)).files[0]
    assert os.path.basename(second) == 'nagy (2).mp4' and _same(first, second) and not drives.left()


@pytest.mark.skipif(not FF, reason='ffmpeg missing')
@pytest.mark.parametrize('kw', [
    {'video_format': 'mp4'}, {'video_format': 'mkv'}, {'video_format': 'mov'},
    {'mode': Mode.AUDIO, 'audio_format': 'mp3', 'save_cover_jpg': True}, {'mode': Mode.AUDIO, 'audio_format': 'm4a'}])
def test_the_file_is_the_same_as_without_it(server, drives, kw):
    """The whole chain: conversion, tags, cover."""
    def make(kind: int) -> tuple[list[str], dict]:
        drives.kinds['lassu'] = kind
        folder = drives.slow / str(kind)
        res = Engine().download(DownloadRequest(url=f'{server}/page.html', output_dir=str(folder), **kw))
        probe = ffprobe(res.files[0])
        for part in (probe['format'], *probe['streams']):
            part.pop('filename', None)
        return _names(folder), probe
    assert make(drive.SLOW) == make(drive.FAST)
    assert not drives.left()


# ---------------------------------------------------------------- pause and cancel while it is copied
def _stop_at(event: threading.Event, percent: float):
    def on_progress(p):
        if p.message == COPYING and p.percent >= percent:
            event.set()
    return on_progress


def test_a_pause_stops_the_copy_and_it_goes_on_from_there(site, drives, small_steps):
    eng, job, seen = Engine(), Job(), []
    with pytest.raises(DownloadPaused):
        eng.download(_req(site, drives), _stop_at(job.pause, 30), job=job)
    [half] = _names(drives.slow / 'Zene')
    size = (drives.slow / 'Zene' / half).stat().st_size
    assert half.endswith('-0.part') and SIZE * 0.3 <= size < SIZE * 0.5
    asked = len(site.log)
    job.pause.clear()
    res = eng.download(_req(site, drives), lambda p: seen.append((p.message, p.percent)), job=job)
    assert len(site.log) == asked                                        # nothing was downloaded again
    assert seen[0][0] == COPYING and seen[0][1] > 100 * size / SIZE      # and not copied again either
    assert _same(res.files[0], site.root + '/nagy.mp4') and not drives.left()


def test_a_cancel_while_copying_leaves_nothing(site, drives, small_steps):
    from yt_dlp.utils import DownloadCancelled
    cancel = threading.Event()
    with pytest.raises(DownloadCancelled):
        Engine().download(_req(site, drives), _stop_at(cancel, 30), cancel)
    assert not drives.left() and not _names(drives.slow / 'Zene')


def test_the_row_knows_that_it_is_being_copied(site, drives, slow_copy):
    seen = []
    q = DownloadQueue(Engine(), on_update=lambda t: seen.append((t.status, t.copying)))
    task = q.add(_req(site, drives))
    assert q.wait(20) and task.status is Status.DONE and not task.copying
    assert (Status.PROCESSING, True) in seen and (Status.DOWNLOADING, True) not in seen


def test_a_paused_download_can_be_cancelled_from_the_queue(site, drives, slow_copy):
    q = DownloadQueue(Engine())
    q._on_update = lambda t: 0 < t.percent < 100 and t.status is Status.PROCESSING and q.pause(t.id)
    task = q.add(_req(site, drives))
    assert q.wait(20) and task.status is Status.PAUSED and len(drives.left()) == 2
    q.cancel(task.id)
    assert task.status is Status.CANCELLED and not drives.left()


def test_one_file_at_a_time_for_each_drive(drives, small_steps, tmp_path):
    drives.work.mkdir()
    now, most, order = set(), [], threading.Lock()

    def copy(name: str) -> None:
        def on_bytes(done, size):
            with order:
                now.add(name)
                most.append(len(now))
                if done == size:
                    now.discard(name)
            time.sleep(0.002)
        files.carry(str(drives.work / name), str(drives.slow / name), on_bytes=on_bytes)
    threads = []
    for n in range(4):
        (drives.work / f'{n}').write_bytes(os.urandom(1 << 20))
        threads.append(threading.Thread(target=copy, args=(f'{n}',)))
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert max(most) == 1 and all(_same(drives.slow / str(n), drives.work / str(n)) for n in range(4))


# ---------------------------------------------------------------- when something is wrong
def test_a_full_download_drive_does_not_lose_the_file(site, drives):
    drives.free['lassu'] = 1_000_000
    with pytest.raises(BlokiMusicError) as e:
        Engine().download(_req(site, drives))
    kept = drives.fast / 'Letöltések' / 'nagy.mp4'
    assert 'megtelt a meghajtó' in str(e.value) and str(kept) in str(e.value)
    assert _same(kept, site.root + '/nagy.mp4') and not drives.left() and not _names(drives.slow / 'Zene')


def test_an_unplugged_drive_does_not_lose_the_file(site, drives, small_steps, monkeypatch):
    synced = []

    def fsync(fd):
        synced.append(fd)
        if len(synced) == 5:
            raise OSError(errno.EIO, 'I/O error')
    monkeypatch.setattr(files.os, 'fsync', fsync)
    with pytest.raises(BlokiMusicError) as e:
        Engine().download(_req(site, drives))
    kept = drives.fast / 'Letöltések' / 'nagy.mp4'
    assert 'nem sikerült ide átmásolni' in str(e.value) and str(kept) in str(e.value)
    assert _same(kept, site.root + '/nagy.mp4') and not drives.left()


def test_a_drive_unplugged_during_a_pause(site, drives, small_steps, monkeypatch):
    eng, job, real = Engine(), Job(), os.makedirs
    with pytest.raises(DownloadPaused):
        eng.download(_req(site, drives), _stop_at(job.pause, 30), job=job)
    job.pause.clear()

    def makedirs(path, *a, **kw):
        if str(path).startswith(str(drives.slow)):
            raise FileNotFoundError(errno.ENOENT, 'no such drive', str(path))
        return real(path, *a, **kw)
    monkeypatch.setattr(os, 'makedirs', makedirs)
    with pytest.raises(BlokiMusicError) as e:
        eng.download(_req(site, drives), job=job)
    assert _same(drives.fast / 'Letöltések' / 'nagy.mp4', site.root + '/nagy.mp4') and 'Itt van:' in str(e.value)


def test_a_list_goes_on_when_one_file_could_not_be_copied(site, drives, monkeypatch):
    feed = write_feed(site.root, site.url, SONGS)
    real = files.carry

    def carry(src, dst, *a):
        if dst.endswith('-3.part'):
            raise OSError(errno.EIO, 'I/O error')
        real(src, dst, *a)
    monkeypatch.setattr(files, 'carry', carry)
    res = Engine().download(_req(site, drives, 'feed.xml', playlist=True))
    assert len(res.files) == 5 and [x.title for x in res.failed] == ['3. dal'] and 'Itt van:' in res.failed[0].why
    assert len(_names(drives.slow / 'Zene' / 'Teszt Lista')) == 4 and not drives.left()
    assert feed and _same(res.files[2], site.root + '/s3.mp4') and res.files[2].startswith(str(drives.fast))


def test_a_faster_drive_that_becomes_full(site, drives, monkeypatch):
    """The download goes on in the download folder, as it would have without the faster drive."""
    site.rate = 8_000_000
    seen, full = set(), []

    def on_progress(p):
        seen.update(_names(drives.slow / 'Zene'))
        if p.percent > 40 and not full:
            full.append(p.percent)
            drives.free['gyors'] = 1_000_000
            raise OSError(errno.ENOSPC, 'No space left on device')
    res = Engine().download(_req(site, drives), on_progress)
    assert full and _same(res.files[0], site.root + '/nagy.mp4') and not drives.left()
    assert any(n.startswith(FOLDER_PREFIX) and not n.endswith('.part') for n in seen)


# ---------------------------------------------------------------- playlists
def test_a_list_on_a_slow_drive(site, drives):
    write_feed(site.root, site.url, SONGS)
    q = DownloadQueue(Engine(), 3)
    task = q.add(_req(site, drives, 'feed.xml', playlist=True))
    assert q.wait(30) and task.status is Status.DONE and not task.skipped
    folder = drives.slow / 'Zene' / 'Teszt Lista'
    assert len(_names(folder)) == 5
    for n, path in enumerate(task.files, 1):
        assert _same(path, f'{site.root}/s{n}.mp4')
    assert not drives.left()


def test_the_items_of_a_list_when_the_faster_drive_is_full(site, drives):
    write_feed(site.root, site.url, SONGS)
    done, seen = [], set()

    def on_progress(p):
        seen.update(_names(drives.slow / 'Zene'))
        if p.playlist_done == 2 and not done:
            done.append(1)
            drives.free['gyors'] = drive.RESERVE - 1     # what is not begun yet, begins in the download folder
    res = Engine().download(_req(site, drives, 'feed.xml', playlist=True), on_progress)
    assert len(res.files) == 5 and done and not drives.left()
    assert any(n.startswith(FOLDER_PREFIX) and not n.endswith('.part') for n in seen)


def test_a_list_paused_while_an_item_is_copied(site, drives, small_steps):
    write_feed(site.root, site.url, SONGS)
    eng, job = Engine(), Job()
    real = files.carry

    def carry(src, dst, check, on_bytes):
        def on(done, size):
            on_bytes(done, size)
            if dst.endswith('-3.part') and done > size / 3:
                job.pause.set()
        real(src, dst, check, on)
    files.carry = carry
    try:
        with pytest.raises(DownloadPaused):
            eng.download(_req(site, drives, 'feed.xml', playlist=True), job=job)
    finally:
        files.carry = real
    assert sorted(job.finished) == [1, 2] and list(job.ready) == [3]
    before = len(site.requests('s3.mp4'))
    job.pause.clear()
    res = eng.download(_req(site, drives, 'feed.xml', playlist=True), job=job)
    assert len(site.requests('s3.mp4')) == before and len(res.files) == 5
    assert all(_same(p, f'{site.root}/s{n}.mp4') for n, p in enumerate(res.files, 1)) and not drives.left()


# ---------------------------------------------------------------- the program is closed, or stopped (US-35)
def _queue(path, eng) -> tuple[SavedQueue, DownloadQueue]:
    saved = SavedQueue(str(path))
    q = DownloadQueue(eng, 3, on_change=saved.changed)
    q.restore(saved.load())
    saved.follow(lambda: q.tasks)
    return saved, q


def _until(cond, timeout=20.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


@pytest.fixture
def slow_copy(monkeypatch, small_steps):
    """The copy takes about a second and a half."""
    real = os.fsync

    def fsync(fd):
        time.sleep(0.06)
        real(fd)
    monkeypatch.setattr(files.os, 'fsync', fsync)


def test_closing_the_program_while_a_file_is_copied(site, drives, slow_copy, tmp_path):
    path = tmp_path / 'queue.json'
    saved, q = _queue(path, Engine())
    q.add(_req(site, drives))
    half = drives.slow / 'Zene'
    assert _until(lambda: any(n.endswith('.part') and (half / n).stat().st_size > SIZE / 4 for n in _names(half)))
    t0 = time.monotonic()
    assert q.suspend(10) and time.monotonic() - t0 < 1.5                 # not the end of the copy is waited for
    saved.close()
    asked = len(site.log)

    saved, q = _queue(path, Engine())
    [task] = q.tasks
    assert task.status is Status.PAUSED and list(task.job.ready) == [0]
    q.resume(task.id)
    assert q.wait(20) and task.status is Status.DONE and len(site.log) == asked
    saved.close()
    assert _same(task.files[0], site.root + '/nagy.mp4') and not drives.left()


def test_a_program_that_was_killed_leaves_nothing_behind(site, drives, small_steps, tmp_path, monkeypatch):
    path = tmp_path / 'queue.json'
    # The copy stands still until this test has seen what it needs. Windows refuses to replace queue.json while it is
    # read here; the next save comes a second later, and a copy that goes on would be over by then.
    seen, carry = threading.Event(), files.carry
    monkeypatch.setattr(files, 'carry', lambda src, dst, check, on_bytes: carry(
        src, dst, check, lambda done, size: seen.wait(30) and on_bytes(done, size)))
    saved, q = _queue(path, Engine())
    task = q.add(_req(site, drives))
    half, text = drives.slow / 'Zene', ''

    def copying() -> bool:
        nonlocal text
        try:
            text = path.read_text(encoding='utf-8')
        except (FileNotFoundError, PermissionError):     # not saved yet, or Windows is just replacing the file
            return False
        return any(n.endswith('.part') for n in _names(half)) and os.path.basename(task.job.folder or '?') in text
    assert _until(copying)
    # what a power cut would leave: the queue as it was saved, the folders as they are
    folder = task.job.folder
    assert RUNNING in _names(folder) and len(traces(folder, str(half))) == 2
    q.pause(task.id)
    seen.set()
    assert q.wait(20)
    saved.close()
    open(os.path.join(folder, RUNNING), 'w').close()
    path.write_text(text, encoding='utf-8')

    saved, q = _queue(path, Engine())
    [again] = q.tasks
    assert again.job.folder is None and not again.job.ready and not drives.left()
    q.resume(again.id)
    assert q.wait(20) and _same(again.files[0], site.root + '/nagy.mp4')
    saved.close()


def test_a_saved_file_outside_our_folders_is_not_touched(drives, tmp_path):
    """Only a file from the temp folder may be taken, and only into the download folder."""
    from blokimusic.core.saved_queue import _to_task
    folder = drives.work / f'{FOLDER_PREFIX}abc'
    folder.mkdir(parents=True)
    (folder / 'a.mp4').write_bytes(b'1')
    mine = tmp_path / 'fontos.txt'
    mine.write_text('x')
    out = str(drives.slow / 'Zene')
    raw = {'title': 'x', 'folder': str(folder), 'request': {'url': 'u', 'output_dir': out, 'mode': 'video'},
           'ready': {'1': [str(mine), [], out + '/a.mp4'], '2': [str(folder / 'a.mp4'), [], str(tmp_path / 'b.mp4')],
                     '3': [str(folder / 'a.mp4'), [str(mine)], out + '/a.mp4'],
                     '4': [str(folder / 'a.mp4'), [], out + '/a.mp4']}}
    assert list(_to_task(raw, []).job.ready) == [4]


def test_forgotten_folders_are_deleted_after_a_day(drives):
    names = {'regi': 2 * drive.OLD, 'friss': 60, 'soros': 2 * drive.OLD}
    for name, age in names.items():
        (drives.work / f'{FOLDER_PREFIX}{name}').mkdir(parents=True)
        file = drives.work / f'{FOLDER_PREFIX}{name}' / 'x.part'
        file.write_bytes(b'1')
        for p in (file, file.parent):
            os.utime(p, (time.time() - age,) * 2)
    (drives.work / 'masvalami').mkdir()
    drive.sweep([str(drives.work / f'{FOLDER_PREFIX}soros')])
    assert _names(drives.work) == [f'{FOLDER_PREFIX}friss', f'{FOLDER_PREFIX}soros', 'masvalami']


# ---------------------------------------------------------------- with Spotify links (US-67, US-68)
@pytest.fixture
def net(drives, media_root, tmp_path, monkeypatch):
    fake = FakeSpotify(tmp_path / 'spotify', media_root, monkeypatch)
    yield fake
    fake.close()


@pytest.mark.skipif(not FF, reason='ffmpeg missing')
def test_a_spotify_album_is_made_on_the_faster_drive(drives, net, monkeypatch):
    """Each recording has a folder of its own there (OwnFolderPP), and still only the finished songs are copied."""
    songs = [net.song(f'Dal {n}', 'Előadó', 180 + n, 'Lemez', number=n) for n in range(1, 4)]
    url, out = net.list('album', 'Lemez', songs, by='Előadó', date='2004-05-06'), drives.slow / 'Zene'
    copied, carry = [], files.carry
    monkeypatch.setattr(files, 'carry', lambda src, *a, **kw: copied.append(src) or carry(src, *a, **kw))
    req = DownloadRequest(url=url, output_dir=str(out), mode=Mode.AUDIO, audio_format='m4a', playlist=True)
    result = Engine().download(req)
    assert _names(out / 'Lemez') == [f'0{n} - Dal {n}.m4a' for n in range(1, 4)] and not result.failed
    assert len(copied) == 3 and all(str(src).startswith(str(drives.work)) for src in copied)
    assert drives.left() == [] and _names(out) == ['Lemez']
    tags = MP4(out / 'Lemez' / '02 - Dal 2.m4a').tags
    assert (tags['©nam'], tags['©alb'], tags['trkn'][0][0]) == (['Dal 2'], ['Lemez'], 2) and tags['covr']
