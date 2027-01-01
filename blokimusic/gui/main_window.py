"""Main window: sidebar navigation, FFmpeg and update banners, the four pages and the queue wiring."""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QEvent, QSize, Qt, QThreadPool, QTimer
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__
from ..core.engine import Engine
from ..core.models import Status
from ..core.queue import DownloadQueue, Task
from ..core.saved_queue import SavedQueue
from ..core.lists import KnownList, KnownLists
from ..core.playlist import list_key
from ..core.settings import History, Settings
from ..core import links, motor
from ..core.lang import tr
from ..core.system import find_ffmpeg, has_ffprobe, store_app, ytdlp_version
from ..core.updates import check_due, check_for_update, fetch_latest
from .pages import DownloadPage, HistoryPage, QueuePage, SettingsPage
from .lists_page import ListsPage
from .convert_page import ConvertPage
from .queue_page import format_texts
from .icons import ICON_SIZE, app_icon, nav_icon
from .notices import ResumeBar, UpdateBar
from .setup_dialog import SetupDialog
from .theme import palette, qss
from .tip_dialog import TaskbarTipDialog
from .workers import Job, ProgressBridge, QueueBridge


PAGES = ('download', 'queue', 'history', 'settings', 'lists', 'convert')     # by their number: go(2) is the history
NAV = (('Letöltés', 'download'), ('Sor', 'queue'), ('Listák', 'lists'), ('Konverter', 'convert'),
       ('Előzmények', 'history'), ('Beállítások', 'settings'))                                 # from top to bottom


class MainWindow(QMainWindow):
    def __init__(self, settings_path: str | None = None, history_path: str | None = None,
                 engine: Engine | None = None):
        super().__init__()
        self.settings_path = settings_path
        self.settings = Settings.load(settings_path)
        self.history = History(history_path)
        self.lists = KnownLists(os.path.join(os.path.dirname(history_path), 'lists.json') if history_path else None)
        self.engine = engine or Engine()
        self.pool = QThreadPool.globalInstance()
        self.bridge = QueueBridge()
        self.bridge.task_updated.connect(self._task_updated, Qt.QueuedConnection)
        self.saved = SavedQueue(os.path.join(os.path.dirname(settings_path), 'queue.json') if settings_path else None)
        self.queue = DownloadQueue(self.engine, self.settings.max_parallel, self.bridge,
                                   self.settings.list_parallel, self.saved.changed, self.settings.auto_parallel)
        self._recorded: set[int] = set()
        self._jobs: list[Job] = []
        self._left: list[Task] = []     # the unfinished downloads of the last time that the bar offers
        self.setup_installer = None     # tests inject a local-server installer here
        self.update_fetch = fetch_latest  # tests inject a fake GitHub answer here
        self.setup_checker = None
        self.setup_dialog = None
        self.restart_wanted = False       # main() starts the program again when the window is closed
        self._stop_update = threading.Event()

        self.tip_dialog = None
        self.setWindowTitle(f'BlokiMusic {__version__}')
        self.setWindowIcon(app_icon())
        self.resize(1280, 860)
        self.setMinimumSize(980, 680)

        root = QWidget()
        root.setObjectName('root')
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._sidebar())

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.banner = self._banner()
        right.addWidget(self.banner)
        self.update_bar = UpdateBar()
        right.addWidget(self.update_bar)
        self.resume_bar = ResumeBar()
        self.resume_bar.accepted.connect(self._resume_left)
        self.resume_bar.dismissed.connect(lambda: self._offer([]))
        right.addWidget(self.resume_bar)
        self.stack = QStackedWidget()
        self.download_page = DownloadPage(self.settings, self.engine, self.pool, self.lists)
        self.queue_page = QueuePage()
        self.history_page = HistoryPage(self.history)
        self.settings_page = SettingsPage(self.settings)
        self.lists_page = ListsPage(self.lists, self.settings, self.engine, self.pool, self._list_in_queue)
        self.convert_page = ConvertPage(self.settings, self.history, self.engine, self.pool)
        for p in (self.download_page, self.queue_page, self.history_page, self.settings_page, self.lists_page, self.convert_page):
            self.stack.addWidget(p)
        right.addWidget(self.stack, 1)
        h.addLayout(right, 1)
        self.setCentralWidget(root)

        self.download_page.download_requested.connect(self._enqueue)
        self.queue_page.cancel_requested.connect(self.queue.cancel)
        self.queue_page.retry_requested.connect(self.queue.retry)
        self.queue_page.left_out_wanted.connect(self.queue.fetch_left_out)
        self.queue_page.pause_requested.connect(self.queue.pause)
        self.queue_page.resume_requested.connect(self.queue.resume)
        self.queue_page.pause_all_requested.connect(self.queue.pause_all)
        self.queue_page.resume_all_requested.connect(self.queue.resume_all)
        self.queue_page.move_requested.connect(self._move_task)
        self.queue_page.clear_requested.connect(self._clear_finished)
        self.lists_page.found.connect(self.queue.add)
        self.lists_page.queue_wanted.connect(lambda: self.go(1))
        self.settings_page.saved.connect(self._settings_saved)
        self.settings_page.theme_changed.connect(self.set_theme)
        self.settings_page.language_changed.connect(self.set_language)
        self.settings_page.update_requested.connect(self._update_engine)
        self.settings_page.restart_requested.connect(self.restart)
        self.engine_bridge = ProgressBridge()
        self.engine_bridge.told.connect(self.settings_page.engine_told, Qt.QueuedConnection)
        self.settings_page.check_requested.connect(lambda: self.run_setup())
        self._refresh_engine_info()
        if motor.state().problem:
            self.settings_page.engine_told(motor.state().problem, 'warnText')
        self.apply_theme()
        self.go(0)
        self._saved_timer = QTimer(self, interval=1000)
        self._saved_timer.timeout.connect(self._open_saved)
        self._saved_timer.start()
        self._open_saved()
        # the list of sites behind the clipboard check is built once, off the GUI thread
        self._start(Job(links.warm_up))

    # ---- layout pieces
    def _sidebar(self) -> QWidget:
        side = QFrame()
        side.setObjectName('sidebar')
        side.setFixedWidth(232)
        v = QVBoxLayout(side)
        v.setContentsMargins(16, 24, 16, 16)
        v.setSpacing(6)
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(8, 0, 0, 18)
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(QSize(32, 32)))   # an exact icon size: crisp mosaic
        self.brand = QLabel('BlokiMusic')
        self.brand.setObjectName('brand')
        self.brand.setAccessibleName('BlokiMusic')
        brand_row.addWidget(logo)
        brand_row.addWidget(self.brand)
        brand_row.addStretch(1)
        v.addLayout(brand_row)
        self.nav_group = QButtonGroup(self)
        buttons: dict[str, QPushButton] = {}
        c = palette(self.settings.theme)
        for text, key in NAV:
            b = QPushButton(tr(text))
            b.setObjectName('nav')
            b.setIcon(nav_icon(key, c['nav'], c['accent_line']))
            b.setIconSize(ICON_SIZE)
            b.setProperty('iconKey', key)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.nav_group.addButton(b)
            v.addWidget(b)
            buttons[key] = b
        self.nav_buttons = [buttons[key] for key in PAGES]
        for i, b in enumerate(self.nav_buttons):
            b.clicked.connect(lambda _=False, idx=i: self.go(idx))
        v.addStretch(1)
        self.engine_info = QLabel('')
        self.engine_info.setObjectName('engineInfo')
        self.engine_info.setContentsMargins(8, 0, 0, 0)
        v.addWidget(self.engine_info)
        return side

    def _banner(self) -> QWidget:
        wrap = QWidget()
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(40, 20, 40, 0)
        f = QFrame()
        f.setObjectName('banner')
        fl = QHBoxLayout(f)
        fl.setContentsMargins(16, 12, 16, 12)
        t = QLabel(tr('⚠  Az FFmpeg nem található – nélküle nem lehet videót és hangot összefűzni vagy konvertálni.'))
        t.setObjectName('bannerText')
        t.setWordWrap(True)
        fl.addWidget(t, 1)
        self.banner_btn = QPushButton(tr('Telepítés most'))
        self.banner_btn.setObjectName('small')
        self.banner_btn.clicked.connect(lambda: self.run_setup())
        fl.addWidget(self.banner_btn)
        lay.addWidget(f)
        wrap.setVisible(not self.ffmpeg_ok())
        return wrap

    def ffmpeg_ok(self) -> bool:
        return bool(self.engine.ffmpeg_dir and has_ffprobe(self.engine.ffmpeg_dir))

    def _refresh_ffmpeg(self, *_):
        self.engine.ffmpeg_dir = find_ffmpeg()
        self.banner.setVisible(not self.ffmpeg_ok())
        self._refresh_engine_info()

    def run_setup(self) -> int:
        """Opens the setup wizard (first start, banner button, Settings > Rendszerellenőrzés)."""
        kw = {}
        if self.setup_installer is not None:
            kw['installer'] = self.setup_installer
        if self.setup_checker is not None:
            kw['checker'] = self.setup_checker
        dlg = SetupDialog(self.settings.output_dir, self, **kw)
        dlg.ffmpeg_installed.connect(self._refresh_ffmpeg)
        self.setup_dialog = dlg
        result = dlg.exec()
        self.settings.setup_done = True   # also when skipped: the banner keeps reminding
        self.settings.save(self.settings_path)
        self._refresh_ffmpeg()
        self.setup_dialog = None
        return result

    # ---- behaviour
    def go(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.nav_buttons[index].setChecked(True)
        self.resume_bar.show_on(index != 1)
        if index == 2:
            self.history.reload()                # another window may have written it
            self.history_page.refresh()
        if index == 4:
            self.lists_page.refresh()
        if index == 5:
            self.convert_page.refresh()
        if index == 0 and self.isActiveWindow():
            self.download_page.check_clipboard()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.window_activated()

    def window_activated(self) -> None:
        """Switching to the window: offer a link from the clipboard (US-30) when the download page is open."""
        if self.stack.currentIndex() == 0:
            self.download_page.check_clipboard()

    def _start(self, job: Job) -> None:
        self._jobs = [j for j in self._jobs if j is not job][-20:] + [job]
        self.pool.start(job)

    # ---- update check (US-29)
    def start_update_check(self) -> None:
        """Called once after start: asks GitHub at most once a day, off the GUI thread; silent on errors."""
        if not self.settings.check_updates or store_app():
            return
        if not check_due(self.settings.last_update_check, time.time()):
            self._update_fetched(None)      # no request today: what was learnt earlier is enough
            return
        job = Job(self.update_fetch)
        job.signals.done.connect(self._update_fetched)
        job.signals.failed.connect(lambda _msg, _detail: self._update_fetched(None))
        self._start(job)

    def _update_fetched(self, release) -> None:
        newer = check_for_update(self.settings, __version__, fetch=lambda: release)
        self.settings.save(self.settings_path)
        if newer is not None and self.settings.check_updates:
            self.update_bar.show_release(newer, __version__)

    def apply_theme(self) -> None:
        app = QApplication.instance()
        if app:
            app.setStyleSheet(qss(self.settings.theme))
        c = palette(self.settings.theme)
        # the wordmark as on the icon and the download page: "Music" in the BlokiMusic colour
        self.brand.setText(f'Bloki<span style="color:{c["accent_line"]}">Music</span>')
        for b in getattr(self, 'nav_buttons', []):
            b.setIcon(nav_icon(b.property('iconKey'), c['nav'], c['accent_line']))
        self.update_bar.set_colors(c['accent_line'], c['muted'])
        self.resume_bar.set_colors(c['accent_line'], c['muted'])
        self.download_page.clip_bar.set_colors(c['accent_line'], c['text'])

    def set_theme(self, theme: str) -> None:
        """Switch the look at once (Settings > Téma) and remember it, no Mentés needed."""
        if theme == self.settings.theme:
            return
        self.settings.theme = theme
        self.settings.save(self.settings_path)
        combo = self.settings_page.theme
        i = combo.findData(theme)
        if i >= 0 and i != combo.currentIndex():
            combo.blockSignals(True)      # keep the list in step when the theme is set from code
            combo.setCurrentIndex(i)
            combo.blockSignals(False)
        self.apply_theme()

    def set_language(self, language: str) -> None:
        """Remembers it at once, like the theme; main() uses it at the next start (Beállítások > Nyelv, US-59)."""
        self.settings.language = language
        self.settings.save(self.settings_path)

    def first_start(self, is_windows: bool | None = None) -> None:
        """Wizard on the very first start, then (Windows only, once) the taskbar tip."""
        if not self.settings.setup_done:
            self.run_setup()
        if is_windows is None:
            is_windows = os.name == 'nt'
        if is_windows and not self.settings.taskbar_tip_shown:
            self.tip_dialog = TaskbarTipDialog(self)
            self.tip_dialog.exec()
            self.settings.taskbar_tip_shown = True
            self.settings.save(self.settings_path)
            self.tip_dialog = None

    def _refresh_engine_info(self) -> None:
        there = bool(self.engine.ffmpeg_dir)
        self.engine_info.setText(f'yt-dlp {ytdlp_version()}\n' + tr('FFmpeg: rendben' if there else 'FFmpeg: hiányzik'))
        self.settings_page.set_engine_text(
            f'{motor.state().label} · ' + tr('FFmpeg megtalálva' if there else 'FFmpeg nem található'))

    def _enqueue(self, req, title: str) -> Task:
        page = self.download_page
        task = self.queue.add(req, title, page.chosen_count(req), page.known_site(), page.known_sound())
        self.go(1)
        return task

    # ---- the downloads that were left unfinished (US-35)
    def _open_saved(self) -> None:
        """Only one program keeps the queue. The one that had it may still be busy closing, so try again."""
        if not self.saved.take_over():
            return
        self._saved_timer.stop()
        self.history.reload()                    # the old program wrote its last entries while it was closing
        if self.stack.currentIndex() == 2:
            self.history_page.item_added()
        left = self.saved.load()
        self.queue.restore(left)
        self.queue_page.rebuild(self.queue.tasks)
        self.saved.follow(lambda: self.queue.tasks)
        self._offer([t for t in left if t.status is Status.PAUSED])

    def _offer(self, tasks: list[Task]) -> None:
        self._left = tasks
        self.resume_bar.offer([t.title for t in tasks])

    def _resume_left(self) -> None:
        tasks = self._left
        self._offer([])
        for t in tasks:
            self.queue.resume(t.id)
        self.go(1)

    def _task_updated(self, task: Task) -> None:
        self.queue_page.update_task(task)
        if any(t.status is not Status.PAUSED for t in self._left):      # continued or cancelled on the Sor page
            self._offer([t for t in self._left if t.status is Status.PAUSED])
        n = self.queue_page.active_count()
        self.nav_buttons[1].setText(tr('Sor') + (f'  ({n})' if n else ''))
        self._record(task)

    def _record(self, task: Task) -> None:
        if task.status is Status.DONE and task.id not in self._recorded:
            self._recorded.add(task.id)
            self.history.add(task.title, task.request.url, task.site, format_texts(task)[0], task.files, task.skipped)
            if self.stack.currentIndex() == 2:
                self.history_page.item_added()
            if task.seen:
                self.lists.remember(task.seen, task.request, task.site, os.path.dirname(task.files[0]))
                if self.stack.currentIndex() == 4:
                    self.lists_page.refresh()

    def _list_in_queue(self, known: KnownList) -> bool:
        return any(not t.finished and t.request.mode is known.request.mode
                   and (t.request.url == known.request.url or (t.job.info and list_key(t.job.info) == known.key))
                   for t in self.queue.tasks)

    def _move_task(self, task_id: int, before_id: int | None) -> None:
        if self.queue.move(task_id, before_id):
            self.queue_page.place(task_id, before_id)

    def _clear_finished(self) -> None:
        self.queue.clear_finished()
        self.queue_page.rebuild(self.queue.tasks)

    def _settings_saved(self) -> None:
        self.settings.save(self.settings_path)
        self.queue.set_max_parallel(self.settings.max_parallel, self.settings.list_parallel,
                                    self.settings.auto_parallel)
        self.download_page.dest_lbl.setText(self.settings.output_dir)
        if not self.settings.check_updates:
            self.update_bar.hide()
        if not self.settings.clipboard_links:
            self.download_page.clip_bar.hide()
        self.apply_theme()

    # ---- the engine (US-42)
    def _update_engine(self) -> None:
        self.settings_page.update_btn.setEnabled(False)
        job = Job(lambda: motor.update(self.engine_bridge, self._stop_update))
        job.signals.done.connect(self._engine_updated)
        job.signals.failed.connect(self._engine_failed)
        self._start(job)

    def _engine_updated(self, result: motor.Result) -> None:
        self.settings_page.update_btn.setEnabled(True)
        if result.changed:
            self.settings_page.engine_told(tr('Letöltve: yt-dlp {version}. A BlokiMusic újraindítása után ezt használja.',
                                              version=result.version), 'okText', restart=True)
        else:
            self.settings_page.engine_told(tr('Már a legújabb letöltőmotor fut (yt-dlp {version}).', version=result.version), 'okText')

    def _engine_failed(self, text: str, _detail: str) -> None:
        self.settings_page.update_btn.setEnabled(True)
        self.settings_page.engine_told(tr('A motor nem frissült.') + ' ' + text, 'errorText')

    def restart(self) -> None:
        """Closes the window like an ordinary exit; main() starts the program again."""
        self.restart_wanted = True
        self.restart_wanted = self.close()

    def closeEvent(self, event) -> None:
        if self.saved.ours:
            # US-35: nothing to ask, the downloads go on after the next start
            self.hide()
            self.queue.suspend(10)
            for t in self.queue.tasks:
                self._record(t)                 # finished in these last seconds
        elif self.queue_page.active_count():
            title, text = ((tr('Újraindítás'), tr('A sorban még van félbehagyott vagy futó letöltés. '
                                                  'Megszakítod őket és újraindítod a programot?')) if self.restart_wanted
                           else (tr('Kilépés'), tr('A sorban még van félbehagyott vagy futó letöltés. '
                                                   'Megszakítod őket és kilépsz?')))
            ans = QMessageBox.question(self, title, text)
            if ans != QMessageBox.Yes:
                event.ignore()
                return
            self.queue.cancel_all()
            self.queue.wait(10)
        self._stop_update.set()
        self.saved.close()
        self.settings.save(self.settings_path)
        event.accept()
