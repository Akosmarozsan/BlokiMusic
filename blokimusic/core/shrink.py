"""Smaller music files: without cover and tags (US-105), and at a lower bitrate when that is wanted (US-106).

Taking out the cover and the tags does not touch the sound. It is also not much: a cover is 1 to 4% of a song, so
whoever needs real room has to give up some of the quality.

A song is never changed where it stands. The smaller one is made next to it under a hidden name and takes its place
only when it is whole, so a full disk, a crash or "Mégse" leaves the song as it was.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import mutagen
from yt_dlp.utils import DownloadCancelled

from .audiopp import bitrate_options
from .conversion import StoppablePopen, stoppable
from .errors import CONVERSION, BlokiMusicError, explain
from .files import move_into_place
from .job import FOLDER_PREFIX
from .lang import tr
from .log import log
from .models import DownloadRequest, LeftOut, Mode
from .presets import AUDIO_FORMATS
from .quality import audio_kbps, audio_text
from .settings import History, _patiently
from .tagger import extras, read_tags, strip_tags, write_tags

_ENCODERS = {'mp3': 'libmp3lame', 'm4a': 'aac', 'opus': 'libopus', 'ogg': 'libvorbis'}
WORTH = 1.1                 # a song is encoded again only if its bitrate is this many times the wanted one


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower().lstrip('.')


@dataclass(frozen=True)
class Song:
    path: str
    size: int
    cover: int = 0              # bytes of its pictures
    tagged: bool = False        # it has other data too
    kbps: int = 0               # of a lossless one: what its size comes to
    seconds: float = 0.0


@dataclass(frozen=True)
class Wish:
    cover: bool = True
    tags: bool = True
    kbps: int | None = None     # None: the sound stays as it is

    def encodes(self, song: Song) -> bool:
        return bool(self.kbps) and song.kbps > self.kbps * WORTH

    def concerns(self, song: Song) -> bool:
        """Is there anything to do with this song?"""
        return (self.cover and song.cover > 0) or (self.tags and song.tagged) or self.encodes(song)

    def size(self, song: Song) -> int:
        """About how large the song will be."""
        kept = 0 if self.cover else song.cover
        if self.encodes(song):
            return min(song.size, int(self.kbps * 125 * song.seconds) + kept)
        return song.size - song.cover + kept


@dataclass
class Outcome:
    changed: dict[str, str] = field(default_factory=dict)       # old path -> new one; a FLAC becomes an MP3
    freed: int = 0
    failed: list[LeftOut] = field(default_factory=list)


def look(path: str) -> Song:
    size, (cover, tagged) = os.path.getsize(path), extras(path)
    seconds = mutagen.File(path).info.length
    kbps = audio_kbps(path) or (round((size - cover) / 125 / seconds) if seconds else 0)
    return Song(path, size, cover, tagged, kbps, seconds)


def songs_in(folder: str, stop: Callable[[], bool] = lambda: False) -> list[Song]:
    """The music in a folder and in the folders in it. What cannot be read is not a song."""
    found = []
    for base, folders, names in os.walk(folder):
        folders[:] = sorted(f for f in folders if not f.startswith(FOLDER_PREFIX))
        for name in sorted(names):
            if stop():
                return found
            if _ext(name) in AUDIO_FORMATS and not name.startswith('.'):
                try:
                    found.append(look(os.path.join(base, name)))
                except (OSError, mutagen.MutagenError):
                    pass
    return found


def _encode(src: str, dst: str, kbps: int, ffmpeg_dir: str | None) -> None:
    codec, sound = _ENCODERS[_ext(dst)], mutagen.File(src).info
    rate = bitrate_options(codec, kbps, int(getattr(sound, 'sample_rate', 48000)), sound.channels)      # Opus has only this one
    cmd = [os.path.join(ffmpeg_dir or '', 'ffmpeg'), '-y', '-v', 'error', '-i', src, '-map', '0:a:0', '-c:a', codec, *rate, dst]
    _, err, failed = StoppablePopen.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                        encoding='utf-8', errors='replace')
    if failed:
        raise BlokiMusicError(tr(CONVERSION), err.strip())
    if mutagen.File(dst).info.length < sound.length - max(1, sound.length / 50):
        raise BlokiMusicError(tr(CONVERSION), 'the new file is shorter')     # FFmpeg goes on after a damaged place
    write_tags(dst, *read_tags(src))


def shrink(song: Song, wish: Wish, ffmpeg_dir: str | None = None) -> str:
    """Puts the smaller song in the place of the old one; returns its path."""
    path, ext = song.path, _ext(song.path)
    new_ext = ext if ext in _ENCODERS else 'mp3'
    made = tempfile.mkdtemp(prefix=FOLDER_PREFIX, dir=os.path.dirname(path))
    try:
        small = os.path.join(made, f'small.{new_ext}')
        if wish.encodes(song):
            _encode(path, small, wish.kbps, ffmpeg_dir)
            strip_tags(small, wish.cover, wish.tags)
        if not os.path.exists(small) or os.path.getsize(small) >= song.size:
            small = os.path.join(made, f'same.{ext}')
            shutil.copyfile(path, small)
            strip_tags(small, wish.cover, wish.tags)
        try:
            shutil.copystat(path, small)         # a folder in the order of the dates stays in that order
        except OSError:
            pass
        if _ext(small) == ext:
            _patiently(lambda: os.replace(small, path))
            return path
        new = move_into_place(small, [], f'{os.path.splitext(path)[0]}.{new_ext}')[0]
        try:
            _patiently(lambda: os.remove(path))
        except OSError:
            os.remove(new)                       # the old one is open somewhere: not both of them
            raise
        return new
    finally:
        shutil.rmtree(made, ignore_errors=True)


def _why(e: Exception) -> str:
    if isinstance(e, mutagen.MutagenError) and not isinstance(e.__cause__ or e.__context__, OSError):
        return tr('Ez a fájl sérült, vagy nem zene.')
    return str(explain(e))


def shrink_all(songs: list[Song], wish: Wish, ffmpeg_dir: str | None = None, cancel: threading.Event | None = None,
               tell: Callable[[int, Song], None] = lambda done, song: None) -> Outcome:
    """All of them; one that cannot be done does not stop the others. `tell`: so many are ready, and this was the last."""
    out, cancel, lock = Outcome(), cancel or threading.Event(), threading.Lock()
    done = 0

    def one(song: Song) -> None:
        nonlocal done
        if cancel.is_set():
            return
        try:
            with stoppable(cancel):
                new = shrink(song, wish, ffmpeg_dir)
            freed = song.size - os.path.getsize(new)
        except DownloadCancelled:
            return
        except Exception as e:
            log.error('Nem lett kisebb: %s: %s', song.path, e)
            with lock:
                out.failed.append(LeftOut(os.path.basename(song.path), _why(e)))
        else:
            with lock:
                out.changed[song.path] = new
                out.freed += freed
        with lock:
            done += 1
            tell(done, song)

    # the encoder uses one processor; the rest is only reading and writing, and a drive does that best one by one
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 1) // 2) if wish.kbps else 1) as pool:
        list(pool.map(one, songs))
    return out


def note_in(history: History, changed: dict[str, str]) -> None:
    """The history tells the size, the bitrate and the place of the files as they are now."""
    def key(path: str) -> str:
        return os.path.normcase(os.path.abspath(path))

    new = {key(old): path for old, path in changed.items()}
    history.reload()
    for item in history.items:
        if not any(key(f) in new for f in item['files']):
            continue
        files = item['files'] = [new.get(key(f), f) for f in item['files']]
        there = [f for f in files if os.path.isfile(f)]
        item['size'] = sum(map(os.path.getsize, there))
        kinds, kbps = {_ext(f) for f in there}, [k for k in map(audio_kbps, there) if k]
        if len(kinds) == 1 and (ext := kinds.pop()) in AUDIO_FORMATS:
            item['format'] = audio_text(DownloadRequest('', '', Mode.AUDIO, audio_format=ext), None, kbps)[0]
    if new:
        history.save()
