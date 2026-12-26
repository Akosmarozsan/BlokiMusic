"""US-65: a finished video is the same as before, but it is written fewer times."""
import json
import os
import subprocess

import pytest
from conftest import FF, ffprobe, run
from mutagen.mp4 import MP4
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.postprocessor.embedthumbnail import EmbedThumbnailPP
from yt_dlp.postprocessor.ffmpeg import FFmpegMetadataPP
from yt_dlp.utils import DownloadCancelled

from blokimusic.core import conversion, finalpp
from blokimusic.core.engine import Engine
from blokimusic.core.job import Job
from blokimusic.core.models import DownloadRequest
from blokimusic.core.options import postprocessors

pytestmark = pytest.mark.skipif(not FF, reason='ffmpeg missing')
CHAPTERS = [{'start_time': i / 10, 'end_time': (i + 1) / 10, 'title': f'{i}. fejezet, őű;='} for i in range(30)]


@pytest.fixture(scope='module')
def streams(media_root):
    """Picture and sound apart, as YouTube has them."""
    for name, what in (('kep.mp4', '-an'), ('hang.m4a', '-vn')):
        run([FF, '-y', '-i', os.path.join(media_root, 'clip.mp4'), what, '-c', 'copy', os.path.join(media_root, name)])
    run([FF, '-y', '-i', os.path.join(media_root, 'cover.jpg'), os.path.join(media_root, 'cover.png')])
    return media_root


@pytest.fixture
def passes(monkeypatch):
    """The FFmpeg runs that wrote a media file."""
    seen, real = [], conversion.StoppablePopen.__init__

    def init(self, args, *a, **k):
        if str(args[-1]).endswith(('.mp4', '.mkv', '.mov')) and 'ffprobe' not in str(args[0]):
            seen.append(list(args))
        real(self, args, *a, **k)
    monkeypatch.setattr(conversion.StoppablePopen, '__init__', init)
    return seen


def _info(server, **more):
    def fmt(name, i, **kw):
        return {'format_id': i, 'url': f'{server}/{name}', 'ext': name[-3:], 'protocol': 'http', **kw}
    return {'_type': 'video', 'id': 'v', 'title': 'Cím – őű', 'extractor': 'youtube', 'extractor_key': 'Youtube',
            'webpage_url': f'{server}/v', 'description': 'Leírás\n' * 400, 'uploader': 'Feltöltő',
            'upload_date': '20261226', 'thumbnails': [{'url': f'{server}/cover.jpg', 'id': '0'}],
            'formats': [fmt('hang.m4a', '140', vcodec='none', acodec='mp4a.40.2', abr=128, language='hu'),
                        fmt('kep.mp4', '137', vcodec='avc1.640028', acodec='none', width=1280, height=720)], **more}


def _get(server, folder, fmt='mp4', info=None, **kw):
    job = Job()
    job.info = info or _info(server, chapters=[dict(c) for c in CHAPTERS])
    res = Engine().download(DownloadRequest(url=f'{server}/v', output_dir=str(folder), video_format=fmt, **kw), job=job)
    assert os.listdir(folder) == [os.path.basename(res.files[0])]
    return res.files[0]


def _boxes(path):
    out = subprocess.run([FF.replace('ffmpeg', 'ffprobe'), '-v', 'trace', path], capture_output=True, text=True,
                         errors='replace').stderr
    return [line.split("type:'")[1][:4] for line in out.splitlines() if "type:'" in line and "parent:'root'" in line]


def _seen_by_ffprobe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-show_chapters', '-of', 'json',
                          path], check=True, capture_output=True, text=True, encoding='utf-8').stdout
    probe = json.loads(out)
    for part in (probe['format'], *probe['streams']):
        for key in ('filename', 'size', 'bit_rate', 'id'):
            part.pop(key, None)
    return probe


@pytest.fixture
def as_before(monkeypatch):
    """The steps of 2.3.0."""
    def old(req):
        cover = [{'key': 'EmbedThumbnail', 'already_have_thumbnail': False}] if req.embed_thumbnail else []
        return [*[p for p in postprocessors(req) if p['key'] != 'BlokiFinal'],
                {'key': 'FFmpegMetadata', 'add_metadata': True, 'add_chapters': True, 'add_infojson': False}, *cover]

    def switch():
        monkeypatch.setattr('blokimusic.core.options.postprocessors', old)
        monkeypatch.setattr(PostProcessor, '_configuration_args', lambda *a, **k: [])
    return switch


@pytest.mark.parametrize('fmt', ['mp4', 'mkv'])
@pytest.mark.parametrize('cover', [True, False])
def test_the_file_is_the_same_as_before(streams, server, tmp_path, as_before, passes, fmt, cover):
    new = _get(server, tmp_path / 'uj', fmt, embed_thumbnail=cover)
    assert len(passes) == 2                              # picture and sound put together, then all the rest
    as_before()
    old = _get(server, tmp_path / 'regi', fmt, embed_thumbnail=cover)
    assert len(passes) == 2 + (3 if fmt == 'mkv' and cover else 2)       # and an MP4 twice each time
    a, b = _seen_by_ffprobe(new), _seen_by_ffprobe(old)
    assert a['chapters'] == b['chapters'] and len(a['chapters']) == 30
    assert a['format']['tags']['title'] == 'Cím – őű'
    assert a == b
    if fmt == 'mp4':
        assert MP4(new).tags == MP4(old).tags and len(MP4(new).tags.get('covr', [])) == cover
        order = _boxes(new)
        assert order.index('moov') < order.index('mdat')         # plays while it is still being loaded
        assert abs(os.path.getsize(new) - os.path.getsize(old)) < 400_000


def test_an_mp4_is_written_once_in_each_step(streams, server, tmp_path, passes):
    _get(server, tmp_path)
    for args in passes:
        flags = [args[i + 1] for i, a in enumerate(args) if a == '-movflags']
        assert flags[-1] == '-faststart'


def test_a_mov_has_its_cover_and_tags_with_fewer_writes(streams, server, tmp_path, passes):
    path = _get(server, tmp_path, 'mov')
    assert len(MP4(path).tags['covr']) == 1 and len(passes) == 3
    assert all([a for i, a in enumerate(args) if args[i - 1] == '-movflags'][-1] == '-faststart' for args in passes)
    assert ffprobe(path)['format']['tags']['title'] == 'Cím – őű'


@pytest.mark.parametrize('fmt', ['mp4', 'mkv'])
def test_when_it_does_not_work_at_once_the_steps_come_one_by_one(streams, server, tmp_path, monkeypatch, passes, fmt):
    monkeypatch.setattr(finalpp, 'SPARE', -200_000)      # too little room for the index: FFmpeg refuses that
    if fmt == 'mkv':
        monkeypatch.setitem(finalpp.COVERS, '.jpg', None)
    path = _get(server, tmp_path, fmt, _info(server, description='', chapters=[dict(c) for c in CHAPTERS]))
    assert len(passes) == 3
    probe = _seen_by_ffprobe(path)
    assert [s['disposition']['attached_pic'] for s in probe['streams'] if s['codec_type'] == 'video'] == [0, 1]
    assert len(probe['chapters']) == 30 and probe['format']['tags']['title'] == 'Cím – őű'
    if fmt == 'mp4':
        order = _boxes(path)
        assert order.index('moov') < order.index('mdat')


def test_a_cover_that_is_missing_is_no_problem(streams, server, tmp_path):
    info = _info(server, thumbnails=[{'url': f'{server}/nincs.jpg', 'id': '0'}])
    path = _get(server, tmp_path, 'mp4', info)
    assert 'covr' not in MP4(path).tags and MP4(path).tags['\xa9nam'] == ['Cím – őű']


def test_a_cover_of_another_kind(streams, server, tmp_path):
    path = _get(server, tmp_path, 'mp4', _info(server, thumbnails=[{'url': f'{server}/cover.png', 'id': '0'}]))
    assert len(MP4(path).tags['covr']) == 1


def test_a_file_in_one_piece_with_its_own_cover_gets_the_new_one(streams, media_root, server, tmp_path):
    whole = os.path.join(media_root, 'boritos.mp4')
    run([FF, '-y', '-i', os.path.join(media_root, 'clip.mp4'), '-i', os.path.join(media_root, 'cover.png'), '-map', '0',
         '-map', '1', '-c', 'copy', '-disposition:v:1', 'attached_pic', whole])
    info = _info(server)
    info['formats'] = [{'format_id': '18', 'url': f'{server}/boritos.mp4', 'ext': 'mp4', 'protocol': 'http',
                        'vcodec': 'avc1', 'acodec': 'mp4a', 'width': 1280, 'height': 720}]
    covers = MP4(_get(server, tmp_path, 'mp4', info)).tags['covr']
    with open(os.path.join(media_root, 'cover.jpg'), 'rb') as f:
        assert [bytes(c) for c in covers] == [f.read()]


def test_the_index_of_an_mp4(streams, media_root, tmp_path):
    assert 1000 < finalpp.index_size(os.path.join(media_root, 'clip.mp4')) < 100_000
    pieces = str(tmp_path / 'darabos.mp4')
    run([FF, '-y', '-i', os.path.join(media_root, 'clip.mp4'), '-c', 'copy', '-movflags', 'frag_keyframe+empty_moov', pieces])
    assert finalpp.index_size(pieces) is None
    for junk in (b'', b'abc', b'\0' * 100, b'\0\0\0\x04moov' * 9):
        (tmp_path / 'x.mp4').write_bytes(junk)
        assert finalpp.index_size(str(tmp_path / 'x.mp4')) is None


def test_a_video_in_pieces_gets_a_normal_index(streams, media_root, server, tmp_path):
    run([FF, '-y', '-i', os.path.join(media_root, 'clip.mp4'), '-c', 'copy', '-movflags', 'frag_keyframe+empty_moov',
         os.path.join(media_root, 'darabos.mp4')])
    info = _info(server)
    info['formats'] = [{'format_id': '18', 'url': f'{server}/darabos.mp4', 'ext': 'mp4', 'protocol': 'http',
                        'vcodec': 'avc1', 'acodec': 'mp4a', 'width': 1280, 'height': 720}]
    path = _get(server, tmp_path, 'mp4', info)
    order = _boxes(path)
    assert order.index('moov') < order.index('mdat') and 'moof' not in order
    assert len(MP4(path).tags['covr']) == 1


def test_a_cancel_in_the_last_step_is_not_taken_for_an_error(streams, server, tmp_path, monkeypatch):
    monkeypatch.setattr(FFmpegMetadataPP, 'run_ffmpeg_multiple_files',
                        lambda *a, **k: (_ for _ in ()).throw(DownloadCancelled('cancelled')))
    monkeypatch.setattr(EmbedThumbnailPP, 'run', lambda *a: pytest.fail('nem kellene'))
    with pytest.raises(DownloadCancelled):
        _get(server, tmp_path)
    assert os.listdir(tmp_path) == []
