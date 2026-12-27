"""Sprint 18, US-67: only the same recording is good enough."""
import pytest

from blokimusic.core.matching import Candidate, Song, best, from_video, score


def song(title='Never Gonna Give You Up', artists=('Rick Astley',), duration=213.6, **kw):
    return Song(title, tuple(artists), duration, **kw)


def found(title, artists=('Rick Astley',), duration=214.0, id='x', **kw):
    return Candidate(id, title, tuple(artists), duration, **{'official': True} | kw)


SAME = [
    # what Spotify calls it, what YouTube Music calls it
    ('Never Gonna Give You Up', 'Never Gonna Give You Up'),
    ('Take Me to Your Heart - 2023 Remaster', 'Take Me to Your Heart (2023 Remaster)'),
    ('Take Me to Your Heart - 2023 Remaster', 'Take Me To Your Heart'),
    ('Cry for Help - Single Version', 'Cry for Help (Single Version)'),
    ('Hold Me in Your Arms - 7" Version', 'Hold Me In Your Arms (7" Version)'),
    ('Raindance (feat. Tems)', 'Raindance'),
    ('Rein Me In (with Olivia Dean)', 'Rein Me In'),
    ('Talk To You (ft. 54 Ultra)', 'Talk To You (feat. 54 Ultra)'),
    ("Choosin' Texas", 'Choosing Texas'),
    ("Don't Say Goodbye", 'Don’t Say Goodbye'),
    ('WHERE IS MY HUSBAND!', 'Where Is My Husband!'),
    ('Another Brick in the Wall, Pt. 2', 'Another Brick In The Wall (Part II)'),
    ("(I Can't Get No) Satisfaction", "(I Can't Get No) Satisfaction"),
    ('Live Forever', 'Live Forever (Remastered)'),
    ('Dracula - JENNIE Remix', 'Dracula (JENNIE Remix)'),
    ('Őrült város', 'Orult varos'),
    ('Rock and Roll', 'Rock & Roll'),
    ('???', '???'),
    ("Love Story (Taylor's Version)", 'Love Story (Taylor’s Version)'),
]

OTHER = [
    ('Never Gonna Give You Up', 'Together Forever'),
    ('Never Gonna Give You Up', 'Never Gonna Give You Up (Live)'),
    ('Never Gonna Give You Up', 'Never Gonna Give You Up - Cake Mix'),
    ('Never Gonna Give You Up - Live', 'Never Gonna Give You Up'),
    ('Never Gonna Give You Up', 'Never Gonna Give You Up (Karaoke Version)'),
    ('Never Gonna Give You Up', 'Never Gonna Give You Up (Instrumental)'),
    ('Never Gonna Give You Up', 'Never Gonna Give You Up (Sped Up)'),
    ('Never Gonna Give You Up', 'Never Gonna Give You Up slowed + reverb'),
    ('Live Forever', 'Live Forever (Live at Wembley)'),
    ('Blinding Lights - Major Lazer Remix', 'Blinding Lights (Remix)'),
    ('Another Brick in the Wall, Pt. 2', 'Another Brick in the Wall, Pt. 1'),
    ("Love Story (Taylor's Version)", 'Love Story'),
    ('Love Story', "Love Story (Taylor's Version)"),
    ('Őrült város', 'Őrült város (Élő)'),
    ('Őrült város', 'Őrült város - akusztikus'),
    ('???', '!!!'),
]


@pytest.mark.parametrize('wanted, other', SAME)
def test_the_same_recording_under_another_spelling(wanted, other):
    assert score(song(wanted), found(other)) is not None


@pytest.mark.parametrize('wanted, other', OTHER)
def test_another_song_or_version_is_never_taken(wanted, other):
    assert best(song(wanted), [found(other)]) is None


@pytest.mark.parametrize('spotify, youtube, ok', [
    (('Rick Astley',), ('Rick Astley',), True),
    (('Rick Astley',), ('Cover Heaven',), False),
    (('Sam Fender', 'Olivia Dean'), ('Sam Fender & Olivia Dean',), True),
    (('Sam Fender', 'Olivia Dean'), ('Sam Fender',), True),
    (('Shakira', 'Burna Boy'), ('Burna Boy',), True),
    (('Simon & Garfunkel',), ('Simon & Garfunkel',), True),
    (('Tyler, The Creator',), ('Tyler, The Creator',), True),
    (('Earth, Wind & Fire',), ('Earth, Wind & Fire',), True),
    (('Beyoncé',), ('BEYONCE',), True),
    (('HUNTR/X', 'EJAE'), ('HUNTR/X, EJAE, AUDREY NUNA & REI AMI',), True),
    (('Halott Pénz',), ('Halott Penz',), True),
    (('U2',), ('U2 Tribute Band',), False),
    (('Air',), ('Airbourne',), False),
])
def test_the_artist_has_to_be_there(spotify, youtube, ok):
    assert (score(song(artists=spotify), found('Never Gonna Give You Up', youtube)) is not None) is ok


def test_a_name_in_other_letters_needs_everything_else_to_fit():
    wanted = song('Группа крови', ('Кино',), 286.0, album='Группа крови')
    assert best(wanted, [found('Группа крови', ('Kino',), 286.5, album='Группа крови')])
    assert best(wanted, [found('Группа крови', ('Kino',), 286.5)]) is None
    assert best(wanted, [found('Группа крови', ('Kino',), 286.5, album='Группа крови', official=False)]) is None


@pytest.mark.parametrize('length, ok', [(213, True), (216, True), (211, True), (218, False), (209, False), (232, False), (180, False), (None, False)])
def test_the_length_has_to_fit(length, ok):
    assert (best(song(), [found('Never Gonna Give You Up', duration=length)]) is not None) is ok


def test_a_long_song_may_not_be_longer_off():
    assert score(song(duration=1200.0), found('Never Gonna Give You Up', duration=1202))
    assert score(song(duration=1200.0), found('Never Gonna Give You Up', duration=1210)) is None


# Real ones, from the trials on 2026-12-26: Spotify's title, artist, length and album, then YouTube Music's.
REAL = [
    # the same release, YouTube Music leaves out that it is a concert
    (('Szeress, Ahogy Rég - Live', 'Bon-Bon', 205.586, 'Dupla Élvezet (Live)'), ('Szeress, ahogy rég', 'Bonbon', 206, 'Dupla Élvezet'), True),
    (('Viva Espana - Live', 'Bon-Bon', 233.186, 'Dupla Élvezet (Live)'), ('Viva Espana (feat. Irigy Hónaljmirigy)', 'Bonbon', 234, 'Dupla Élvezet'), True),
    (('Viva Espana - Live', 'Bon-Bon', 233.186, 'Dupla Élvezet (Live)'), ('Viva Espana', 'Bon-Bon', 217, 'Id¿utazás 1995-2000'), False),
    # the two members under their own names, and the album's joke in one place only
    (('Azt Csinálok Amit Én Akarok', 'Pa-Dö-Dö', 201.386, 'Fele Más (Az Igazi Besztof)'),
     ('Azt Csinálok Amit Én Akarok', 'Lang Györgyi & Falusi Mariann', 202, 'Fele Más (Döluksz Vörzsön) (Az Igazi Besztof)'), True),
    (('Azt Csinálok Amit Én Akarok', 'Pa-Dö-Dö', 201.386, 'Fele Más (Az Igazi Besztof)'),
     ('Azt Csinálok, Amit Én Akarok (Edit)', 'PA-DÖ-DŐ', 186, 'Hét'), False),
    # the album's name alone tells that it is a concert
    (('Hova visz a hajo (album version)', 'TNT', 232.106, 'Best of'), ('Hova visz a hajó', 'TNT', 233, 'Koncert a Kisstadionban'), False),
    # sung again or cut otherwise: only the length tells
    (('Nika se perimeno', 'Gjon Delhusa', 217.426, 'Sláger Slágerek 4.'), ('Nika se perimeno', 'Gjon Delhusa', 222, 'Disco Party 2.'), False),
    (('Afrika', 'KFT', 415.24, 'Bál az Interneten'), ('Afrika', 'KFT', 316, 'Bábu vagy'), False),
    # another release of the same recording
    (('Balatoni láz', '4F-Club', 254.373, 'Retro Party 1.'), ('Balatoni Láz', '4F-Club', 257, 'Fórefkláb'), True),
    (('A 67-es út', 'Republic', 292.52, 'Aranyalbum 1990-2000'), ('A 67-Es Út', 'Republic', 292, 'Disco'), True),
    (('220 felett', 'Neoton', 243.84, 'Szep nyari nap'), ('220 felett', 'Neoton Família, Kerényi Miklós Máté & Szabó David', 244, 'Szép nyári nap'), True),
]


@pytest.mark.parametrize('spotify, youtube, ok', REAL)
def test_what_real_links_showed(spotify, youtube, ok):
    title, artist, length, album = spotify
    title2, artist2, length2, album2 = youtube
    assert (score(Song(title, (artist,), length, album), found(title2, (artist2,), length2, album=album2)) is not None) is ok


@pytest.mark.parametrize('title, album, title2, album2, length, ok', [
    ('Dal - Live', 'Lemez (Live)', 'Dal', 'Lemez', 214, True),
    ('Dal - Live', 'Lemez (Live)', 'Dal', 'Lemez', 215.5, False),               # the studio's own recording is about as long
    ('Dal - Live', 'Lemez (Deluxe)', 'Dal', 'Lemez (Deluxe)', 214, False),      # an album with both kinds
    ('Dal - Live', 'Lemez (Live)', 'Dal', 'Más lemez', 214, False),
    ('Dal', 'Lemez', 'Dal (Live)', 'Lemez (Live)', 214, False),
    ('Dal', 'Lemez', 'Dal', 'Lemez (Live)', 214, False),
    ('Dal', 'Lemez (Live)', 'Dal', 'Lemez', 214, True),
    ('Dal', 'Lemez (Live)', 'Dal (Live)', 'Lemez', 214, True),
    ('Dal', 'Lemez (Live)', 'Dal (Remix)', 'Lemez (Live)', 214, False),
    ('Dal', 'Lemez (Live)', 'Dal', 'Lemez', 215.5, False),
    ('Dal', 'Lemez', 'Dal', 'Más lemez: élőben', 214, False),
    ('Dal', 'Lemez (MTV Unplugged)', 'Dal', 'Válogatás', 214, False),
    ('Dal', 'Válogatás', 'Dal', 'The Very Best of ELO', 214, True),             # not 'élő'
    ('Live While You Can', 'Live While You Can', 'Live While You Can', 'Más lemez', 214, True),
    ('Dal', 'Lemez', 'Dal', '', 214, True)])
def test_a_concert_is_another_recording(title, album, title2, album2, length, ok):
    assert (score(song(title, album=album), found(title2, duration=length, album=album2)) is not None) is ok


def test_the_recording_that_says_it_is_live_is_preferred():
    wanted = song('Dal - Live', album='Lemez (Live)')
    assert best(wanted, [found('Dal', album='Lemez', id='a'), found('Dal (Live)', album='Lemez (Live)', id='b')]).id == 'b'


def test_another_artist_needs_the_same_album():
    wanted = song('Dal', ('Valaki',), album='A legjobbak')
    assert score(wanted, found('Dal', ('Más',), album='A legjobbak (Tribute)')) is None
    assert score(wanted, found('Dal', ('Más',), album='A legjobbak (Deluxe)', duration=216)) is None
    assert score(wanted, found('Dal', ('Más',), album='A legjobbak (Deluxe)', official=False)) is None


def test_the_best_one_wins_not_the_first():
    wanted = song('Cry for Help', album='Free')
    choices = [found('Cry for Help (Single Version)', duration=214, id='single'),
               found('Cry for Help', duration=214, id='best-of', album='The Best of Me'),
               found('Cry for Help', duration=214, id='album', album='Free'),
               found('Cry for Help', duration=214, id='video', official=False)]
    assert best(wanted, choices).id == 'album'
    assert best(wanted, choices[:2]).id == 'best-of'
    assert best(wanted, []) is None


def test_the_explicit_one_is_preferred_when_it_was_chosen():
    choices = [found('Never Gonna Give You Up', id='clean', explicit=False),
               found('Never Gonna Give You Up', id='explicit', explicit=True)]
    assert best(song(explicit=True), choices).id == 'explicit'
    assert best(song(explicit=False), choices).id == 'clean'
    assert best(song(), choices).id == 'clean'


@pytest.mark.parametrize('title, channel, ok', [
    ('Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)', 'Rick Astley', True),
    ('Never Gonna Give You Up', 'Rick Astley - Topic', True),
    ('Never Gonna Give You Up', 'RickAstleyVEVO', True),
    ('Rick Astley - Never Gonna Give You Up [Lyrics]', 'Dalszövegek', True),
    ('Rick Astley - Never Gonna Give You Up (Karaoke)', 'Sing King', False),
    ('Never Gonna Give You Up - Rick Astley (Cover by Valaki)', 'Valaki', False),
    ('Rick Astley - Never Gonna Give You Up LIVE 2023', 'Rick Astley', False),
    ('Never Gonna Give You Up', 'Valaki Zenéi', False),
])
def test_ordinary_youtube_videos(title, channel, ok):
    assert (best(song(), [from_video('v', title, channel, 213)]) is not None) is ok


def test_the_companys_upload_is_better_than_a_video():
    video = from_video('video', 'Rick Astley - Never Gonna Give You Up (Official Video)', 'Rick Astley', 213)
    topic = from_video('topic', 'Never Gonna Give You Up', 'Rick Astley - Topic', 214)
    assert best(song(), [video, topic]).id == 'topic'
