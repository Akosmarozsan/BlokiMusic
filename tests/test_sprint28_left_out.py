"""Sprint 28: exactly which songs could not be downloaded (US-103), and that they are still listed after the program was closed
(US-104). The downloads come from a local server."""
import json
import os
import shutil
import time

import pytest
from range_server import RangeServer, write_feed
from test_sprint12_core import _left_over, _music, _names

from blokimusic.core.engine import BlokiMusicError, Engine
from blokimusic.core.models import DownloadRequest, LeftOut, Status
from blokimusic.core.queue import DownloadQueue, Task
from blokimusic.core.saved_queue import SavedQueue
from blokimusic.core.settings import History

SONGS = [(f'Dal {n}', f's{n}.m4a') for n in range(1, 5)]


@pytest.fixture
def site(media_root, tmp_path):
    www = tmp_path / 'www'
    www.mkdir()
    for _, name in SONGS:
        shutil.copy(os.path.join(media_root, 'song.m4a'), www / name)
    s = RangeServer(www, rate=4_000_000)
    yield s
    s.close()


def _a_list_without(site, tmp_path, *missing):
    """A downloaded list with these songs missing from the server; gives (queue, task)."""
    for name in missing:
        os.remove(os.path.join(site.root, name))
    q = DownloadQueue(Engine(), max_parallel=3)
    task = q.add(_music(write_feed(site.root, site.url, SONGS), tmp_path / 'ki', playlist=True), 'Lista')
    assert q.wait(40)
    return q, task


# ---------------------------------------------------------------- US-103: which ones, and why
def test_each_song_that_is_left_out_has_its_place_name_reason_and_link(site, tmp_path):
    _, task = _a_list_without(site, tmp_path, 's2.m4a', 's4.m4a')
    assert task.status is Status.DONE and len(task.files) == 2
    assert [(x.index, x.title) for x in task.skipped] == [(2, 'Dal 2'), (4, 'Dal 4')]
    assert all('404' in x.why and x.url == f'{site.url}/s{x.index}.m4a' for x in task.skipped)
    assert str(task.skipped[0]) == f'2. Dal 2: {task.skipped[0].why}\n{site.url}/s2.m4a'


def test_when_nothing_came_of_a_list_all_its_songs_are_named(site, tmp_path):
    q, task = _a_list_without(site, tmp_path, *(name for _, name in SONGS))
    assert task.status is Status.ERROR and [x.title for x in task.skipped] == [t for t, _ in SONGS]
    assert task.error == task.skipped[0].why
    with pytest.raises(BlokiMusicError) as e:
        Engine().download(task.request)
    assert len(e.value.failed) == 4
    assert BlokiMusicError('más').failed == []                           # not kept from one error to the next


def test_the_ones_left_out_can_be_fetched_later(site, tmp_path):
    q, task = _a_list_without(site, tmp_path, 's2.m4a', 's4.m4a')
    assert task.can_fetch_left_out
    for name in ('s2.m4a', 's4.m4a'):
        shutil.copy(os.path.join(site.root, 's1.m4a'), os.path.join(site.root, name))
    write_feed(site.root, site.url, [('Új dal', 's1.m4a'), *SONGS])      # the list has changed: the places are as they were
    again = q.fetch_left_out(task.id)
    assert again.title == 'Teszt Lista (2 / 4 elem)' and again.playlist_count == 2
    assert q.wait(40) and again.status is Status.DONE and again.skipped == []
    assert _names(again.files) == ['02 - Dal 2.m4a', '04 - Dal 4.m4a']
    assert _names(os.listdir(os.path.dirname(task.files[0]))) == [f'0{n} - Dal {n}.m4a' for n in range(1, 5)]
    assert not task.can_fetch_left_out and q.fetch_left_out(task.id) is None      # only once
    assert _left_over(tmp_path / 'ki') == []


def test_cancelling_that_leaves_the_songs_that_are_here(site, tmp_path):
    q, task = _a_list_without(site, tmp_path, 's2.m4a')
    q.pause_all()
    shutil.copy(os.path.join(site.root, 's1.m4a'), os.path.join(site.root, 's2.m4a'))
    site.rate = 50_000
    again = q.fetch_left_out(task.id)
    q.cancel(again.id)
    assert q.wait(20) and again.status is Status.CANCELLED
    assert len(task.files) == 3 and all(os.path.exists(f) for f in task.files)


def test_nothing_to_fetch_where_nothing_is_missing(site, tmp_path):
    q, task = _a_list_without(site, tmp_path)
    assert not task.can_fetch_left_out and q.fetch_left_out(task.id) is None and q.fetch_left_out(99) is None


def test_the_history_keeps_them(tmp_path):
    path = str(tmp_path / 'history.json')
    lost = [LeftOut('Előadó – Dal', 'A tartalom nem található (404).', 7, 'https://pelda.hu/7')]
    History(path).add('Lista', 'https://pelda.hu', 'YouTube', 'MP3 · 320 kbps', [], lost)
    History(path).add('Egy dal', 'https://pelda.hu', 'YouTube', 'MP3 · 320 kbps', [])
    whole, some = History(path).items
    assert [LeftOut(**x) for x in some['left_out']] == lost and 'left_out' not in whole


# ---------------------------------------------------------------- US-104: still there after a restart
def _saved(path, tasks) -> list[Task]:
    saved = SavedQueue(path)
    assert saved.save(tasks)
    saved.close()
    again = SavedQueue(path)
    try:
        return again.load()
    finally:
        again.close()


def test_a_failed_download_is_there_after_a_restart(tmp_path):
    bad = Task(DownloadRequest('https://pelda.hu/a', str(tmp_path)), 'Egy dal', site='YouTube', status=Status.ERROR,
               error='A tartalom nem található (404).', detail='HTTP Error 404', skipped=[LeftOut('Dal', 'Nincs meg.', 1, 'https://pelda.hu/1')])
    waiting = Task(DownloadRequest('https://pelda.hu/b', str(tmp_path)), 'Másik')
    done = Task(DownloadRequest('https://pelda.hu/c', str(tmp_path)), 'Kész', status=Status.DONE)
    cancelled = Task(DownloadRequest('https://pelda.hu/d', str(tmp_path)), 'Nem kell', status=Status.CANCELLED)
    back = _saved(str(tmp_path / 'queue.json'), [bad, waiting, done, cancelled])
    assert [(t.title, t.status) for t in back] == [('Egy dal', Status.ERROR), ('Másik', Status.PAUSED)]
    assert (back[0].error, back[0].detail, back[0].skipped) == (bad.error, bad.detail, bad.skipped)


def test_it_can_be_tried_again_then(site, tmp_path):
    os.remove(os.path.join(site.root, 's1.m4a'))
    q = DownloadQueue(Engine(), max_parallel=1)
    q.add(_music(f'{site.url}/s1.m4a', tmp_path / 'ki'))
    assert q.wait(20)
    shutil.copy(os.path.join(site.root, 's2.m4a'), os.path.join(site.root, 's1.m4a'))
    back, = _saved(str(tmp_path / 'queue.json'), q.tasks)
    new = DownloadQueue(Engine(), max_parallel=1)
    new.restore([back])
    time.sleep(0.2)
    assert back.status is Status.ERROR                                   # it does not start by itself
    assert new.retry(back.id) and new.wait(20) and back.status is Status.DONE and len(back.files) == 1


def test_clearing_forgets_them(tmp_path):
    path = str(tmp_path / 'queue.json')
    saved = SavedQueue(path)
    q = DownloadQueue(Engine())
    q.restore([Task(DownloadRequest('x', str(tmp_path)), 'Dal', status=Status.ERROR, error='Hiba')])
    assert saved.save(q.tasks) and len(json.loads(open(path, encoding='utf-8').read())['tasks']) == 1
    q.clear_finished()
    assert saved.save(q.tasks) and not os.path.exists(path)
    saved.close()
