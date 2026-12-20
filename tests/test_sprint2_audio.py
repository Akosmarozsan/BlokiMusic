"""US-05, US-06, US-07: audio formats, bitrate, full tags and cover art."""
import io
import os

import pytest
from PIL import Image

from conftest import FF, ffprobe, run
from blokimusic.core.engine import Engine
from blokimusic.core.models import DownloadRequest, Mode
from blokimusic.core.tagger import prepare_cover, read_tags, write_tags

ENC = {'mp3': ['-c:a', 'libmp3lame'], 'm4a': ['-c:a', 'aac'], 'flac': ['-c:a', 'flac'],
       'opus': ['-c:a', 'libopus'], 'ogg': ['-c:a', 'libvorbis'], 'wav': ['-c:a', 'pcm_s16le']}
TAGS = {'title': 'Próba Dal', 'artist': 'Teszt Előadó', 'album': 'Első Album', 'album_artist': 'Teszt Előadó',
        'year': '2024', 'genre': 'Pop', 'track': '7', 'comment': 'https://example.com/v'}


def _jpeg(w, h):
    b = io.BytesIO()
    Image.new('RGB', (w, h), (200, 30, 30)).save(b, 'JPEG')
    return b.getvalue()


def test_prepare_cover_square_and_resize():
    c = prepare_cover(_jpeg(1920, 1080), square=True)
    im = Image.open(io.BytesIO(c))
    assert im.format == 'JPEG' and im.size == (1080, 1080)
    c = prepare_cover(_jpeg(3000, 1000), square=False)
    assert Image.open(io.BytesIO(c)).size == (1200, 400)


@pytest.mark.parametrize('ext', list(ENC))
def test_tag_roundtrip_every_format(tmp_path, ext):
    path = str(tmp_path / f'a.{ext}')
    run([FF, '-y', '-f', 'lavfi', '-i', 'sine=duration=1', *ENC[ext], path])
    cover = prepare_cover(_jpeg(800, 600))
    write_tags(path, TAGS, cover)
    got, got_cover = read_tags(path)
    for k, v in TAGS.items():
        assert got.get(k) == v, (ext, k, got.get(k))
    assert got_cover == cover
    # rewriting must replace, not duplicate
    write_tags(path, dict(TAGS, title='Új cím'), cover)
    assert read_tags(path)[0]['title'] == 'Új cím'
    assert ffprobe(path)['streams'][0]['codec_type'] == 'audio'   # file still plays


@pytest.mark.parametrize('ext,codec', [('mp3', 'mp3'), ('m4a', 'aac'), ('flac', 'flac'),
                                        ('opus', 'opus'), ('ogg', 'vorbis'), ('wav', 'pcm_s16le')])
def test_audio_download_tags_and_cover(server, tmp_path, ext, codec):
    req = DownloadRequest(url=f'{server}/page.html', output_dir=str(tmp_path), mode=Mode.AUDIO,
                          audio_format=ext, audio_bitrate=192, tag_overrides={'album': 'Kézi Album', 'year': ''})
    res = Engine().download(req)
    assert len(res.files) == 1 and res.files[0].endswith('.' + ext)
    path = res.files[0]
    streams = ffprobe(path)['streams']
    audio = [s for s in streams if s['codec_type'] == 'audio']
    assert audio and audio[0]['codec_name'] == codec
    tags, cover = read_tags(path)
    assert tags['artist'] == 'Teszt Előadó'
    assert tags['title'].startswith('Próba Dal') and 'Official' not in tags['title']
    assert tags['album'] == 'Kézi Album'                 # override wins
    assert tags['comment'].endswith('/page.html')        # source URL kept
    im = Image.open(io.BytesIO(cover))
    assert im.format == 'JPEG' and im.size[0] == im.size[1] == 360   # 640x360 source, square crop
    assert sorted(os.listdir(tmp_path)) == [os.path.basename(path)]  # no stray thumbnail / temp


def test_mp3_bitrate_respected(server, tmp_path):
    for br in (320, 128):
        req = DownloadRequest(url=f'{server}/page.html', output_dir=str(tmp_path / str(br)), mode=Mode.AUDIO,
                              audio_format='mp3', audio_bitrate=br)
        path = Engine().download(req).files[0]
        # stream bitrate (the container figure also counts the embedded cover image)
        a = next(s for s in ffprobe(path)['streams'] if s['codec_type'] == 'audio')
        assert int(a['bit_rate']) == br * 1000


def test_cover_saved_separately_and_not_square(server, tmp_path):
    req = DownloadRequest(url=f'{server}/page.html', output_dir=str(tmp_path), mode=Mode.AUDIO,
                          audio_format='m4a', square_cover=False, save_cover_jpg=True)
    path = Engine().download(req).files[0]
    jpg = os.path.splitext(path)[0] + '.jpg'
    assert os.path.isfile(jpg) and Image.open(jpg).size == (640, 360)
    assert Image.open(io.BytesIO(read_tags(path)[1])).size == (640, 360)


def test_video_mode_keeps_thumbnail_embedded_not_on_disk(server, tmp_path):
    req = DownloadRequest(url=f'{server}/clip.mp4', output_dir=str(tmp_path), video_format='mkv')
    path = Engine().download(req).files[0]
    assert os.listdir(tmp_path) == [os.path.basename(path)]
