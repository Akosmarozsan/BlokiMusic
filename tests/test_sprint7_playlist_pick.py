"""US-26: pick which items of a playlist to download."""
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from blokimusic.core.engine import Engine  # noqa: E402
from blokimusic.core.info import parse_info, playlist_entries  # noqa: E402
from blokimusic.core.models import DownloadRequest, MediaInfo, Mode, PlaylistEntry, Progress, Status  # noqa: E402
from blokimusic.core.options import build_ydl_opts  # noqa: E402
from blokimusic.core.tagger import read_tags  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from test_sprint4_gui import SHOTS, wait_until  # noqa: E402


# ---- core -------------------------------------------------------------------------------------------
def test_playlist_entries_keep_list_positions():
    raw = [{'id': 'a', 'title': 'Első', 'uploader': 'Előadó - Topic', 'duration': 185.0},
           None,                                     # an unavailable item still takes its place
           {'id': 'c', 'url': 'https://x/c'},
           {'id': 'd', 'title': 'Negyedik', 'channel': 'Csatorna', 'duration': 3725}]
    es = playlist_entries(raw)
    assert [e.index for e in es] == [1, 3, 4]
    assert es[0] == PlaylistEntry(1, 'Első', 'Előadó', 185)
    assert es[0].duration_text == '3:05' and es[2].duration_text == '1:02:05'
    assert es[1].title == 'c' and es[1].uploader == '' and es[1].duration is None
    assert es[2].uploader == 'Csatorna'


def test_parse_info_fills_entries_only_for_playlists():
    mi = parse_info({'_type': 'playlist', 'title': 'L', 'entries': [{'id': 1, 'title': 'A'}, {'id': 2}]}, 'u')
    assert [(e.index, e.title) for e in mi.entries] == [(1, 'A'), (2, '2')]
    assert parse_info({'title': 'Egy videó', 'entries': [{'id': 1}]}, 'u').entries == []


def test_ydl_opts_playlist_items():
    base = dict(url='u', output_dir='/tmp/o', playlist=True)
    assert 'playlist_items' not in build_ydl_opts(DownloadRequest(**base), '/tmp/t')
    o = build_ydl_opts(DownloadRequest(**base, playlist_items=[5, 1, 3, 3]), '/tmp/t')
    assert o['playlist_items'] == '1,3,5' and o['noplaylist'] is False
    # a single video ignores any leftover selection
    single = DownloadRequest(url='u', output_dir='/tmp/o', playlist=False, playlist_items=[2])
    assert 'playlist_items' not in build_ydl_opts(single, '/tmp/t')


@pytest.fixture(scope='module')
def three_songs(media_root, server):
    with open(os.path.join(media_root, 'harom.html'), 'w', encoding='utf-8') as f:
        f.write('<!doctype html><html><head><title>Három Dal</title>'
                f'<meta property="og:image" content="{server}/cover.jpg"></head><body>'
                '<video src="/song.m4a"></video><video src="/clip.mp4"></video>'
                '<video src="/song.m4a?v=3"></video></body></html>')
    return f'{server}/harom.html'


def test_engine_downloads_only_picked_items(three_songs, tmp_path):
    mi = Engine().fetch_info(three_songs)
    assert mi.is_playlist and [e.index for e in mi.entries] == [1, 2, 3]
    seen: list[Progress] = []
    req = DownloadRequest(url=three_songs, output_dir=str(tmp_path), mode=Mode.AUDIO, audio_format='mp3',
                          playlist=True, playlist_items=[1, 3])
    res = Engine().download(req, seen.append)
    names = sorted(os.path.basename(f) for f in res.files)
    assert len(names) == 2
    # file names and track tags keep the place in the whole list
    assert names[0].startswith('01 - ') and names[1].startswith('03 - ')
    assert sorted(read_tags(f)[0]['track'] for f in res.files) == ['1', '3']
    # progress counts the picked items: 1/2, 2/2 (never 3/2)
    counted = {(p.playlist_index, p.playlist_count) for p in seen if p.playlist_index}
    assert counted <= {(1, 2), (2, 2)} and (2, 2) in counted


# ---- GUI --------------------------------------------------------------------------------------------
@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(str(tmp_path / 's.json'), str(tmp_path / 'h.json'))
    w.settings.setup_done = True
    w.resize(1200, 900)
    yield w
    w.close()


def _playlist(n=5):
    es = [PlaylistEntry(i, f'Dal {i}' if i != 3 else 'Különleges szám', 'Előadó', 200 + i) for i in range(1, n + 1)]
    return MediaInfo('https://pl', 'Saját lista', site='YoutubeTab', is_playlist=True, entry_count=n, entries=es)


def test_picker_shows_items_all_ticked(win):
    p = win.download_page
    win.show()
    p.url.setText('https://pl')
    p._analyzed_url = 'https://pl'
    p.set_info(_playlist())
    QApplication.processEvents()
    tp = p.track_picker
    assert tp.isVisible() and tp.total() == 5
    assert tp.selected_indices() == [1, 2, 3, 4, 5] and tp.all_selected()
    assert tp.count_lbl.text() == '5 / 5 kiválasztva'
    assert tp.list.item(0).text().startswith('1.  Dal 1') and '3:21' in tp.list.item(0).text()
    assert p.build_request().playlist_items is None            # whole list: no filter sent
    p.audio_btn.setChecked(True)
    tp.set_checked(2, False)
    tp.set_checked(4, False)
    QApplication.processEvents()
    os.makedirs(SHOTS, exist_ok=True)
    p.info_card.grab().save(os.path.join(SHOTS, '10_lista_valogatas.png'))


def test_picker_partial_selection_goes_into_request(win):
    p = win.download_page
    p.url.setText('https://pl')
    p._analyzed_url = 'https://pl'
    p.set_info(_playlist())
    tp = p.track_picker
    tp.set_checked(2, False)
    tp.set_checked(5, False)
    assert tp.count_lbl.text() == '3 / 5 kiválasztva'
    r = p.build_request()
    assert r.playlist and r.playlist_items == [1, 3, 4]


def test_none_selected_disables_download(win):
    p = win.download_page
    p.url.setText('https://pl')
    p._analyzed_url = 'https://pl'
    p.set_info(_playlist())
    p.track_picker.none_btn.click()
    assert p.track_picker.selected_indices() == [] and not p.dl_btn.isEnabled()
    assert p.track_picker.count_lbl.text() == '0 / 5 kiválasztva'
    p.track_picker.set_checked(3, True)
    assert p.dl_btn.isEnabled()
    p.track_picker.all_btn.click()
    assert p.track_picker.all_selected()


def test_search_filters_and_buttons_act_on_visible(win):
    p = win.download_page
    p.url.setText('https://pl')
    p._analyzed_url = 'https://pl'
    p.set_info(_playlist())
    tp = p.track_picker
    tp.none_btn.click()
    tp.search.setText('különleges')                           # case-insensitive, accents kept
    hidden = [tp.list.item(i).isHidden() for i in range(tp.total())]
    assert hidden == [True, True, False, True, True]
    tp.all_btn.click()
    assert tp.selected_indices() == [3]
    tp.search.clear()
    assert not any(tp.list.item(i).isHidden() for i in range(tp.total()))
    assert p.build_request().playlist_items == [3]


def test_click_on_row_text_toggles(win):
    p = win.download_page
    win.show()
    p.url.setText('https://pl')
    p._analyzed_url = 'https://pl'
    p.set_info(_playlist())
    QApplication.processEvents()
    lst = p.track_picker.list
    rect = lst.visualItemRect(lst.item(1))
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(rect.right() - 20, rect.center().y()))
    assert p.track_picker.selected_indices() == [1, 3, 4, 5]
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(rect.right() - 20, rect.center().y()))
    assert p.track_picker.all_selected()


def test_picker_hidden_for_single_or_list_off_or_other_link(win):
    p = win.download_page
    win.show()
    p.url.setText('https://pl')
    p._analyzed_url = 'https://pl'
    p.set_info(_playlist())
    p.track_picker.none_btn.click()
    p.playlist_chk.setChecked(False)                          # only the linked single item
    QApplication.processEvents()
    assert not p.track_picker.isVisible() and p.dl_btn.isEnabled()
    assert p.build_request().playlist_items is None
    p.playlist_chk.setChecked(True)
    p.url.setText('https://masik-lista')                      # link changed after analysis
    assert p.dl_btn.isEnabled() and p.build_request().playlist_items is None
    p.url.setText('https://pl')
    p.set_info(MediaInfo('https://v', 'Egy videó', heights=[720]))
    QApplication.processEvents()
    assert not p.track_picker.isVisible() and p.track_picker.total() == 0 and p.dl_btn.isEnabled()


def test_full_flow_pick_one_song(win, three_songs):
    p = win.download_page
    p.url.setText(three_songs)
    p.analyze()
    assert wait_until(lambda: p.info is not None, 60), p.status.text()
    assert p.track_picker.total() == 3
    p.audio_btn.setChecked(True)
    p.aformat.setCurrentIndex(p.aformat.findData('mp3'))
    p.track_picker.none_btn.click()
    p.track_picker.set_checked(2, True)
    p.dl_btn.click()
    task = win.queue.tasks[-1]
    assert task.title == 'Három Dal (1 / 3 elem)'
    assert wait_until(lambda: task.finished, 120)
    assert task.status is Status.DONE, task.error
    assert len(task.files) == 1 and os.path.basename(task.files[0]).startswith('02 - ')
    assert wait_until(lambda: win.queue_page.table.rowCount() == 1)
    assert '1/1' in win.queue_page.table.cellWidget(0, 0).findChildren(type(p.title_lbl))[0].text()
