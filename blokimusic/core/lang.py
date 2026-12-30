"""The language of the program, Hungarian or English (US-59).

The code holds the Hungarian texts. tr() gives a text in the language in use; the English pairs are in english.py,
and tests/test_sprint21_language.py fails when one is missing. The log (naplo.txt) stays Hungarian.

Translate where a text is shown, not where a module is loaded: the language is chosen only at start.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import sys

from .english import EN

LANGUAGES = {'hu': 'Magyar', 'en': 'English'}      # each by its own name
_HUNGARIAN = 0x0E                                  # Windows' number for it, whatever the country
_PICKED = re.compile(r' \((\d+) (?:/|of) (\d+) (?:elem|items?)\)$')      # how many songs of a list were wanted
_MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()

_now = 'hu'


def use(language: str) -> None:
    global _now
    _now = language if language in LANGUAGES else 'hu'


def current() -> str:
    return _now


def system_language() -> str:
    """Hungarian where the computer speaks Hungarian, English everywhere else."""
    if sys.platform == 'win32':
        import ctypes
        return 'hu' if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == _HUNGARIAN else 'en'
    env = next(filter(None, (os.environ.get(k) for k in ('LC_ALL', 'LC_MESSAGES', 'LANG'))), '')
    return 'hu' if env.lower().startswith('hu') else 'en'


def tr(text: str, sense: str = '', /, language: str = '', **values: object) -> str:
    """The text in the language in use, with the `values` put into its {places}. `n` also decides between the
    English singular and plural. `sense`: tells apart a Hungarian text that has two English pairs."""
    if (language or _now) == 'en':
        pair = EN.get((text, sense)) or EN.get(text, text)
        text = pair if isinstance(pair, str) else pair[values['n'] != 1]
    return text.format(**values) if values else text


def tr_parts(text: str) -> str:
    """'MP4 · Legjobb · felirat': stored in Hungarian (history.json), so each part is translated when it is shown."""
    return ' · '.join(tr(part) for part in text.split(' · '))


def tr_title(title: str) -> str:
    """'Some list (2 / 5 elem)': the title of a download was made in the language of that day."""
    m = _PICKED.search(title)
    return tr('{title} ({picked} / {n} elem)', title=title[:m.start()], picked=m[1], n=int(m[2])) if m else title


def number(value: float) -> str:
    """One decimal: 1,5 or 1.5."""
    text = f'{value:.1f}'
    return text if _now == 'en' else text.replace('.', ',')


def day(year: int, month: int, date: int) -> str:
    """2026. 12. 30. or 30 Dec 2026: the English one names the month, so nobody can mix it up with the day."""
    return f'{date} {_MONTHS[month - 1]} {year}' if _now == 'en' else f'{year}. {month:02d}. {date:02d}.'


def moment(seconds: float) -> str:
    """Date and time in a table: as wide in English as in Hungarian."""
    return f'{dt.datetime.fromtimestamp(seconds):{"%Y-%m-%d %H:%M" if _now == "en" else "%Y.%m.%d. %H:%M"}}'


def subtitle_preference() -> tuple[str, ...]:
    """The subtitle languages offered first, and taken when nobody chose."""
    return ('en',) if _now == 'en' else ('hu', 'en')
