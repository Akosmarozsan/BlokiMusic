"""Sprint 12 with the real yt-dlp + FFmpeg chain and a local server that behaves like the big sites:
US-51 playlist items side by side, US-52 one analysis and YouTube files in pieces, US-53 pause/continue."""
import os
import shutil
import threading
import time

import pytest
from conftest import FF, ffprobe, run
from range_server import RangeServer, write_feed
from test_sprint11_reliable import _pick, _v
from yt_dlp.downloader.fragment import FragmentFD
from yt_dlp.utils import DownloadCancelled

from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.job import DownloadPaused, Job
from blokimusic.core.models import DownloadRequest, Mode, Status
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.tagger import read_tags

SONGS = [('Első dal', 's1.m4a'), ('Második dal', 's2.m4a'), ('Harmadik dal', 's3.m4a'),
         ('Negyedik dal', 's4.m4a'), ('Ötödik dal', 's5.m4a'), ('Hatodik dal', 's6.m4a')]


@pytest.fixture(scope='module')
def long_song(media_root, tmp_path_factory):
    path = str(tmp_path_factory.mktemp('dal') / 'hosszu.m4a')
    run([FF, '-y', '-f', 'lavfi', '-i', 'anoisesrc=d=12:a=0.2', '-c:a', 'aac', '-b:a', '192k', path])
    return path


@pytest.fixture
def site(media_root, long_song, tmp_path):
    """The generated media behind a server that is slow enough to be interrupted."""
    www = tmp_path / 'www'
    www.mkdir()
    for _, name in SONGS:
        shutil.copy(long_song, www / name)
    for name in ('clip.mp4', 'cover.jpg'):
        shutil.copy(os.path.join(media_root, name), www / name)
    shutil.copytree(os.path.join(media_root, 'hls'), www / 'hls')
    s = RangeServer(www, rate=400_000)
    yield s
    s.close()


def _music(url, folder, **kw) -> DownloadRequest:
    return DownloadRequest(url=url, output_dir=str(folder), mode=Mode.AUDIO, audio_format='m4a', **kw)


def _until(cond, timeout=20.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def _names(files) -> list[str]:
    return sorted(os.path.basename(f) for f in files)


def _left_over(folder) -> list[str]:
    return [n for n in os.listdir(folder) if n.startswith('.blokimusic-')]


# ---------------------------------------------------------------- US-51: items side by side
def test_playlist_uses_the_free_places(site, tmp_path):
    feed = write_feed(site.root, site.url, SONGS)
    seen = set()                                         # every change, so a quick one is not missed
    q = DownloadQueue(Engine(), max_parallel=3, on_update=lambda t: seen.add(
        (t.playlist_active, t.playlist_done, t.playlist_count)))
    task = q.add(_music(feed, tmp_path / 'ki', playlist=True), 'Lista')
    assert q.wait(40)
    assert task.status is Status.DONE and task.error == '' and task.skipped == []
    assert site.peak_files == 3 and max(a for a, _, _ in seen) == 3
    assert {c for _, _, c in seen} <= {None, 6} and max(d for _, d, _ in seen) >= 4
    assert _names(task.files) == [f'{i:02d} - {t}.m4a' for i, (t, _) in enumerate(SONGS, 1)]
    assert [read_tags(f)[0]['track'] for f in task.files] == [str(i) for i in range(1, 7)]
    assert {read_tags(f)[0]['album'] for f in task.files} == {'Teszt Lista'}
    assert _left_over(tmp_path / 'ki') == []


def test_playlist_leaves_room_for_the_next_download(site, tmp_path):
    feed = write_feed(site.root, site.url, SONGS)
    q = DownloadQueue(Engine(), max_parallel=2)
    big = q.add(_music(feed, tmp_path / 'lista', playlist=True), 'Lista')
    assert _until(lambda: big.playlist_active == 2)
    single = q.add(_music(f'{site.url}/s1.m4a', tmp_path / 'egy'), 'Egy dal')
    assert _until(lambda: single.running)                # did not have to wait for the whole list
    assert big.running and big.playlist_done < 6
    assert q.wait(40) and site.peak_files <= 2
    assert single.status is Status.DONE and big.status is Status.DONE and len(big.files) == 6


def test_one_place_means_one_at_a_time(site, tmp_path):
    feed = write_feed(site.root, site.url, SONGS[:3])
    q = DownloadQueue(Engine(), max_parallel=1)
    task = q.add(_music(feed, tmp_path / 'ki', playlist=True))
    assert q.wait(40) and task.status is Status.DONE and site.peak_files == 1


def test_picked_items_keep_their_numbers(site, tmp_path):
    feed = write_feed(site.root, site.url, SONGS)
    eng = Engine()
    assert eng.fetch_info(feed).entry_count == 6
    res = eng.download(_music(feed, tmp_path / 'ki', playlist=True, playlist_items=[5, 2]))
    assert _names(res.files) == ['02 - Második dal.m4a', '05 - Ötödik dal.m4a']
    assert [n for n in ('s1.m4a', 's3.m4a') if site.requests(n)] == []


def test_a_missing_item_is_named_and_the_rest_arrives(site, tmp_path):
    os.remove(os.path.join(site.root, 's2.m4a'))
    feed = write_feed(site.root, site.url, SONGS[:3])
    q = DownloadQueue(Engine(), max_parallel=3)
    task = q.add(_music(feed, tmp_path / 'ki', playlist=True))
    assert q.wait(40) and task.status is Status.DONE and len(task.files) == 2
    assert [x.title for x in task.skipped] == ['Második dal'] and '404' in task.skipped[0].why


def test_a_list_with_nothing_left_is_an_error(site, tmp_path):
    feed = write_feed(site.root, site.url, [('Nincs', 'nincs1.m4a'), ('Ez sincs', 'nincs2.m4a')])
    with pytest.raises(BlokiMusicError, match='404'):
        Engine().download(_music(feed, tmp_path / 'ki', playlist=True))
    assert os.listdir(tmp_path / 'ki') == []


def test_an_items_passing_error_is_retried(site, tmp_path):
    feed = write_feed(site.root, site.url, SONGS[:2])
    site.fail['/s2.m4a'] = [403]
    res = Engine().download(_music(feed, tmp_path / 'ki', playlist=True))
    assert len(res.files) == 2 and res.failed == []


def test_cancel_stops_every_item(site, tmp_path):
    feed = write_feed(site.root, site.url, SONGS)
    q = DownloadQueue(Engine(), max_parallel=3)
    task = q.add(_music(feed, tmp_path / 'ki', playlist=True))
    assert _until(lambda: task.playlist_active == 3)
    q.cancel(task.id)
    assert q.wait(20) and task.status is Status.CANCELLED
    assert [n for _, _, names in os.walk(tmp_path / 'ki') for n in names] == []
    assert _left_over(tmp_path / 'ki') == []


# ---------------------------------------------------------------- US-52: one analysis
def test_the_analysis_is_not_repeated_for_the_download(media_root, site, tmp_path):
    shutil.copy(os.path.join(media_root, 'page.html'), site.root)
    shutil.copy(os.path.join(media_root, 'song.m4a'), site.root)
    eng = Engine()
    assert eng.fetch_info(f'{site.url}/page.html', playlist=True).title
    res = eng.download(_music(f'{site.url}/page.html', tmp_path / 'ki'))
    assert len(res.files) == 1 and len(site.requests('page.html')) == 1
    assert read_tags(res.files[0])[0]['title'].startswith('Próba Dal')


def test_an_expired_link_is_analysed_again(media_root, site, tmp_path):
    shutil.copy(os.path.join(media_root, 'page.html'), site.root)
    shutil.copy(os.path.join(media_root, 'song.m4a'), site.root)
    eng = Engine()
    eng.fetch_info(f'{site.url}/page.html')
    site.fail['/song.m4a'] = [410]                       # the stream link of the first analysis is dead
    res = eng.download(_music(f'{site.url}/page.html', tmp_path / 'ki'))
    assert len(res.files) == 1 and len(site.requests('page.html')) == 2


def test_an_old_or_live_analysis_is_not_used(site, tmp_path):
    eng = Engine()
    req = DownloadRequest(url='x', output_dir=str(tmp_path))
    eng._keep_info(('x', False, ''), {'id': '1', 'is_live': True})
    assert eng._kept_info(req) is None
    eng._keep_info(('x', False, ''), {'id': '1'})
    assert eng._kept_info(req) == {'id': '1'}
    eng.INFO_TTL = 0
    assert eng._kept_info(req) is None
    for i in range(20):
        eng._keep_info((str(i), False, ''), {'id': str(i)})
    assert len(eng._infos) == eng.INFO_KEEP


# ---------------------------------------------------------------- US-52: YouTube files in pieces
def _youtube_info(site, name='nagy.mp4'):
    size = os.path.getsize(os.path.join(site.root, name))
    return {'_type': 'video', 'id': 'v1', 'title': 'Nagy videó', 'extractor': 'youtube', 'extractor_key': 'Youtube',
            'webpage_url': f'{site.url}/{name}', 'formats': [{
                'format_id': '137', 'ext': 'mp4', 'protocol': 'http', 'url': f'{site.url}/{name}?itag=137',
                'vcodec': 'avc1', 'acodec': 'mp4a', 'height': 720, 'width': 1280, 'filesize': size,
                'downloader_options': {'http_chunk_size': 10 << 20}}]}


@pytest.fixture
def big_file(media_root, site):
    """A real, playable MP4 padded to 6 MB (a 'free' box players skip)."""
    with open(os.path.join(media_root, 'clip.mp4'), 'rb') as f:
        data = f.read()
    pad = 6_000_000 - len(data)
    path = os.path.join(site.root, 'nagy.mp4')
    with open(path, 'wb') as f:
        f.write(data + pad.to_bytes(4, 'big') + b'free' + os.urandom(pad - 8))
    return path


def _raw(monkeypatch):
    """No processing after the download, so the result can be compared byte by byte."""
    monkeypatch.setattr('blokimusic.core.options.postprocessors', lambda req: [])


def _youtube_req(site, folder, **kw):
    return DownloadRequest(url=f'{site.url}/nagy.mp4', output_dir=str(folder), embed_thumbnail=False, **kw)


def test_a_youtube_file_comes_over_several_connections(site, big_file, tmp_path, monkeypatch):
    _raw(monkeypatch)
    site.rate = 2_000_000
    job = Job()
    job.info = _youtube_info(site)
    res = Engine().download(_youtube_req(site, tmp_path / 'ki'), job=job)
    assert site.peak >= 3 and len(site.requests('nagy.mp4')) == 6
    assert open(res.files[0], 'rb').read() == open(big_file, 'rb').read()


def test_a_piece_that_never_comes_is_not_left_out_silently(site, big_file, tmp_path, monkeypatch):
    _raw(monkeypatch)
    site.rate = 0
    eng = Engine()
    monkeypatch.setattr(eng, '_analyse', lambda *a, **k: _youtube_info(site))
    job, calls = Job(), []
    job.info = _youtube_info(site)
    real = site.serve

    def serve(h, body=True):
        if 'range=2097152-' in h.path:                   # the third piece is always refused
            calls.append(h.path)
            h.send_response(403)
            h.send_header('Content-Length', '0')
            h.end_headers()
            return
        real(h, body)
    site.serve = serve
    try:
        res = eng.download(_youtube_req(site, tmp_path / 'ki', retries=1), job=job)
    except BlokiMusicError:
        assert os.listdir(tmp_path / 'ki') == []
    else:                                                # the second try, in one go, may bring it whole
        assert open(res.files[0], 'rb').read() == open(big_file, 'rb').read()
    assert calls


# ---------------------------------------------------------------- US-53: pause and continue
def _with_pauses(eng, req, job, every: float) -> tuple:
    """Downloads with a pause after every `every` percent; returns (result, number of pauses)."""
    pauses, at = 0, [0.0]

    def on_progress(p):
        if p.status is Status.DOWNLOADING and p.percent >= at[0] + every:
            at[0] = p.percent
            job.pause.set()
    while True:
        try:
            return eng.download(req, on_progress, job=job), pauses
        except DownloadPaused:
            pauses += 1
            assert pauses < 60
            job.pause.clear()


def test_a_plain_file_continues_where_it_stopped(site, big_file, tmp_path, monkeypatch):
    _raw(monkeypatch)
    site.rate = 2_000_000
    res, pauses = _with_pauses(Engine(), _youtube_req(site, tmp_path / 'ki'), Job(), 15)
    assert pauses >= 3
    assert open(res.files[0], 'rb').read() == open(big_file, 'rb').read()
    starts = [s for s in site.requests('nagy.mp4') if s]
    assert len(starts) >= 3 and starts == sorted(starts)          # each time from where it was
    assert _left_over(tmp_path / 'ki') == []


def test_pieces_continue_without_holes(site, big_file, tmp_path, monkeypatch):
    _raw(monkeypatch)
    site.rate = 3_000_000
    for i in range(3):
        job = Job()
        job.info = _youtube_info(site)
        res, pauses = _with_pauses(Engine(), _youtube_req(site, tmp_path / f'ki{i}'), job, 12)
        assert pauses >= 3
        assert open(res.files[0], 'rb').read() == open(big_file, 'rb').read()


def test_the_saved_position_is_never_ahead_of_the_file():
    """yt-dlp's progress hook may already count a later piece when an earlier one is written."""
    saved = []

    class Fake(FragmentFD):
        def __init__(self):
            pass

        def ytdl_filename(self, name):
            return name

        def sanitize_open(self, name, mode):
            class F:
                write = staticmethod(saved.append)
                close = staticmethod(lambda: None)
            return F, name
    ctx = {'filename': 'x', 'fragment_index': 7, 'fragment_filename_sanitized': 'x.part-Frag4'}
    Fake()._write_ytdl_file(ctx)
    assert '"index": 4' in saved[0] and ctx['fragment_index'] == 7


def test_a_stream_continues_and_plays_whole(site, tmp_path):
    site.rate = 1_500_000
    res, pauses = _with_pauses(Engine(), DownloadRequest(url=f'{site.url}/hls/master.m3u8', max_height=720,
                                                         output_dir=str(tmp_path / 'ki')), Job(), 20)
    info = ffprobe(res.files[0])
    assert pauses >= 1 and abs(float(info['format']['duration']) - 4) < 0.3
    assert {s['codec_type'] for s in info['streams']} >= {'video', 'audio'}


def test_a_paused_playlist_keeps_its_finished_songs(site, tmp_path):
    feed = write_feed(site.root, site.url, SONGS)
    q = DownloadQueue(Engine(), max_parallel=2)
    task = q.add(_music(feed, tmp_path / 'ki', playlist=True))
    assert _until(lambda: task.playlist_done >= 2)
    q.pause(task.id)
    assert q.wait(20) and task.status is Status.PAUSED
    done = sorted(task.job.finished)
    assert 2 <= len(done) < 6 and all(os.path.isfile(f) for f in task.job.files)
    before = len(site.requests('s1.m4a'))
    q.resume(task.id)
    assert q.wait(40) and task.status is Status.DONE and len(task.files) == 6
    assert len(site.requests('s1.m4a')) == before                  # a finished song is not fetched again
    assert _names(task.files) == [f'{i:02d} - {t}.m4a' for i, (t, _) in enumerate(SONGS, 1)]
    assert _left_over(tmp_path / 'ki') == []


def test_cancelling_a_paused_playlist_removes_it(site, tmp_path):
    feed = write_feed(site.root, site.url, SONGS)
    q = DownloadQueue(Engine(), max_parallel=2)
    task = q.add(_music(feed, tmp_path / 'ki', playlist=True))
    assert _until(lambda: task.playlist_done >= 1)
    q.pause(task.id)
    assert q.wait(20)
    q.cancel(task.id)
    assert task.status is Status.CANCELLED
    assert [n for _, _, names in os.walk(tmp_path / 'ki') for n in names] == []


def test_a_pause_waits_for_a_running_conversion(site, tmp_path):
    job, seen = Job(), []

    def on_progress(p):
        seen.append(p)
        if p.message == 'ExtractAudio':                            # the conversion is running
            job.pause.set()
    site.rate = 0
    res = Engine().download(DownloadRequest(url=f'{site.url}/s1.m4a', output_dir=str(tmp_path / 'ki'),
                                            mode=Mode.AUDIO, audio_format='mp3'), on_progress, job=job)
    assert job.pause.is_set() and res.files[0].endswith('.mp3')


def test_a_dropped_connection_continues_the_half_file(site, big_file, tmp_path, monkeypatch):
    """US-43 and US-53 together: the automatic retry goes on instead of starting over."""
    _raw(monkeypatch)
    site.rate = 0
    real, cut = site.serve, []

    class Cut:
        """Lets the first 3 MB through, then the connection is gone; the next requests get 503 for a while."""

        def __init__(self, f):
            self.f, self.sent = f, 0

        def write(self, data):
            if self.sent > 3_000_000:
                raise ConnectionResetError
            self.sent += len(data)
            return self.f.write(data)

        def __getattr__(self, name):
            return getattr(self.f, name)

    def serve(h, body=True):
        first = not cut
        if first:
            cut.append(1)
            h.wfile = Cut(h.wfile)
            h.close_connection = True
        real(h, body)
        if first:
            site.fail['/nagy.mp4'] = [503] * 2
    eng, req = Engine(), _youtube_req(site, tmp_path / 'ki', retries=1)
    eng.fetch_info(req.url)
    cut.clear()
    site.log.clear()
    site.serve = serve
    res = eng.download(req)
    assert open(res.files[0], 'rb').read() == open(big_file, 'rb').read()
    assert max(site.requests('nagy.mp4')) > 0


def test_the_bar_does_not_start_at_100_percent(site, tmp_path):
    """The steps before the download (cover, subtitles) used to show 'Feldolgozás, 100%'."""
    seen = []
    Engine().download(_music(f'{site.url}/s1.m4a', tmp_path / 'ki'), lambda p: seen.append((p.status, p.percent)))
    assert seen[0][0] is Status.DOWNLOADING and seen[0][1] < 50


def test_plain_cancel_still_raises(site, tmp_path):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(DownloadCancelled):
        Engine().download(_music(f'{site.url}/s1.m4a', tmp_path / 'ki'), cancel=cancel)
    assert os.listdir(tmp_path / 'ki') == []


def test_cancel_stops_a_running_conversion(site, tmp_path):
    """A long conversion (a 4K video for MOV, or WEBM as here) used to run to its end after "Mégse"."""
    site.rate = 0
    q = DownloadQueue(Engine(), max_parallel=1)
    began, passed = threading.Event(), []
    real = q._progress

    def on_progress(task, p):
        real(task, p)
        if p.message == 'VideoConvertor':
            began.set()
        elif began.is_set() and p.message:
            passed.append(p.message)                     # a later step: the conversion was not stopped
    q._progress = on_progress
    task = q.add(DownloadRequest(url=f'{site.url}/clip.mp4', output_dir=str(tmp_path / 'ki'), video_format='webm'))
    assert began.wait(20)
    time.sleep(0.5)
    q.cancel(task.id)
    t = time.monotonic()
    assert q.wait(20) and task.status is Status.CANCELLED
    assert time.monotonic() - t < 2 and passed == []
    assert os.listdir(tmp_path / 'ki') == []


# ---------------------------------------------------------------- the right sound of a YouTube video
def _a(fid, codec, abr, lang=None, **kw):
    return {'format_id': fid, 'ext': 'webm' if codec == 'opus' else 'm4a', 'vcodec': 'none', 'acodec': codec,
            'abr': abr, 'asr': 48000, 'audio_channels': 2, 'language_preference': lang, **kw}


def test_the_volume_levelled_sound_is_not_taken():
    """Test on the owner's PC: 251-drc won with 137.840 kbit/s against the original's 137.823."""
    fmts = [_a('140', 'mp4a.40.2', 129.5), _a('251', 'opus', 137.823), _a('251-drc', 'opus', 137.840, quality=-.5)]
    assert _pick(fmts, mode=Mode.AUDIO) == '251'
    video = _v('vp9-720', 'vp9', 720)
    assert _pick([*fmts, video], video_format='mkv') == 'vp9-720+251'
    assert _pick([*(f for f in fmts if f['format_id'] != '251'), video], video_format='mkv') == 'vp9-720+140'
    assert _pick(fmts[-1:], mode=Mode.AUDIO) == '251-drc'                 # nothing else: better than an error


def test_a_dubbed_sound_does_not_win_with_its_bitrate():
    fmts = [_a('251-en', 'opus', 140, -1), _a('251-hu', 'opus', 121, 10), _a('140-hu', 'mp4a.40.2', 129, 10),
            _a('140-en', 'mp4a.40.2', 130, -1)]
    assert _pick(fmts, mode=Mode.AUDIO) == '140-hu'                       # the best of the original language
    assert _pick([*fmts, _v('avc-720', 'avc1.640028', 720)], video_format='mp4').endswith('-hu')


# ---------------------------------------------------------------- the wait before a YouTube download
def test_pause_and_cancel_do_not_sit_out_the_sites_wait(site, big_file, tmp_path, monkeypatch):
    """YouTube starts a download only when the ad before the video could be skipped."""
    _raw(monkeypatch)
    info = _youtube_info(site)
    info['formats'][0]['available_at'] = int(time.time()) + 4
    eng = Engine()
    monkeypatch.setattr(eng, '_kept_info', lambda req: info)
    q = DownloadQueue(eng, max_parallel=2)
    paused, cancelled = (q.add(_youtube_req(site, tmp_path / n)) for n in ('a', 'b'))
    time.sleep(1)
    asked = time.time()
    q.pause(paused.id)
    q.cancel(cancelled.id)
    assert _until(lambda: paused.status is Status.PAUSED and cancelled.finished) and time.time() - asked < 1.5
    assert site.requests('nagy.mp4') == []                                # and it did wait until then
    q.resume(paused.id)
    assert q.wait(30) and paused.status is Status.DONE
    assert open(paused.files[0], 'rb').read() == open(big_file, 'rb').read()


def test_pause_and_cancel_do_not_wait_for_the_cover_search(site, big_file, tmp_path):
    """YouTube lists many cover sizes that do not exist; yt-dlp asks for them one after the other."""
    site.latency = 0.3
    info = _youtube_info(site)
    info['thumbnails'] = [{'url': f'{site.url}/nincs{i}.jpg', 'id': str(i)} for i in range(15)]
    eng = Engine()
    eng._kept_info = lambda req: info
    q = DownloadQueue(eng, max_parallel=2)
    paused, cancelled = (q.add(_music(f'{site.url}/nagy.mp4', tmp_path / n)) for n in ('a', 'b'))
    time.sleep(1)
    asked = time.time()
    q.pause(paused.id)
    q.cancel(cancelled.id)
    assert _until(lambda: paused.status is Status.PAUSED and cancelled.finished) and time.time() - asked < 1
    assert site.requests('nagy.mp4') == [] and _left_over(tmp_path / 'b') == []
    site.latency = 0
    q.resume(paused.id)
    assert q.wait(30) and paused.status is Status.DONE and len(paused.files) == 1


def test_a_continued_playlist_does_not_step_back(site, tmp_path):
    """The songs that are half here count from the first moment, not only when their turn comes again."""
    feed = write_feed(site.root, site.url, SONGS)
    seen = []
    q = DownloadQueue(Engine(), max_parallel=3, on_update=lambda t: seen.append((t.status, t.percent)))
    task = q.add(_music(feed, tmp_path / 'ki', playlist=True))
    assert _until(lambda: task.playlist_active == 3 and task.percent > 20)
    q.pause(task.id)
    assert _until(lambda: task.status is Status.PAUSED)
    at = task.percent
    seen.clear()
    q.resume(task.id)
    assert q.wait(40) and task.status is Status.DONE
    after = [p for s, p in seen if s in (Status.DOWNLOADING, Status.PROCESSING)]
    assert at > 20 and min(after) >= at - 0.1
    assert min(b - a for a, b in zip(after, after[1:])) > -5      # (two items may report at the same moment)
