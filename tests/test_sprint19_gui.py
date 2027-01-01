"""Sprint 19, GUI: several links in one step (US-70), the Listák page and only the new songs of a list (US-71), and a
row that says when a video has holes in it (US-58)."""
import os
import shutil
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtCore import QCoreApplication, QEvent, QRect, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from range_server import RangeServer, write_feed  # noqa: E402
from test_sprint8_blokimusic import contrast  # noqa: E402
from blokimusic.core.info import parse_info  # noqa: E402
from blokimusic.core.links import ClipboardOffer  # noqa: E402
from blokimusic.core.models import DownloadRequest, LeftOut, ListSeen, Mode, PlaylistEntry, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui import main_window  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.theme import PALETTES, THEMES, palette  # noqa: E402

DOWNLOAD, QUEUE, HISTORY, SETTINGS, LISTS = range(5)
LINKS = ['https://www.youtube.com/watch?v=aB3xY9kLm2Q', 'https://soundcloud.com/minta/esti-vonat', 'https://vimeo.com/76979871']
SPOTIFY = 'https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC'
VIDEO = {'title': 'Videó', 'extractor_key': 'Youtube', 'webpage_url': LINKS[0], 'uploader': 'Csatorna',
         'formats': [{'vcodec': 'avc1', 'acodec': 'mp4a', 'height': 1080}]}
LIST_URL = 'https://www.youtube.com/playlist?list=PLfutas'


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def win(app, tmp_path):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, check_updates=False,
             clipboard_links=False, last_mode='audio', audio_format='m4a').save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'))
    w.resize(1280, 800)
    w.show()
    yield w
    w.hide()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture
def parked(win, monkeypatch):
    """Nothing starts: the downloads that were asked for."""
    asked = []

    def add(req, title='', count=None, site='', source=None):
        task = Task(request=req, title=title or req.url, site=site, playlist_count=count, source=source)
        asked.append(task)
        return task
    monkeypatch.setattr(win.queue, 'add', add)
    win.lists_page.found.disconnect()
    win.lists_page.found.connect(add)
    return asked


@pytest.fixture
def site(media_root, tmp_path):
    www = tmp_path / 'www'
    www.mkdir()
    for name in ('s1.m4a', 's2.m4a', 's3.m4a', 's4.m4a'):
        shutil.copy(os.path.join(media_root, 'song.m4a'), www / name)
    s = RangeServer(www)
    yield s
    s.close()


def wait_until(cond, seconds=30.0):
    end = time.time() + seconds
    while time.time() < end and not cond():
        QApplication.processEvents()
        time.sleep(0.01)
    return cond()


def settle():
    for _ in range(5):
        QApplication.processEvents()


def paste(win, text):
    QGuiApplication.clipboard().setText(text)
    win.download_page.paste_btn.click()
    settle()


def never(*_args, **_kw):
    raise AssertionError('nem szabad most kérdezni az oldalt')


# ---------------------------------------------------------------- US-70: several links
def test_pasted_links_are_shown_at_once(win, monkeypatch):
    monkeypatch.setattr(win.engine, 'fetch_info', never)
    p = win.download_page
    paste(win, '\r\n'.join(['Ezeket kérem:', *LINKS, '']))
    assert p.info_card.isVisible() and p.title_lbl.text() == '3 link'
    assert [p.track_picker.list.item(i).text() for i in range(3)] == [
        '1.  youtube.com/watch?v=aB3xY9kLm2Q', '2.  soundcloud.com/minta/esti-vonat', '3.  vimeo.com/76979871']
    assert p.track_picker.count_lbl.text() == '3 / 3 kiválasztva' and p.dl_btn.text() == 'Letöltés (3)'
    assert not p.analyze_btn.isEnabled() and 'nem kell elemezni' in p.analyze_btn.toolTip()
    hidden = (p.thumb, p.site_chip, p.best_chip, p.subs_chip, p.playlist_chk, p.new_lbl, p.track_picker.new_btn)
    assert not any(w.isVisible() for w in hidden)
    assert p.url.text() == ' '.join(LINKS) and p.url.cursorPosition() == 0
    p.url.setFocus()
    QTest.keyClick(p.url, Qt.Key_Return)                      # does nothing: there is nothing to analyse
    assert p.status.text() == '' and not win.queue.tasks


def test_every_ticked_link_becomes_a_download_of_its_own(win, parked):
    p = win.download_page
    paste(win, '\n'.join(LINKS))
    p.track_picker.set_checked(2, False)
    assert p.dl_btn.text() == 'Letöltés (2)'
    p.aformat.setCurrentIndex(p.aformat.findData('flac'))
    p.tag_edits['genre'].setText('Rock')
    assert not p.tag_edits['title'].isEnabled() and p.tag_edits['title'].placeholderText() == 'számonként kitöltve'
    p.dl_btn.click()
    assert [t.request.url for t in parked] == [LINKS[0], LINKS[2]] == [t.title for t in parked]
    for t in parked:
        r = t.request
        assert (r.playlist, r.playlist_items, r.mode, r.audio_format, r.tag_overrides) == (None, None, Mode.AUDIO, 'flac', {'genre': 'Rock'})
        assert (t.site, t.source, t.playlist_count) == ('', None, None)
    assert p.status.text() == '2 link hozzáadva a sorhoz.' and win.stack.currentIndex() == QUEUE


def test_none_ticked_is_nothing_to_download(win):
    p = win.download_page
    paste(win, '\n'.join(LINKS))
    p.track_picker.none_btn.click()
    assert not p.dl_btn.isEnabled() and p.dl_btn.text() == 'Letöltés' and p.dl_btn.toolTip()


def test_the_ticks_stay_while_the_same_links_are_in_the_field(win):
    p = win.download_page
    paste(win, '\n'.join(LINKS))
    p.track_picker.set_checked(1, False)
    p.url.setText(p.url.text() + '  ')
    assert p.track_picker.selected_indices() == [2, 3]
    p.url.setText(' '.join(LINKS + ['https://vimeo.com/2']))
    assert p.track_picker.selected_indices() == [1, 2, 3, 4]


def test_back_to_a_single_link(win, parked):
    p = win.download_page
    paste(win, '\n'.join(LINKS))
    p.url.setText(LINKS[0])
    settle()
    assert not p.info_card.isVisible() and p.playlist_chk.isVisible() and p.analyze_btn.isEnabled() and not p.analyze_btn.toolTip()
    assert p.dl_btn.text() == 'Letöltés' and p.dl_btn.isEnabled() and not p.track_picker.isVisible()
    p._analyzed_url = LINKS[0]
    p.set_info(parse_info(VIDEO, LINKS[0]))
    settle()
    assert all(w.isVisible() for w in (p.info_card, p.thumb, p.site_chip, p.best_chip)) and p.title_lbl.text() == 'Videó'
    p.dl_btn.click()
    assert [(t.request.url, t.request.playlist, t.site) for t in parked] == [(LINKS[0], False, 'YouTube')]


def test_an_analysis_on_its_way_does_not_replace_the_links(win, monkeypatch):
    p = win.download_page
    go = []

    def slow(url, **_kw):
        while not go:
            time.sleep(0.01)
        return parse_info(VIDEO, url)
    monkeypatch.setattr(win.engine, 'fetch_info', slow)
    p.url.setText(LINKS[0])
    p.analyze()
    paste(win, '\n'.join(LINKS))
    assert p.status.text() == ''
    go.append(1)
    assert win.pool.waitForDone(5000)
    settle()
    assert p.info is None and p.title_lbl.text() == '3 link' and p.dl_btn.text() == 'Letöltés (3)'


def test_the_site_of_an_earlier_link_is_not_used_for_the_next(win, parked):
    p = win.download_page
    p.url.setText(LINKS[0])
    p._analyzed_url = LINKS[0]
    p.set_info(parse_info(VIDEO, LINKS[0]))
    p.url.setText(LINKS[2])                                    # not analysed
    p.start_download()
    assert parked[0].site == ''


def test_a_very_long_list_of_links_is_not_cut(win):
    links = [f'https://www.youtube.com/watch?v={n:011d}' for n in range(1000)]
    paste(win, '\n'.join(links))
    assert win.download_page.links == links and win.download_page.dl_btn.text() == 'Letöltés (1000)'


def test_subtitles_of_several_videos(win):
    p = win.download_page
    p.video_btn.setChecked(True)
    p.subs_btns['file'].setChecked(True)
    paste(win, '\n'.join(LINKS))
    assert p.subs_hint.text() == 'Több linknél a magyar és az angol felirat, ha van.'
    req = p.build_request()
    assert (req.mode, req.subtitle_file, req.subtitle_langs) == (Mode.VIDEO, True, [])


def test_a_spotify_link_among_the_others(win):
    p = win.download_page
    p.video_btn.setChecked(True)
    paste(win, f'{LINKS[0]}\n{SPOTIFY}')
    assert p.spotify_bar.isVisible() and p.mode() is Mode.VIDEO      # the others may be videos
    paste(win, f'{SPOTIFY}\n{SPOTIFY}a')
    assert p.spotify_bar.isVisible() and p.mode() is Mode.AUDIO
    paste(win, '\n'.join(LINKS))
    assert not p.spotify_bar.isVisible()


def test_links_on_the_clipboard_are_offered_together(win):
    p = win.download_page
    p.settings.clipboard_links = True
    p.check_clipboard('Zenék:\n' + '\n'.join(LINKS))
    assert p.clip_bar.isVisible() and '10 link' not in p.clip_bar.text.text() and '3 link' in p.clip_bar.text.text()
    assert p.clip_bar.use_btn.text() == 'Beillesztés' and p.clip_bar.text.toolTip() == '\n'.join(LINKS)
    p.clip_bar.use_btn.click()
    settle()
    assert not p.clip_bar.isVisible() and p.links == LINKS and p.dl_btn.text() == 'Letöltés (3)'
    p.check_clipboard('Zenék:\n' + '\n'.join(LINKS))                  # they are in the field already
    assert not p.clip_bar.isVisible()
    p.check_clipboard(LINKS[1])
    assert p.clip_bar.use_btn.text() == 'Beillesztés és elemzés' and 'soundcloud.com/minta/esti-vonat' in p.clip_bar.text.text()


def test_only_the_links_that_can_be_downloaded_are_offered():
    asked = []

    def supported(url):
        asked.append(url)
        return 'jo' in url
    offer = ClipboardOffer(supported)
    assert offer.check('https://jo.hu/1 https://rossz.hu/2 https://jo.hu/3') == 'https://jo.hu/1 https://jo.hu/3'
    assert offer.check('https://jo.hu/1 https://rossz.hu/2 https://jo.hu/3') is None
    assert offer.check('https://rossz.hu/2 https://jo.hu/3') is None          # not a list of links to download
    asked.clear()
    many = [f'https://jo.hu/{n}' for n in range(400)]
    assert offer.check('\n'.join(many)).split() == many and len(asked) <= 50   # the window must not freeze


def test_links_from_the_field_to_the_files(win, site, tmp_path):
    p = win.download_page
    paste(win, f'{site.url}/s1.m4a\n{write_feed(site.root, site.url, [("Első", "s2.m4a"), ("Második", "s3.m4a")])}\n{site.url}/nincs.m4a')
    p.dl_btn.click()
    assert wait_until(lambda: len(win.queue.tasks) == 3 and all(t.finished for t in win.queue.tasks), 60)
    settle()
    one, several, wrong = win.queue.tasks
    assert [t.status for t in (one, several, wrong)] == [Status.DONE, Status.DONE, Status.ERROR]
    assert several.title == 'Teszt Lista' and len(several.files) == 2 and several.site
    assert [t.request.playlist for t in (one, several)] == [False, True]      # the rows speak of a list from now on
    assert {i['title'] for i in win.history.items} == {one.title, 'Teszt Lista'}
    assert [(k.title, k.count) for k in win.lists.all()] == [('Teszt Lista', 2)]


# ---------------------------------------------------------------- US-71: a list that was downloaded earlier
def _list(*ids, url=LIST_URL, title='Reggeli futás', key='PLfutas'):
    return parse_info({'_type': 'playlist', 'extractor_key': 'YoutubeTab', 'id': key, 'title': title, 'webpage_url': url, 'entries': [
        {'id': i, 'title': f'{i} dal', 'url': f'https://www.youtube.com/watch?v={i}', 'duration': 200} for i in ids]}, url)


def _known(win, have, passed='', mode=Mode.AUDIO, key='PLfutas', title='Reggeli futás', url=LIST_URL):
    win.lists.remember(ListSeen(f'YoutubeTab:{key}', title, list(have), list(passed)),
                       DownloadRequest(url=url, output_dir='D:\\Zene', mode=mode, playlist=True), 'YouTube', f'D:\\Zene\\{title}')


def _analysed(win, info):
    p = win.download_page
    p.url.setText(info.url)
    p._analyzed_url = info.url
    p.set_info(info)
    settle()
    return p


def test_only_the_new_songs_are_ticked(win, parked):
    _known(win, 'abc', passed='d')
    p = _analysed(win, _list(*'xabcdy'))
    assert p.new_lbl.isVisible() and p.new_lbl.text() == '2 új dal a legutóbbi letöltés óta, 3 már megvan.'
    assert p.track_picker.selected_indices() == [1, 6] and p.track_picker.count_lbl.text() == '2 / 6 kiválasztva'
    texts = [p.track_picker.list.item(i).text() for i in range(6)]
    assert [t.endswith('már megvan') for t in texts] == [False, True, True, True, False, False]
    p.track_picker.all_btn.click()
    assert p.track_picker.all_selected()
    p.track_picker.new_btn.click()
    assert p.track_picker.selected_indices() == [1, 6]
    p.dl_btn.click()
    assert parked[0].request.playlist_items == [1, 6] and parked[0].title == 'Reggeli futás (2 / 6 elem)'


def test_the_first_new_song_is_in_sight(win):
    ids = [f'n{i}' for i in range(300)]
    _known(win, ids[:-2])
    p = _analysed(win, _list(*ids))
    box = p.track_picker.list
    assert box.viewport().rect().intersects(box.visualItemRect(box.item(298)))


def test_a_long_title_does_not_hide_what_is_here_already(win):
    """Found on the owner's PC: the end of a long row was cut off, and „már megvan” with it."""
    picker = _analysed(win, _list('a')).track_picker
    song = PlaylistEntry(1, 'Nagyon hosszú című koncertfelvétel, teljes előadás ráadással ' * 4, 'Előadó', 166, 'a')

    def look(have):
        picker.set_entries([song], ticked=[], have=have)
        settle()
        return picker.list.viewport().grab().toImage()
    assert look([]) == look([])
    assert look([]) != look([1])


def test_the_next_list_starts_at_its_top(win):
    ids = [f'n{i}' for i in range(60)]
    _known(win, ids[:-1])
    p = _analysed(win, _list(*ids))
    bar = p.track_picker.list.verticalScrollBar()
    assert bar.value() > 0
    paste(win, '\n'.join(LINKS + [f'https://vimeo.com/{n}' for n in range(30)]))
    assert bar.value() == 0


def test_a_list_without_anything_new(win):
    _known(win, 'abc')
    p = _analysed(win, _list(*'cab'))
    assert p.new_lbl.text() == 'Nincs új dal a listában, 3 már megvan.'
    assert not p.dl_btn.isEnabled() and not p.track_picker.new_btn.isVisible()
    p.track_picker.all_btn.click()                                    # all of it once more
    assert p.dl_btn.isEnabled()


def test_a_list_that_was_never_downloaded_is_as_before(win):
    p = _analysed(win, _list(*'abc'))
    assert p.track_picker.all_selected() and not p.new_lbl.isVisible() and not p.track_picker.new_btn.isVisible()


def test_music_and_video_have_their_own_new_ones(win):
    _known(win, 'abc')
    p = _analysed(win, _list(*'abcd'))
    p.video_btn.setChecked(True)
    assert p.track_picker.all_selected() and not p.new_lbl.isVisible()
    assert 'már megvan' not in p.track_picker.list.item(0).text()
    p.audio_btn.setChecked(True)
    assert p.track_picker.selected_indices() == [4] and p.new_lbl.isVisible()
    p.track_picker.set_checked(2, True)                               # the user's own choice stays
    p.video_btn.setChecked(True)
    assert p.track_picker.selected_indices() == [2, 4]


def test_a_search_in_an_unknown_list_stays_when_the_mode_changes(win):
    p = _analysed(win, _list(*'abc'))
    p.track_picker.search.setText('b dal')
    p.video_btn.setChecked(True)
    assert p.track_picker.search.text() == 'b dal'


# ---------------------------------------------------------------- the Listák page
def _rows(win):
    t = win.lists_page.table
    return [tuple(t.cellWidget(r, c).text() for c in range(3)) for r in range(t.rowCount())]


def _button(win, row, name):
    return next(b for b in win.lists_page.table.cellWidget(row, 4).findChildren(QPushButton) if b.text() == name)


def test_the_menu_has_the_page_where_it_was_drawn(win):
    shown = sorted(win.nav_buttons, key=lambda b: b.mapTo(win, b.rect().topLeft()).y())
    assert [b.text() for b in shown] == ['Letöltés', 'Sor', 'Listák', 'Konverter', 'Előzmények', 'Beállítások']
    shown[2].click()
    assert win.stack.currentWidget() is win.lists_page and shown[2].isChecked()
    b, order = win.nav_buttons[QUEUE], []
    for _ in range(3):
        order.append(b.text())
        b = b.nextInFocusChain()
    assert order == ['Sor', 'Listák', 'Konverter']                      # with the Tab key too


def test_the_page_shows_what_is_known(win):
    win.go(LISTS)
    assert win.lists_page.empty.isVisible() and not win.lists_page.all_btn.isEnabled()
    _known(win, 'abc')
    _known(win, 'xy', mode=Mode.VIDEO, key='PLfozo', title='Főzőiskola', url='https://www.youtube.com/playlist?list=PLfozo')
    win.go(DOWNLOAD)
    win.go(LISTS)
    assert _rows(win) == [('Főzőiskola', 'YouTube', '2 videó'), ('Reggeli futás', 'YouTube', '3 dal')]
    assert not win.lists_page.empty.isVisible() and win.lists_page.all_btn.isEnabled()
    assert _button(win, 0, 'Új videók').isEnabled() and _button(win, 1, 'Új dalok').isEnabled()


def test_the_folder_button(win, monkeypatch):
    opened = []
    monkeypatch.setattr('blokimusic.gui.lists_page.open_folder', opened.append)
    _known(win, 'abc')
    win.go(LISTS)
    _button(win, 0, 'Mappa').click()
    assert opened == ['D:\\Zene\\Reggeli futás']


def test_one_click_brings_the_new_songs(win, site, tmp_path):
    songs = [('Első', 's1.m4a'), ('Második', 's2.m4a'), ('Harmadik', 's3.m4a')]
    p = win.download_page
    p.url.setText(write_feed(site.root, site.url, songs))
    p.analyze()
    assert wait_until(lambda: p.info is not None)
    p.start_download()
    assert wait_until(lambda: win.lists.all(), 60)
    win.go(LISTS)
    assert _rows(win) == [('Teszt Lista', 'Weboldal', '3 dal')]
    _button(win, 0, 'Új dalok').click()
    assert wait_until(lambda: not win.lists_page._waiting)
    assert win.lists_page.told.text() == 'Nincs új dal ebben a listában: Teszt Lista. Mind megvan (3).'
    assert win.stack.currentIndex() == LISTS and len(win.queue.tasks) == 1

    write_feed(site.root, site.url, [songs[0], ('Negyedik', 's4.m4a'), *songs[1:]])
    site.log.clear()
    _button(win, 0, 'Új dalok').click()
    assert wait_until(lambda: len(win.queue.tasks) == 2)
    assert win.stack.currentIndex() == QUEUE and win.queue.tasks[1].title == 'Teszt Lista (1 új dal)'
    assert wait_until(lambda: win.queue.tasks[1].finished, 60)
    settle()
    task = win.queue.tasks[1]
    assert [os.path.basename(f) for f in task.files] == ['02 - Negyedik.m4a'] and site.requests('s1.m4a') == []
    assert os.path.dirname(task.files[0]) == win.lists.all()[0].folder == os.path.dirname(win.queue.tasks[0].files[0])
    win.go(LISTS)
    assert _rows(win) == [('Teszt Lista', 'Weboldal', '4 dal')] and win.lists_page.told.text() == ''


def _look_answers(win, monkeypatch, answers):
    def fetch(url, **_kw):
        got = answers[url]
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(win.engine, 'fetch_info', fetch)


def test_a_list_that_is_downloading_does_not_come_twice(win, parked, monkeypatch):
    monkeypatch.setattr(win.engine, 'fetch_info', never)
    _known(win, 'abc')
    running = Task(DownloadRequest(url=LIST_URL, output_dir='D:', mode=Mode.AUDIO, playlist=True), 'Reggeli futás', status=Status.DOWNLOADING)
    monkeypatch.setattr(type(win.queue), 'tasks', property(lambda _self: [running]))
    win.go(LISTS)
    _button(win, 0, 'Új dalok').click()
    assert win.lists_page.told.text() == 'Ez a lista már a sorban van: Reggeli futás.' and not parked
    running.status = Status.DONE
    _look_answers(win, monkeypatch, {LIST_URL: _list(*'abcd')})
    _button(win, 0, 'Új dalok').click()
    assert wait_until(lambda: parked)
    assert parked[0].request.playlist_items == [4] and parked[0].site == 'YouTube' and parked[0].playlist_count == 1


def test_all_the_lists_in_one_step(win, parked, monkeypatch):
    urls = [f'https://www.youtube.com/playlist?list=PL{n}' for n in range(4)]
    for n, url in enumerate(urls):
        _known(win, 'abc', key=f'PL{n}', title=f'{n}. lista', url=url, mode=Mode.VIDEO if n == 1 else Mode.AUDIO)
    _look_answers(win, monkeypatch, {
        urls[0]: _list(*'abcde', key='PL0', url=urls[0], title='0. lista'), urls[1]: _list(*'xabc', key='PL1', url=urls[1], title='1. lista'),
        urls[2]: _list(*'abc', key='PL2', url=urls[2]), urls[3]: OSError('HTTP Error 404: Not Found')})
    win.go(LISTS)
    page = win.lists_page
    page.all_btn.click()
    assert not page.all_btn.isEnabled() and page.told.text().startswith('1 / 4 lista: 3. lista')
    assert not _button(win, 0, 'Keresés…').isEnabled()
    assert wait_until(lambda: not page._waiting)
    assert sorted((t.title, t.request.playlist_items) for t in parked) == [('0. lista (2 új dal)', [4, 5]), ('1. lista (1 új videó)', [1])]
    assert page.told.text().startswith('3 új elem került a sorba 2 listából. Nem sikerült megnézni: 3. lista. ')
    assert page.told.objectName() == 'errorText' and page.all_btn.isEnabled()
    assert win.stack.currentIndex() == LISTS                             # the outcome is to be read here


def test_nothing_new_anywhere(win, parked, monkeypatch):
    for n in '12':
        _known(win, 'abc', key=f'PL{n}', title=n, url=f'https://www.youtube.com/playlist?list=PL{n}')
    _look_answers(win, monkeypatch, {k.request.url: _list(*'abc', key=k.key.split(':')[1]) for k in win.lists.all()})
    win.go(LISTS)
    win.lists_page.all_btn.click()
    assert wait_until(lambda: not win.lists_page._waiting)
    assert win.lists_page.told.text() == 'Nem találtam újat a listákban.' and not parked


def test_who_went_on_to_another_page_stays_there(win, parked, monkeypatch):
    _known(win, 'abc')
    go = []

    def slow(url, **_kw):
        while not go:
            time.sleep(0.01)
        return _list(*'abcd')
    monkeypatch.setattr(win.engine, 'fetch_info', slow)
    win.go(LISTS)
    _button(win, 0, 'Új dalok').click()
    win.go(SETTINGS)
    go.append(1)
    assert wait_until(lambda: parked and not win.lists_page._waiting)
    assert win.stack.currentIndex() == SETTINGS
    win.go(LISTS)
    assert win.lists_page.told.text() == '1 új dal a sorba került: Reggeli futás.'


def test_a_list_that_finishes_while_the_page_is_open_appears(win):
    win.go(LISTS)
    task = Task(DownloadRequest(url=LIST_URL, output_dir='D:', mode=Mode.AUDIO, playlist=True), 'Reggeli futás', status=Status.DONE,
                site='YouTube', files=['D:/Zene/Reggeli futás/01 - a.mp3'], seen=ListSeen('YoutubeTab:PLfutas', 'Reggeli futás', ['a'], []))
    win._task_updated(task)
    assert _rows(win) == [('Reggeli futás', 'YouTube', '1 dal')] and win.lists.all()[0].folder == 'D:/Zene/Reggeli futás'


@pytest.mark.parametrize('font', ['', 'DejaVu Sans'])        # Segoe UI on Windows, and a wide one
def test_the_page_fits_in_the_smallest_window(win, font):
    _known(win, 'abc', mode=Mode.VIDEO, title='Egy igazán hosszú című lejátszási lista, amelynek a neve sehogy sem fér ki')
    win.resize(980, 680)
    win.go(LISTS)
    page = win.lists_page
    if font:
        page.setStyleSheet(f'QPushButton {{ font-family: "{font}" }}')
    settle()
    assert page.table.isColumnHidden(3) and not page.table.horizontalScrollBar().isVisible()
    assert page.table.columnWidth(0) >= 200
    cell = page.table.cellWidget(0, 4)
    new, folder = cell.findChildren(QPushButton)
    assert folder.x() - new.geometry().right() > 8                         # not squeezed together
    for b in (new, folder):
        assert b.sizeHint().width() <= b.width(), b.text()
        assert cell.rect().contains(QRect(b.mapTo(cell, b.rect().topLeft()), b.size())), b.text()
    win.resize(1280, 800)
    settle()
    assert not page.table.isColumnHidden(3)


# ---------------------------------------------------------------- US-58: a file with holes is not simply "Kész"
def _finished(**kw):
    playlist = kw.pop('playlist', False)
    return Task(DownloadRequest(url='https://pelda.hu/x', output_dir='D:', playlist=playlist), 'Közvetítés', status=Status.DONE, percent=100, **kw)


@pytest.mark.parametrize('task, text, style, bar', [
    (_finished(), 'Kész', 'muted', 'done'),
    (_finished(incomplete=[('Közvetítés', 2)]), 'Kész, de hiányos', 'warnText', 'proc'),
    (_finished(playlist=True, skipped=[LeftOut('7. rész', 'Nincs meg.')]), 'Kész, 1 elem kimaradt', 'muted', 'done'),
    (_finished(playlist=True, incomplete=[('9. rész', 1), ('11. rész', 3)]), 'Kész, 2 hiányos', 'warnText', 'proc'),
    (_finished(playlist=True, incomplete=[('9. rész', 1)], skipped=[LeftOut('7. rész', 'Nincs meg.')]), 'Kész, 1 hiányos, 1 kimaradt', 'warnText', 'proc')])
def test_the_row_says_what_is_missing(win, task, text, style, bar):
    win.go(QUEUE)
    win.queue_page.update_task(task)
    row = win.queue_page.widgets[task.id]
    assert row.sub.text().split(' · ')[0] == text and row.sub.objectName() == style and row.bar.property('state') == bar
    tip = row.sub.toolTip()
    assert all(f'{title}: {n} darab hiányzik' in tip for title, n in task.incomplete)
    assert all(str(x) in tip for x in task.skipped)


@pytest.mark.parametrize('name', [key for _, key in THEMES])
def test_the_warning_can_be_read_in_every_theme(name):
    assert name in PALETTES and contrast(palette(name)['warn_text'], palette(name)['panel']) >= 4.5


def test_the_page_numbers_and_the_menu_agree():
    assert sorted(key for _, key in main_window.NAV) == sorted(main_window.PAGES)
