"""Links in a text (US-70), and on the clipboard: find the first one worth offering, and never offer the same
one twice in a row.

Nothing is downloaded and nothing leaves the computer: the text is only looked at."""
from __future__ import annotations

import re
import threading
from urllib.parse import urlsplit

from .spotify import LINKS

_URL_RE = re.compile(r'https?://[^\s<>"\'`]+', re.I)
_TRAILING = '.,;:!?)]}»”’\''
# where a link was pasted right behind another one; a link can also hold one ('...?url=https://...')
_GLUED = re.compile(r'(?<=[\w,;)\]-])(?=https?://)', re.I)
MAX_SCAN = 4000   # a huge clipboard (a whole document) is offered only when a link comes this early in it
MAX_ASKED = 50    # ...and of very many links the rest is taken as it is: each question takes some ms
# direct media files are fine too, even on a site yt-dlp has no extractor for
MEDIA_EXT = ('.mp4', '.m4v', '.mkv', '.webm', '.mov', '.avi', '.mp3', '.m4a', '.aac', '.ogg', '.opus',
             '.flac', '.wav', '.m3u8', '.mpd')

_NOT_SITES = ('Generic', 'KnownDRM', 'KnownPiracy', 'KnownLiability')
_extractors: list | None = None
_lock = threading.Lock()


def first_link(text: str | None) -> str | None:
    """The first http(s) link in the text, without the punctuation a sentence puts after it."""
    m = _URL_RE.search((text or '')[:MAX_SCAN])
    return _tidy(m.group(0)) if m else None


def all_links(text: str | None) -> list[str]:
    """Every different http(s) link in the text, in its order; what separates them does not matter."""
    found = (_tidy(url) for url in _URL_RE.findall(_GLUED.sub(' ', text or '')))
    return list(dict.fromkeys(filter(None, found)))


def _tidy(url: str) -> str | None:
    while url and url[-1] in _TRAILING:
        # keep a closing bracket that belongs to the link, e.g. .../Foo_(band)
        if url[-1] == ')' and url.count('(') >= url.count(')'):
            break
        url = url[:-1]
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.hostname or ''
    if not host or ('.' not in host and host != 'localhost'):
        return None
    return url


def _site_extractors() -> list:
    """The program's own and yt-dlp's extractors, except the catch-all generic one and those that only refuse
    a site (built once, ~0.2 s)."""
    global _extractors
    with _lock:
        if _extractors is None:
            from yt_dlp.extractor import gen_extractor_classes
            _extractors = [*LINKS, *(ie for ie in gen_extractor_classes() if ie.ie_key() not in _NOT_SITES)]
        return _extractors


def warm_up() -> None:
    """Build the extractor list ahead of time (call it from a worker thread at start)."""
    _site_extractors()


def is_supported(url: str) -> bool:
    """A site yt-dlp knows by name, or a direct link to a media file."""
    path = urlsplit(url).path.lower()
    if path.endswith(MEDIA_EXT):
        return True
    for ie in _site_extractors():
        try:
            if ie.suitable(url):
                return True
        except Exception:
            continue
    return False


def short_link(url: str, limit: int = 48) -> str:
    """'https://www.youtube.com/watch?v=abc' -> 'youtube.com/watch?v=abc', cut to the limit with '…'."""
    p = urlsplit(url)
    host = (p.hostname or '').removeprefix('www.')
    rest = p.path + (f'?{p.query}' if p.query else '')
    text = host + (rest if rest != '/' else '')
    return text if len(text) <= limit else text[:limit - 1] + '…'


class ClipboardOffer:
    """Decides whether the link on the clipboard should be offered.

    The same link is offered once: after that it is remembered until a different link shows up. When the first link
    is a supported one, the other supported ones come with it, with a space between them (US-70)."""

    def __init__(self, supported=is_supported) -> None:
        self.last: str | None = None
        self._supported = supported

    def check(self, clipboard_text: str | None, field_text: str = '', enabled: bool = True) -> str | None:
        if not enabled:
            return None
        links = all_links(clipboard_text) if first_link(clipboard_text) else []
        text = ' '.join(links)
        if not links or text == self.last:
            return None
        self.last = text
        if links == all_links(field_text):
            return None   # it is already in the field
        good = [url for url in links[:MAX_ASKED] if self._supported(url)]
        return ' '.join(good + links[MAX_ASKED:]) if links[0] in good else None
