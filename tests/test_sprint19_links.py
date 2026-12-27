"""US-70: several links in one step. The links of a text, and downloads whose link nobody has looked at before."""
import os
import shutil

import pytest
from conftest import ffprobe
from range_server import RangeServer, write_feed
from test_sprint13_core import _id, youtube  # noqa: F401 (a fixture)
from test_sprint18_spotify import _album, net  # noqa: F401 (a fixture)

from blokimusic.core.engine import Engine
from blokimusic.core.links import all_links, first_link
from blokimusic.core.models import DownloadRequest, Mode, Status
from blokimusic.core.queue import DownloadQueue, Task
from blokimusic.core.saved_queue import SavedQueue

A, B, C = 'https://youtu.be/aaaaaaaaaaa', 'https://soundcloud.com/x/b', 'https://vimeo.com/1'


# ---------------------------------------------------------------- the links of a text
@pytest.mark.parametrize('text', [
    f'{A}\n{B}\n{C}', f'{A}\r\n\r\n{B}\r\n{C}\r\n', f'{A} {B} {C}', f'{A}, {B}; {C}.', f'{A},{B};{C}', f'{A}{B}{C}',
    f'1. Első dal: {A}\n2. Második ({B})\n- „{C}”', f'{A}\t{B}\t{C}', f'{A} {B} {A} {C} {B}', f'<{A}><{B}><{C}>'])
def test_what_separates_the_links_does_not_matter(text):
    assert all_links(text) == [A, B, C]


@pytest.mark.parametrize('link', [
    'https://web.archive.org/web/2020/https://pelda.hu/dal.mp3', 'https://pelda.hu/tovabb?url=https://masik.hu/dal',
    'https://hu.wikipedia.org/wiki/Dal_(sz%C3%A1m)', 'https://pelda.hu/a,b;c/dal.mp3',
    'https://www.youtube.com/watch?v=aaaaaaaaaaa&list=PLx&index=3'])
def test_a_link_stays_in_one_piece(link):
    assert all_links(link) == [link] == [first_link(link)]
    assert all_links(f'{link}\n{A}') == [link, A]


@pytest.mark.parametrize('text', ['', None, 'nincs benne semmi', 'https://', 'http://nincs-pont/x', 'youtu.be/aaaaaaaaaaa'])
def test_a_text_without_links(text):
    assert all_links(text) == []


def test_a_long_text_is_read_to_its_end():
    links = [f'https://www.youtube.com/watch?v={n:011d}' for n in range(500)]
    assert all_links('\n'.join(links)) == links


# ---------------------------------------------------------------- what is behind a link is found out by the download
@pytest.fixture
def site(media_root, tmp_path):
    www = tmp_path / 'www'
    www.mkdir()
    for name in ('clip.mp4', 'song.m4a', 'page.html', 'cover.jpg'):
        shutil.copy(os.path.join(media_root, name), www / name)
    s = RangeServer(www)
    yield s
    s.close()


def _unseen(url, folder, **kw):
    return DownloadRequest(**{'url': url, 'output_dir': str(folder), 'playlist': None, 'audio_format': 'm4a'} | kw)


def _names(files):
    return sorted(os.path.basename(f) for f in files)


def test_many_links_become_what_they_are(site, tmp_path):
    """A video, a song, a list and a dead link, all with the same choices."""
    feed = write_feed(site.root, site.url, [('Első dal', 'song.m4a'), ('Második dal', 'clip.mp4')])
    text = f'{site.url}/clip.mp4\n{site.url}/song.m4a\n{feed}\n{site.url}/nincs.mp4'.replace('127.0.0.1', 'localhost')
    q = DownloadQueue(Engine())
    video, song, songs, dead = [q.add(_unseen(url, tmp_path / 'ki'), url) for url in all_links(text)]
    assert q.wait(60)
    assert video.status is song.status is songs.status is Status.DONE and dead.status is Status.ERROR
    assert (video.title, video.request.playlist, video.request.mode) == ('clip', False, Mode.VIDEO)
    assert _names(video.files) == ['clip.mp4'] and len(ffprobe(video.files[0])['streams']) >= 2
    assert (song.title, song.request.mode, _names(song.files)) == ('song', Mode.AUDIO, ['song.m4a'])      # no picture: music
    assert (songs.title, songs.request.playlist, songs.playlist_count) == ('Teszt Lista', True, 2)
    assert _names(songs.files) == ['01 - Első dal.mp4', '02 - Második dal.mp4']
    assert '404' in dead.error and dead.title == dead.request.url
    assert {t.site for t in (video, song, songs)} == {'Weboldal'}


def test_a_video_opened_from_a_list_is_only_that_video(youtube, tmp_path):  # noqa: F811
    q = DownloadQueue(Engine())
    links = [f'https://www.youtube.com/watch?v={_id(n)}&list=PLabcdefghijkl&index={n}' for n in (1, 2)]
    tasks = [q.add(_unseen(url, tmp_path / 'ki', mode=Mode.AUDIO), url) for url in links]
    assert q.wait(60) and [t.status for t in tasks] == [Status.DONE] * 2, [t.error for t in tasks]
    assert [(t.title, t.site, t.request.playlist) for t in tasks] == [(f'Dal {_id(n)}', 'YouTube', False) for n in (1, 2)]
    assert sorted(youtube.names()) == [(_id(1), 'gyors'), (_id(2), 'gyors')]         # asked once each, as from the info card


def test_a_refused_video_still_goes_the_complete_way(youtube, tmp_path):  # noqa: F811
    youtube.refused.add(_id(1))
    youtube.quick_fails.add(_id(2))
    q = DownloadQueue(Engine())
    tasks = [q.add(_unseen(f'https://www.youtube.com/watch?v={_id(n)}', tmp_path / 'ki', mode=Mode.AUDIO)) for n in (1, 2)]
    assert q.wait(60) and [t.status for t in tasks] == [Status.DONE] * 2, [t.error for t in tasks]
    assert youtube.names().count((_id(1), 'teljes')) == youtube.names().count((_id(2), 'teljes')) == 1


def test_a_busy_site_is_asked_once_more(youtube, tmp_path):  # noqa: F811
    youtube.busy[_id(1)] = 1
    q = DownloadQueue(Engine())
    task = q.add(_unseen(f'https://www.youtube.com/watch?v={_id(1)}', tmp_path / 'ki', mode=Mode.AUDIO))
    assert q.wait(60) and task.status is Status.DONE, task.error


def test_spotify_links_are_music(net, tmp_path):  # noqa: F811
    q = DownloadQueue(Engine())
    task = q.add(_unseen(_album(net), tmp_path / 'ki', mode=Mode.VIDEO))
    assert q.wait(60) and task.status is Status.DONE, task.error
    assert (task.title, task.site, task.request.mode, task.request.playlist) == ('Lemez', 'Spotify', Mode.AUDIO, True)
    assert len(task.files) == 4


def test_a_waiting_link_survives_a_restart(site, tmp_path):
    saved = SavedQueue(str(tmp_path / 'b' / 'queue.json'))
    saved.save([Task(_unseen(f'{site.url}/song.m4a', tmp_path / 'ki'), 'még nem tudni')])
    saved.close()
    back, = SavedQueue(str(tmp_path / 'b' / 'queue.json')).load()
    q = DownloadQueue(Engine())
    q.restore([back])
    q.resume(back.id)
    assert q.wait(30) and back.status is Status.DONE and back.title == 'song' and _names(back.files) == ['song.m4a']
