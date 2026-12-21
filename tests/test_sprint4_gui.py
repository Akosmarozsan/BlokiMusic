"""GUI (offscreen Qt): pages build, controls follow the designs, a full analyse -> download -> history flow."""
import os
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication  # noqa: E402

from blokimusic.core.models import MediaInfo, Mode, Status  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402

SHOTS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'screens')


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
    w.close()


def wait_until(cond, timeout=60):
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


def test_navigation_and_pages(win):
    for i in range(4):
        win.nav_buttons[i].click()
        assert win.stack.currentIndex() == i and win.nav_buttons[i].isChecked()


def test_mode_switch_formats_and_bitrate(win):
    p = win.download_page
    p.video_btn.setChecked(True)
    assert p.panels.currentIndex() == 0
    assert [p.vformat.itemData(i) for i in range(p.vformat.count())] == ['mp4', 'mkv', 'webm', 'mov', 'avi']
    p.audio_btn.setChecked(True)
    assert p.panels.currentIndex() == 1
    assert [p.aformat.itemData(i) for i in range(p.aformat.count())] == ['mp3', 'm4a', 'flac', 'opus', 'ogg', 'wav']
    p.aformat.setCurrentIndex(p.aformat.findData('flac'))
    assert not p.bitrate.isEnabled()
    p.aformat.setCurrentIndex(p.aformat.findData('mp3'))
    assert p.bitrate.isEnabled()
    p.vformat.setCurrentIndex(p.vformat.findData('avi'))
    assert not p.subs_btns['embed'].isEnabled() and p.subs_btns['file'].isEnabled()


def test_set_info_fills_quality_and_playlist(win):
    p = win.download_page
    p.set_info(MediaInfo('u', 'Videó', uploader='Csatorna', heights=[1080, 720, 360], max_fps=60,
                         site='Youtube', duration=252, upload_date='20240105'))
    assert [p.quality.itemData(i) for i in range(p.quality.count())] == [None, 720, 480, 360]
    assert p.best_chip.text() == 'Legjobb elérhető: 1080p · 60 fps'
    assert 'Csatorna' in p.sub_lbl.text() and '4:12' in p.sub_lbl.text()
    assert not p.playlist_chk.isChecked()
    p.set_info(MediaInfo('u', 'Lista', site='YoutubeTab', is_playlist=True, entry_count=12))
    assert p.playlist_chk.isChecked() and '12 elem' in p.playlist_chk.text()
    assert 'Lejátszási lista · 12 elem' == p.best_chip.text()
    p.playlist_chk.setChecked(False)                      # user can still take only one item
    assert p.build_request().playlist is False


def test_build_request_uses_controls(win):
    p = win.download_page
    p.url.setText('https://example.com/x')
    p.audio_btn.setChecked(True)
    p.aformat.setCurrentIndex(p.aformat.findData('m4a'))
    p.bitrate.setCurrentIndex(p.bitrate.findData(192))
    p.tag_edits['artist'].setText('Kézi Előadó')
    p.tag_edits['track'].setText('5')
    r = p.build_request()
    assert (r.mode, r.audio_format, r.audio_bitrate) == (Mode.AUDIO, 'm4a', 192)
    assert r.tag_overrides == {'artist': 'Kézi Előadó', 'track': '5'}
    p.playlist_chk.setChecked(True)
    assert 'artist' not in p.build_request().tag_overrides   # per-song fields not forced on a whole list


def test_full_flow_playlist_audio(win, server, media_root):
    page = os.path.join(media_root, 'gui_album.html')
    with open(page, 'w', encoding='utf-8') as f:
        f.write(f'<!doctype html><html><head><title>GUI Album</title>'
                f'<meta property="og:image" content="{server}/cover.jpg"></head><body>'
                f'<video src="/song.m4a"></video><video src="/clip.mp4"></video></body></html>')
    p = win.download_page
    p.url.setText(f'{server}/gui_album.html')
    p.analyze()
    assert wait_until(lambda: p.info is not None, 60), p.status.text()
    assert p.info.is_playlist and p.playlist_chk.isChecked()
    p.audio_btn.setChecked(True)
    p.aformat.setCurrentIndex(p.aformat.findData('mp3'))
    shot(win, '2_letoltes_zene.png')
    p.dl_btn.click()
    assert win.stack.currentIndex() == 1                     # jumps to the queue
    task = win.queue.tasks[-1]
    assert wait_until(lambda: task.finished, 120)
    assert task.status is Status.DONE, task.error
    assert len(task.files) == 2
    assert wait_until(lambda: win.queue_page.table.rowCount() == 1)
    assert '2/2' in win.queue_page.table.cellWidget(0, 0).findChildren(type(p.title_lbl))[0].text()
    shot(win, '3_sor.png')
    assert win.history.items and win.history.items[0]['title'] == 'GUI Album'
    win.go(2)
    assert win.history_page.table.rowCount() == 1
    shot(win, '4_elozmenyek.png')


def test_video_flow_and_error_row(win, server):
    p = win.download_page
    p.url.setText(f'{server}/hls/master.m3u8')
    p.analyze()
    assert wait_until(lambda: p.info is not None, 60)
    assert [p.quality.itemData(i) for i in range(p.quality.count())] == [None, 480, 360]
    p.video_btn.setChecked(True)
    QApplication.processEvents()
    # the video controls must sit right under the mode switch, not pushed down by the audio page
    assert p.vformat.isVisible() and p.vformat.mapTo(p, p.vformat.rect().topLeft()).y() < \
        p.video_btn.mapTo(p, p.video_btn.rect().topLeft()).y() + 140
    assert p.playlist_chk.mapTo(p, p.playlist_chk.rect().topLeft()).y() < \
        p.subs_seg.mapTo(p, p.subs_seg.rect().topLeft()).y() + 130
    shot(win, '1_letoltes_video.png')
    p.quality.setCurrentIndex(p.quality.findData(360))
    p.dl_btn.click()
    p.url.setText(f'{server}/nincs-ilyen.mp4')      # changed after analysis: must not reuse the old title
    p.dl_btn.click()
    assert wait_until(lambda: all(t.finished for t in win.queue.tasks), 120)
    ok, bad = win.queue.tasks
    assert ok.status is Status.DONE and bad.status is Status.ERROR
    assert ok.title == 'master' and bad.title.endswith('nincs-ilyen.mp4')
    sub = win.queue_page.table.cellWidget(1, 0).findChildren(type(p.title_lbl))[1]
    assert sub.text().startswith('Hiba:') and bad.error in sub.text()
    shot(win, '3b_sor_hibaval.png')


def test_settings_save_persist_and_parallel(win, tmp_path):
    sp = win.settings_page
    sp.parallel.setCurrentIndex(sp.parallel.findData(5))
    sp.cookies.setCurrentIndex(sp.cookies.findData('firefox'))
    sp.theme.setCurrentIndex(sp.theme.findData('light'))
    win.go(3)
    sp.save_btn.click()
    assert win.queue.max_parallel == 5
    from blokimusic.core.settings import Settings
    s = Settings.load(str(tmp_path / 'settings.json'))
    assert s.max_parallel == 5 and s.cookies_browser == 'firefox' and s.theme == 'light'
    shot(win, '5_beallitasok_vilagos.png')
    sp.theme.setCurrentIndex(sp.theme.findData('dark'))
    sp.save_btn.click()
    shot(win, '5_beallitasok.png')
