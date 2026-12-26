"""US-46: every error the user sees is Hungarian, names the real cause, and the raw text is kept."""
from __future__ import annotations

import re

import pytest
from yt_dlp.utils import DownloadError, ExtractorError, GeoRestrictedError

from blokimusic.core.errors import BlokiMusicError, UNKNOWN, explain, friendly_error, main_error

LOGIN = 'Ehhez bejelentkezés kell'


def _text(raw: str) -> str:
    return friendly_error(DownloadError(raw))


# the messages of the Windows test (B9, B10) and what the big sites say in yt-dlp 2026.12.12
@pytest.mark.parametrize('raw, start', [
    ('ERROR: [youtube] xxxxxxxxxxx: This video is unavailable', 'Ez a tartalom nem érhető el'),
    ('ERROR: [youtube] xxxxxxxxxxx: Video unavailable. This video is no longer available because the YouTube '
     'account associated with this video has been terminated.', 'Ez a tartalom nem érhető el'),
    ('ERROR: [youtube] xxxxxxxxxxx: Video unavailable. This video has been removed by the uploader',
     'Ez a tartalom nem érhető el'),
    ('ERROR: [vimeo] 1084537: The web client only works when logged-in. Use --cookies, --cookies-from-browser, '
     '--username and --password, --netrc-cmd, or --netrc (vimeo) to provide account credentials.', LOGIN),
    ('ERROR: [x] 1: This video is only available for registered users. Use --cookies-from-browser or --cookies for '
     'the authentication.', LOGIN),
    ('ERROR: [twitter] 1: NSFW tweet requires authentication. Use --cookies', LOGIN),
    ('ERROR: [Instagram] a: You need to log in to access this content', LOGIN),
    ('ERROR: [youtube] a: Sign in to confirm your age. This video may be inappropriate for some users.',
     'Korhatáros tartalom'),
    ('ERROR: [facebook] 1: This video is age-restricted and requires authentication', 'Korhatáros tartalom'),
    ('ERROR: [youtube] a: Sign in to confirm you’re not a bot. Use --cookies-from-browser or --cookies for the '
     'authentication.', 'A YouTube most túl sok kérést lát'),
    ('ERROR: [youtube] a: Private video. Sign in if you\'ve been granted access to this video', 'Ez egy privát'),
    ('ERROR: [tiktok] a: This user\'s account is private. Log into an account that has access', 'Ez egy privát'),
    ('ERROR: [youtube] a: Join this channel to get access to members-only content like this video, and other '
     'exclusive perks.', 'Ezt csak a csatorna támogatói'),
    ('ERROR: [vimeo] 1: This video is protected by a password, use the --video-password option',
     'Ezt a tartalmat jelszó védi'),
    ('ERROR: [generic] a: This video is DRM protected', 'Másolásvédett (DRM)'),
    ('ERROR: [youtube] a: Premieres in 3 hours', 'Ez a tartalom még nem indult el'),
    ('ERROR: [youtube] a: This live event will begin in a few moments.', 'Ez a tartalom még nem indult el'),
    ('ERROR: [youtube] a: The uploader has not made this video available in your country', 'A tartalom nem érhető el eb'),
    ('ERROR: [x] a: This video is not available from your location due to geo restriction', 'A tartalom nem érhető el eb'),
    ('ERROR: [twitter] 1: No video could be found in this tweet', 'Ezen a linken nem találtam'),
    ('ERROR: [Instagram] a: There is no video in this post', 'Ezen a linken nem találtam'),
    ('ERROR: [facebook] a: No video formats found!', 'Ezen a linken nem találtam'),
    ('ERROR: Unsupported URL: https://example.com/nincs-itt-video', 'Ez a link nem támogatott'),
    ("ERROR: [generic] 'abc' is not a valid URL. Set --default-search", 'Érvénytelen link'),
    ('ERROR: [vimeo] 1: Unable to download webpage: HTTP Error 404: Not Found (caused by <HTTPError 404: Not Found>)',
     'A tartalom nem található (404)'),
    ('ERROR: unable to download video data: HTTP Error 403: Forbidden', 'A szerver megtagadta a hozzáférést (403)'),
    ('ERROR: [x] a: Unable to download webpage: HTTP Error 429: Too Many Requests', 'Az oldal most túl sok kérést'),
    ('ERROR: [x] a: Unable to download webpage: HTTP Error 503: Service Unavailable', 'Az oldal szervere most hibát'),
    ("ERROR: [youtube] a: Unable to download webpage: <urllib3.connection.HTTPSConnection object>: Failed to resolve "
     "'www.youtube.com' ([Errno 11001] getaddrinfo failed)", 'Nem érem el az oldalt'),
    ('ERROR: [x] a: Unable to download webpage: Failed to perform, curl: (6) Could not resolve host: x.com.',
     'Nem érem el az oldalt'),
    ('ERROR: [download] Got error: The read operation timed out', 'A kapcsolat megszakadt'),
    ('ERROR: [download] Got error: 1024 bytes read, 2048 more expected', 'A kapcsolat megszakadt'),
    ('ERROR: Postprocessing: Conversion failed!', 'Az átalakítás nem sikerült'),
    ('ERROR: Postprocessing: ffprobe and ffmpeg not found. Please install or provide the path using --ffmpeg-location',
     'Az FFmpeg nem található'),
    ('ERROR: unable to write data: [Errno 28] No space left on device', 'Betelt a lemez'),
    ("ERROR: unable to open for writing: [Errno 13] Permission denied: 'C:\\\\Program Files\\\\a.mp4'",
     'Nem tudok írni a mentési mappába'),
    ('ERROR: Could not copy Chrome cookie database. See https://github.com/yt-dlp/yt-dlp/issues/7271 for more info',
     'Nem tudom kiolvasni a böngésző sütijeit'),
    ("ERROR: Failed to decrypt with DPAPI. See https://github.com/yt-dlp/yt-dlp/issues/10927 for more info",
     'Nem tudom kiolvasni a böngésző sütijeit'),
    ('ERROR: could not find firefox cookies database in C:\\Users\\a', 'Nem tudom kiolvasni a böngésző sütijeit'),
    ('ERROR: [youtube] a: Requested format is not available. Use --list-formats for a list of available formats',
     'A kért formátum nem érhető el'),
    ('ERROR: [vimeo] 1: Unable to extract info section; please report this issue on  '
     'https://github.com/yt-dlp/yt-dlp/issues?q= , filling out the appropriate issue template. Confirm you are on '
     'the latest version using  yt-dlp -U', 'A program nem tudta értelmezni az oldalt'),
])
def test_known_errors_are_told_in_hungarian(raw, start):
    text = _text(raw)
    assert text.startswith(start), text
    assert not re.search(r'--cookies|ERROR|yt-dlp|\bvideo is\b', text)


def test_login_advice_names_the_setting():
    text = _text('ERROR: [vimeo] 1084537: The web client only works when logged-in. Use --cookies')
    assert 'Beállítások' in text and 'böngésző' in text and 'süti' in text


def test_an_unknown_error_is_a_hungarian_sentence_and_the_raw_text_is_kept():
    e = explain(DownloadError('ERROR: [abc] 12: Something nobody has seen before'))
    assert isinstance(e, BlokiMusicError)
    assert str(e) == UNKNOWN and 'Something' not in str(e) and 'napló' not in UNKNOWN     # „Részletek” shows it
    assert e.detail == '[abc] 12: Something nobody has seen before'


def test_what_the_site_itself_says_is_shown():
    """'Vimeo says: ...' is the site's own explanation: the only text that tells what is wrong."""
    text = _text('ERROR: [soundcloud] a: soundcloud said: This track was removed at the request of Xy')
    assert text == 'Az oldal ezt válaszolta: „This track was removed at the request of Xy”'


def test_known_errors_keep_the_raw_text_too():
    e = explain(DownloadError('ERROR: [youtube] x: Private video. Sign in'))
    assert str(e).startswith('Ez egy privát') and e.detail == '[youtube] x: Private video. Sign in'


def test_our_own_errors_pass_unchanged():
    mine = BlokiMusicError('A lista üres, nincs mit letölteni.')
    assert explain(mine) is mine and mine.detail == ''


def test_exceptions_without_text():
    e = explain(KeyError())
    assert str(e) == UNKNOWN and e.detail == 'KeyError'


def test_extractor_errors_of_the_real_classes():
    assert friendly_error(GeoRestrictedError('not here')).startswith('A tartalom nem érhető el eb')
    assert friendly_error(ExtractorError('Unable to extract title', video_id='1', ie='Vimeo')).startswith(
        'A program nem tudta értelmezni')


# ---- the real cause, not another error that was only logged on the way

def test_the_cause_wins_over_what_followed_from_it():
    assert main_error(['ERROR: fragment 3 not found, unable to continue',
                       'ERROR: unable to write data: write to closed file']).startswith('ERROR: fragment 3')
    assert '403' in main_error(['ERROR: unable to download video data: HTTP Error 403: Forbidden',
                                'ERROR: write to closed file'])


def test_the_last_error_counts_when_they_are_equal():
    """An item ends with its last error; an earlier one was survived."""
    assert main_error(['ERROR: HTTP Error 403: Forbidden', 'ERROR: Postprocessing: Conversion failed!']
                      ) == 'ERROR: Postprocessing: Conversion failed!'
    assert main_error([]) == ''


def test_a_403_inside_a_conversion_error_is_not_a_refused_download():
    """B3: the message must be about the step that failed."""
    text = _text('ERROR: Postprocessing: Error opening output file HTTP Error 403 - Forbidden Song.ogg.')
    assert text.startswith('Az átalakítás nem sikerült')


def test_a_title_cannot_pass_for_an_error():
    """yt-dlp quotes file names and titles: only what stands outside the quotes counts."""
    text = _text("ERROR: unable to open for writing: [Errno 22] Invalid argument: 'Private video DRM protected.mp4'")
    assert not text.startswith(('Ez egy privát', 'Másolásvédett'))


@pytest.mark.parametrize('raw', [
    # word for word from the owner's PC, 2026-12-22
    '[Bandcamp] let: Got client challenge webpage response with chrome-152:windows-10; please report this issue on '
    'https://github.com/yt-dlp/yt-dlp/issues?q= , filling out the appropriate issue template. Confirm you are on the '
    'latest version using yt-dlp -U',
    '[generic] Got HTTP Error 403 caused by Cloudflare anti-bot challenge; try again with --extractor-args '
    '"generic:impersonate"'])
def test_a_site_checking_its_visitors(raw):
    """Nothing is wrong with the program or the link, so no 'update the engine' here; and it is not walked around."""
    text = friendly_error(Exception(raw))
    assert 'ellenőrzi a látogatóit' in text and 'később' in text and 'Motor frissítése' not in text
