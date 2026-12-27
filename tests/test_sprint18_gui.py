"""Sprint 18, GUI: whoever gives a Spotify link is told at once where the sound comes from (US-66, 67), and what
Spotify does not show of a list (US-68)."""
import os
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from fake_spotify import FakeSpotify  # noqa: E402
from test_sprint8_blokimusic import contrast  # noqa: E402
from blokimusic.core.info import parse_info  # noqa: E402
from blokimusic.core.models import Mode, Status  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.gui import pages  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.theme import THEMES, palette  # noqa: E402

ID = '4uLU6hMCjMI75M1A2tKUQC'
SONG_URL = f'https://open.spotify.com/track/{ID}'
LIST_URL = f'https://open.spotify.com/playlist/{ID}'
VIDEO_URL = 'https://www.youtube.com/watch?v=K4DyBUG242c'
FOUND = 'https://www.youtube.com/watch?v=aB3xY9kLm2Q'


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def win(app, tmp_path):
    path = str(tmp_path / 's.json')
    Settings(output_dir=str(tmp_path / 'ki'), setup_done=True, taskbar_tip_shown=True, check_updates=False,
             clipboard_links=False).save(path)
    w = MainWindow(path, str(tmp_path / 'h.json'))
    w.resize(1280, 800)
    w.show()
    yield w
    w.hide()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def wait_until(cond, seconds=30.0):
    end = time.time() + seconds
    while time.time() < end and not cond():
        QApplication.processEvents()
        time.sleep(0.01)
    return cond()


def settle():
    for _ in range(5):
        QApplication.processEvents()


def song(p, **more):
    """The page after the analysis of a Spotify song."""
    p.url.setText(SONG_URL)
    p._analyzed_url = SONG_URL
    p.set_info(parse_info({'id': 'x', 'title': 'Esti vonat', 'artists': ['Minta Előadó'], 'album': 'Első Album',
                           'duration': 214, 'webpage_url': FOUND, 'spotify': {'kind': 'track'},
                           'formats': [{'vcodec': 'none', 'acodec': 'opus', 'abr': 140}]} | more, SONG_URL))
    settle()


def songs(p, missing, shown=3):
    p.url.setText(LIST_URL)
    p._analyzed_url = LIST_URL
    p.set_info(parse_info({'_type': 'playlist', 'id': 'x', 'title': 'Hosszú útra', 'webpage_url': LIST_URL,
                           'playlist_count': shown, 'spotify': {'kind': 'playlist', 'missing': missing},
                           'entries': [{'_type': 'url', 'id': str(i), 'title': f'{i}. dal', 'artists': ['Valaki'],
                                        'duration': 200} for i in range(1, shown + 1)]}, LIST_URL))
    settle()


# ---- the notice: before anything is downloaded -----------------------------------------------------------
@pytest.mark.parametrize('url', [SONG_URL, LIST_URL, SONG_URL + '?si=0123', f'spotify:track:{ID}', f'  {SONG_URL} ',
                                 'https://spotify.link/AbCdEf123'])
def test_a_spotify_link_tells_at_once_where_the_sound_comes_from(win, url):
    p = win.download_page
    assert not p.spotify_bar.isVisible()
    p.url.setText(url)
    assert p.spotify_bar.isVisible()                                   # no analysis, no click was needed
    said = p.spotify_bar.text.text()
    assert 'nem a Spotifyról jön' in said and 'teljesen megegyező felvételt' in said and 'YouTube' in said
    assert 'nem tölt le helyette mást' in said


@pytest.mark.parametrize('url', ['', VIDEO_URL, 'https://soundcloud.com/spotify', 'spotify'])
def test_other_links_get_no_notice(win, url):
    p = win.download_page
    p.url.setText(SONG_URL)
    p.url.setText(url)
    assert not p.spotify_bar.isVisible()


def test_a_pasted_link_gets_it_too(win, monkeypatch):
    p = win.download_page
    monkeypatch.setattr(p, 'analyze', lambda: None)
    QGuiApplication.clipboard().setText(SONG_URL)
    p.paste()
    assert p.spotify_bar.isVisible()


def test_the_notice_stays_while_the_song_is_shown(win):
    p = win.download_page
    song(p)
    assert p.spotify_bar.isVisible() and p.info_card.isVisible()


@pytest.mark.parametrize('width', [980, 1280, 1900])
def test_the_whole_notice_can_be_read(win, width):
    p = win.download_page
    win.resize(width, 800)
    p.url.setText(SONG_URL)
    settle()
    text = p.spotify_bar.text
    assert text.height() >= text.heightForWidth(text.width())
    # the music panel did not fit into the smallest window: the end of every line was beyond its edge
    assert p.spotify_bar.width() <= p.width()


# ---- a song has no picture to choose ---------------------------------------------------------------------
def test_the_sound_is_chosen_without_an_analysis(win):
    p = win.download_page
    assert p.mode() is Mode.VIDEO
    p.url.setText(SONG_URL)
    assert p.mode() is Mode.AUDIO and p.build_request().mode is Mode.AUDIO


# ---- what was found --------------------------------------------------------------------------------------
def test_the_found_recording_can_be_opened(win, monkeypatch):
    opened = []
    monkeypatch.setattr(pages.QDesktopServices, 'openUrl', lambda url: opened.append(url.toString()))
    p = win.download_page
    song(p)
    assert p.source_lbl.text() == 'Megegyező felvétel a YouTube-ról.' and p.source_lbl.isVisible()
    assert p.source_btn.isVisible() and p.source_btn.text() == 'A megtalált felvétel megnyitása'
    p.source_btn.click()
    assert opened == [FOUND]
    assert p.site_chip.text() == 'Spotify' and p.best_chip.text() == 'Csak hang'


def test_a_list_tells_how_many_songs_are_not_shown(win):
    p = win.download_page
    songs(p, missing=130)
    assert p.source_lbl.text() == 'A Spotify ebből a listából csak 3 dalt mutat meg, a többi 130 kimarad.'
    assert p.source_lbl.isVisible() and not p.source_btn.isVisible()
    songs(p, missing=0)
    assert not p.source_lbl.isVisible()                                # everything is there: nothing to say


def test_nothing_of_it_stays_for_the_next_link(win):
    p = win.download_page
    song(p)
    p.url.setText(VIDEO_URL)
    p._analyzed_url = VIDEO_URL
    p.set_info(parse_info({'id': 'y', 'title': 'Videó', 'extractor_key': 'Youtube', 'webpage_url': VIDEO_URL,
                           'formats': [{'vcodec': 'avc1', 'acodec': 'mp4a', 'height': 1080}]}, VIDEO_URL))
    settle()
    assert not any(w.isVisible() for w in (p.spotify_bar, p.source_lbl, p.source_btn))


# ---- all of it together ----------------------------------------------------------------------------------
@pytest.fixture
def net(media_root, tmp_path, monkeypatch):
    fake = FakeSpotify(tmp_path / 'www', media_root, monkeypatch)
    yield fake
    fake.close()


def test_from_the_link_to_the_file(win, net, tmp_path):
    p = win.download_page
    p.url.setText(net.song('Esti vonat', 'Minta Előadó'))
    p.analyze()
    assert wait_until(lambda: p.info is not None), p.status.text()
    assert p.source_lbl.isVisible() and p.tag_edits['title'].text() == 'Esti vonat'
    p.start_download()
    assert wait_until(lambda: win.history.items), [t.error for t in win.queue.tasks]
    assert win.queue.tasks[0].status is Status.DONE
    assert [os.path.basename(f) for f in win.history.items[0]['files']] == ['Esti vonat.mp3']


def test_no_wrong_song_and_the_reason_is_said(win, net):
    p = win.download_page
    p.url.setText(net.song('Esti vonat', 'Minta Előadó', youtube=False))
    p.analyze()
    assert wait_until(lambda: p.status.text() not in ('', 'Elemzés…'))
    assert 'nem találtunk biztosan ugyanolyan felvételt' in p.status.text()
    assert p.info is None and not p.info_card.isVisible() and p.spotify_bar.isVisible()


# ---- the three themes ------------------------------------------------------------------------------------
@pytest.mark.parametrize('name', THEMES)
def test_the_link_can_be_read_in_every_theme(name):
    c = palette(name)
    assert contrast(c['accent_line'], c['panel']) >= 4.5
