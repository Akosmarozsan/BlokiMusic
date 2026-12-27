"""Where a download works, when the download folder is on a slow drive (US-63).

Until a video is ready, all of it is written several times over: the pieces, the pieces put together, picture
and sound put together, then the tags and the cover. A 128 MB file meant 892 MB on the drive; a USB stick was
busy with that for a minute after the download had ended. So when the download folder is on a slower drive than
the program's own data, the work is done here and only the finished file goes there (core/files.py: carry).

How fast a drive is, is not measured: that would cost time and wear at each start, and the answer changes with
what else is running. Its kind says enough.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from . import files
from .job import FOLDER_PREFIX

FAST, DISK, SLOW = 0, 1, 2      # SSD; hard disk; USB stick, memory card, network

RESERVE = 5 << 30               # bytes that stay free on the drive the work is done on (it is Windows' own)
TIMES = 2.2                     # the most a download needs of its own size while it is put together
MAX_PATH = 255 if os.name == 'nt' else 4000      # Windows refuses longer paths
NAMES = 75                      # what the names of the temp folders and yt-dlp's endings may add to a path
OLD = 24 * 3600                 # s: a temp folder nobody has touched for so long is forgotten

_promised: dict[str, int] = {}  # temp folder -> bytes its download may still need
_lock = threading.Lock()


def work_root() -> str:
    """The folder on the drive of the program's own data (%LOCALAPPDATA%, which does not travel over the network)."""
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()
    elif sys.platform == 'darwin':
        base = os.path.expanduser('~/Library/Caches')
    else:
        base = os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache')
    return os.path.join(base, 'BlokiMusic', 'munka')


# ---- what kind of drive is it
def drive_kind(folder: str) -> int | None:
    """FAST, DISK or SLOW; None = cannot tell (then nothing changes)."""
    try:
        if os.name == 'nt':
            return _windows_kind(folder)
        if sys.platform.startswith('linux'):
            return _linux_kind(folder)
    except Exception:                            # an odd driver must not stop a download
        pass
    return None


_REMOVABLE, _FIXED, _REMOTE, _CDROM, _RAMDISK = 2, 3, 4, 5, 6           # GetDriveTypeW
_BUS_1394, _BUS_USB, _BUS_SD, _BUS_MMC = 4, 7, 12, 13                   # STORAGE_BUS_TYPE (winioctl.h)
_DEVICE, _SEEK_PENALTY, _TRIM = 0, 7, 8                                 # STORAGE_PROPERTY_ID
_QUERY_PROPERTY = 0x2D1400                                              # IOCTL_STORAGE_QUERY_PROPERTY


def _judge(kind: int, bus: int | None, seeks: bool | None, trims: bool | None = None) -> int | None:
    """`kind`: GetDriveTypeW, `bus`: how it is connected, `seeks`: it has a moving head, `trims`: it wants to be
    told what was deleted, as an SSD does. None = it did not say."""
    if kind == _RAMDISK:
        return FAST
    if kind in (_REMOVABLE, _REMOTE, _CDROM):
        return SLOW
    if kind != _FIXED:
        return None
    if seeks:
        return DISK
    if bus in (_BUS_SD, _BUS_MMC):               # the built-in eMMC of a cheap laptop counts as a hard disk
        return DISK
    if seeks is None:                            # an external disk whose adapter does not know the question
        if bus in (_BUS_USB, _BUS_1394):
            return DISK
        return FAST if trims else None           # the disk of a virtual machine, some RAID drivers
    return FAST


def _windows_kind(folder: str) -> int | None:
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    mount = ctypes.create_unicode_buffer(1024)
    if not k.GetVolumePathNameW(os.path.abspath(folder), mount, len(mount)):
        return None
    kind = k.GetDriveTypeW(mount.value)
    if kind != _FIXED:
        return _judge(kind, None, None)
    name = ctypes.create_unicode_buffer(64)      # \\?\Volume{...}\ ; without the last \ it is the device itself
    if not k.GetVolumeNameForVolumeMountPointW(mount.value, name, len(name)):
        return None
    # no right to read or write is asked for, so this works without being an administrator
    handle = k.CreateFileW(name.value.rstrip('\\'), 0, 3, None, 3, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        return None

    def ask(prop: int) -> bytes:
        query = (wintypes.DWORD * 3)(prop, 0, 0)
        answer, got = ctypes.create_string_buffer(1024), wintypes.DWORD()
        ok = k.DeviceIoControl(handle, _QUERY_PROPERTY, query, ctypes.sizeof(query), answer, len(answer),
                               ctypes.byref(got), None)
        return answer.raw[:got.value] if ok else b''
    try:
        device, penalty, trim = ask(_DEVICE), ask(_SEEK_PENALTY), ask(_TRIM)
    finally:
        k.CloseHandle(handle)
    return _judge(kind, int.from_bytes(device[28:32], 'little') if len(device) >= 32 else None,
                  bool(penalty[8]) if len(penalty) > 8 else None, bool(trim[8]) if len(trim) > 8 else None)


_NETWORK = ('nfs', 'nfs4', 'cifs', 'smb3', 'fuse.sshfs', 'fuse.rclone', '9p', 'davfs')


def _linux_kind(folder: str) -> int | None:
    dev = os.stat(folder).st_dev
    number = f'{os.major(dev)}:{os.minor(dev)}'
    with open('/proc/self/mountinfo', encoding='utf-8') as f:
        for line in f:
            head, _, tail = line.partition(' - ')
            if head.split()[2] == number and tail.split()[0] in _NETWORK:
                return SLOW
    device = os.path.realpath(f'/sys/dev/block/{number}')
    if os.path.exists(os.path.join(device, 'partition')):
        device = os.path.dirname(device)

    def says(name: str) -> bool:
        with open(os.path.join(device, name), encoding='ascii') as f:
            return f.read().strip() == '1'
    if says('removable'):
        return SLOW
    return DISK if says('queue/rotational') else FAST


# ---- the choice
def faster_place(output_dir: str, size: int, name_length: int = 0) -> str | None:
    """Where to work instead of `output_dir`; None = there, as there is nothing to win or not enough room.
    `size`: of what is going to be downloaded; `name_length`: of its file and folder name."""
    root = work_root()
    try:
        os.makedirs(root, exist_ok=True)
        if files.drive_of(root) == files.drive_of(output_dir):
            return None
        here, there = drive_kind(root), drive_kind(output_dir)
        if here is None:                         # it does not say, but at worst it is a hard disk
            here = DISK
        if there is None or there <= here:
            return None
        if len(root) + NAMES + name_length > MAX_PATH:
            return None
        with _lock:
            if shutil.disk_usage(root).free < RESERVE + need(size) + sum(_promised.values()):
                return None
    except OSError:
        return None
    return root


def need(size: int) -> int:
    return int(size * TIMES)


@contextmanager
def promised(folder: str, size: int) -> Iterator[None]:
    """Keeps room for the download that works in `folder`, so the others do not count on it."""
    with _lock:
        _promised[folder] = need(size)
    try:
        yield
    finally:
        with _lock:
            _promised.pop(folder, None)


def has_room(folder: str) -> bool:
    try:
        return shutil.disk_usage(folder).free >= RESERVE
    except OSError:
        return False


def is_full(folder: str) -> bool:
    """Is an error in `folder` likely because its drive is full? FFmpeg and Windows say that in many ways."""
    try:
        return shutil.disk_usage(folder).free < 200 << 20
    except OSError:
        return False


def sweep(keep: Iterable[str] = ()) -> None:
    """Deletes what a program that was stopped has left in the work folder. Nobody would find it there.
    Only what is a day old: another BlokiMusic may be running."""
    root, kept = work_root(), {os.path.normcase(os.path.abspath(k)) for k in keep}
    try:
        folders = [e.path for e in os.scandir(root) if e.name.startswith(FOLDER_PREFIX)]
    except OSError:
        return
    for folder in folders:
        if os.path.normcase(os.path.abspath(folder)) not in kept and time.time() - _touched(folder) > OLD:
            shutil.rmtree(folder, ignore_errors=True)


def _touched(folder: str) -> float:
    times = [0.0]
    for at, _, names in os.walk(folder):
        for name in ('', *names):
            try:
                times.append(os.stat(os.path.join(at, name)).st_mtime)
            except OSError:
                pass
    return max(times)
