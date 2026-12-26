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


@pytest.mark.parametrize('length, ok', [(213, True), (219, True), (208, True), (232, False), (180, False), (None, False)])
def test_the_length_has_to_fit(length, ok):
    assert (best(song(), [found('Never Gonna Give You Up', duration=length)]) is not None) is ok


def test_an_unknown_part_in_the_title_needs_an_even_closer_length():
    assert score(song(), found('Never Gonna Give You Up (2022 Mixtape)', duration=214))
    assert score(song(), found('Never Gonna Give You Up (2022 Mixtape)', duration=218)) is None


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
