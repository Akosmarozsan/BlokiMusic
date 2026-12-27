"""Sprint 15, without the GUI: clean music data and covers (US-48), a history that can be taken back (US-49),
the small fixes of the queue and the history (US-50)."""
import io
import os
import time

import pytest
import yt_dlp
from PIL import Image, ImageDraw

from conftest import FF, ffprobe, run
from blokimusic.core.audiopp import bitrate_options
from blokimusic.core.engine import Engine
from blokimusic.core.info import parse_info, suggested_tags, tags_from_info
from blokimusic.core.models import DownloadRequest, Mode, Status
from blokimusic.core.options import build_ydl_opts
from blokimusic.core.postprocess import finish_file
from blokimusic.core.quality import AudioSource, audio_kbps, audio_source, audio_text, kept_as_is, quality_note
from blokimusic.core.queue import DownloadQueue
from blokimusic.core.settings import History
from blokimusic.core.tagger import prepare_cover, read_tags, write_tags
from blokimusic.core.titles import clean_title, plain_commas, split_artist_title


# ---- US-48: titles --------------------------------------------------------------------------------------
@pytest.mark.parametrize('raw, clean', [
    # what the Windows test found (B11)
    ('On & On (feat. Daniel Levi) | Electronic Pop | NCS - Copyright Free Music', 'On & On (feat. Daniel Levi)'),
    ('Forces [NCS Release]', 'Forces'),
    ('Forces | NCS Release', 'Forces'),
    # the usual additions, in any mix of the words, in brackets or after a line or a dash
    ('Dal (Official Music Video)', 'Dal'),
    ('Dal (Official 4K Video)', 'Dal'),
    ('Dal [Official Lyric Video] [HD]', 'Dal'),
    ('Dal (Official Video 2019)', 'Dal'),
    ('Dal (Hivatalos videoklip)', 'Dal'),
    ('Dal (dalszöveggel)', 'Dal'),
    ('Dal - Official Video', 'Dal'),
    ('Dal Official Music Video', 'Dal'),
    ('Dal ｜ Official Audio', 'Dal'),
    ('Dal (Free Download)', 'Dal'),
    # found on real videos: a bracket may hold the song's part and the upload's part, and must stay a pair
    ('Dal (hivatalos videoklip / official music video)', 'Dal'),
    ('Dal (Klip/Video)', 'Dal'),
    ('Dal (Kygo Remix Official Audio)', 'Dal (Kygo Remix)'),
    ('Dal (Kygo Remix | Official Audio)', 'Dal (Kygo Remix)'),
    ('Dal [Kygo Remix - Official Video]', 'Dal [Kygo Remix]'),
    ('Dal (Remix - Official 4K Video) ft. O.D.B.', 'Dal (Remix) ft. O.D.B.'),
    ('Dal (Egyik | Másik)', 'Dal (Egyik | Másik)'),
    ('Dal // hivatalos videóklip', 'Dal'),
    ('Tik-Tak/ Hivatalos Videoklip', 'Tik-Tak'),
    ('Dal| Hivatalos videóklip 2026', 'Dal'),
    ('Dal (Poolside Remix) Official Visual', 'Dal (Poolside Remix)'),
    ('Dal (nincs bezárva | Official Video', 'Dal (nincs bezárva'),
    # what belongs to the song stays
    ('Dal (Live at Wembley)', 'Dal (Live at Wembley)'),
    ('Dal | Live at Wembley', 'Dal (Live at Wembley)'),
    ('Dal (Remastered 2009)', 'Dal (Remastered 2009)'),
    ('Dal (Acoustic Version)', 'Dal (Acoustic Version)'),
    ('Dal (Kygo Remix)', 'Dal (Kygo Remix)'),
    ('Video Killed the Radio Star', 'Video Killed the Radio Star'),
    ('Video Games', 'Video Games'),
    ('Free', 'Free'),
    ('Music', 'Music'),
    ('Official Video', 'Official Video'),
    ('Dal (Music)', 'Dal (Music)'),
    ('AC|DC', 'AC|DC'),
    ('', ''),
])
def test_clean_title(raw, clean):
    assert clean_title(raw) == clean


@pytest.mark.parametrize('raw, parts', [
    ('Cartoon, Jéja - On & On (feat. Daniel Levi) | Electronic Pop | NCS - Copyright Free Music',
     ('Cartoon, Jéja', 'On & On (feat. Daniel Levi)')),
    ('Jim Yosef - Forces [NCS Release]', ('Jim Yosef', 'Forces')),
    ('NCS Release | Jim Yosef - Forces', ('Jim Yosef', 'Forces')),
    ('Queen – Bohemian Rhapsody – Official Video', ('Queen', 'Bohemian Rhapsody')),
    ('Dal | NCS - Copyright Free Music', None),
    ('Egy cím - Official Video', None),
    ('Jay-Z', None),
    ('ROKKÓ –Tik-Tak/ Hivatalos Videoklip', ('ROKKÓ', 'Tik-Tak')),
    ('Magyarország, szeretlek! zenekar | Demjén Ferenc – Szeress úgy', ('Demjén Ferenc', 'Szeress úgy')),
    # a date is not an artist
    ('HUNGÁRIA koncertfilm | 2024.06.01. - Puskás Aréna', None),
    ('2024.06.01. - Puskás Aréna', None),
    ('1975 - Dal', ('1975', 'Dal')),
    # a dash in a bracket does not follow an artist
    ('Dal (Kygo - Remix)', None),
    ('Queen - Dal (Kygo - Remix)', ('Queen', 'Dal (Kygo - Remix)')),
])
def test_split_artist_and_title(raw, parts):
    assert split_artist_title(raw) == parts


def test_wide_commas_become_plain_ones_but_not_in_chinese_or_japanese_text():
    assert plain_commas('Jim Yosef， Ivan Jamile') == 'Jim Yosef, Ivan Jamile'
    assert plain_commas('Jim Yosef，Ivan Jamile') == 'Jim Yosef, Ivan Jamile'
    assert plain_commas('你好，世界') == '你好，世界'


# ---- US-48: tags ----------------------------------------------------------------------------------------
def test_tags_of_the_two_songs_of_the_windows_test():
    youtube = {'title': 'Cartoon, Jéja - On & On (feat. Daniel Levi) | Electronic Pop | NCS - Copyright Free Music',
               'uploader': 'NoCopyrightSounds', 'upload_date': '20150709'}
    t = tags_from_info(youtube)
    assert (t['artist'], t['title'], t['year']) == ('Cartoon, Jéja', 'On & On (feat. Daniel Levi)', '2015')
    # SoundCloud gives the whole title as the song's name too; yt-dlp writes a wide comma into 'artist'
    soundcloud = {'title': 'Jim Yosef - Forces', 'track': 'Jim Yosef - Forces', 'uploader': 'NCS',
                  'artists': ['Jim Yosef, Ivan Jamile'], 'artist': 'Jim Yosef， Ivan Jamile', 'genres': ['Dance, EDM'],
                  'genre': 'Dance， EDM'}
    t = tags_from_info(soundcloud)
    assert (t['artist'], t['title'], t['genre']) == ('Jim Yosef, Ivan Jamile', 'Forces', 'Dance, EDM')
    assert t['album_artist'] == 'Jim Yosef, Ivan Jamile'


@pytest.mark.parametrize('artist, title, result', [
    ('Jim Yosef', 'Jim Yosef - Forces', ('Jim Yosef', 'Forces')),
    ('jim yosef', 'Jim Yosef – Forces [NCS Release]', ('jim yosef', 'Forces')),
    ('Jéja', 'Jeja - On & On', ('Jéja', 'On & On')),
    ('Jim Yosef & Anna Yvette', 'Jim Yosef x Anna Yvette - Linked', ('Jim Yosef & Anna Yvette', 'Linked')),
    # the title names more artists than the site: none of them may get lost
    ('Jim Yosef', 'Jim Yosef, Anna Yvette - Linked', ('Jim Yosef, Anna Yvette', 'Linked')),
    # not the artist in front of the dash: the title stays whole
    ('Beethoven', 'Symphony No. 5 - Allegro con brio', ('Beethoven', 'Symphony No. 5 - Allegro con brio')),
    ('Real', 'A - B', ('Real', 'A - B')),
    # the artist behind a line instead of a dash
    ('Tones And I', 'Tones And I | Dance Monkey', ('Tones And I', 'Dance Monkey')),
])
def test_the_artist_in_front_of_the_title_goes(artist, title, result):
    t = tags_from_info({'title': title, 'artist': artist})
    assert (t['artist'], t['title']) == result


@pytest.mark.parametrize('title, uploader, result', [
    # the artist stands behind the dash: the channel tells
    ('The Emptiness Machine (Official Music Video) - Linkin Park', 'Linkin Park', ('Linkin Park', 'The Emptiness Machine')),
    ('Forever Young - Music Travel Love ft. Bugoy Drilon', 'Music Travel Love',
     ('Music Travel Love ft. Bugoy Drilon', 'Forever Young')),
    ('Numb - Linkin Park', 'Linkin Park Official', ('Linkin Park', 'Numb')),
    ('Donk - Kae Kajora', 'KaeKajoraVEVO', ('Kae Kajora', 'Donk')),
    ('Most szeress, amíg itt vagyok - KISAPUS| Hivatalos videóklip 2026', 'Kisapus',
     ('KISAPUS', 'Most szeress, amíg itt vagyok')),
    ('Ismerős Arcok: Nélküled (Hivatalos videoklip - 2019.)', 'Ismerős Arcok', ('Ismerős Arcok', 'Nélküled')),
    # ...but not when the channel is in front, or is somebody else's
    ('Raggamoffin: 2. rész', 'lljuniorofficial', ('lljuniorofficial', 'Raggamoffin: 2. rész')),
    ('L.L. Junior - Gizda', 'lljuniorofficial', ('L.L. Junior', 'Gizda')),
    ('Queen - Queen', 'Queen Official', ('Queen', 'Queen')),
    ('Jim Yosef - Forces', 'NoCopyrightSounds', ('Jim Yosef', 'Forces')),
    # the names twice
    ('Lil Baby, GloRilla - Lil Baby & GloRilla - Redbone (Official Video)', 'Lil Baby Official ',
     ('Lil Baby, GloRilla', 'Redbone')),
    # no artist in the title: the channel, without what is not a name in it
    ('Te Vagy A Gyógyszerem', 'GABI OFFICIAL ', ('GABI', 'Te Vagy A Gyógyszerem')),
    ('Donk', 'Tyla - Topic', ('Tyla', 'Donk')),
    ('Donk', 'Official', ('Official', 'Donk')),
])
def test_the_channel_tells_which_side_is_the_artist(title, uploader, result):
    t = tags_from_info({'title': title, 'uploader': uploader})
    assert (t['artist'], t['title']) == result


@pytest.mark.parametrize('title', ['A - &', '- -', ' | ', '(', ')', '()', '( )', 'A - (', '& - &', ': :', '!!! - ...', '🎵 - 🎵', '// - //', 'A |', '| A'])
def test_odd_titles_give_some_title(title):
    for name in ('', '&', 'A'):
        assert tags_from_info({'title': title, 'uploader': name})['title']
        assert tags_from_info({'title': title, 'artist': name})['title']


def test_a_very_long_title_does_not_stop_the_program():
    start = time.perf_counter()
    for part in ('a - ', ' | ', '- ', 'official - ', '(a | '):
        tags_from_info({'title': part * 1500, 'uploader': 'a'})
    assert time.perf_counter() - start < 5


def test_without_splitting_the_title_keeps_the_artist():
    t = tags_from_info({'title': 'Jim Yosef - Forces [NCS Release]', 'artist': 'Jim Yosef'}, split=False)
    assert t['title'] == 'Jim Yosef - Forces'


def test_a_cleared_field_stays_empty_but_a_file_always_has_a_title():
    info = {'title': 'A - B', 'album': 'LP', 'upload_date': '20200101'}
    t = tags_from_info(info, overrides={'title': '', 'album': '', 'year': ' '})
    assert (t['title'], t['album'], t['year']) == ('B', '', '')


def test_the_analysis_knows_the_tags_the_file_will_get():
    info = {'title': 'Queen - Bohemian Rhapsody (Official Video)', 'uploader': 'Queen Official',
            'upload_date': '20081001', 'formats': [{'vcodec': 'none', 'acodec': 'opus', 'abr': 133.4}]}
    media = parse_info(info, 'u')
    t = suggested_tags(media)
    assert (t['title'], t['artist'], t['album'], t['year']) == ('Bohemian Rhapsody', 'Queen', '', '2008')
    assert t == {k: v for k, v in tags_from_info(info).items() if k != 'comment'}
    assert suggested_tags(media, split=False)['artist'] == 'Queen'      # the channel's name


def test_for_a_playlist_only_the_fields_of_the_whole_album_are_suggested():
    media = parse_info({'_type': 'playlist', 'title': 'Sprout', 'uploader': 'creative common',
                        'entries': [{'title': 'Let', 'id': '1'}]}, 'u')
    assert suggested_tags(media) == {'album': 'Sprout'}


def test_a_cleared_field_goes_from_the_file_too(server, media_root, tmp_path):
    # the source file has tags of its own, and the sound is copied with them
    run([FF, '-y', '-f', 'lavfi', '-i', 'sine=duration=1', '-c:a', 'aac', '-metadata', 'album=Gyári album',
         '-metadata', 'genre=Pop', os.path.join(media_root, 'tagged.m4a')])
    path = Engine().download(DownloadRequest(url=f'{server}/tagged.m4a', output_dir=str(tmp_path), mode=Mode.AUDIO,
                                             audio_format='m4a', tag_overrides={'album': ''})).files[0]
    tags = read_tags(path)[0]
    assert 'album' not in tags and tags['genre'] == 'Pop'


def test_no_wide_comma_in_the_file_name(server, tmp_path):
    req = DownloadRequest(url='x', output_dir=str(tmp_path), mode=Mode.AUDIO, audio_format='m4a',
                          filename_template='%(artist)s - %(title)s')
    info = {'id': '1', 'title': 'Forces', 'artists': ['Jim Yosef, Ivan Jamile'], 'url': f'{server}/song.m4a',
            'ext': 'm4a', 'vcodec': 'none', 'extractor': 'x', 'extractor_key': 'X', 'webpage_url': f'{server}/song.m4a'}
    with yt_dlp.YoutubeDL(build_ydl_opts(req, str(tmp_path / 'temp'))) as ydl:
        ydl.process_ie_result(info, download=True)
    assert [n for n in os.listdir(tmp_path) if n.endswith('.m4a')] == ['Jim Yosef, Ivan Jamile - Forces.m4a']


# ---- US-48: cover ---------------------------------------------------------------------------------------
def picture(size, box, colour=(200, 60, 40), bars=(0, 0, 0)):
    """A picture in `box` on black: what a site makes of a picture with other proportions."""
    im = Image.new('RGB', size, bars)
    ImageDraw.Draw(im).rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=colour)
    b = io.BytesIO()
    im.save(b, 'JPEG', quality=80)
    return b.getvalue()


def cover_of(data, **kw):
    return Image.open(io.BytesIO(prepare_cover(data, **kw)))


def darkest_edge(im):
    im = im.convert('L')
    w, h = im.size
    return min(im.crop(box).getextrema()[1] for box in
               ((0, 0, w, 1), (0, h - 1, w, h), (0, 0, 1, h), (w - 1, 0, w, h)))


@pytest.mark.parametrize('size, box, side', [
    ((640, 480), (0, 60, 640, 420), 360),            # 16:9 video in a 4:3 picture (B12: YouTube's sddefault)
    ((480, 360), (0, 45, 480, 315), 270),
    ((1280, 720), (280, 0, 1000, 720), 720),         # square cover in a 16:9 picture
    ((1280, 720), (0, 90, 1280, 630), 540),          # film with bars in it
    ((480, 360), (105, 45, 375, 315), 270),          # square cover in a 16:9 picture in a 4:3 picture
])
def test_black_bars_are_cut_off(size, box, side):
    im = cover_of(picture(size, box))
    assert im.size[0] == im.size[1] and abs(im.size[0] - side) <= 10
    assert darkest_edge(im) > 60


def test_bars_go_from_a_cover_that_is_not_square_too():
    im = cover_of(picture((640, 480), (0, 60, 640, 420)), square=False)
    assert im.size[0] > im.size[1] and darkest_edge(im) > 60


def test_a_dark_cover_is_not_taken_for_bars():
    # a small logo on black: a design, not bars
    im = Image.new('RGB', (1000, 1000))
    ImageDraw.Draw(im).ellipse((400, 400, 600, 600), fill=(240, 240, 240))
    b = io.BytesIO()
    im.save(b, 'PNG')
    assert cover_of(b.getvalue()).size == (1000, 1000)
    # the same on a wide picture: cut to a square, but not down to the logo
    im = Image.new('RGB', (1280, 720))
    ImageDraw.Draw(im).ellipse((540, 260, 740, 460), fill=(240, 240, 240))
    b = io.BytesIO()
    im.save(b, 'PNG')
    assert cover_of(b.getvalue()).size == (720, 720)
    # nothing but black
    b = io.BytesIO()
    Image.new('RGB', (640, 480)).save(b, 'JPEG')
    assert cover_of(b.getvalue()).size == (480, 480)


def test_a_bar_on_one_side_only_belongs_to_the_picture():
    assert cover_of(picture((1000, 1000), (0, 200, 1000, 1000))).size == (1000, 1000)
    assert cover_of(picture((1280, 720), (0, 100, 1280, 720))).size == (720, 720)


def test_the_largest_picture_becomes_the_cover(tmp_path):
    path = tmp_path / 'a.m4a'
    run([FF, '-y', '-f', 'lavfi', '-i', 'sine=duration=1', '-c:a', 'aac', str(path)])
    for name, side in (('kicsi.jpg', 90), ('a.jpg', 600), ('kozepes.jpg', 300)):
        Image.new('RGB', (side, side), (90, 120, 200)).save(tmp_path / name)
    (tmp_path / 'hibas.jpg').write_bytes(b'nem kep')
    info = {'title': 'x', 'thumbnails': [{'filepath': str(tmp_path / n)} for n in ('hibas.jpg', 'kicsi.jpg', 'kozepes.jpg')]}
    finish_file(str(path), info, DownloadRequest('u', str(tmp_path), mode=Mode.AUDIO, audio_format='m4a'))
    assert Image.open(io.BytesIO(read_tags(str(path))[1])).size == (600, 600)
    assert os.listdir(tmp_path) == ['a.m4a']


# ---- US-48: sound ---------------------------------------------------------------------------------------
def _audio(path):
    return next(s for s in ffprobe(path)['streams'] if s['codec_type'] == 'audio')


@pytest.mark.parametrize('ext', ['flac', 'wav'])
def test_lossless_files_from_a_lossy_source_are_16_bit(server, tmp_path, ext):
    path = Engine().download(DownloadRequest(url=f'{server}/song.m4a', output_dir=str(tmp_path), mode=Mode.AUDIO,
                                             audio_format=ext)).files[0]
    s = _audio(path)
    assert s['sample_fmt'] == 's16' and int(s.get('bits_per_raw_sample') or s['bits_per_sample']) == 16


def test_a_24_bit_lossless_source_keeps_its_bits(server, media_root, tmp_path):
    run([FF, '-y', '-f', 'lavfi', '-i', 'sine=frequency=300:duration=1', '-c:a', 'pcm_s24le',
         os.path.join(media_root, 'studio.wav')])
    path = Engine().download(DownloadRequest(url=f'{server}/studio.wav', output_dir=str(tmp_path), mode=Mode.AUDIO,
                                             audio_format='flac')).files[0]
    assert int(_audio(path)['bits_per_raw_sample']) == 24


@pytest.mark.parametrize('ext, codec', [('opus', 'opus'), ('ogg', 'vorbis'), ('mp3', 'mp3'), ('m4a', 'aac')])
@pytest.mark.parametrize('rate, channels', [(44100, 1), (22050, 2), (8000, 1), (96000, 2)])
def test_the_highest_bitrate_works_with_every_sound(server, media_root, tmp_path, ext, codec, rate, channels):
    """Opus and Vorbis refuse 320 kbps for a mono or an old recording, and the download ended with an error."""
    name = f'felvetel-{rate}-{channels}.wav'
    run([FF, '-y', '-f', 'lavfi', '-i', f'anoisesrc=duration=1:sample_rate={rate}', '-ac', str(channels),
         os.path.join(media_root, name)])
    files = Engine().download(DownloadRequest(url=f'{server}/{name}', output_dir=str(tmp_path), mode=Mode.AUDIO,
                                              audio_format=ext, audio_bitrate=320)).files
    s = _audio(files[0])
    assert (s['codec_name'], s['channels']) == (codec, channels)


@pytest.mark.parametrize('codec, kbps, rate, channels, options', [
    ('libopus', 320, 48000, 2, ['-b:a', '320k']),
    ('libopus', 320, 48000, 1, ['-b:a', '256k']),
    ('libopus', 192, 8000, 1, ['-b:a', '192k']),
    ('libvorbis', 320, 44100, 2, ['-b:a', '320k']),
    ('libvorbis', 192, 44100, 1, ['-b:a', '192k']),
    ('libvorbis', 256, 44100, 1, ['-q:a', '10']),                      # its best quality
    ('libvorbis', 320, 22050, 2, ['-q:a', '10']),
    ('libvorbis', 320, 96000, 2, ['-ar', '48000', '-b:a', '320k']),
    ('libmp3lame', 320, 8000, 1, ['-b:a', '320k']),                    # lame picks what it can do by itself
])
def test_a_bitrate_the_encoder_refuses_becomes_its_best(codec, kbps, rate, channels, options):
    assert bitrate_options(codec, kbps, rate, channels) == options


@pytest.mark.parametrize('info, source', [
    ({'acodec': 'opus', 'abr': 133.4}, AudioSource('opus', 133)),
    ({'acodec': 'mp4a.40.2', 'abr': 129.5}, AudioSource('aac', 130)),
    ({'acodec': 'mp3', 'tbr': 128, 'vcodec': 'none'}, AudioSource('mp3', 128)),
    ({'acodec': 'mp4a.40.2', 'vcodec': 'avc1', 'tbr': 2500}, AudioSource('aac', None)),
    ({'formats': [{'vcodec': 'avc1', 'acodec': 'none', 'tbr': 900}, {'acodec': 'opus', 'abr': 60},
                  {'acodec': 'mp4a.40.2', 'abr': 129}]}, AudioSource('aac', 129)),
    ({'acodec': 'none', 'vcodec': 'avc1'}, None),
    ({}, None),
])
def test_what_the_source_sounds_like(info, source):
    assert audio_source(info) == source


def test_the_same_kind_of_sound_is_copied_not_encoded_again():
    assert kept_as_is('m4a', AudioSource('aac', 160)) and kept_as_is('opus', AudioSource('opus', 133))
    assert not kept_as_is('mp3', AudioSource('aac', 160)) and not kept_as_is('opus', None)


def test_the_queue_promises_no_more_than_the_file_has():
    def text(fmt, chosen, **kw):
        return audio_text(DownloadRequest('u', 'd', mode=Mode.AUDIO, audio_format=fmt, audio_bitrate=chosen), **kw)
    aac = AudioSource('aac', 160)
    assert text('m4a', 256) == ('M4A · 256 kbps', '')                       # nothing is known yet
    assert text('m4a', 256, source=aac) == ('M4A · 160 kbps', '')           # copied: the source's own
    assert text('mp3', 320, source=aac) == ('MP3 · 320 kbps', 'forrás: 160 kbps')
    assert text('mp3', 128, source=aac) == ('MP3 · 128 kbps', '')           # the source is better than that
    assert text('m4a', 256, source=aac, kbps=[161]) == ('M4A · 161 kbps', '')
    assert text('opus', 320, kbps=[133, 128, 140]) == ('OPUS · 128–140 kbps', '')
    assert text('opus', 320, kbps=[133, 134, 133]) == ('OPUS · 133 kbps', '')
    assert text('flac', 320, source=aac) == ('FLAC', 'forrás: 160 kbps')
    assert text('flac', 320, source=AudioSource('flac', 900)) == ('FLAC', '')


@pytest.mark.parametrize('ext, source, note', [
    ('mp3', AudioSource('opus', 133), 'A forrás 133 kbps-os Opus: nagyobb bitrátától nem szól jobban.'),
    ('flac', AudioSource('aac', 160), 'A forrás 160 kbps-os AAC: a FLAC ennél nem szól jobban, csak nagyobb.'),
    ('opus', AudioSource('opus', 133),
     'A forrás hangja változtatás nélkül kerül a fájlba (133 kbps), a bitráta itt nem számít.'),
    ('mp3', AudioSource('flac', 900), ''),
    ('mp3', AudioSource('opus'), ''),
    ('mp3', None, ''),
])
def test_what_the_page_says_about_the_source(ext, source, note):
    assert quality_note(ext, source) == note


@pytest.mark.parametrize('ext, args, kbps', [
    ('mp3', ['-c:a', 'libmp3lame', '-b:a', '192k'], 192), ('m4a', ['-c:a', 'aac', '-b:a', '128k'], 128),
    ('opus', ['-c:a', 'libopus', '-b:a', '96k', '-vbr', 'off'], 96)])
def test_the_bitrate_of_a_file_is_measured_without_its_cover(tmp_path, ext, args, kbps):
    path = str(tmp_path / f'a.{ext}')
    run([FF, '-y', '-f', 'lavfi', '-i', 'anoisesrc=duration=8:colour=pink', '-ac', '2', *args, path])
    before = audio_kbps(path)
    assert before == pytest.approx(kbps, rel=0.06)
    noise = Image.effect_noise((300, 300), 90)
    b = io.BytesIO()
    noise.convert('RGB').save(b, 'JPEG', quality=95)
    write_tags(path, {'title': 'x'}, b.getvalue())
    assert audio_kbps(path) == pytest.approx(before, rel=0.03)
    assert audio_kbps(str(tmp_path / 'nincs.mp3')) is None


def test_the_queue_shows_what_was_really_downloaded(server, tmp_path):
    """song.m4a is AAC with about 192 kbps; asked for 320 it stays as it is, and the row says so (B16)."""
    q = DownloadQueue(Engine())
    seen = []
    q._on_update = lambda t: seen.append((t.status, t.source))
    task = q.add(DownloadRequest(url=f'{server}/song.m4a', output_dir=str(tmp_path), mode=Mode.AUDIO,
                                 audio_format='m4a', audio_bitrate=320))
    assert q.wait(60) and task.status is Status.DONE
    real = round(int(_audio(task.files[0])['bit_rate']) / 1000)
    assert abs(task.kbps[0] - real) <= 3
    assert audio_text(task.request, task.source, task.kbps)[0] == f'M4A · {task.kbps[0]} kbps'


# ---- US-49, US-50 ---------------------------------------------------------------------------------------
def test_a_cleared_history_can_be_taken_back(tmp_path):
    p = str(tmp_path / 'h.json')
    h = History(p)
    h.add('Régi', 'u1', 'YouTube', 'MP3', [])
    h.add('Újabb', 'u2', 'YouTube', 'MP3', [])
    removed = h.clear()
    assert [i['title'] for i in removed] == ['Újabb', 'Régi'] and History(p).items == []
    h.add('Közben kész', 'u3', 'YouTube', 'MP3', [])
    h.restore(removed)
    assert [i['title'] for i in h.items] == ['Közben kész', 'Újabb', 'Régi']
    assert [i['title'] for i in History(p).items] == ['Közben kész', 'Újabb', 'Régi']
    h.restore(removed)                                       # twice is not double
    assert len(h.items) == 3


def test_history_search_does_not_care_about_accents(tmp_path):
    h = History(str(tmp_path / 'h.json'))
    h.add('Cartoon, Jéja - On & On', 'u', 'YouTube', 'MP3', [])
    h.add('Őszi szél', 'u', 'SoundCloud', 'MP3', [])
    assert [i['title'] for i in h.search('jeja')] == ['Cartoon, Jéja - On & On']
    assert [i['title'] for i in h.search('OSZI SZEL')] == ['Őszi szél']
    assert [i['title'] for i in h.search('őszi')] == ['Őszi szél']
    assert h.search('nincs ilyen') == []


def test_a_single_download_shows_its_own_title(server, tmp_path):
    """One song out of a list link: the row had the name of the list (B17)."""
    q = DownloadQueue(Engine())
    task = q.add(DownloadRequest(url=f'{server}/page.html', output_dir=str(tmp_path), mode=Mode.AUDIO), 'Egy lista')
    assert q.wait(60) and task.status is Status.DONE
    assert task.title.startswith('Teszt Előadó - Próba Dal')
    assert read_tags(task.files[0])[0]['title'].startswith('Próba Dal')


def test_a_playlist_keeps_its_name():
    class Fake:
        def download(self, req, progress, cancel, job=None):
            from blokimusic.core.models import DownloadResult, Progress
            progress(Progress(Status.DOWNLOADING, 10.0, title='Egy szám'))
            return DownloadResult([], 'Egy szám')
    q = DownloadQueue(Fake())
    task = q.add(DownloadRequest('u', 'd', playlist=True), 'A lista (3 / 9 elem)')
    assert q.wait(10) and task.title == 'A lista (3 / 9 elem)'
