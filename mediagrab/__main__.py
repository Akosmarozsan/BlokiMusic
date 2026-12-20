"""Start MediaGrab:  python -m mediagrab"""
import sys


def main() -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .gui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName('MediaGrab')
    win = MainWindow()
    win.show()
    if not win.settings.setup_done:
        # first start: the setup wizard checks the machine and offers to install FFmpeg
        QTimer.singleShot(0, win.run_setup)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
