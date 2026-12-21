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
