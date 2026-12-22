"""Sprint 10 GUI (offscreen Qt): update banner (US-29), clipboard link (US-30), subtitle choice (US-31),
the new Settings card – built after the approved sketches in sprint10-terv/."""
import json
import os
import shutil
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtGui import QDesktopServices, QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from blokimusic import __version__  # noqa: E402
from blokimusic.core.models import MediaInfo, Mode  # noqa: E402
from blokimusic.core.subtitles import SubtitleLang  # noqa: E402
from blokimusic.core.updates import Release, parse_version  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.pages import subtitle_summary  # noqa: E402
from blokimusic.gui.queue_page import describe_format  # noqa: E402
from blokimusic.gui.theme import THEMES  # noqa: E402

SHOTS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'screens')
ASSET = 'https://github.com/Akosmarozsan/BlokiMusic/releases/download/v9.0.0/BlokiMusic-Setup.exe'
YT = 'https://www.youtube.com/watch?v=aB3xY9kLm2Q'


def newer_version() -> str:
    major, minor, _ = parse_version(__version__)
    return f'{major}.{minor + 1}.0'


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(str(tmp_path / 'settings.json'), str(tmp_path / 'history.json'))
    w.settings.output_dir = str(tmp_path / 'out')
    w.download_page.dest_lbl.setText(w.settings.output_dir)
    w.resize(1280, 860)
    w.show()
    yield w
    w.queue.cancel_all()
    w.queue.wait(20)
    w.hide()


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', staticmethod(lambda url: urls.append(url.toString()) or True))
    return urls


def wait_until(cond, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def shot(w, name):
    os.makedirs(SHOTS, exist_ok=True)
    QApplication.processEvents()
    w.grab().save(os.path.join(SHOTS, name))


def saved(win) -> dict:
    with open(win.settings_path, encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- US-29: update banner

def test_update_banner_shows_a_newer_release_and_opens_the_installer(win, opened):
    bar = win.update_bar
    assert bar.isHidden()
    calls = []
    win.update_fetch = lambda: calls.append(1) or Release(newer_version(), ASSET)
    win.start_update_check()
    assert wait_until(lambda: not bar.isHidden())
    assert calls == [1]
    assert f'Megjelent a BlokiMusic {newer_version()}.' in bar.text.text()
    assert f'Jelenleg: {__version__}.' in bar.text.text()
    assert (bar.download_btn.text(), bar.later_btn.text()) == ('Letöltés', 'Később')
    # sits above the page, at the top of the content area
    assert bar.mapTo(win, bar.rect().topLeft()).y() < win.stack.mapTo(win, win.stack.rect().topLeft()).y()
    shot(win, 's10_frissites_sav.png')
    # what was learnt is saved, so the next start needs no request
    assert saved(win)['latest_version'] == newer_version() and saved(win)['last_update_check'] > 0
    bar.download_btn.click()
    assert opened == [ASSET]
    assert 'böngészőben' in bar.text.text() and bar.download_btn.isHidden()
    assert bar.later_btn.text() == 'Bezárás'
    bar.later_btn.click()
    assert bar.isHidden()


def test_update_banner_later_hides_it_for_this_session(win):
    win.update_fetch = lambda: Release(newer_version(), ASSET)
    win.start_update_check()
    assert wait_until(lambda: not win.update_bar.isHidden())
    win.update_bar.later_btn.click()
    assert win.update_bar.isHidden()


def test_no_banner_when_up_to_date_or_offline(win):
    win.update_fetch = lambda: Release(__version__, ASSET)
    win.start_update_check()
    assert wait_until(lambda: win.settings.last_update_check > 0)
    assert win.update_bar.isHidden()
    win.settings.last_update_check = 0.0
    win.settings.latest_version = ''
    win.update_fetch = lambda: None          # no network: silent, tried again next start
    win.start_update_check()
    wait_until(lambda: False, 0.5)
    assert win.update_bar.isHidden() and win.settings.last_update_check == 0.0


def test_update_check_asks_once_a_day_but_remembers(win):
    win.settings.last_update_check = time.time() - 60
    win.settings.latest_version = newer_version()
    win.settings.latest_setup_url = ASSET
    win.update_fetch = lambda: pytest.fail('asked GitHub twice on the same day')
    win.start_update_check()
    assert not win.update_bar.isHidden()
    assert win.update_bar.release.setup_url == ASSET


def test_update_check_off_in_settings(win):
    win.go(3)
    sp = win.settings_page
    assert sp.updates_chk.isChecked() and sp.clipboard_chk.isChecked()
    win.update_bar.show_release(Release(newer_version(), ASSET), __version__)
    sp.updates_chk.setChecked(False)
    sp.save_btn.click()
    assert win.settings.check_updates is False and saved(win)['check_updates'] is False
    assert win.update_bar.isHidden()
    win.update_fetch = lambda: pytest.fail('checked although switched off')
    win.start_update_check()


# ---------------------------------------------------------------- US-30: link on the clipboard

def test_clipboard_link_is_offered_once_and_pasted_on_click(win, monkeypatch):
    p = win.download_page
    analysed = []
    monkeypatch.setattr(p, 'analyze', lambda: analysed.append(p.url.text()))
    QGuiApplication.clipboard().setText(f'Ezt nézd meg: {YT} nagyon jó')
    win.window_activated()
    assert not p.clip_bar.isHidden()
    assert 'youtube.com/watch?v=aB3xY9kLm2Q' in p.clip_bar.text.text()
    assert p.url.text() == '' and analysed == []           # nothing happens by itself
    bar_y = p.clip_bar.mapTo(p, p.clip_bar.rect().topLeft()).y()
    assert p.url.mapTo(p, p.url.rect().topLeft()).y() < bar_y   # right under the link field
    shot(win, 's10_vagolap.png')
    p.clip_bar.use_btn.click()
    assert p.url.text() == YT and analysed == [YT] and p.clip_bar.isHidden()
    # switching back to the window with the same link on the clipboard: not offered again
    p.url.clear()
    win.window_activated()
    assert p.clip_bar.isHidden()


def test_clipboard_offer_can_be_closed_and_hides_when_pasted_by_hand(win):
    p = win.download_page
    p.check_clipboard('https://vimeo.com/123456')
    assert not p.clip_bar.isHidden()
    p.clip_bar.close_btn.click()
    assert p.clip_bar.isHidden()
    p.check_clipboard('https://soundcloud.com/artist/track')
    assert not p.clip_bar.isHidden()
    p.url.setText('https://soundcloud.com/artist/track')
    assert p.clip_bar.isHidden()


def test_clipboard_ignores_other_links_and_other_pages(win):
    p = win.download_page
    p.check_clipboard('https://docs.google.com/document/d/abc/edit')
    p.check_clipboard('nincs benne link')
    assert p.clip_bar.isHidden()
    QGuiApplication.clipboard().setText('https://vimeo.com/987654')
    win.go(3)
    win.window_activated()                       # on the Settings page: no offer
    assert p.clip_bar.isHidden()


def test_clipboard_offer_can_be_switched_off(win):
    p = win.download_page
    p.check_clipboard('https://vimeo.com/555')
    assert not p.clip_bar.isHidden()
    win.go(3)
    win.settings_page.clipboard_chk.setChecked(False)
    win.settings_page.save_btn.click()
    assert win.settings.clipboard_links is False and saved(win)['clipboard_links'] is False
    assert p.clip_bar.isHidden()
    p.check_clipboard('https://vimeo.com/556')
    assert p.clip_bar.isHidden()


# ---------------------------------------------------------------- US-31: subtitles

LANGS = [SubtitleLang(c) for c in ('hu', 'en', 'de', 'fr', 'es', 'it', 'ja')]


def video(subtitles=None, **kw) -> MediaInfo:
    return MediaInfo(YT, 'Naplemente a Balatonon – drónfelvétel 4K', uploader='Minta Csatorna', duration=252,
                     upload_date='20251014', heights=[2160, 1440, 1080, 720], max_fps=60, site='Youtube',
                     subtitles=LANGS if subtitles is None else subtitles, **kw)


def show(p, info):
    p.url.setText(info.url)
    p._analyzed_url = info.url
    p.set_info(info)
    QApplication.processEvents()


def test_info_card_lists_the_subtitle_languages(win):
    p = win.download_page
    show(p, video())
    assert p.subs_chip.isVisible()
    assert p.subs_chip.text() == 'Felirat: magyar, angol, német, francia +3'
    show(p, video(subtitles=[SubtitleLang('en-orig', auto=True)]))
    assert p.subs_chip.text() == 'Felirat: angol (eredeti) (automatikus)'
    show(p, video(subtitles=[]))
    assert not p.subs_chip.isVisible()
    assert subtitle_summary(LANGS[:2]) == 'Felirat: magyar, angol'


def test_subtitles_are_off_by_default_with_hu_and_en_ready(win):
    p = win.download_page
    show(p, video())
    assert p.sub_mode() == 'off'
    assert [c.text() for c in p.lang_chips] == ['✓ magyar', '✓ angol', 'német', 'francia']
    assert not any(c.isEnabled() for c in p.lang_chips) and not p.more_btn.isEnabled()
    assert p.more_btn.text() == '+3 további'
    req = p.build_request()
    assert (req.embed_subtitles, req.subtitle_file, req.subtitle_langs) == (False, False, [])


@pytest.mark.parametrize('mode, embed, file', [('embed', True, False), ('file', False, True), ('both', True, True)])
def test_subtitle_modes_reach_the_request(win, mode, embed, file):
    p = win.download_page
    show(p, video())
    p.subs_btns[mode].click()
    assert all(c.isEnabled() for c in p.lang_chips)
    req = p.build_request()
    assert (req.embed_subtitles, req.subtitle_file, req.subtitle_langs) == (embed, file, ['hu', 'en'])


def test_languages_from_chips_and_the_more_menu(win):
    p = win.download_page
    show(p, video())
    p.subs_btns['file'].click()
    p.lang_chips[0].click()                        # untick magyar
    assert p.lang_chips[0].text() == 'magyar'
    p.lang_chips[2].click()                        # tick német
    ja = next(a for a in p._extra_actions if a.data() == 'ja')
    ja.setChecked(True)
    assert p.more_btn.text() == '+3 további (1 kijelölve)'
    assert p.build_request().subtitle_langs == ['en', 'de', 'ja']
    for c in p.lang_chips:
        c.setChecked(False)
    ja.setChecked(False)
    req = p.build_request()                         # nothing ticked: no subtitles at all
    assert (req.embed_subtitles, req.subtitle_file, req.subtitle_langs) == (False, False, [])


def test_the_users_languages_are_ticked_and_shown_first(win):
    p = win.download_page
    win.settings.subtitle_langs = ['ja']
    show(p, video())
    assert [c.property('lang') for c in p.lang_chips] == ['hu', 'en', 'de', 'ja']
    assert [c.property('lang') for c in p.lang_chips if c.isChecked()] == ['ja']
    win.settings.subtitle_langs = ['sv']           # not offered: falls back to Hungarian and English
    show(p, video())
    assert [c.property('lang') for c in p.lang_chips if c.isChecked()] == ['hu', 'en']
    show(p, video(subtitles=[SubtitleLang('de'), SubtitleLang('fr')]))
    assert [c.property('lang') for c in p.lang_chips if c.isChecked()] == ['de']   # the first one at least
    assert p.more_btn is None


def test_formats_that_cannot_hold_subtitles(win):
    p = win.download_page
    show(p, video())
    p.subs_btns['embed'].click()
    p.vformat.setCurrentIndex(p.vformat.findData('avi'))
    assert not p.subs_btns['embed'].isEnabled() and not p.subs_btns['both'].isEnabled()
    assert 'nem lehet feliratot ágyazni' in p.subs_btns['embed'].toolTip()
    assert p.sub_mode() == 'file'                  # they wanted subtitles: a separate file still works
    req = p.build_request()
    assert (req.embed_subtitles, req.subtitle_file) == (False, True)
    p.vformat.setCurrentIndex(p.vformat.findData('mkv'))
    assert p.subs_btns['embed'].isEnabled()


def test_no_subtitles_playlists_and_before_analysis(win):
    p = win.download_page
    assert 'elemzés után' in p.subs_hint.text()   # nothing analysed yet
    p.url.setText(YT)
    p.subs_btns['embed'].click()
    req = p.build_request()
    assert (req.embed_subtitles, req.subtitle_langs) == (True, [])   # [] = Hungarian and English, if any
    show(p, video(subtitles=[]))
    assert p.subs_hint.text() == 'Ehhez a videóhoz nincs felirat.' and not p.subs_seg.isEnabled()
    assert p.lang_chips == []
    req = p.build_request()
    assert (req.embed_subtitles, req.subtitle_file) == (False, False)
    show(p, MediaInfo('https://www.youtube.com/playlist?list=x', 'Lista', site='YoutubeTab', is_playlist=True,
                      entry_count=3))
    assert 'Lejátszási listánál' in p.subs_hint.text() and p.subs_seg.isEnabled()
    # the link was changed after analysis: the chips no longer apply
    show(p, video())
    p.subs_btns['file'].click()
    p.url.setText('https://vimeo.com/1')
    assert p.build_request().subtitle_langs == []


def test_audio_mode_has_no_subtitles(win):
    p = win.download_page
    show(p, video())
    p.subs_btns['both'].click()
    p.audio_btn.setChecked(True)
    req = p.build_request()
    assert req.mode is Mode.AUDIO and (req.embed_subtitles, req.subtitle_file) == (False, False)


def test_subtitle_choice_is_remembered(win):
    p = win.download_page
    p.download_requested.disconnect()               # no real download from YouTube in a test
    sent = []
    p.download_requested.connect(lambda req, title: sent.append(req))
    show(p, video())
    p.subs_btns['file'].click()
    p.lang_chips[1].click()                         # only Hungarian
    p.start_download()
    assert (win.settings.embed_subtitles, win.settings.subtitle_file, win.settings.subtitle_langs) == \
        (False, True, ['hu'])
    assert describe_format(sent[0]) == 'MP4 · Legjobb · felirat'
    win.close()                                     # saves the settings
    again = MainWindow(win.settings_path, os.path.join(os.path.dirname(win.settings_path), 'h2.json'))
    try:
        assert again.download_page.sub_mode() == 'file'
        show(again.download_page, video())
        assert [c.property('lang') for c in again.download_page.lang_chips if c.isChecked()] == ['hu']
    finally:
        again.hide()


def test_subtitle_row_wraps_on_a_narrow_window(win):
    p = win.download_page
    show(p, video(subtitles=[SubtitleLang('en-orig', auto=True), SubtitleLang('hu', auto=True)] + LANGS[2:]))
    p.subs_btns['file'].click()
    win.resize(1280, 860)
    QApplication.processEvents()
    seg_y = p.subs_seg.mapTo(p, p.subs_seg.rect().topLeft()).y()
    win.resize(980, 760)
    QApplication.processEvents()
    QApplication.processEvents()
    last = p.more_btn or p.lang_chips[-1]
    right = last.mapTo(p, last.rect().topRight()).x()
    assert right <= p.width()                       # nothing runs off the card
    assert last.mapTo(p, last.rect().topLeft()).y() > p.subs_seg.mapTo(p, p.subs_seg.rect().topLeft()).y()
    assert seg_y > 0


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg missing')
def test_analyse_and_download_subtitles_from_a_local_page(win, media_root, server):
    """The real chain: a page with two <track> subtitles -> chips -> separate .srt files in the queue result."""
    for name, text in (('gui.hu.vtt', 'WEBVTT\n\n00:00.000 --> 00:01.000\nMagyar felirat.\n'),
                       ('gui.en.vtt', 'WEBVTT\n\n00:00.000 --> 00:01.000\nEnglish subtitle.\n')):
        with open(os.path.join(media_root, name), 'w', encoding='utf-8') as f:
            f.write(text)
    with open(os.path.join(media_root, 'gui-feliratos.html'), 'w', encoding='utf-8') as f:
        f.write('<!doctype html><html><head><title>Feliratos GUI-próba</title></head><body><video src="/clip.mp4">'
                '<track kind="subtitles" src="/gui.en.vtt" srclang="en">'
                '<track kind="subtitles" src="/gui.hu.vtt" srclang="hu"></video></body></html>')
    p = win.download_page
    p.url.setText(f'{server}/gui-feliratos.html')
    p.analyze()
    assert wait_until(lambda: p.info is not None, 60)
    assert p.subs_chip.text() == 'Felirat: magyar, angol'
    p.video_btn.setChecked(True)     # the sample page does not say it has video, so the page chose music
    p.subs_btns['both'].click()
    p.lang_chips[1].click()                          # only Hungarian
    p.dl_btn.click()
    assert wait_until(lambda: all(t.finished for t in win.queue.tasks), 120)
    task = win.queue.tasks[-1]
    names = [os.path.basename(f) for f in task.files]
    assert names[0].endswith('.mp4') and [n[-7:] for n in names[1:]] == ['.hu.srt'], names
    assert 'Magyar felirat.' in open(task.files[1], encoding='utf-8').read()


@pytest.mark.parametrize('theme', [key for _, key in THEMES])
def test_screens_in_every_theme(win, theme):
    win.set_theme(theme)
    win.update_bar.show_release(Release(newer_version(), ASSET), __version__)
    win.download_page.check_clipboard(YT)
    shot(win, f's10_{theme}_1.png')
    win.update_bar.hide()
    win.download_page.clip_bar.hide()
    show(win.download_page, video())
    win.download_page.subs_btns['file'].click()
    shot(win, f's10_{theme}_2.png')
    win.go(3)
    shot(win, f's10_{theme}_3.png')
    assert win.update_bar.icon.pixmap() is not None and not win.update_bar.icon.pixmap().isNull()
