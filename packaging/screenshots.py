"""Screenshots of the real program for the README and the download page.

    QT_QPA_PLATFORM=offscreen python packaging/screenshots.py

Builds the actual MainWindow and setup wizard off-screen with sample data (no network, no
download) and writes:

  docs/screenshots/  letoltes-video.png, letoltes-zene.png, sor.png, listak.png, beallito-varazslo.png (dark theme)
                     tema-vilagos.png, tema-oled.png, beallitasok.png (the three themes, Settings > Téma)
  docs/assets/       app.webp (1280 wide), app-800.webp  (the download page's picture),
                     app-en.webp, app-en-800.webp  (the same in English, for docs/en/)
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from blokimusic.core import ffmpeg_setup as fs, lang  # noqa: E402
from blokimusic.core.checks import Check, Level  # noqa: E402
from blokimusic.core.info import parse_info  # noqa: E402
from blokimusic.core.models import AudioSource, DownloadRequest, ListSeen, MediaInfo, Mode, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.settings import Settings  # noqa: E402
from blokimusic.core.subtitles import SubtitleLang  # noqa: E402
from blokimusic.gui.main_window import MainWindow  # noqa: E402
from blokimusic.gui.setup_dialog import SetupDialog  # noqa: E402
from blokimusic.gui.theme import qss  # noqa: E402

SHOTS = os.path.join(ROOT, 'docs', 'screenshots')
ASSETS = os.path.join(ROOT, 'docs', 'assets')
OUT_DIR = 'C:\\Users\\Felhasznalo\\Downloads\\BlokiMusic'   # how it looks on Windows


def _png(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return buf.getvalue()


def sunset_thumb() -> bytes:
    """A made-up video still: sunset over a lake, in the BlokiMusic colours."""
    w, h = 960, 540
    im = Image.new('RGB', (w, h), '#17222D')
    d = ImageDraw.Draw(im)
    for i in range(h // 2):                       # sky: steel blue to warm haze
        t = i / (h / 2)
        d.line([(0, i), (w, i)], fill=(int(40 + 150 * t), int(60 + 90 * t), int(90 + 40 * t)))
    d.ellipse([w * 0.56, h * 0.26, w * 0.56 + 170, h * 0.26 + 170], fill='#F5A524')
    d.rectangle([0, h // 2, w, h], fill='#2B4256')
    for k, y in enumerate(range(h // 2 + 18, h, 26)):   # water: soft stripes, the sun's reflection
        d.line([(0, y), (w, y)], fill='#80A2BC' if k % 2 else '#3A5870', width=6)
        d.line([(w * 0.56 + 20 + k * 3, y), (w * 0.56 + 150 - k * 3, y)], fill='#F5B341', width=6)
    d.polygon([(0, h // 2), (180, h * 0.38), (330, h // 2)], fill='#1D2C3A')
    return _png(im.resize((480, 270), Image.LANCZOS))


def cover_art() -> bytes:
    """A made-up album cover: equalizer blocks, like the BlokiMusic icon."""
    s = 1000
    im = Image.new('RGB', (s, s), '#101A24')
    d = ImageDraw.Draw(im)
    heights = [380, 600, 460, 760, 520, 300]
    colours = ['#3A5870', '#80A2BC', '#56788F', '#9DBAD0', '#6A8EAA', '#F5A524']
    x = 150
    for hgt, col in zip(heights, colours):
        d.rounded_rectangle([x, s - 120 - hgt, x + 90, s - 120], radius=26, fill=col)
        x += 120
    return _png(im.resize((600, 600), Image.LANCZOS))


def wait(app: QApplication, seconds: float = 0.3) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def grab(app: QApplication, widget, name: str, w: int, h: int) -> str:
    widget.resize(w, h)
    wait(app)
    path = os.path.join(SHOTS, name)
    widget.grab().save(path)
    return path


def show_video(win: MainWindow, title: str, channel: str) -> None:
    """The download page with an analysed video, 1080p and a separate subtitle file chosen."""
    page = win.download_page
    page.url.setText('https://www.youtube.com/watch?v=aB3xY9kLm2Q')
    page.set_info(MediaInfo(url=page.url.text(), title=title, uploader=channel, upload_date='20251014', duration=252, site='Youtube',
                            heights=[2160, 1440, 1080, 720, 480, 360], max_fps=60,
                            subtitles=[SubtitleLang(c) for c in ('hu', 'en', 'de', 'fr', 'es', 'it')]),
                  sunset_thumb())
    page.video_btn.setChecked(True)
    page.subs_btns['file'].setChecked(True)      # subtitles as .srt next to the video (Sprint 10)
    page.quality.setCurrentIndex(page.quality.findData(1080))
    win.go(0)


def page_picture(shot: str, name: str) -> None:
    """The download page's picture, in two sizes."""
    im = Image.open(shot).convert('RGB')
    im.save(os.path.join(ASSETS, f'{name}.webp'), 'WEBP', quality=82, method=6)
    im.resize((800, round(im.height * 800 / im.width)), Image.LANCZOS).save(
        os.path.join(ASSETS, f'{name}-800.webp'), 'WEBP', quality=82, method=6)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    tmp = tempfile.mkdtemp()
    settings_path = os.path.join(tmp, 's.json')
    # no clipboard offer: the pictures must not depend on what happens to be on the clipboard
    Settings(output_dir=OUT_DIR, language='hu', setup_done=True, taskbar_tip_shown=True, clipboard_links=False).save(settings_path)
    win = MainWindow(settings_path, os.path.join(tmp, 'h.json'))
    win.banner.hide()                     # FFmpeg is found on a real machine after setup
    win.engine_info.setText('yt-dlp 2026.12.12\nFFmpeg: rendben')
    win.show()
    os.makedirs(SHOTS, exist_ok=True)
    page = win.download_page

    # --- download, video
    show_video(win, 'Naplemente a Balatonon – drónfelvétel 4K', 'Minta Csatorna')
    page_picture(grab(app, win, 'letoltes-video.png', 1280, 820), 'app')
    for theme, name in (('light', 'tema-vilagos.png'), ('oled', 'tema-oled.png')):
        win.set_theme(theme)
        grab(app, win, name, 1280, 820)
    win.set_theme('dark')
    win.go(3)
    combo = win.settings_page.theme           # as a user would: pick it in Settings > Téma
    combo.setCurrentIndex(combo.findData('oled'))
    assert win.settings.theme == 'oled'
    grab(app, win, 'beallitasok.png', 1280, 820)
    win.set_theme('dark')

    # --- download, music
    win.go(0)
    song = 'https://soundcloud.com/minta-eloado/esti-vonat'
    page.url.setText(song)
    page.set_info(parse_info({'title': 'Minta Előadó - Esti vonat', 'uploader': 'Minta Előadó', 'genre': 'Elektronikus',
                              'upload_date': '20240305', 'duration': 214, 'extractor_key': 'Soundcloud', 'webpage_url': song,
                              'formats': [{'vcodec': 'none', 'acodec': 'mp4a.40.2', 'abr': 160}]}, song), cover_art())
    grab(app, win, 'letoltes-zene.png', 1280, 940)

    # --- queue
    def task(url, title, mode=Mode.VIDEO, **kw):
        req = DownloadRequest(url=url, output_dir=OUT_DIR, mode=mode, **{k: v for k, v in kw.items()
                                                                          if k in DownloadRequest.__dataclass_fields__})
        t = Task(req, title)
        for k, v in kw.items():
            if k in Task.__dataclass_fields__:
                setattr(t, k, v)
        return t

    tasks = [
        task('https://www.youtube.com/watch?v=aB3xY9kLm2Q', 'Naplemente a Balatonon – drónfelvétel 4K',
             max_height=1080, status=Status.DOWNLOADING, percent=62, speed=8 * 1048576, eta=41),
        task('https://soundcloud.com/minta-eloado/sets/elso-album', 'Minta Előadó – Első Album', Mode.AUDIO,
             audio_format='flac', playlist=True, status=Status.DOWNLOADING, percent=35, speed=3 * 1048576, eta=95,
             playlist_index=12, playlist_count=12, playlist_done=4, playlist_active=6),
        task('https://vimeo.com/987654321', 'Interjú – teljes felvétel', max_height=720, status=Status.PAUSED, percent=27),
        task('https://www.youtube.com/watch?v=Kk17', 'Podcast – 43. rész', Mode.AUDIO, status=Status.QUEUED,
             source=AudioSource('opus', 133)),
        task('https://vimeo.com/123456789', 'Koncertfelvétel – teljes előadás', video_format='mkv',
             status=Status.PROCESSING, percent=100),
        task('https://www.youtube.com/watch?v=Pd42xQ', 'Podcast – 42. rész', Mode.AUDIO, audio_format='mp3',
             status=Status.DONE, percent=100, source=AudioSource('opus', 133), kbps=[320]),
        task('https://pelda.hu/nem-letezo', 'https://pelda.hu/nem-letezo', status=Status.ERROR,
             error='A tartalom nem található (404). Nézd meg, jó-e a link.', detail='HTTP Error 404: Not Found'),
    ]
    for t in tasks:
        win.queue_page.update_task(t)
    win.go(1)
    grab(app, win, 'sor.png', 1280, 680)

    # --- downloaded playlists
    for title, site, mode, count in (('Csendes esték', 'SoundCloud', Mode.AUDIO, 24), ('Főzőiskola, 3. évad', 'YouTube', Mode.VIDEO, 9),
                                     ('Vezetéshez', 'Spotify', Mode.AUDIO, 71), ('Reggeli futás', 'YouTube', Mode.AUDIO, 38)):
        win.lists.remember(ListSeen(title, title, [str(n) for n in range(count)], []),
                           DownloadRequest(url='https://pelda.hu/lista', output_dir=OUT_DIR, mode=mode), site, OUT_DIR)
    win.go(4)
    grab(app, win, 'listak.png', 1280, 520)
    win.hide()

    # --- first start wizard
    checks = [
        Check('engine', 'Letöltőmotor', Level.OK, 'yt-dlp 2026.12.12'),
        Check('ffmpeg', 'FFmpeg', Level.ERROR, 'Nem található – videó összefűzéshez és konvertáláshoz kell'),
        Check('ffprobe', 'FFprobe', Level.ERROR, 'Nem található – az FFmpeg csomaggal együtt érkezik'),
        Check('folder', 'Letöltési mappa', Level.OK, f'{OUT_DIR} – írható'),
        Check('network', 'Internetkapcsolat', Level.OK, 'GitHub elérhető'),
    ]
    app.setStyleSheet(qss('dark'))
    dlg = SetupDialog(OUT_DIR, checker=lambda _out: checks, asset=fs.asset_for('Windows', 'AMD64'))
    dlg.show()
    end = time.time() + 10
    while not (dlg.checks and dlg.recheck_btn.isEnabled()) and time.time() < end:
        wait(app, 0.1)
    grab(app, dlg, 'beallito-varazslo.png', 720, 680)
    dlg.hide()

    # --- the English download page's picture
    lang.use('en')
    Settings(output_dir=OUT_DIR.replace('Felhasznalo', 'User'), language='en', setup_done=True, taskbar_tip_shown=True,
             clipboard_links=False).save(settings_path)
    win = MainWindow(settings_path, os.path.join(tmp, 'h.json'))
    win.banner.hide()
    win.engine_info.setText('yt-dlp 2026.12.12\nFFmpeg: OK')
    win.show()
    show_video(win, 'Sunset over Lake Balaton – 4K drone footage', 'Sample Channel')
    page_picture(grab(app, win, os.path.join(tmp, 'app-en.png'), 1280, 820), 'app-en')
    win.hide()
    print('kész:', ', '.join(sorted(os.listdir(SHOTS))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
