"""Start BlokiMusic:  python -m blokimusic   (--self-test: check the build and exit, used by CI)"""
import os
import sys


def qt_language(app) -> bool:
    """Qt's own words (Yes and No, the menu of a text field) in the language of the program; False when they are missing."""
    from PySide6.QtCore import QLibraryInfo, QTranslator

    from .core import lang
    words = QTranslator(app)
    found = words.load(f'qtbase_{lang.current()}', QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))
    return found and app.installTranslator(words)


def self_test() -> int:
    """Imports every dependency, builds the main window off-screen, reads the settings, prints versions.

    Exit 0 = OK."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    import tempfile

    from .core import motor
    engine = motor.activate()           # before anything imports yt_dlp

    import mutagen
    import PIL
    import yt_dlp
    from PySide6 import __version__ as qt_version
    from PySide6.QtWidgets import QApplication

    from . import __version__
    from .core.drive import drive_kind, work_root
    from .core.settings import History, Settings, config_dir
    from .core.system import engine_features, store_app
    from .gui.icons import images_ok
    from .gui.main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('BlokiMusic')
    tmp = tempfile.mkdtemp()
    win = MainWindow(os.path.join(tmp, 's.json'), os.path.join(tmp, 'h.json'))
    ok = images_ok() and win.stack.count() == 5 and qt_language(app)
    # US-41: the engine must be complete in the .exe too (Bandcamp needs curl_cffi, YouTube yt-dlp-ejs)
    feats = engine_features()
    # ...and the installed program carries deno, the JavaScript runtime YouTube needs (US-41)
    engine_ok = feats['impersonate'] > 0 and feats['ejs'] and (feats['deno'] or not getattr(sys, 'frozen', False))
    # the user's real settings, read the way a normal start reads them (an update from an older name
    # moves its folder here once); the update test of the installer checks this line
    settings, history = Settings.load(), History()
    line = (f'BlokiMusic {__version__} | yt-dlp {yt_dlp.version.__version__} | PySide6 {qt_version} | '
            f'mutagen {mutagen.version_string} | Pillow {PIL.__version__} | icon+window {"OK" if ok else "HIBA"} | '
            f'settings {config_dir()} | output {settings.output_dir} | theme {settings.theme} | '
            f'language {settings.language} | history {len(history.items)} | '
            # US-63: 0 SSD, 1 hard disk, 2 USB stick or network, None: it does not say
            f'drive {drive_kind(tmp)} work {work_root()} | store {"igen" if store_app() else "nem"} | '
            f'engine impersonate {feats["impersonate"]} ejs {"OK" if feats["ejs"] else "HIBA"} '
            f'{"OK" if engine_ok else "HIBA"} | motor {"frissített" if engine.updated else "beépített"}'
            f'{" (" + engine.problem + ")" if engine.problem else ""} | js deno {feats["deno"] or "nincs"}')
    # a windowed .exe has no console (sys.stdout is None), so CI can ask for a file instead
    out = os.environ.get('BLOKIMUSIC_SELFTEST_OUT')
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            f.write(line + '\n')
    if sys.stdout is not None:
        print(line)
    win.close()
    return 0 if ok and engine_ok else 1


EXIT_WAIT = 10      # s, for what still runs in the background when the window is closed


def finish(code: int) -> int:
    """Lets the background jobs end while the window they report to is still in memory: one that finds it
    half taken apart crashes the program. One that hangs (a dead site) must not keep it alive either."""
    from PySide6.QtCore import QThreadPool
    if not QThreadPool.globalInstance().waitForDone(int(EXIT_WAIT * 1000)):
        os._exit(code)
    return code


def set_windows_app_id() -> None:
    """Own taskbar identity, so the pinned icon groups with the running window. The Store's package has one."""
    from .core.system import store_app
    if os.name == 'nt' and not store_app():
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('BlokiMusic.BlokiMusic')
        except Exception:
            pass


def main() -> int:
    if '--self-test' in sys.argv:
        return self_test()
    if '--motor-proba' in sys.argv:         # a new engine tried out by the running program (US-42)
        from .core import trial
        return trial.run(*sys.argv[sys.argv.index('--motor-proba') + 1:][:2])
    from .core import lang, log, motor
    from .core.settings import Settings
    log.start()
    lang.use(Settings.load().language)      # US-59: before the first text, a new choice counts from the next start
    motor.activate()                        # before anything imports yt_dlp
    log.log_versions()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .gui.icons import app_icon
    from .gui.main_window import MainWindow

    set_windows_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName('BlokiMusic')
    app.setWindowIcon(app_icon())
    qt_language(app)
    win = MainWindow()
    win.show()
    QTimer.singleShot(0, win.first_start)
    QTimer.singleShot(1500, win.start_update_check)   # US-29: a moment after start, in the background
    code = app.exec()
    if win.restart_wanted:                  # „Újraindítás most” after an update of the engine (US-42)
        motor.restart()
    return finish(code)


if __name__ == '__main__':
    sys.exit(main())
