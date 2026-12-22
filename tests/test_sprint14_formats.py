"""US-47: the file is what was chosen in the list (B7, B8, B13)."""
from __future__ import annotations

import os

import pytest
import yt_dlp

from blokimusic.core.engine import Engine
from blokimusic.core.formats import codec_name, preview, video_note
from blokimusic.core.info import available_heights, parse_info
from blokimusic.core.models import DownloadRequest, Mode
from blokimusic.core.options import build_ydl_opts, format_selector, format_sort
from blokimusic.core.presets import nearest_quality, qualities_for
from blokimusic.core.videopp import codec_options, lower_rate
from conftest import FF, ffprobe, run

needs_ffmpeg = pytest.mark.skipif(not FF, reason='ffmpeg missing')


def _v(fid, codec, height, fps=30, ext=None, **kw):
    return {'format_id': fid, 'ext': ext or ('webm' if codec.startswith('vp') else 'mp4'), 'vcodec': codec,
            'acodec': 'none', 'height': height, 'width': height * 16 // 9, 'fps': fps, **kw}


AAC = {'format_id': 'aac', 'ext': 'm4a', 'vcodec': 'none', 'acodec': 'mp4a.40.2', 'abr': 128, 'audio_channels': 2}
OPUS = {'format_id': 'opus', 'ext': 'webm', 'vcodec': 'none', 'acodec': 'opus', 'abr': 140, 'audio_channels': 2}
# what YouTube offers for a 4K, 60 fps video (L1 of the Windows test)
YT60 = [_v('401', 'av01.0.13M.08', 2160, 60), _v('315', 'vp9', 2160, 60),
        _v('701', 'av01.0.13M.10', 2160, 60, dynamic_range='HDR10'),
        _v('299', 'avc1.64002a', 1080, 60), _v('303', 'vp9', 1080, 60), _v('399', 'av01.0.09M.08', 1080, 60),
        _v('298', 'avc1.4d4020', 720, 60), _v('302', 'vp9', 720, 60), _v('398', 'av01.0.08M.08', 720, 60),
        _v('135', 'avc1.4d401f', 480, 30), _v('244', 'vp9', 480, 30), _v('397', 'av01.0.04M.08', 480, 30),
        AAC, OPUS]


def _info(fmts):
    return {'id': 't', 'title': 't', 'extractor': 'generic', 'extractor_key': 'Generic', 'webpage_url': 'https://x',
            'formats': [dict(f, url=f'https://x/{f["format_id"]}', protocol='https') for f in fmts]}


def _pick(fmts, **kw):
    """What yt-dlp really takes with our options."""
    req = DownloadRequest(url='u', output_dir='/o', **kw)
    with yt_dlp.YoutubeDL({'quiet': True, 'simulate': True, 'format': format_selector(req),
                           'format_sort': format_sort(req)}) as y:
        return y.process_ie_result(_info(fmts), download=False)['format_id']


# ---------------------------------------------------------------- B7: MP4 is H.264 and AAC

@pytest.mark.parametrize('height, want', [(1080, '299+aac'), (720, '298+aac'), (480, '135+aac')])
def test_mp4_takes_h264_where_there_is_one(height, want):
    assert _pick(YT60, max_height=height) == want


def test_the_chosen_size_comes_before_the_codec():
    assert _pick(YT60) == _pick(YT60, max_height=2160) == '401+aac'     # AV1: YouTube has no H.264 above 1080p


def test_mp4_and_mov_leave_hdr_to_the_others():
    """HDR turned into H.264 would be grey, and an MP4 is meant for every player."""
    fmts = [_v('hdr', 'av01.0.13M.10', 2160, dynamic_range='HDR10'), _v('sdr', 'av01.0.13M.08', 2160), AAC]
    assert _pick(fmts) == _pick(fmts, video_format='mov') == 'sdr+aac'
    assert _pick(fmts, video_format='mkv') == 'hdr+aac'


def _s(i, kind, codec, **kw):
    return {'index': i, 'codec_type': kind, 'codec_name': codec, **kw}


def test_mp4_sound_is_always_aac():
    opts, changed = codec_options([_s(0, 'video', 'h264'), _s(1, 'audio', 'opus')], 'mp4')
    assert changed and opts == ['-map', '0:0', '-c:0', 'copy', '-map', '0:1', '-c:1', 'aac', '-b:1', '192k']
    assert codec_options([_s(0, 'video', 'h264'), _s(1, 'audio', 'aac')], 'mp4')[1] is False


@pytest.mark.parametrize('codec, h264, copied', [
    ('h264', True, True), ('av1', False, True), ('av1', True, False), ('vp9', True, False), ('mpeg4', True, False),
    ('mpeg4', False, True), ('theora', False, False), ('vp8', False, False)])
def test_mp4_picture(codec, h264, copied):
    """AV1 and VP9 stay as they are unless H.264 was asked for; what an MP4 cannot hold is always converted."""
    opts, _ = codec_options([_s(0, 'video', codec)], 'mp4', h264)
    assert ('copy' in opts) is copied and ('libx264' in opts) is not copied


@pytest.fixture(scope='module')
def clips(media_root, server):
    """Two-second clips: a page of formats is not needed, one file each."""
    def make(name, *codec, fps=60, size='640x360', picture='testsrc2'):
        path = os.path.join(media_root, name)
        if not os.path.exists(path):
            run([FF, '-y', '-f', 'lavfi', '-i', f'{picture}=size={size}:rate={fps}:duration=2', '-f', 'lavfi',
                 '-i', 'sine=frequency=440:duration=2', *codec, '-shortest', path])
        return f'{server}/{name}'
    x264 = ('-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac')
    return {
        'avc60': make('avc60.mp4', *x264),
        'avc5994': make('avc5994.mp4', *x264, fps='60000/1001'),
        'vp9': make('vp9-60.webm', '-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '8', '-c:a', 'libopus'),
        'odd': make('vp9-odd.webm', '-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '8', '-c:a', 'libopus',
                    '-pix_fmt', 'yuv420p', size='321x241', picture='testsrc'),      # testsrc2 rounds the size
        'xvid': make('xvid.avi', '-c:v', 'mpeg4', '-c:a', 'libmp3lame', fps=25),
        'theora': make('theora.ogv', '-c:v', 'libtheora', '-c:a', 'libvorbis', fps=25),
    }


def _download(url, folder, **kw):
    path = Engine().download(DownloadRequest(url=url, output_dir=str(folder), **kw)).files[0]
    probe = ffprobe(path)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    audio = next(s for s in probe['streams'] if s['codec_type'] == 'audio')
    a, b = map(int, video['avg_frame_rate'].split('/'))
    assert os.listdir(folder) == [os.path.basename(path)]
    return os.path.splitext(path)[1], video['codec_name'], audio['codec_name'], round(a / b, 2), video['height']


@needs_ffmpeg
@pytest.mark.parametrize('clip, kw, want', [
    ('vp9', {}, ('.mp4', 'vp9', 'aac')),
    ('vp9', {'to_h264': True}, ('.mp4', 'h264', 'aac')),
    ('xvid', {}, ('.mp4', 'mpeg4', 'aac')),
    ('xvid', {'to_h264': True}, ('.mp4', 'h264', 'aac')),
    ('theora', {}, ('.mp4', 'h264', 'aac')),
    ('avc60', {'to_h264': True}, ('.mp4', 'h264', 'aac'))])
def test_real_mp4_files(clips, tmp_path, clip, kw, want):
    assert _download(clips[clip], tmp_path, **kw)[:3] == want


# ---------------------------------------------------------------- B8: at most 30 fps

def test_size_stays_when_only_60_fps_has_it():
    """It was 854x480: the 720p of a 60 fps video exists only with 60 fps."""
    assert _pick(YT60, max_height=720, max_fps=30) == '298+aac'
    assert _pick(YT60, video_format='mkv', max_height=720, max_fps=30).split('+')[0] in ('398', '302', '298')
    assert 'fps' not in format_selector(DownloadRequest(url='u', output_dir='/o', max_fps=30))


def test_a_stream_that_has_30_fps_is_taken_as_it_is():
    fmts = [_v('60', 'avc1.64', 720, 60), _v('30', 'avc1.64', 720, 30), _v('24', 'avc1.64', 720, 24), AAC]
    assert _pick(fmts, max_fps=30) == '30+aac'
    assert _pick(fmts) == '60+aac'


@pytest.mark.parametrize('rate, want', [
    ('60/1', '60/2'), ('60000/1001', '60000/2002'), ('50/1', '50/2'), ('120/1', '120/4'), ('48/1', '48/2'),
    ('30/1', None), ('30000/1001', None), ('25/1', None), ('0/0', None), ('', None), ('valami', None)])
def test_frames_are_left_out_evenly(rate, want):
    """Every second (third, fourth) picture: anything else would jerk."""
    assert lower_rate(rate, 30) == want


@needs_ffmpeg
@pytest.mark.parametrize('clip, fmt, want', [
    ('avc60', 'mp4', ('.mp4', 'h264', 'aac', 30.0, 360)),
    ('avc5994', 'mp4', ('.mp4', 'h264', 'aac', 29.97, 360)),
    ('vp9', 'webm', ('.webm', 'vp9', 'opus', 30.0, 360)),
    ('avc60', 'mkv', ('.mkv', 'h264', 'aac', 30.0, 360)),
    ('avc60', 'mov', ('.mov', 'h264', 'aac', 30.0, 360)),
    ('avc60', 'avi', ('.avi', 'mpeg4', 'mp3', 30.0, 360))])
def test_real_30_fps_files(clips, tmp_path, clip, fmt, want):
    assert _download(clips[clip], tmp_path, video_format=fmt, max_fps=30) == want


@needs_ffmpeg
def test_hdr_stays_hdr_in_an_mkv(clips, tmp_path, media_root, server):
    path = os.path.join(media_root, 'hdr60.mkv')
    run([FF, '-y', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=60:duration=1', '-f', 'lavfi',
         '-i', 'sine=frequency=440:duration=1', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p10le',
         '-vf', 'setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc', '-c:a', 'aac', path])
    req = DownloadRequest(url=f'{server}/hdr60.mkv', output_dir=str(tmp_path), video_format='mkv', max_fps=30)
    video = ffprobe(Engine().download(req).files[0])['streams'][0]
    assert (video['avg_frame_rate'], video['pix_fmt'], video['color_transfer']) == ('30/1', 'yuv420p10le', 'smpte2084')


@needs_ffmpeg
@pytest.mark.parametrize('kw, fps', [({'video_format': 'mov'}, 60.0), ({'to_h264': True}, 60.0),
                                     ({'max_fps': 30}, 30.0)])
def test_odd_sizes_can_be_converted_too(clips, tmp_path, kw, fps):
    """H.264 has only even sizes, VP9 and AV1 have 321x241 too: FFmpeg refused those."""
    got = _download(clips['odd'], tmp_path, **kw)
    assert (got[1], *got[3:]) == ('h264', fps, 240)


@pytest.fixture()
def commands(monkeypatch):
    """The output options of every FFmpeg run."""
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
    seen = []
    orig = FFmpegPostProcessor.real_run_ffmpeg

    def spy(self, inputs, outputs, **kw):
        seen.append(' '.join(map(str, outputs)))
        return orig(self, inputs, outputs, **kw)
    monkeypatch.setattr(FFmpegPostProcessor, 'real_run_ffmpeg', spy)
    return seen


@needs_ffmpeg
def test_nothing_is_converted_without_need(clips, tmp_path, commands):
    _download(clips['avc60'], tmp_path, to_h264=True, max_fps=60, embed_thumbnail=False)
    assert commands and not any('libx264' in s or '-c:1 aac' in s for s in commands)


@needs_ffmpeg
@pytest.mark.parametrize('fmt', ['mp4', 'mov'])
def test_the_picture_is_converted_only_once(clips, tmp_path, commands, fmt):
    """A lower frame rate needs a conversion anyway, so the picture becomes H.264 in the same step (it was
    made into VP9 again, and then, for a MOV, into H.264)."""
    assert _download(clips['vp9'], tmp_path, video_format=fmt, max_fps=30) == (f'.{fmt}', 'h264', 'aac', 30.0, 360)
    assert sum('libx264' in s for s in commands) == 1 and not any('libvpx' in s for s in commands)


def test_steps_come_in_the_right_order():
    req = DownloadRequest(url='u', output_dir='/o', max_fps=30, to_h264=True)
    pps = build_ydl_opts(req, '/t')['postprocessors']
    keys = [p['key'] for p in pps]
    assert keys.index('BlokiVideo') < keys.index('FFmpegMetadata') and 'BlokiFps' not in keys
    assert pps[keys.index('BlokiVideo')] == {'key': 'BlokiVideo', 'container': 'mp4', 'h264': True, 'max_fps': 30}
    keys = [p['key'] for p in build_ydl_opts(DownloadRequest(url='u', output_dir='/o', video_format='mkv', max_fps=30),
                                             '/t')['postprocessors']]
    assert keys.index('BlokiFps') < keys.index('FFmpegVideoRemuxer')
    assert 'BlokiFps' not in [p['key'] for p in build_ydl_opts(
        DownloadRequest(url='u', output_dir='/o', video_format='mkv'), '/t')['postprocessors']]


# ---------------------------------------------------------------- B13: formats of unknown codec

def _ia(name, ext, height=None):
    """The Internet Archive extractor gives no codecs, only name, size and extension."""
    return {'format_id': name, 'url': f'https://x/{name}', 'ext': ext, 'height': height,
            'width': height * 16 // 9 if height else None, 'protocol': 'https'}


def test_archive_video_is_a_video():
    fmts = [_ia('orig', 'avi', 1080), _ia('h264', 'mp4', 480), _ia('ogv', 'ogv', 404), _ia('sound', 'mp3')]
    mi = parse_info({'id': 'b', 'title': 'BBB', 'formats': fmts}, 'u')
    assert mi.has_video and mi.heights == [1080, 480, 404]


def test_archive_music_is_not_a_video():
    fmts = [_ia('1', 'flac'), _ia('2', 'mp3'), _ia('3', 'ogg')]
    mi = parse_info({'id': 'b', 'title': 'Koncert', 'formats': fmts}, 'u')
    assert not mi.has_video and mi.heights == []


def test_video_of_unknown_size_and_codec():
    mi = parse_info({'id': 'b', 'title': 'x', 'formats': [_ia('1', 'mp4')]}, 'u')
    assert mi.has_video and mi.heights == []


def test_storyboards_are_not_sizes():
    sb = {'format_id': 'sb0', 'ext': 'mhtml', 'vcodec': 'none', 'acodec': 'none', 'height': 180, 'width': 320}
    assert available_heights([sb, _v('1', 'avc1', 360)]) == [360]
    sb.pop('vcodec')
    assert available_heights([sb]) == []


# ---------------------------------------------------------------- the quality list

def test_list_shows_only_sizes_that_exist():
    assert qualities_for([1080, 720, 360]) == [('Legjobb (1080p)', None), ('720p', 720), ('360p', 360)]
    assert qualities_for([1080, 480, 404]) == [('Legjobb (1080p)', None), ('480p', 480)]
    assert qualities_for([1080, 404]) == [('Legjobb (1080p)', None), ('404p', 480)]
    assert qualities_for([240, 144]) == [('Legjobb (240p)', None)]
    assert qualities_for([4320, 2160])[1] == ('2160p (4K)', 2160)


def test_a_remembered_quality_moves_to_the_nearest_smaller():
    have = [h for _, h in qualities_for([1080, 720, 360])]
    assert nearest_quality(have, 720) == 720
    assert nearest_quality(have, 480) == 360            # never more than what was asked for
    assert nearest_quality(have, 1440) is None          # everything here is within that: the best one
    assert nearest_quality(have, 1080) is None
    assert nearest_quality(have, None) is None
    assert nearest_quality([None, 720], 360) == 720     # nothing that small: the smallest


# ---------------------------------------------------------------- upright videos (Shorts, TikTok, Reels)

def _up(fid, codec, size, fps=30):
    """`size` is the shorter side, as the sites themselves call it: a 1080p Short is 1080x1920."""
    return _v(fid, codec, size, fps) | {'width': size, 'height': round(size * 16 / 9)}


SHORT = [_up('399', 'av01.0.08M.08', 1080), _up('137', 'avc1.640028', 1080), _up('136', 'avc1.4d401f', 720),
         _up('135', 'avc1.4d401e', 480), _up('134', 'avc1.4d401e', 360), AAC]


@pytest.mark.parametrize('size, want', [(None, '137'), (1080, '137'), (720, '136'), (480, '135'), (360, '134')])
@pytest.mark.parametrize('container', ['mp4', 'mkv'])
def test_upright_video_comes_in_the_chosen_size(size, want, container):
    """1080p gave a 480x854 file: the longer side was measured."""
    got = _pick([f for f in SHORT if f['format_id'] != '399'], max_height=size, video_format=container)
    assert got == want + '+aac'


def test_sizes_of_an_upright_video():
    sizes = available_heights(SHORT)
    assert sizes == [1080, 720, 480, 360]
    assert qualities_for(sizes) == [('Legjobb (1080p)', None), ('720p', 720), ('480p', 480), ('360p', 360)]


def test_preview_of_an_upright_video():
    p = _preview(SHORT, max_height=720)
    assert (p.size, p.codec, p.h264, p.h264_size) == (720, 'H.264', True, 720)
    assert _preview([f for f in SHORT if f['format_id'] != '137']).h264_size == 720


def test_nothing_small_enough_gives_the_smallest():
    """720p chosen for a list, and one video has only 1080p and 4K: it was the 4K one."""
    assert _pick([_v('4k', 'avc1.64', 2160), _v('hd', 'avc1.64', 1080), AAC], max_height=720) == 'hd+aac'


def test_unknown_size_is_better_than_too_large():
    assert _pick([_v('4k', 'avc1.64', 2160), _v('x', 'avc1.64', 0) | {'width': None, 'height': None}, AAC],
                 max_height=720) == 'x+aac'


# ---------------------------------------------------------------- what the program will tell beforehand

@pytest.mark.parametrize('raw, name', [
    ('avc1.64002a', 'H.264'), ('h264', 'H.264'), ('av01.0.13M.08', 'AV1'), ('vp09.00.51.08', 'VP9'), ('vp9', 'VP9'),
    ('hev1.1.6.L150', 'H.265'), ('hvc1', 'H.265'), ('bytevc1', 'H.265'), ('vp8', 'VP8'), ('mp4v.20.9', 'MPEG-4'),
    (None, ''), ('none', ''), ('valami', 'valami')])
def test_codec_names(raw, name):
    assert codec_name(raw) == name


def _preview(fmts, **kw):
    return preview(_info(fmts), DownloadRequest(url='u', output_dir='/o', **kw))


def test_preview_tells_when_there_is_no_h264():
    p = _preview(YT60)
    assert (p.size, p.fps, p.codec, p.h264, p.h264_size) == (2160, 60, 'AV1', False, 1080)
    p = _preview(YT60, max_height=1080)
    assert (p.size, p.codec, p.h264) == (1080, 'H.264', True)


def test_preview_of_a_single_file():
    info = {'id': 'a', 'title': 't', 'url': 'https://x/a.mp4', 'ext': 'mp4', 'vcodec': 'avc1.64', 'acodec': 'mp4a',
            'height': 720, 'width': 1280, 'fps': 25, 'extractor': 'x', 'extractor_key': 'X', 'webpage_url': 'https://x'}
    p = preview(info, DownloadRequest(url='u', output_dir='/o'))
    assert (p.size, p.codec, p.h264) == (720, 'H.264', True)


def test_preview_with_unknown_codecs():
    p = _preview([_ia('orig', 'avi', 1080), _ia('kicsi', 'mp4', 480)])
    assert p.size == 1080 and p.codec == '' and p.h264 is None


def test_preview_tells_when_the_frame_rate_needs_conversion():
    assert _preview(YT60, max_height=720, max_fps=30).slower_fps is True
    assert _preview(YT60, max_height=480, max_fps=30).slower_fps is False
    assert _preview(YT60, max_height=720).slower_fps is False
    p = _preview(YT60, max_fps=30)                      # converted anyway, so it becomes H.264 too
    assert (p.size, p.codec, p.h264, p.slower_fps) == (2160, 'AV1', True, True)


@pytest.mark.parametrize('kw, note', [
    (dict(), '2160p-ben csak AV1 van, ezt nem minden tévé és telefon játssza le. H.264-ben legfeljebb 1080p.'),
    (dict(max_height=1080), ''),                                        # H.264, as the list says
    (dict(max_height=720, max_fps=30), '720p-ben csak 60 fps van: a program átszámolja 30-ra, hosszú videónál ez '
                                       'sokáig tart.'),
    (dict(video_format='mov'), '2160p-ben csak VP9 van, a MOV-ba viszont H.264 kell: a program átkódolja, hosszú '
                               'videónál ez sokáig tart.'),
    # converted for the frame rate anyway, so the codec is no news any more
    (dict(max_fps=30), '2160p-ben csak 60 fps van: a program átszámolja 30-ra, hosszú videónál ez sokáig tart.'),
    (dict(video_format='mkv'), ''),                                     # MKV promises no codec
])
def test_what_is_told_before_the_download(kw, note):
    req = DownloadRequest(url='u', output_dir='/o', **kw)
    assert video_note(preview(_info(YT60), req), req) == note


def test_nothing_is_told_that_is_not_known():
    req = DownloadRequest(url='u', output_dir='/o')
    assert video_note(None, req) == ''
    assert video_note(preview(_info([_ia('orig', 'avi', 1080)]), req), req) == ''       # codec unknown
    only_vp9 = preview(_info([_v('303', 'vp9', 1080), OPUS]), req)
    assert video_note(only_vp9, req) == '1080p-ben csak VP9 van, ezt nem minden tévé és telefon játssza le.'


def test_preview_only_for_one_analysed_video(server):
    eng = Engine()
    req = DownloadRequest(url=f'{server}/hls/master.m3u8', output_dir='/o')
    assert eng.preview(req) is None                      # not analysed yet
    eng.fetch_info(req.url)
    p = eng.preview(req)
    assert (p.size, p.codec, p.h264) == (720, 'H.264', True)
    assert eng.preview(DownloadRequest(url=req.url, output_dir='/o', mode=Mode.AUDIO)) is None


def test_a_small_video_does_not_change_the_wish(tmp_path):
    """1080p chosen, then a video that has only 480p: the next video is in 1080p again, not in 480p or 4K."""
    from PySide6.QtWidgets import QApplication
    from blokimusic.core.models import MediaInfo
    from blokimusic.gui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])       # noqa: F841  (it lives as long as the window)
    win = MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'))
    try:
        page = win.download_page

        def show(*heights):
            page.set_info(MediaInfo(url='u', title='t', heights=list(heights)))
            return page.quality.currentData()
        show(2160, 1080, 480)
        page.quality.setCurrentIndex(page.quality.findData(1080))
        assert show(480, 360) is None and show(2160, 1440, 480) == 480
        assert show(2160, 1080, 480) == 1080
        assert show(480) is None
        page.url.setText('')
        page.remember_choices(page.build_request())
        assert win.settings.max_height == 1080              # the next start begins with it too
    finally:
        win.hide()
