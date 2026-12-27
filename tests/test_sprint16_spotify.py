"""US-35 with US-68: a list of Spotify is continued after the program was closed. Its songs are named only by their
links, so everything that Spotify said of them has to be in the saved queue."""
import os

import pytest
from mutagen.mp4 import MP4
from test_sprint16_saved_queue import _restarted, _until
from test_sprint18_spotify import _album, _names, _req, _tags, net  # noqa: F401 (a fixture)

from blokimusic.core.engine import Engine
from blokimusic.core.models import Status
from blokimusic.core.queue import DownloadQueue


@pytest.fixture
def path(tmp_path) -> str:
    return str(tmp_path / 'beallitasok' / 'queue.json')


def test_a_spotify_album_goes_on_after_a_restart(net, tmp_path, path):  # noqa: F811
    url, out = _album(net), tmp_path / 'ki'
    q = DownloadQueue(Engine(), max_parallel=1, list_parallel=1)
    q.engine.fetch_info(url)
    task = q.add(_req(url, out, playlist=True, playlist_items=[1, 2, 4]), 'Lemez', count=3, site='Spotify')
    assert _until(lambda: task.playlist_done >= 1)
    done = [n for n in _names(out) if n.startswith('Lemez/')]
    first = {n: os.path.getmtime(out / n) for n in done}
    assert first and len(first) < 3
    net.asked.clear()

    q, task = _restarted(q, path)
    assert (task.title, task.site, task.playlist_count) == ('Lemez', 'Spotify', 3) and task.playlist_done >= 1
    q.resume(task.id)
    assert q.wait(60) and task.status is Status.DONE and not task.skipped, task.error
    assert _names(out) == ['Lemez/01 - Dal 1.m4a', 'Lemez/02 - Dal 2.m4a', 'Lemez/04 - Dal 4.m4a']
    assert all(os.path.getmtime(out / n) == t for n, t in first.items())                   # not once more
    tags = _tags(out / 'Lemez' / '04 - Dal 4.m4a')
    assert (tags['©ART'], tags['aART'], tags['©alb'], tags['©day']) == ('Előadó', 'Előadó', 'Lemez', '2004')
    assert MP4(out / 'Lemez' / '04 - Dal 4.m4a').tags['trkn'][0][0] == 4 and tags['cover']
    assert net.asked == []                                                                 # Spotify is not asked again
