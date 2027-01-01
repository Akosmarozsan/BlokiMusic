"""What went wrong, told in the language of the user (US-46, US-59).

yt-dlp reports everything as English text. `explain()` turns it into an error whose text is a Hungarian
(or English) sentence that says what happened and what helps, and keeps the raw text in `detail` for those who want to
see it. The log (core/log.py) gets the raw text too.
"""
from __future__ import annotations

import re

from yt_dlp.utils import GeoRestrictedError

from .lang import tr
from .models import LeftOut
from .spotify import CHANGED, NOT_FOUND, NOT_SHOWN, NOTHING, OTHER_KIND


class BlokiMusicError(Exception):
    """Error with a message that can be shown to the user as-is (already in the user's language)."""

    busy = False            # the site was too busy: it may work when fewer downloads are running (US-64)
    failed: list[LeftOut] = []      # when nothing came of a playlist: each of its items (US-103)

    def __init__(self, message: str = '', detail: str = '') -> None:
        super().__init__(message)
        self.detail = detail            # the raw, usually English text behind it


UNKNOWN = 'Ismeretlen hiba történt, a letöltés nem sikerült.'
CONVERSION = 'Az átalakítás nem sikerült.'
NO_FILE = 'A letöltés nem hozott létre fájlt.'
_DISK_FULL = 'Betelt a lemez. Szabadíts fel helyet, vagy válassz másik mentési mappát.'
_NO_WRITE = 'Nem tudok írni a mentési mappába. Válassz másikat, vagy nézd meg, nincs-e megnyitva a fájl.'
_NO_FFMPEG = 'Az FFmpeg nem található. A Beállításokban a „Rendszerellenőrzés” letölti.'
_LOGIN = ('Ehhez bejelentkezés kell. Jelentkezz be az oldalra a böngésződben, majd a Beállításokban válaszd ki '
          'azt a böngészőt a sütikhez.')
_GEO = 'A tartalom nem érhető el ebben az országban.'
_LATER = 'A szerver a fájl egy részét újrapróbálás után sem adta oda. Próbáld újra kicsit később.'

# problems of this computer; these can stop the download and the conversion too
_LOCAL = [
    (r'errno 28\b|winerror 112\b|no space left', _DISK_FULL),
    (r'errno 13\b|winerror (5|32)\b|permission denied', _NO_WRITE),
    (r'ffmpeg not found|ffprobe not found|ffprobe and ffmpeg not found', _NO_FFMPEG),
]

# the first line that fits is told, so the exact ones come before the general ones
_KNOWN = [
    # Spotify links (US-66..68), core/spotify.py
    (NOT_FOUND.lower(), 'Ehhez a dalhoz nem találtunk biztosan ugyanolyan felvételt a YouTube-on, ezért nem töltöttük le.'),
    (NOT_SHOWN.lower(), 'Ezt a Spotify belépés nélkül nem mutatja meg. A lejátszási listát a Spotifyban lehet nyilvánossá tenni.'),
    (NOTHING.lower(), 'Ezen a linken a Spotify nem mutat semmit. Nézd meg, jó-e a link.'),
    (CHANGED.lower(), 'A Spotify oldala megváltozott, ezért a dal adatait most nem tudjuk kiolvasni.'),
    (OTHER_KIND.lower(), 'A Spotifyról dal, album és lejátszási lista linkje használható.'),
    (r'unsupported url', 'Ez a link nem támogatott, vagy nem médiát tartalmaz.'),
    (r'is not a valid url', 'Érvénytelen link.'),
    (r'cookie database|cookies database|decrypt with dpapi|failed to load cookies',
     'Nem tudom kiolvasni a böngésző sütijeit. Zárd be a böngészőt, és próbáld újra, vagy válassz másikat a '
     'Beállításokban (a Firefox szokott működni).'),
    (r'not a bot', 'A YouTube most túl sok kérést lát erről a gépről. Várj néhány percet, és próbáld újra; '
                   'segít, ha a Beállításokban kevesebb elem jön egyszerre.'),
    (r'confirm your age|age.restricted', 'Korhatáros tartalom: a Beállításokban válassz böngészőt a sütikhez.'),
    (r'members.only|join this channel', 'Ezt csak a csatorna támogatói nézhetik meg. Ha te is az vagy, a '
                                        'Beállításokban válassz böngészőt a sütikhez.'),
    (r'private video|account is (likely either )?private|private subreddit|protected tweet',
     'Ez egy privát tartalom. Ha neked látható, a Beállításokban válassz böngészőt a sütikhez.'),
    (r'password.protected|protected by a password|--video-password', 'Ezt a tartalmat jelszó védi, ezért nem tölthető le.'),
    (r'drm.protected|\bdrm\b', 'Másolásvédett (DRM) tartalom, ezért nem tölthető le.'),
    (r'premieres in|live event will begin|is scheduled for|not started yet',
     'Ez a tartalom még nem indult el. Próbáld újra, amikor már látható.'),
    (r'geo.?restrict|(in|from) your (country|location|region)|not available in this country', _GEO),
    (r'only works when logged.in|registered users|requires authentication|authentication is required|'
     r'(need|must|have) to (be )?log(ged)? ?in|must be logged into|log into an account|login required|'
     r'redirected to the login page|cookies.* are needed|sign in\b|--cookies', _LOGIN),
    (r'client challenge|anti-bot challenge', 'Az oldal most ellenőrzi a látogatóit, és nem engedi be a programot. '
                                             'Ez többnyire elmúlik; próbáld újra később.'),
    (r'impersonat', 'Ez az oldal csak böngészőnek válaszol, és most nem sikerült annak látszani. Próbáld újra '
                    'kicsit később.'),
    (r'\bip (address )?(is|was|has been) blocked', 'Az oldal nem engedi megnyitni ezt a tartalmat erről az internetkapcsolatról. '
                                                'Lehet, hogy törölték, vagy csak máshonnan érhető el.'),
    (r'no video (could be )?found|no videos? found|there (is no video|are no entries)|no media found|no video formats found|'
     r'does not have (a|any) videos?', 'Ezen a linken nem találtam letölthető videót vagy zenét.'),
    (r'video (is )?unavailable|(content|tweet|video|clip|broadcast) is (unavailable|unreachable|not available|'
     r'no longer available)|video not available|no longer available|has been removed|does not exist|'
     r'account .*terminated', 'Ez a tartalom nem érhető el: törölték, letiltották, vagy rossz a link.'),
    (r'http error 404|http error 410', 'A tartalom nem található (404). Nézd meg, jó-e a link.'),
    (r'http error 429|too many requests', 'Az oldal most túl sok kérést kap erről a gépről (429). Várj néhány '
                                          'percet, és próbáld újra.'),
    # 403 gives no 'update the engine' advice: the usual reason is a passing refusal (B4, B5)
    (r'http error 403', 'A szerver megtagadta a hozzáférést (403), újrapróbálás után is. Próbáld újra kicsit később.'),
    (r'http error 5\d\d', 'Az oldal szervere most hibát ad. Próbáld újra kicsit később.'),
    (r'requested format is not available', 'A kért formátum nem érhető el ennél a tartalomnál.'),
    (r'write to closed file|unable to continue', _LATER),
    (r'failed to resolve|could not resolve|getaddrinfo|name or service not known|name resolution|errno 1100[1-4]\b|'
     r'winerror 100(50|51|65)\b|network is unreachable|no route to host|connection refused|winerror 10061\b',
     'Nem érem el az oldalt. Nézd meg, van-e internetkapcsolat.'),
    (r'certificate', 'Nem sikerült biztonságos kapcsolatot létesíteni az oldallal. Nézd meg, jó-e a gép dátuma és '
                     'órája, és nem szól-e bele vírusirtó vagy proxy.'),
    (r'timed out|timeout|winerror 100(53|54|60)\b|connection (was )?(reset|aborted|closed)|remote end closed|'
     r'incompleteread|bytes read|more expected|curl: \((18|28|35|52|55|56)\)',
     'A kapcsolat megszakadt. Próbáld újra.'),
    (r'unable to download', 'A letöltés nem sikerült (hálózati hiba). Próbáld újra kicsit később.'),
    (r'please report this issue|unable to extract|failed to extract|failed to parse',
     'A program nem tudta értelmezni az oldalt; lehet, hogy az oldal megváltozott. Segíthet a Beállításokban a '
     '„Motor frissítése”.'),
]

_SITE_SAYS = re.compile(r'\b(?:said|says):\s*(?P<text>[^\n]{3,200})', re.I)
_QUOTED_FILE = re.compile(r"""(['"])[^'"\n]*\.\w{2,5}\1""")


def raw_text(exc: BaseException) -> str:
    """The error's own words, without yt-dlp's 'ERROR: '."""
    text = re.sub(r'^\s*(ERROR:\s*)+', '', str(exc)).strip()
    return text or exc.__class__.__name__


def _is_geo_block(exc: BaseException) -> bool:
    """yt-dlp has a class for this one, whatever words the site used."""
    inner = (getattr(exc, 'exc_info', None) or (None, None))[1]
    return any(isinstance(e, GeoRestrictedError) for e in (exc, inner))


def _find(table: list[tuple[str, str]], text: str) -> str:
    return tr(next((told for pattern, told in table if re.search(pattern, text)), ''))


def friendly_error(exc: BaseException) -> str:
    """The sentence for an error; for one nobody has seen yet, a general one (UNKNOWN)."""
    if isinstance(exc, BlokiMusicError):
        return str(exc)
    raw = raw_text(exc)
    # a title or file name can hold anything, also words that look like an error
    text = _QUOTED_FILE.sub("''", raw).lower()
    if 'postprocessing' in text:
        return _find(_LOCAL, text) or tr(CONVERSION)
    if _is_geo_block(exc):
        return tr(_GEO)
    known = _find(_LOCAL, text) or _find(_KNOWN, text)
    if known:
        return known
    said = _SITE_SAYS.search(raw)
    return tr('Az oldal ezt válaszolta: „{answer}”', answer=said['text'].strip()) if said else tr(UNKNOWN)


def explain(exc: BaseException) -> BlokiMusicError:
    """The error to show: our sentence, the raw one in `detail`. Our own errors pass unchanged."""
    return exc if isinstance(exc, BlokiMusicError) else BlokiMusicError(friendly_error(exc), raw_text(exc))


_FOLLOWS = re.compile(r'write to closed file|i/o operation on closed file', re.I)


def main_error(errors: list[str]) -> str:
    """Of the errors yt-dlp logged for one item, the one that ended it: the last one, unless that only
    followed from an earlier one (a file closed because a piece of it was refused)."""
    causes = [e for e in errors if not _FOLLOWS.search(e)]
    return (causes or errors or [''])[-1]


def cause_of(exc: BaseException | None, errors: list[str], ffmpeg: str = '') -> BlokiMusicError:
    """The error to show for an item that ended with `exc`, or without a file (None). `errors`: what yt-dlp
    logged for it, `ffmpeg`: the last words of a failed FFmpeg."""
    if exc is None or _FOLLOWS.search(str(exc)):
        text = main_error(errors)
        if exc is None and not text:
            return BlokiMusicError(tr(NO_FILE))
        exc = Exception(text) if text else exc
    if ffmpeg and 'postprocessing' in str(exc).lower():
        exc = Exception(f'{exc}\n{ffmpeg}')
    return explain(exc)


# US-43 (B4): errors that are often gone a moment later (YouTube's 403 on a stream URL that went stale,
# a dropped connection). One automatic retry runs the whole download again, with a fresh analysis.
_TRANSIENT = ('http error 403', 'http error 429', 'http error 500', 'http error 502', 'http error 503',
              'http error 504', 'timed out', 'connection reset', 'connection aborted', 'remote end closed',
              'incompleteread', 'unable to download', 'got error',
              # a piece of the file was refused, even when asked again. yt-dlp closes the file then, and a
              # piece arriving on another connection may run into that first
              'not found, unable to continue', 'write to closed file')


def whole_text(exc: BaseException) -> str:
    """The words of an error and of those that led to it."""
    chain, e = [], exc
    while e is not None and len(chain) < 5:
        chain.append(str(e).lower())
        e = e.__cause__ or e.__context__
    return ' | '.join(chain)


def is_transient(exc: BaseException) -> bool:
    """True for download errors worth one more try (never for a failed conversion)."""
    text = whole_text(exc)
    return 'postprocessing' not in text and any(t in text for t in _TRANSIENT)


def asks_if_robot(text: str) -> bool:
    """True when the site takes the program for a robot: more questions would only make that longer."""
    return 'not a bot' in text.lower()


def too_busy(text: str) -> bool:
    """True for an error that may be gone when nothing else is loading any more."""
    text = text.lower()
    return is_transient(Exception(text)) and not asks_if_robot(text) and not any(
        no in text for no in ('http error 404', 'http error 410'))


def before_processing(exc: BaseException) -> bool:
    """False when the download itself was fine and only the conversion failed: no use downloading again."""
    return 'postprocessing' not in str(exc.__cause__ or exc).lower()
