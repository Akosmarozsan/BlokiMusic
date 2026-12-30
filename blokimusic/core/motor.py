"""A newer download engine (yt-dlp) without a new BlokiMusic (US-42).

The installed program carries its engine inside, and Windows keeps those files in place. So the "Motor
frissítése" button downloads the newest yt-dlp from PyPI into the user's folder:

    %APPDATA%\\BlokiMusic\\motor\\2026.12.30\\yt_dlp, yt_dlp_ejs     the engine and YouTube's scripts
    %APPDATA%\\BlokiMusic\\motor\\motor.json                         which one to use

and activate(), called before anything imports yt_dlp, lets that one be imported when it is newer than the
built-in. Every download is checked against the SHA-256 PyPI gives for it, and a new engine is first tried
out in a process of its own (core/trial.py). If it does not start one day, the built-in one takes over.

Nothing here runs by itself: PyPI is asked only when the button is pressed.
This module must not import yt_dlp, not even through another module of the program.
"""
from __future__ import annotations

import compileall
import importlib
import importlib.util
import json
import os
import py_compile
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import zipfile
from dataclasses import dataclass
from importlib.machinery import PathFinder
from typing import Callable, TypeVar

from .ffmpeg_setup import (
    ConnectionLost, ProgressCb, SetupError, SetupProgress, Step, download, fetch_text, sha256_file)
from .lang import tr
from .log import log
from .settings import _atomic_write, config_dir

PYPI = 'https://pypi.org/pypi'
FILES = 'https://files.pythonhosted.org/'
PACKAGES = ('yt_dlp', 'yt_dlp_ejs')         # what is taken from the wheels; the rest comes with the program
NOTE = 'motor.json'
MAX_WHEEL = 40 * 1024 * 1024                # bytes; yt-dlp's wheel is about 3 MB
MAX_UNPACKED = 200 * 1024 * 1024
MAX_PAGE = 20 * 1024 * 1024                 # PyPI lists every old version too (about 1.3 MB for yt-dlp)
TRIAL_TIMEOUT = 180                         # s; a slow disk and a virus scanner reading 1900 new files

T = TypeVar('T')
_VERSION = re.compile(r'\d{1,6}(\.\d{1,6}){1,5}')


# ---------------------------------------------------------------- versions

def version_key(version: object) -> tuple[int, ...]:
    """'2026.02.05' -> (2026, 2, 5); anything unusual (also a pre-release) -> (), older than everything."""
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        return ()
    return tuple(int(x) for x in version.split('.'))


def builtin_version() -> str:
    """The engine the program came with. Reads only yt_dlp/version.py, does not start the engine."""
    if _state is not None:
        return _state.builtin
    try:
        spec = importlib.util.find_spec('yt_dlp')
        for finder in sys.meta_path:            # find_spec('yt_dlp.version') would import the whole package
            found = finder.find_spec('yt_dlp.version', spec.submodule_search_locations)
            if found is not None:
                module = importlib.util.module_from_spec(found)
                found.loader.exec_module(module)
                return str(module.__version__)
    except Exception:
        log.exception('A beépített motor verziója nem olvasható')
    return ''


@dataclass(frozen=True)
class State:
    """The engine this program runs with."""
    version: str
    updated: bool = False       # downloaded by the user (False: the one the program came with)
    problem: str = ''           # why the downloaded one is not used; told once
    builtin: str = ''

    @property
    def label(self) -> str:
        return f'yt-dlp {self.version} ({tr("frissített") if self.updated else tr("beépített")})'


_state: State | None = None


def state() -> State:
    if _state is not None:
        return _state
    version = builtin_version()
    return State(version, builtin=version)


# ---------------------------------------------------------------- the user's folder

@dataclass(frozen=True)
class Installed:
    version: str
    folder: str


def root() -> str:
    return os.path.join(config_dir(), 'motor')


def installed() -> Installed | None:
    """The downloaded engine that motor.json names, if its files are there."""
    try:
        with open(os.path.join(root(), NOTE), encoding='utf-8') as f:
            version = json.load(f)['version']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not version_key(version):                # also keeps the folder name harmless
        return None
    folder = os.path.join(root(), version)
    return Installed(version, folder) if os.path.isdir(os.path.join(folder, 'yt_dlp')) else None


def _clean_up(*keep: str) -> None:
    """Removes every downloaded engine but these versions (the running one is still being read)."""
    try:
        names = os.listdir(root())
    except OSError:
        return
    for name in names:
        if name != NOTE and name not in keep:
            shutil.rmtree(os.path.join(root(), name), ignore_errors=True)


def _drop() -> None:
    try:
        os.remove(os.path.join(root(), NOTE))
    except OSError:
        pass
    _clean_up()


# ---------------------------------------------------------------- using it

class _Finder:
    """Finds the engine's packages in `folder` before the ones built into the program."""

    def __init__(self, folder: str):
        self.folder = folder

    def find_spec(self, name: str, path=None, target=None):
        if name.partition('.')[0] not in PACKAGES:
            return None
        return PathFinder.find_spec(name, [self.folder] if path is None else path, target)


def use(folder: str) -> _Finder:
    finder = _Finder(folder)
    sys.meta_path.insert(0, finder)
    return finder


def _forget(before: set[str]) -> None:
    """Takes back what a failed start imported, so that the built-in engine starts clean."""
    ours = PACKAGES + (__package__.partition('.')[0],)
    for name in [n for n in sys.modules if n not in before and n.partition('.')[0] in ours]:
        del sys.modules[name]
        parent, _, child = name.rpartition('.')
        if parent in sys.modules and hasattr(sys.modules[parent], child):
            delattr(sys.modules[parent], child)


def activate() -> State:
    """Called once at start, before anything imports yt_dlp: picks the engine and makes sure it starts."""
    global _state
    built_in = builtin_version()
    mine = installed()
    if mine is not None and version_key(mine.version) <= version_key(built_in):
        log.info('A beépített motor (%s) újabb a letöltöttnél (%s)', built_in, mine.version)
        mine = None
    if mine is None:
        _drop()
        _state = State(built_in, builtin=built_in)
        return _state
    before = set(sys.modules)
    finder = use(mine.folder)
    try:
        importlib.import_module('yt_dlp')
        importlib.import_module(f'{__package__}.engine')    # builds on yt-dlp's insides too
        _state = State(mine.version, True, builtin=built_in)
    except Exception:
        log.exception('A frissített motor (%s) nem indul el', mine.version)
        sys.meta_path.remove(finder)
        _forget(before)
        _drop()
        _state = State(built_in, False, tr('A frissített letöltőmotor ({new}) nem indult el, ezért a program a beépítettel '
                                           '({old}) működik tovább.', new=mine.version, old=built_in), built_in)
    return _state


# ---------------------------------------------------------------- PyPI

@dataclass(frozen=True)
class Wheel:
    package: str        # 'yt_dlp'
    version: str
    url: str
    sha256: str
    size: int


_ODD_ANSWER = 'A PyPI válasza hiányos vagy szokatlan, ezért a motor nem frissült. Próbáld újra később.'


def _offline(e: SetupError) -> SetupError:
    if isinstance(e.__cause__, OSError) and not isinstance(e.__cause__, urllib.error.HTTPError):
        return SetupError(tr('Nincs internetkapcsolat, vagy a PyPI (a letöltőmotor hivatalos forrása) nem érhető el. '
                             'Próbáld újra később.'))
    return e


def _twice(get: Callable[[], T]) -> T:
    """One more try after a lost connection: that often helps, and the user need not press the button again."""
    try:
        return get()
    except ConnectionLost as e:
        log.warning('Megszakadt a kapcsolat a PyPI-val, még egy próba: %s', e.__cause__ or e)
        return get()


def _page(project: str, version: str = '') -> dict:
    url = f'{PYPI}/{project}/{version}/json' if version else f'{PYPI}/{project}/json'
    try:
        data = json.loads(_twice(lambda: fetch_text(url, limit=MAX_PAGE)))
        if isinstance(data['info'], dict) and isinstance(data['urls'], list):
            return data
    except SetupError as e:
        raise _offline(e) from e
    except (ValueError, KeyError, TypeError):
        pass
    raise SetupError(tr(_ODD_ANSWER))


def _wheel(package: str, page: dict) -> Wheel:
    for f in page['urls']:
        try:
            w = Wheel(package, page['info']['version'], f['url'], f['digests']['sha256'].lower(), int(f['size']))
            usual = (f['packagetype'] == 'bdist_wheel' and w.url.endswith('-py3-none-any.whl') and not f['yanked'])
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if (usual and w.url.startswith(FILES) and re.fullmatch('[0-9a-f]{64}', w.sha256)
                and 0 < w.size <= MAX_WHEEL and version_key(w.version)):
            return w
    raise SetupError(tr(_ODD_ANSWER))


def runs_here(requires: str | None, python: tuple[int, ...] = sys.version_info[:2]) -> bool:
    """Whether a 'requires_python' like '>=3.11' lets this Python run it."""
    for rule in (requires or '').split(','):
        m = re.fullmatch(r'\s*(>=|<=|<|>|==|!=)\s*(\d+)(?:\.(\d+))?(\.[\d*]+)?\s*', rule)
        if not m:
            continue
        op, want = m[1], (int(m[2]), int(m[3] or 0))
        if not {'>=': python >= want, '>': python >= want, '<=': python <= want, '<': python < want,
                '==': python == want, '!=': python != want}[op]:
            return False
    return True


def latest() -> tuple[Wheel, Wheel | None]:
    """The newest yt-dlp on PyPI, and the yt-dlp-ejs that belongs to it."""
    page = _page('yt-dlp')
    engine = _wheel('yt_dlp', page)
    if not runs_here(page['info'].get('requires_python')):
        raise SetupError(tr('A legújabb letöltőmotorhoz ({version}) már új BlokiMusic kell. '
                            'Frissítsd a programot a letöltőoldalról.', version=engine.version))
    for need in page['info'].get('requires_dist') or []:
        m = re.match(r'yt-dlp-ejs\s*==\s*([\d.]+)', str(need))
        if m:
            return engine, _wheel('yt_dlp_ejs', _page('yt-dlp-ejs', m[1]))
    return engine, None


# ---------------------------------------------------------------- the update

@dataclass
class Progress(SetupProgress):
    version: str = ''           # '' while it is only being looked up

    @property
    def text(self) -> str:
        if not self.version:
            return tr('Frissítés: a legújabb motor keresése…')
        text = {Step.DOWNLOAD: 'Frissítés: yt-dlp {version} letöltése…',
                Step.VERIFY: 'Frissítés: yt-dlp {version} ellenőrzése…',
                Step.EXTRACT: 'Frissítés: yt-dlp {version} kicsomagolása…',
                Step.TEST: 'Frissítés: yt-dlp {version} kipróbálása…',
                Step.DONE: 'Frissítés: yt-dlp {version} kész.'}[self.step]
        percent = f' {self.percent:.0f}%' if self.step is Step.DOWNLOAD and self.total else ''
        return tr(text, version=self.version) + percent


@dataclass(frozen=True)
class Result:
    version: str
    changed: bool       # True: it is there, and the program uses it from its next start


def _unpack(archive: str, package: str, target: str) -> None:
    """Writes the wheel's `package` folder (nothing else) into `target`."""
    suspicious = SetupError(tr('Gyanús fájlnév van a motor csomagjában, ezért nem használom.'))
    left = MAX_UNPACKED
    try:
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                parts = info.filename.split('/')
                if (info.filename.startswith('/') or '\\' in info.filename or ':' in info.filename
                        or '..' in parts or stat.S_ISLNK(info.external_attr >> 16)):
                    raise suspicious
                if parts[0] != package:
                    if parts[0].startswith(f'{package}-') and parts[0].endswith(('.dist-info', '.data')):
                        continue                # the package's papers; man page and shell completions
                    raise suspicious
                if info.is_dir():
                    continue
                left -= info.file_size
                if left < 0:
                    raise SetupError(tr('A motor csomagja szokatlanul nagy, ezért nem használom.'))
                dest = os.path.join(target, *parts)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with z.open(info) as src, open(dest, 'wb') as out:
                    shutil.copyfileobj(src, out)
    except (zipfile.BadZipFile, EOFError) as e:
        raise SetupError(tr('A letöltött motor sérült. Próbáld újra.')) from e
    if not os.path.isfile(os.path.join(target, package, '__init__.py')):
        raise SetupError(tr(_ODD_ANSWER))


def _get(wheel: Wheel, work: str, target: str, emit: ProgressCb, cancel: threading.Event) -> None:
    archive = os.path.join(work, f'{wheel.package}.whl')
    try:
        _twice(lambda: download(wheel.url, archive, emit, cancel))
    except SetupError as e:
        raise _offline(e) from e
    emit(SetupProgress(Step.VERIFY))
    if os.path.getsize(archive) != wheel.size or sha256_file(archive) != wheel.sha256:
        raise SetupError(tr('A letöltött motor ellenőrzőösszege nem egyezik; nem használom.'))
    emit(SetupProgress(Step.EXTRACT))
    _unpack(archive, wheel.package, target)


def own_command() -> tuple[list[str], str | None]:
    """How this program is started, and in which folder (None: anywhere)."""
    if getattr(sys, 'frozen', False):
        return [sys.executable], None
    from .system import app_dir
    return [sys.executable, '-m', 'blokimusic'], app_dir()


def restart() -> None:
    """Starts the program once more. Called when its window is closed and this process is about to end."""
    cmd, folder = own_command()
    try:
        # without the variable the exe would take the new process for a helper of this one (PyInstaller)
        subprocess.Popen(cmd, cwd=folder, env=os.environ | {'PYINSTALLER_RESET_ENVIRONMENT': '1'})
    except OSError:
        log.exception('A program nem tudta újraindítani magát')


def try_out(folder: str) -> None:
    """Starts the program's engine with the yt-dlp in `folder`, in a process of its own: whatever goes
    wrong there cannot hurt the running program. Raises SetupError when it does not work."""
    own, source = own_command()
    fd, answer = tempfile.mkstemp(suffix='.txt')
    os.close(fd)
    kw = {'creationflags': 0x08000000} if os.name == 'nt' else {}       # CREATE_NO_WINDOW
    try:
        p = subprocess.run([*own, '--motor-proba', folder, answer], capture_output=True, timeout=TRIAL_TIMEOUT,
                           cwd=source, **kw)
        with open(answer, encoding='utf-8') as f:
            text = f.read().strip()
        ok = p.returncode == 0 and text == 'OK'
        why = text or (p.stderr or b'').decode('utf-8', 'replace').strip() or f'kilépési kód {p.returncode}'
    except (OSError, subprocess.TimeoutExpired) as e:
        ok, why = False, str(e)
    finally:
        os.remove(answer)
    if not ok:
        log.error('Az új motor próbája nem sikerült: %s', why)
        raise SetupError(tr('Az új letöltőmotor ezzel a BlokiMusickal nem működik, ezért a mostani megmarad. '
                            'Nézd meg, van-e új BlokiMusic.'))


def _move(src: str, dest: str) -> None:
    """os.replace, with patience: on Windows a virus scanner may still be reading the new files."""
    for wait in (0.5, 1, 2, 4, 0):
        try:
            return os.replace(src, dest)
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def update(on_progress: Callable[[Progress], None] | None = None, cancel: threading.Event | None = None) -> Result:
    """Gets the newest engine. It is used from the next start of the program."""
    report, cancel = on_progress or (lambda p: None), cancel or threading.Event()
    report(Progress(Step.DOWNLOAD))
    engine, ejs = latest()
    running, mine = state().version, installed()
    if version_key(engine.version) <= version_key(running):
        return Result(running, False)
    if mine is not None and mine.version == engine.version:
        return Result(engine.version, True)             # got already, waits for a restart
    os.makedirs(root(), exist_ok=True)
    work = tempfile.mkdtemp(prefix='.uj-', dir=root())
    try:
        new = os.path.join(work, 'motor')
        wheels = [w for w in (engine, ejs) if w]
        size, got = sum(w.size for w in wheels), 0
        for wheel in wheels:
            def emit(p: SetupProgress, before: int = got) -> None:      # the packages together are one download
                report(Progress(p.step, before + p.done, size, p.speed, engine.version))
            _get(wheel, work, new, emit, cancel)
            got += wheel.size
        if cancel.is_set():
            raise SetupError(tr('A frissítést megszakítottad.'))
        report(Progress(Step.TEST, version=engine.version))
        try_out(new)
        # the installed program writes no .pyc files, and without them every start would compile the engine
        compileall.compile_dir(new, quiet=2, workers=1,
                               invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        final = os.path.join(root(), engine.version)
        shutil.rmtree(final, ignore_errors=True)
        _move(new, final)
        _atomic_write(os.path.join(root(), NOTE), {'version': engine.version})
    except OSError as e:
        raise SetupError(tr('A motort nem sikerült a helyére tenni. Nézd meg, van-e szabad hely a lemezen.')) from e
    finally:
        shutil.rmtree(work, ignore_errors=True)
    _clean_up(engine.version, running)
    log.info('Új motor: yt-dlp %s, a következő indításkor lép életbe', engine.version)
    report(Progress(Step.DONE, 1, 1, version=engine.version))
    return Result(engine.version, True)
