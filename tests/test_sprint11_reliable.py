"""Sprint 11 – reliable downloads (bugs found on the Windows test of 2.1.0).

US-44 (B1): a file with the same name in the folder must never make the download silently do nothing.
B15: a playlist must not leave a stray "00 - <list>.jpg" behind.
"""
import os

import pytest

from conftest import FF
from blokimusic.core.engine import Engine
from blokimusic.core.files import renamed_sibling, unique_path
from blokimusic.core.models import DownloadRequest, Mode

needs_ffmpeg = pytest.mark.skipif(not FF, reason='ffmpeg missing')


# ---------------------------------------------------------------- US-44: unique names, unit level

def test_unique_path_keeps_a_free_name(tmp_path):
    p = str(tmp_path / 'Cím.mp4')
    assert unique_path(p) == p


def test_unique_path_counts_up(tmp_path):
    (tmp_path / 'Cím.mp4').write_bytes(b'1')
    assert unique_path(str(tmp_path / 'Cím.mp4')) == str(tmp_path / 'Cím (2).mp4')
    (tmp_path / 'Cím (2).mp4').write_bytes(b'2')
    assert unique_path(str(tmp_path / 'Cím.mp4')) == str(tmp_path / 'Cím (3).mp4')


def test_unique_path_without_extension(tmp_path):
    (tmp_path / 'Lista').write_bytes(b'')
    assert unique_path(str(tmp_path / 'Lista')) == str(tmp_path / 'Lista (2)')


def test_unique_path_reserved_names_count_as_taken(tmp_path):
    taken = {str(tmp_path / 'a.mp3')}
    assert unique_path(str(tmp_path / 'a.mp3'), taken=taken) == str(tmp_path / 'a (2).mp3')


def test_renamed_sibling_follows_the_media_name():
    assert renamed_sibling('/d/Cím.mp4', '/x/Cím (2).mp4', '/d/Cím.hu.srt') == '/x/Cím (2).hu.srt'
    assert renamed_sibling('/d/Cím.mp4', '/x/Cím.mp4', '/d/Cím.en.srt') == '/x/Cím.en.srt'
    # a file that does not start with the media's name keeps its own name, in the new folder
    assert renamed_sibling('/d/Cím.mp4', '/x/Cím (2).mp4', '/d/más.srt') == '/x/más.srt'


# ---------------------------------------------------------------- US-44: real downloads, twice

def _req(url, folder, **kw) -> DownloadRequest:
    return DownloadRequest(url=url, output_dir=str(folder), **kw)


def _no_staging_left(folder):
    return not [n for n in os.listdir(folder) if n.startswith('.blokimusic-')]


@needs_ffmpeg
def test_same_video_twice_gives_two_files(server, tmp_path):
    first = Engine().download(_req(f'{server}/clip.mp4', tmp_path, max_height=360)).files[0]
    before = (os.path.getsize(first), os.path.getmtime(first))
    second = Engine().download(_req(f'{server}/clip.mp4', tmp_path)).files[0]
    assert os.path.basename(first) == 'clip.mp4'
    assert os.path.basename(second) == 'clip (2).mp4'
    assert (os.path.getsize(first), os.path.getmtime(first)) == before
    assert os.path.getsize(second) > 0
    assert _no_staging_left(tmp_path)


@needs_ffmpeg
def test_same_song_twice_with_cover_jpg(server, tmp_path):
    def get():
        return Engine().download(_req(f'{server}/page.html', tmp_path, mode=Mode.AUDIO, audio_format='mp3',
                                      save_cover_jpg=True)).files[0]
    a, b = get(), get()
    stem_a, stem_b = os.path.splitext(a)[0], os.path.splitext(b)[0]
    assert stem_b == stem_a + ' (2)'
    assert os.path.isfile(stem_a + '.jpg') and os.path.isfile(stem_b + '.jpg')
    assert sorted(os.listdir(tmp_path)) == sorted(os.path.basename(p) for p in
                                                  (a, b, stem_a + '.jpg', stem_b + '.jpg'))


VTT = 'WEBVTT\n\n00:00.000 --> 00:02.000\nSzia.\n'


@pytest.fixture(scope='module')
def sub_page(media_root, server):
    with open(os.path.join(media_root, 'ketszer.hu.vtt'), 'w', encoding='utf-8') as f:
        f.write(VTT)
    with open(os.path.join(media_root, 'ketszer.html'), 'w', encoding='utf-8') as f:
        f.write('<!doctype html><html><head><title>Kétszer</title></head><body>'
                '<video src="/clip.mp4"><track kind="subtitles" src="/ketszer.hu.vtt" srclang="hu">'
                '</video></body></html>')
    return server + '/ketszer.html'


@needs_ffmpeg
def test_same_video_twice_with_subtitle_files(sub_page, tmp_path):
    def get():
        return Engine().download(_req(sub_page, tmp_path, subtitle_file=True, subtitle_langs=['hu'])).files
    first, second = get(), get()
    names = [os.path.basename(p) for p in first + second]
    stem = os.path.splitext(names[0])[0]          # the page's title, e.g. 'Kétszer (1)'
    assert stem.startswith('Kétszer')
    assert names == [f'{stem}.mp4', f'{stem}.hu.srt', f'{stem} (2).mp4', f'{stem} (2).hu.srt']
    assert all(os.path.isfile(p) for p in first + second)
    assert _no_staging_left(tmp_path)


@needs_ffmpeg
def test_playlist_twice_keeps_both_and_leaves_no_list_cover(media_root, server, tmp_path):
    with open(os.path.join(media_root, 'ketdal.html'), 'w', encoding='utf-8') as f:
        f.write('<!doctype html><html><head><title>Két Dal</title>'
                f'<meta property="og:image" content="{server}/cover.jpg"></head><body>'
                '<video src="/song.m4a"></video><video src="/song.m4a?v=2"></video></body></html>')
    req = _req(f'{server}/ketdal.html', tmp_path, mode=Mode.AUDIO, audio_format='mp3', playlist=True)
    first = Engine().download(req).files
    second = Engine().download(req).files
    assert len(first) == 2 and len(second) == 2
    assert len({*first, *second}) == 4 and all(os.path.isfile(p) for p in first + second)
    every = [os.path.join(d, n) for d, _, ns in os.walk(tmp_path) for n in ns]
    assert not [p for p in every if p.lower().endswith('.jpg')], every
    assert _no_staging_left(tmp_path)


# ---------------------------------------------------------------- US-45 (B6): MOV never fails on the codec

from conftest import ffprobe, run  # noqa: E402
from yt_dlp.postprocessor import get_postprocessor  # noqa: E402
from yt_dlp.utils import PostProcessingError  # noqa: E402

from blokimusic.core import videopp  # noqa: E402
from blokimusic.core.engine import BlokiMusicError  # noqa: E402
from blokimusic.core.options import build_ydl_opts, format_selector  # noqa: E402


def test_mov_options_reencode_only_what_mov_cannot_hold():
    streams = [
        {'index': 0, 'codec_type': 'video', 'codec_name': 'vp9'},
        {'index': 1, 'codec_type': 'audio', 'codec_name': 'opus'},
        {'index': 2, 'codec_type': 'data', 'codec_name': 'bin_data'},
        {'index': 3, 'codec_type': 'subtitle', 'codec_name': 'subrip'},
        {'index': 4, 'codec_type': 'video', 'codec_name': 'mjpeg', 'disposition': {'attached_pic': 1}},
    ]
    opts, recoded = videopp.codec_options(streams, 'mov')
    assert recoded is True
    assert opts == ['-map', '0:0', '-c:0', 'libx264', '-preset:0', 'veryfast', '-crf:0', '20', '-pix_fmt:0', 'yuv420p',
                    '-map', '0:1', '-c:1', 'aac', '-b:1', '192k',
                    '-map', '0:3', '-c:2', 'mov_text',
                    '-map', '0:4', '-c:3', 'copy']


def test_mov_options_copy_h264_aac():
    opts, recoded = videopp.codec_options([{'index': 0, 'codec_type': 'video', 'codec_name': 'h264'},
                                             {'index': 1, 'codec_type': 'audio', 'codec_name': 'aac'}], 'mov')
    assert not recoded and opts == ['-map', '0:0', '-c:0', 'copy', '-map', '0:1', '-c:1', 'copy']


def test_mov_uses_its_own_step_and_yt_dlp_knows_it():
    req = DownloadRequest(url='u', output_dir='/tmp/o', video_format='mov')
    keys = [p['key'] for p in build_ydl_opts(req, '/tmp/t')['postprocessors']]
    assert 'BlokiVideo' in keys and 'FFmpegVideoRemuxer' not in keys
    assert keys[-2:] == ['BlokiMovTags', 'EmbedThumbnail']
    assert get_postprocessor('BlokiVideo') is videopp.BlokiVideoPP


def test_the_selector_is_the_same_for_every_container():
    from blokimusic.core.options import STEREO
    assert format_selector(DownloadRequest(url='u', output_dir='/o', video_format='mov')) == \
        format_selector(DownloadRequest(url='u', output_dir='/o'))
    assert format_selector(DownloadRequest(url='u', output_dir='/o')) == f'bv*+({STEREO}/ba)/b'
    assert format_selector(DownloadRequest(url='u', output_dir='/o', max_height=720)) == \
        f'bv*[height<=?720]+({STEREO}/ba)/b[height<=?720]/bv*+({STEREO}/ba)/b'


def _pick(fmts, **kw):
    """What yt-dlp really picks from these formats with our selector and sort order."""
    import yt_dlp
    from blokimusic.core.options import format_sort
    req = DownloadRequest(url='u', output_dir='/o', **kw)
    with yt_dlp.YoutubeDL({'quiet': True, 'simulate': True, 'format': format_selector(req),
                           'format_sort': format_sort(req)}) as y:
        info = y.process_ie_result({'id': 't', 'title': 't', 'extractor': 'generic', 'extractor_key': 'Generic',
                                    'webpage_url': 'https://x',
                                    'formats': [dict(f, url=f'https://x/{f["format_id"]}', protocol='https')
                                                for f in fmts]}, download=False)
    return info['format_id']


def _v(fid, codec, height, fps=60, **kw):
    return {'format_id': fid, 'ext': 'mp4' if codec.startswith('avc') else 'webm', 'vcodec': codec,
            'acodec': 'none', 'height': height, 'width': height * 16 // 9, 'fps': fps, **kw}


_AUD = {'format_id': 'aud', 'ext': 'm4a', 'vcodec': 'none', 'acodec': 'mp4a.40.2', 'abr': 128, 'audio_channels': 2}


def test_mov_keeps_the_chosen_quality():
    """Windows test of 2.1.1: "Legjobb (2160p)" gave a 1080p MOV, because H.264 beat the resolution."""
    fmts = [_v('vp9-2160', 'vp9', 2160), _v('avc-1080', 'avc1.640028', 1080), _v('vp9-1080', 'vp9', 1080),
            _v('av1-1080', 'av01.0.09M.08', 1080), _v('vp9-720', 'vp9', 720), _AUD]
    assert _pick(fmts, video_format='mov') == 'vp9-2160+aud'                     # best is best (re-encoded)
    assert _pick(fmts, video_format='mov', max_height=2160) == 'vp9-2160+aud'
    assert _pick(fmts, video_format='mov', max_height=1080) == 'avc-1080+aud'    # same size: no re-encoding
    assert _pick(fmts, video_format='mov', max_height=720) == 'vp9-720+aud'


def test_mov_takes_h264_even_at_a_lower_frame_rate():
    fmts = [_v('vp9-1080', 'vp9', 1080, 60), _v('avc-1080', 'avc1.640028', 1080, 30), _AUD]
    assert _pick(fmts, video_format='mov') == 'avc-1080+aud'
    assert _pick(fmts, video_format='mkv') == 'vp9-1080+aud'


_AUD51 = {'format_id': 'aud51', 'ext': 'm4a', 'vcodec': 'none', 'acodec': 'ac-3', 'abr': 384, 'audio_channels': 6}


@pytest.mark.parametrize('kw', [{'mode': Mode.AUDIO}, {'video_format': 'mp4'}, {'video_format': 'mkv'},
                                {'video_format': 'mov'}])
def test_stereo_comes_before_surround(kw):
    """With deno YouTube also offers 5.1 tracks; the program stays with stereo, as without deno."""
    fmts = [_v('avc-1080', 'avc1.640028', 1080), _AUD, _AUD51]
    assert _pick(fmts, **kw).split('+')[-1] == 'aud'
    assert _pick([fmts[0], _AUD51], **kw).split('+')[-1] == 'aud51'              # nothing else: still works


@pytest.fixture(scope='module')
def vp9_url(media_root, server):
    path = os.path.join(media_root, 'vp9.webm')
    if not os.path.exists(path):
        run([FF, '-y', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=25:duration=2', '-f', 'lavfi',
             '-i', 'sine=frequency=440:duration=2', '-c:v', 'libvpx-vp9', '-deadline', 'realtime',
             '-c:a', 'libopus', '-shortest', path])
    return f'{server}/vp9.webm'


@needs_ffmpeg
def test_vp9_source_becomes_a_playable_mov(vp9_url, tmp_path):
    path = Engine().download(_req(vp9_url, tmp_path, video_format='mov')).files[0]
    assert path.endswith('.mov')
    probe = ffprobe(path)
    codecs = {s['codec_type']: s['codec_name'] for s in probe['streams']}
    assert 'mov' in probe['format']['format_name']
    assert codecs['video'] == 'h264' and codecs['audio'] == 'aac'
    assert _no_staging_left(tmp_path)


@pytest.fixture(scope='module')
def poster_page(media_root, server, vp9_url):
    for name, src in (('poszter', '/clip.mp4'), ('poszter-vp9', '/vp9.webm')):
        with open(os.path.join(media_root, f'{name}.html'), 'w', encoding='utf-8') as f:
            f.write(f'<!doctype html><html><head><title>{name}</title>'
                    '<meta property="og:image" content="/cover.jpg"></head>'
                    f'<body><video poster="/cover.jpg" src="{src}"></video></body></html>')
    return server


@needs_ffmpeg
@pytest.mark.parametrize('name', ['poszter', 'poszter-vp9'])
def test_mov_has_the_cover(poster_page, tmp_path, name):
    """Windows test of 2.1.1: MOV files had no cover, and nothing said so."""
    from mutagen.mp4 import MP4
    path = Engine().download(_req(f'{poster_page}/{name}.html', tmp_path, video_format='mov')).files[0]
    assert path.endswith('.mov')
    assert MP4(path).tags and len(MP4(path).tags['covr']) == 1
    video = [s for s in ffprobe(path)['streams'] if s['codec_type'] == 'video']
    assert [s['disposition']['attached_pic'] for s in video] == [0, 1]
    assert video[0]['codec_name'] == 'h264'
    assert sorted(os.listdir(tmp_path)) == [os.path.basename(path)]


@needs_ffmpeg
def test_mov_with_embedded_subtitles(sub_page, tmp_path):
    path = Engine().download(_req(sub_page, tmp_path, video_format='mov', embed_subtitles=True,
                                  subtitle_langs=['hu'])).files[0]
    subs = [s['codec_name'] for s in ffprobe(path)['streams'] if s['codec_type'] == 'subtitle']
    assert path.endswith('.mov') and subs == ['mov_text']


@needs_ffmpeg
def test_failed_conversion_keeps_the_download(vp9_url, tmp_path, monkeypatch):
    def broken(self, info):
        raise PostProcessingError('Conversion failed!')
    monkeypatch.setattr(videopp.BlokiVideoPP, 'run', broken)
    with pytest.raises(BlokiMusicError) as e:
        Engine().download(_req(vp9_url, tmp_path, video_format='mov'))
    left = os.listdir(tmp_path)
    assert 'megmaradt' in str(e.value) and left == ['vp9.webm'] and left[0] in str(e.value)
    probe = ffprobe(str(tmp_path / 'vp9.webm'))
    assert {s['codec_type'] for s in probe['streams']} == {'video', 'audio'}


# ---------------------------------------------------------------- US-43 (B4): one automatic retry, "Újra"

import functools  # noqa: E402
import http.server  # noqa: E402
import threading  # noqa: E402

from yt_dlp.utils import DownloadError  # noqa: E402

from blokimusic.core.engine import AUTO_RETRIES  # noqa: E402
from blokimusic.core.errors import friendly_error, is_transient  # noqa: E402
from blokimusic.core.models import DownloadResult, Status  # noqa: E402
from blokimusic.core.queue import DownloadQueue  # noqa: E402


def _err(text):
    try:
        raise DownloadError(text)
    except DownloadError as e:
        try:
            raise BlokiMusicError(friendly_error(e)) from e
        except BlokiMusicError as wrapped:
            return wrapped


@pytest.mark.parametrize('text, transient', [
    ('ERROR: unable to download video data: HTTP Error 403: Forbidden', True),
    ('ERROR: [download] Got error: Connection reset by peer', True),
    ('ERROR: The read operation timed out', True),
    ('ERROR: HTTP Error 404: Not Found', False),
    ('ERROR: [youtube] abc: Private video', False),
    ('ERROR: Postprocessing: Conversion failed!', False),
])
def test_which_errors_get_a_retry(text, transient):
    assert is_transient(_err(text)) is transient


def test_the_403_message_gives_no_impossible_advice():
    msg = str(_err('ERROR: unable to download video data: HTTP Error 403: Forbidden'))
    assert '403' in msg and 'motor' not in msg.lower()


class _Flaky(http.server.SimpleHTTPRequestHandler):
    """Answers 403 to the first `fail` requests, like a stream URL that went stale for a moment."""
    fail = 0
    seen = 0
    lock = threading.Lock()

    def log_message(self, *a):
        pass

    def do_GET(self):
        with _Flaky.lock:
            _Flaky.seen += 1
            bad = _Flaky.seen <= _Flaky.fail
        if bad:
            self.send_error(403, 'Forbidden')
        else:
            super().do_GET()

    do_HEAD = do_GET


@pytest.fixture
def flaky(media_root):
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Flaky, directory=media_root))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{httpd.server_address[1]}'
    httpd.shutdown()


@needs_ffmpeg
def test_a_passing_403_is_retried_once(flaky, tmp_path):
    _Flaky.fail, _Flaky.seen = 1, 0
    seen = []
    res = Engine().download(_req(f'{flaky}/clip.mp4', tmp_path), seen.append)
    assert os.path.isfile(res.files[0])
    assert any(p.retry == 1 and p.message == 'Újrapróbálás…' for p in seen)
    assert seen[-1].status is Status.DONE and _no_staging_left(tmp_path)


@needs_ffmpeg
def test_a_lasting_403_stops_after_the_retry(flaky, tmp_path):
    _Flaky.fail, _Flaky.seen = 10_000, 0
    seen = []
    with pytest.raises(BlokiMusicError) as e:
        Engine().download(_req(f'{flaky}/clip.mp4', tmp_path), seen.append)
    assert '403' in str(e.value)
    assert max(p.retry for p in seen) == AUTO_RETRIES == 1
    assert os.listdir(tmp_path) == []


class _FailsOnce(Engine):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def download(self, req, on_progress=None, cancel=None, on_file=None, job=None):
        self.calls += 1
        if self.calls == 1:
            raise BlokiMusicError('A szerver megtagadta a hozzáférést (403).')
        return DownloadResult([os.path.join(req.output_dir, 'kesz.mp4')], 'Kész')


def test_queue_retry_runs_a_failed_task_again(tmp_path):
    eng = _FailsOnce()
    q = DownloadQueue(eng, max_parallel=1)
    task = q.add(_req('https://example.com/v', tmp_path), 'Videó')
    assert q.wait(10) and task.status is Status.ERROR and '403' in task.error
    assert q.retry(task.id) is True
    assert q.wait(10) and task.status is Status.DONE and task.error == ''
    assert task.files and eng.calls == 2
    assert q.retry(task.id) is False             # only failed or cancelled tasks
    assert q.retry(12345) is False
