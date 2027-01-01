"""Sprint 28: the converter that makes music files smaller: without cover and tags (US-105), at a lower bitrate (US-106)."""
import io
import os
import shutil
import subprocess
import threading

import mutagen
import pytest
from conftest import FF, ffprobe, run
from mutagen.id3 import ID3, TYER, USLT
from PIL import Image

from blokimusic.core import shrink as sh
from blokimusic.core.settings import History
from blokimusic.core.shrink import Song, Wish, look, note_in, shrink, shrink_all, songs_in
from blokimusic.core.tagger import extras, prepare_cover, read_tags, strip_tags, write_tags

KINDS = ('mp3', 'm4a', 'flac', 'opus', 'ogg', 'wav')
TAGS = {'title': 'Esti vonat', 'artist': 'Minta Előadó', 'album': 'Reggeli futás', 'album_artist': 'Minta Előadó', 'year': '2024',
        'genre': 'Pop', 'track': '3', 'comment': 'https://pelda.hu/dal'}
FFMPEG = os.path.dirname(FF) if FF else None
HIGH = {'mp3': ['-b:a', '320k'], 'm4a': ['-b:a', '256k'], 'opus': ['-b:a', '256k'], 'ogg': ['-b:a', '256k']}


def _cover(color='#80A2BC') -> bytes:
    b = io.BytesIO()
    im = Image.effect_noise((700, 700), 60).convert('RGB')
    im.paste(color, (0, 0, 350, 700))
    im.save(b, 'PNG')
    return prepare_cover(b.getvalue())


@pytest.fixture(scope='module')
def originals(tmp_path_factory):
    """One tagged song with a cover in every format."""
    if not FF:
        pytest.skip('ffmpeg missing')
    folder, cover = tmp_path_factory.mktemp('dalok'), _cover()
    for ext in KINDS:
        path = str(folder / f'Dal.{ext}')
        run([FF, '-y', '-f', 'lavfi', '-i', 'anoisesrc=d=6:a=0.3:seed=3', '-ac', '2', '-ar', '48000', '-metadata', 'title=Régi cím',
             *(['-c:a', 'libvorbis'] if ext == 'ogg' else []), *HIGH.get(ext, []), path])
        write_tags(path, TAGS, cover)
    return folder


@pytest.fixture
def music(originals, tmp_path):
    shutil.copytree(originals, tmp_path / 'Zene')
    return tmp_path / 'Zene'


def _sound(path) -> str:
    """The fingerprint of the sound as it is heard."""
    return subprocess.run([FF, '-v', 'error', '-i', str(path), '-map', '0:a', '-f', 'md5', '-'], check=True, capture_output=True,
                          text=True).stdout


def _hidden(folder) -> list[str]:
    return [n for n in os.listdir(folder) if n.startswith('.')]


# ---------------------------------------------------------------- US-105: cover and tags
@pytest.mark.parametrize('ext', KINDS)
def test_cover_and_tags_are_gone_and_the_sound_is_the_same(music, ext):
    path = str(music / f'Dal.{ext}')
    sound, song = _sound(path), look(path)
    assert song.cover >= len(read_tags(path)[1])                          # OGG and OPUS keep it as text, that is longer
    assert song.tagged and Wish().concerns(song)
    assert shrink(song, Wish()) == path
    assert _sound(path) == sound
    assert extras(path) == (0, False) and not Wish().concerns(look(path))
    shown = ffprobe(path)
    told = [v for part in (shown['format'], *shown['streams']) for k, v in (part.get('tags') or {}).items()]
    assert len(shown['streams']) == 1 and not any(t in ' '.join(told) for t in ('Esti', 'Régi', 'Minta', 'pelda'))
    assert song.size - os.path.getsize(path) >= song.cover
    assert abs(os.path.getsize(path) - Wish().size(song)) < 12_000       # what it was said to be, but for the tags
    assert _hidden(music) == []


@pytest.mark.parametrize('ext', KINDS)
def test_only_the_cover(music, ext):
    path = str(music / f'Dal.{ext}')
    sound = _sound(path)
    shrink(look(path), Wish(tags=False))
    assert read_tags(path) == (TAGS, None) and _sound(path) == sound
    assert not Wish(tags=False).concerns(look(path)) and Wish().concerns(look(path))


@pytest.mark.parametrize('ext', KINDS)
def test_only_the_tags(music, ext):
    path = str(music / f'Dal.{ext}')
    cover = read_tags(path)[1]
    shrink(look(path), Wish(cover=False))
    assert read_tags(path) == ({}, cover)


def test_an_older_kind_of_mp3_tag_stays_readable(music):
    """ID3v2.3, with the year where that version has it, and with what the program itself never writes."""
    path = str(music / 'Dal.mp3')
    tags = ID3(path)
    tags.update_to_v23()
    tags.add(TYER(encoding=3, text=['1999']))
    tags.add(USLT(encoding=3, lang='hun', desc='', text='Dalszöveg'))
    tags.save(path, v2_version=3)
    strip_tags(path, tags=False)
    with open(path, 'rb') as f:
        assert f.read(4) == b'ID3\x03'
    after = ID3(path, translate=False)
    assert str(after['TYER']) == '1999' and after.getall('USLT')[0].text == 'Dalszöveg' and not after.getall('APIC')


def test_the_file_keeps_its_date(music):
    path = str(music / 'Dal.mp3')
    os.utime(path, (1_600_000_000, 1_600_000_000))
    shrink(look(path), Wish())
    assert int(os.path.getmtime(path)) == 1_600_000_000


# ---------------------------------------------------------------- US-106: a lower bitrate
@pytest.mark.parametrize('ext, after', [('mp3', 'mp3'), ('m4a', 'm4a'), ('opus', 'opus'), ('ogg', 'ogg'), ('flac', 'mp3'), ('wav', 'mp3')])
def test_a_lower_bitrate(music, ext, after):
    os.rename(music / f'Dal.{ext}', music / f'Ez.{ext}')
    path = str(music / f'Ez.{ext}')
    song, wish = look(path), Wish(cover=False, tags=False, kbps=128)
    assert wish.encodes(song)
    new = shrink(song, wish, FFMPEG)
    assert new == str(music / f'Ez.{after}') and os.path.exists(path) == (ext == after)
    assert os.path.getsize(new) - song.cover < (song.size - song.cover) * 0.75
    tags, cover = read_tags(new)
    assert tags == TAGS and cover                                        # only what was asked for is taken away
    assert abs(mutagen.File(new).info.length - 6) < 0.2
    assert not wish.encodes(look(new))                                   # the second time there is nothing to do
    assert _hidden(music) == []


def test_both_at_once(music):
    path = str(music / 'Dal.mp3')
    new = shrink(look(path), Wish(kbps=128), FFMPEG)
    assert extras(new) == (0, False) and abs(os.path.getsize(new) - 6 * 128 * 125) < 5000


def test_a_song_that_is_small_already_is_not_encoded_again(music):
    path = str(music / 'Dal.mp3')
    sound = _sound(path)
    shrink(look(path), Wish(kbps=320), FFMPEG)
    assert _sound(path) == sound and extras(path) == (0, False)


def test_an_mp3_with_the_same_name_is_not_overwritten(music):
    other = (music / 'Dal.mp3').read_bytes()
    new = shrink(look(str(music / 'Dal.flac')), Wish(kbps=192), FFMPEG)
    assert os.path.basename(new) == 'Dal (2).mp3' and (music / 'Dal.mp3').read_bytes() == other


# ---------------------------------------------------------------- nothing gets lost
def test_a_conversion_that_fails_leaves_the_song(music):
    path = music / 'Dal.mp3'
    before = path.read_bytes()
    out = shrink_all([look(str(path))], Wish(kbps=128), str(music / 'nincs'))
    assert out.changed == {} and out.freed == 0 and [x.title for x in out.failed] == ['Dal.mp3'] and out.failed[0].why
    assert path.read_bytes() == before and _hidden(music) == []


def test_a_short_result_is_not_accepted(music, monkeypatch):
    path = music / 'Dal.mp3'
    before, real = path.read_bytes(), sh.StoppablePopen.run
    monkeypatch.setattr(sh.StoppablePopen, 'run', lambda cmd, **kw: real([*cmd[:-1], '-t', '2', cmd[-1]], **kw))
    out = shrink_all([look(str(path))], Wish(kbps=128), FFMPEG)
    assert out.failed[0].why == 'Az átalakítás nem sikerült.' and path.read_bytes() == before


def test_a_damaged_file_does_not_stop_the_others(music):
    songs = [look(str(music / 'Dal.mp3')), look(str(music / 'Dal.flac'))]
    (music / 'Dal.mp3').write_bytes(b'nem zene' * 50)
    out = shrink_all(songs, Wish())
    assert [(x.title, x.why) for x in out.failed] == [('Dal.mp3', 'Ez a fájl sérült, vagy nem zene.')]
    assert list(out.changed) == [songs[1].path] and out.freed == songs[1].size - os.path.getsize(songs[1].path)
    assert (music / 'Dal.mp3').read_bytes() == b'nem zene' * 50


def test_a_file_that_is_open_elsewhere_stays(music, monkeypatch):
    """Windows does not let a file be replaced while a player has it open."""
    def refused(*_):
        raise PermissionError(13, 'Permission denied')
    path, before = music / 'Dal.mp3', (music / 'Dal.mp3').read_bytes()
    monkeypatch.setattr(sh.os, 'replace', refused)
    out = shrink_all([look(str(path))], Wish())
    assert 'megnyitva' in out.failed[0].why and path.read_bytes() == before and _hidden(music) == []
    monkeypatch.undo()
    flac = music / 'Dal.flac'
    song, remove = look(str(flac)), os.remove
    monkeypatch.setattr(sh.os, 'remove', lambda p: refused() if p == str(flac) else remove(p))
    out = shrink_all([song], Wish(kbps=128), FFMPEG)
    assert 'megnyitva' in out.failed[0].why and flac.exists() and not (music / 'Dal (2).mp3').exists()


def test_cancelling_stops_the_rest(music):
    cancel, songs = threading.Event(), songs_in(str(music))
    told = []

    def tell(done, song):
        told.append((done, song.path))
        cancel.set()
    out = shrink_all(songs, Wish(), cancel=cancel, tell=tell)
    assert told == [(1, songs[0].path)] and list(out.changed) == [songs[0].path] and out.failed == []
    assert all(extras(s.path)[0] for s in songs[1:])


def test_cancelling_a_conversion_stops_ffmpeg_at_once(tmp_path):
    path = str(tmp_path / 'hosszu.wav')
    run([FF, '-y', '-f', 'lavfi', '-i', 'anullsrc=d=1800', path])
    before, cancel = os.path.getsize(path), threading.Event()
    timer = threading.Timer(0.3, cancel.set)
    timer.start()
    out = shrink_all([look(path)], Wish(kbps=128), FFMPEG, cancel)
    assert out.changed == {} and out.failed == [] and os.path.getsize(path) == before and os.listdir(tmp_path) == ['hosszu.wav']


# ---------------------------------------------------------------- which songs
def test_the_music_of_a_folder(music):
    (music / 'Lista').mkdir()
    (music / '.blokimusic-abc').mkdir()                                  # a download on its way
    for target in ('Lista/01 - Dal.mp3', '.blokimusic-abc/fel.mp3', '.rejtett.mp3'):
        shutil.copy(music / 'Dal.mp3', music / target)
    (music / 'film.mp4').write_bytes(b'x')
    (music / 'hibas.mp3').write_bytes(b'')
    found = [os.path.relpath(s.path, music).replace('\\', '/') for s in songs_in(str(music))]
    assert found == [f'Dal.{ext}' for ext in sorted(KINDS)] + ['Lista/01 - Dal.mp3']
    assert songs_in(str(music), stop=lambda: True) == [] and songs_in(str(music / 'nincs')) == []


def test_what_it_will_come_to():
    song = Song('a.mp3', 9_700_000, 120_000, True, 320, 240.0)
    assert Wish().size(song) == 9_580_000
    assert Wish(cover=False).size(song) == 9_700_000
    assert Wish(kbps=128).size(song) == 3_840_000 and Wish(cover=False, kbps=128).size(song) == 3_960_000
    assert Wish(kbps=320).size(song) == 9_580_000
    bare = Song('b.mp3', 100, 0, False, 128, 1.0)
    assert not Wish(kbps=128).concerns(bare) and not Wish(cover=False, tags=False).concerns(song)


def test_the_history_tells_what_the_files_are_now(music, tmp_path):
    """Otherwise the FLAC that has become an MP3 counts as deleted there."""
    history, paths = History(str(tmp_path / 'h.json')), {ext: str(music / f'Dal.{ext}') for ext in KINDS}
    history.add('Nem érinti', 'https://pelda.hu/m4a', 'Minta', 'M4A · 256 kbps', [paths['m4a']])
    history.add('Veszteségmentes', 'https://pelda.hu/flac', 'Minta', 'FLAC', [paths['flac']])
    history.add('MP3', 'https://pelda.hu/mp3', 'Minta', 'MP3 · 320 kbps', [paths['mp3'], str(music / 'torolt.mp3')])
    untouched = dict(history.items[2])
    out = shrink_all([look(paths['mp3']), look(paths['flac'])], Wish(kbps=128), FFMPEG)
    note_in(history, out.changed)
    mp3, flac, m4a = History(str(tmp_path / 'h.json')).items
    assert m4a == untouched
    assert flac['files'] == [str(music / 'Dal (2).mp3')] and flac['format'] == mp3['format'] == 'MP3 · 128 kbps'
    assert flac['size'] == os.path.getsize(flac['files'][0]) and mp3['size'] == os.path.getsize(paths['mp3'])
    assert mp3['files'] == [paths['mp3'], str(music / 'torolt.mp3')]
