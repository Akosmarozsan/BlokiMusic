"""Writes and reads music tags + cover art for every supported audio format (mutagen + Pillow)."""
from __future__ import annotations

import base64
import io
import os
from collections.abc import Iterable

import mutagen
from PIL import Image
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TRCK, WOAS, ID3NoHeaderError
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE, _WaveFile

from .cover import trim_bars

COVER_MAX = 1200
_PICTURES = ('APIC', 'covr', 'metadata_block_picture', 'coverart')     # what a cover is called in the tags of each format


def prepare_cover(data_or_path: bytes | str, square: bool = True, max_size: int = COVER_MAX) -> bytes:
    """Any image -> baseline RGB JPEG without black bars; optionally centre-cropped to a square."""
    if isinstance(data_or_path, (bytes, bytearray)):
        img = Image.open(io.BytesIO(data_or_path))
    else:
        img = Image.open(data_or_path)
    img = trim_bars(img.convert('RGB'))
    if square:
        w, h = img.size
        s = min(w, h)
        left, top = (w - s) // 2, (h - s) // 2
        img = img.crop((left, top, left + s, top + s))
    img.thumbnail((max_size, max_size), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=92)
    return out.getvalue()


def _id3_frames(tags: dict[str, str], cover: bytes | None) -> list:
    frames = []
    m = {'title': TIT2, 'artist': TPE1, 'album': TALB, 'album_artist': TPE2,
         'year': TDRC, 'genre': TCON, 'track': TRCK}
    for k, cls in m.items():
        if tags.get(k):
            frames.append(cls(encoding=3, text=[tags[k]]))
    if tags.get('comment'):
        frames.append(COMM(encoding=3, lang='hun', desc='', text=[tags['comment']]))
        if tags['comment'].startswith('http'):
            frames.append(WOAS(url=tags['comment']))
    if cover:
        frames.append(APIC(encoding=3, mime='image/jpeg', type=3, desc='Cover', data=cover))
    return frames


def _write_id3(id3: ID3, tags: dict[str, str], cover: bytes | None) -> None:
    for key in ('TIT2', 'TPE1', 'TALB', 'TPE2', 'TDRC', 'TCON', 'TRCK', 'COMM', 'WOAS', 'APIC'):
        id3.delall(key)
    for f in _id3_frames(tags, cover):
        id3.add(f)


def _picture(cover: bytes) -> Picture:
    pic = Picture()
    pic.type, pic.mime, pic.desc, pic.data = 3, 'image/jpeg', 'Cover', cover
    with Image.open(io.BytesIO(cover)) as im:
        pic.width, pic.height = im.size
    pic.depth = 24
    return pic


_VORBIS = {'title': 'TITLE', 'artist': 'ARTIST', 'album': 'ALBUM', 'album_artist': 'ALBUMARTIST',
           'year': 'DATE', 'genre': 'GENRE', 'track': 'TRACKNUMBER', 'comment': 'COMMENT'}
_MP4 = {'title': '\xa9nam', 'artist': '\xa9ART', 'album': '\xa9alb', 'album_artist': 'aART',
        'year': '\xa9day', 'genre': '\xa9gen', 'comment': '\xa9cmt'}


def _track_no(value: str) -> int | None:
    try:
        return int(str(value).split('/')[0])
    except (TypeError, ValueError):
        return None


def write_tags(path: str, tags: dict[str, str], cover: bytes | None = None, cleared: Iterable[str] = ()) -> None:
    """`cleared`: fields the source file may have filled, and the user emptied."""
    ext = os.path.splitext(path)[1].lower().lstrip('.')
    if ext == 'mp3':
        try:
            id3 = ID3(path)
        except ID3NoHeaderError:
            id3 = ID3()
        _write_id3(id3, tags, cover)
        id3.save(path, v2_version=3)
    elif ext == 'wav':
        f = WAVE(path)
        if f.tags is None:
            f.add_tags()
        _write_id3(f.tags, tags, cover)
        f.save()
    elif ext in ('m4a', 'mp4', 'm4b'):
        f = MP4(path)
        if f.tags is None:
            f.add_tags()
        for k, atom in _MP4.items():
            if tags.get(k):
                f.tags[atom] = [tags[k]]
            elif k in cleared:
                f.tags.pop(atom, None)
        n = _track_no(tags.get('track', ''))
        if n:
            f.tags['trkn'] = [(n, 0)]
        elif 'track' in cleared:
            f.tags.pop('trkn', None)
        if cover:
            f.tags['covr'] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
        f.save()
    elif ext == 'flac':
        f = FLAC(path)
        for k, name in _VORBIS.items():
            if tags.get(k):
                f[name] = tags[k]
            elif k in cleared:
                f.pop(name, None)
        if cover:
            f.clear_pictures()
            f.add_picture(_picture(cover))
        f.save()
    elif ext in ('opus', 'ogg'):
        f = OggOpus(path) if ext == 'opus' else OggVorbis(path)
        for k, name in _VORBIS.items():
            if tags.get(k):
                f[name] = [tags[k]]
            elif k in cleared:
                f.pop(name, None)
        if cover:
            f['METADATA_BLOCK_PICTURE'] = [base64.b64encode(_picture(cover).write()).decode('ascii')]
        f.save()
    else:
        raise ValueError(f'Nem támogatott hangformátum címkézéshez: {ext}')


def read_tags(path: str) -> tuple[dict[str, str], bytes | None]:
    """Reads back what write_tags wrote: (tags, cover jpeg bytes or None)."""
    ext = os.path.splitext(path)[1].lower().lstrip('.')
    tags: dict[str, str] = {}
    cover = None
    if ext in ('mp3', 'wav'):
        id3 = ID3(path) if ext == 'mp3' else WAVE(path).tags
        inv = {'TIT2': 'title', 'TPE1': 'artist', 'TALB': 'album', 'TPE2': 'album_artist',
               'TDRC': 'year', 'TCON': 'genre', 'TRCK': 'track'}
        for fid, k in inv.items():
            if fid in id3:
                tags[k] = str(id3[fid].text[0])
        comms = id3.getall('COMM')
        if comms:
            tags['comment'] = str(comms[0].text[0])
        apics = id3.getall('APIC')
        cover = apics[0].data if apics else None
    elif ext in ('m4a', 'mp4', 'm4b'):
        t = MP4(path).tags or {}
        for k, atom in _MP4.items():
            if atom in t:
                tags[k] = str(t[atom][0])
        if 'trkn' in t:
            tags['track'] = str(t['trkn'][0][0])
        cover = bytes(t['covr'][0]) if 'covr' in t else None
    elif ext == 'flac':
        f = FLAC(path)
        for k, name in _VORBIS.items():
            if name in f:
                tags[k] = f[name][0]
        cover = f.pictures[0].data if f.pictures else None
    elif ext in ('opus', 'ogg'):
        f = OggOpus(path) if ext == 'opus' else OggVorbis(path)
        for k, name in _VORBIS.items():
            if name in f:
                tags[k] = f[name][0]
        if 'METADATA_BLOCK_PICTURE' in f:
            cover = Picture(base64.b64decode(f['METADATA_BLOCK_PICTURE'][0])).data
    return tags, cover


def _opened(path: str) -> mutagen.FileType:
    f = mutagen.File(path)
    if f is None:
        raise mutagen.MutagenError(f'not a music file: {path}')
    return f


def _info_chunk(path: str, remove: bool = False) -> bool:
    """A WAV may have a second set of tags, which FFmpeg writes and mutagen does not show."""
    with open(path, 'r+b' if remove else 'rb') as f:
        riff = _WaveFile(f)
        there = 'LIST' in riff
        if there and remove:
            riff.delete_chunk('LIST')
    return there


def extras(path: str) -> tuple[int, bool]:
    """What a music file holds besides the sound: (bytes of its pictures, has it any other data)."""
    f = _opened(path)
    size = sum(len(p.data) for p in getattr(f, 'pictures', []))
    tagged = isinstance(f, WAVE) and _info_chunk(path)
    for key, value in (f.tags or {}).items():
        if not key.startswith(_PICTURES):
            tagged = True
        elif isinstance(value, APIC):
            size += len(value.data)
        else:                                    # a list: pictures (M4A) or their text (OGG, OPUS)
            size += sum(len(v) for v in value)
    return size, tagged


def strip_tags(path: str, cover: bool = True, tags: bool = True) -> None:
    """Takes the pictures and/or all the other data out of the file, the room they had too. The sound stays as it is."""
    f = _opened(path)
    save = {}
    if isinstance(f.tags, ID3):
        if f.tags.version[1] == 3:               # written back as it was: without this its year would get lost
            f, save = type(f)(path, translate=False), {'v2_version': 3}
    for key in list(f.tags.keys() if f.tags else ()):
        if cover if key.startswith(_PICTURES) else tags:
            del f.tags[key]
    if isinstance(f, FLAC):
        if cover:
            f.clear_pictures()
        f.save(padding=lambda info: 0)
    elif f.tags:
        f.save(padding=lambda info: 0, **save)
    if f.tags is not None and not f.tags:
        f.delete()
    if tags and isinstance(f, WAVE):
        _info_chunk(path, remove=True)
