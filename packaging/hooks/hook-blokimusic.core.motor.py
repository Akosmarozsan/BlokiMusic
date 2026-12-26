"""PyInstaller hook: every module of Python goes into the program, not only the ones used today (US-42).

The "Motor frissítése" button brings a later yt-dlp, and that may use a module nothing in this BlokiMusic
uses. It could not start then, and the update would only work after a new BlokiMusic: the opposite of its aim.
"""
import sys

from PyInstaller.utils.hooks import collect_submodules

# programs of their own, tests and jokes: no download engine needs them
LEFT_OUT = {'__phello__', '_pyrepl', 'antigravity', 'ensurepip', 'idlelib', 'lib2to3', 'pydoc_data', 'test', 'this',
            'tkinter', '_tkinter', 'turtle', 'turtledemo', 'venv'}


def _wanted(name: str) -> bool:
    parts = name.split('.')
    return 'test' not in parts and 'tests' not in parts and '__main__' not in parts


hiddenimports = sorted({name for top in sys.stdlib_module_names - LEFT_OUT
                        for name in (top, *collect_submodules(top, filter=_wanted, on_error='ignore'))})
