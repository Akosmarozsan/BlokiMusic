"""Real yt-dlp + FFmpeg downloads from a local server (US-01, US-03, US-04)."""
import os

import pytest

from conftest import ffprobe
from blokimusic.core.engine import Engine, BlokiMusicError
from blokimusic.core.models import DownloadRequest, Status

EXPECT_FORMAT = {'mp4': 'mp4', 'mkv': 'matroska', 'webm': 'webm', 'mov': 'mov', 'avi': 'avi'}


def _streams(path):
    p = ffprobe(path)
    v = [s for s in p['streams'] if s['codec_type'] == 'video']
    a = [s for s in p['streams'] if s['codec_type'] == 'audio']
    return p, v, a


def test_fetch_info_hls_lists_heights(server):
    mi = Engine().fetch_info(f'{server}/hls/master.m3u8')
    assert mi.heights == [720, 360] and not mi.is_playlist and mi.title


def test_fetch_info_bad_url_is_friendly(server):
    with pytest.raises(BlokiMusicError) as e:
        Engine().fetch_info(f'{server}/nincs.mp4')
    assert '404' in str(e.value) or 'nem' in str(e.value).lower()
    with pytest.raises(BlokiMusicError):
        Engine().fetch_info('   ')


@pytest.mark.parametrize('fmt', ['mp4', 'mkv', 'webm', 'mov', 'avi'])
def test_video_container(server, tmp_path, fmt):
    events = []
    req = DownloadRequest(url=f'{server}/clip.mp4', output_dir=str(tmp_path), video_format=fmt)
    res = Engine().download(req, events.append)
    assert len(res.files) == 1
    path = res.files[0]
    assert path.endswith('.' + fmt) and os.path.dirname(path) == str(tmp_path)
    probe, v, a = _streams(path)
    assert EXPECT_FORMAT[fmt] in probe['format']['format_name']
    assert v and a
    if fmt == 'webm':
        assert v[0]['codec_name'] in ('vp8', 'vp9', 'av1')
    assert events[-1].status is Status.DONE
    # temp folder cleaned, nothing else left behind
    assert os.listdir(tmp_path) == [os.path.basename(path)]


@pytest.mark.parametrize('limit,expected', [(None, 720), (720, 720), (480, 360), (360, 360)])
def test_quality_limit_hls(server, tmp_path, limit, expected):
    req = DownloadRequest(url=f'{server}/hls/master.m3u8', output_dir=str(tmp_path),
                          video_format='mp4', max_height=limit)
    res = Engine().download(req)
    _, v, a = _streams(res.files[0])
    assert v[0]['height'] == expected and a


def test_quality_limit_below_all_still_downloads(server, tmp_path):
    req = DownloadRequest(url=f'{server}/hls/master.m3u8', output_dir=str(tmp_path), max_height=144)
    res = Engine().download(req)
    assert os.path.exists(res.files[0])


def test_progress_reported(server, tmp_path):
    events = []
    Engine().download(DownloadRequest(url=f'{server}/hls/master.m3u8', output_dir=str(tmp_path)),
                      events.append)
    sts = [e.status for e in events]
    assert Status.DOWNLOADING in sts and sts[-1] is Status.DONE
    assert any(e.percent > 0 for e in events if e.status is Status.DOWNLOADING)
