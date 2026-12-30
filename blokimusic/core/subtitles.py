"""Subtitle languages a video offers: which ones, in which order, and what to call them."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .lang import subtitle_preference, tr

# yt-dlp lists these among the subtitles, but they are chat logs, not subtitles
NOT_SUBTITLES = {'live_chat', 'rechat', 'danmaku', 'comments'}
SUB_EXTS = ('.srt', '.vtt', '.ass', '.ssa', '.ttml', '.lrc', '.sbv', '.json3', '.srv1', '.srv2', '.srv3')

LANG_NAMES = {
    'hu': 'magyar', 'en': 'angol', 'de': 'német', 'fr': 'francia', 'es': 'spanyol', 'it': 'olasz',
    'pt': 'portugál', 'nl': 'holland', 'pl': 'lengyel', 'cs': 'cseh', 'sk': 'szlovák', 'ro': 'román',
    'hr': 'horvát', 'sr': 'szerb', 'sl': 'szlovén', 'bg': 'bolgár', 'uk': 'ukrán', 'ru': 'orosz',
    'el': 'görög', 'tr': 'török', 'sv': 'svéd', 'fi': 'finn', 'no': 'norvég', 'nb': 'norvég', 'da': 'dán',
    'et': 'észt', 'lv': 'lett', 'lt': 'litván', 'ja': 'japán', 'ko': 'koreai', 'zh': 'kínai', 'ar': 'arab',
    'he': 'héber', 'hi': 'hindi', 'id': 'indonéz', 'vi': 'vietnámi', 'th': 'thai', 'fa': 'perzsa',
}


@dataclass(frozen=True)
class SubtitleLang:
    code: str            # what yt-dlp's subtitleslangs expects, e.g. 'hu', 'en-US', 'en-orig'
    auto: bool = False   # made by the site's speech recognition, not by a person

    @property
    def base(self) -> str:
        return base_lang(self.code)

    @property
    def label(self) -> str:
        return lang_label(self.code) + (' ' + tr('(automatikus)') if self.auto else '')


def base_lang(code: str) -> str:
    """'en-US' / 'en_GB' / 'en-orig' -> 'en'."""
    return (code or '').replace('_', '-').split('-')[0].lower()


def lang_label(code: str) -> str:
    """Its name: 'hu' -> 'magyar', 'en-US' -> 'angol (US)', 'en-orig' -> 'angol (eredeti)'."""
    base = base_lang(code)
    if base not in LANG_NAMES:
        return code
    name = tr(LANG_NAMES[base])
    rest = (code or '').replace('_', '-').split('-', 1)[1:]
    if not rest:
        return name
    region = rest[0]
    return f"{name} ({tr('eredeti') if region.lower() == 'orig' else region})"


def _order(lang: SubtitleLang) -> tuple:
    base = lang.base
    first = subtitle_preference()
    rank = first.index(base) if base in first else len(first)
    return (lang.auto, rank, lang_label(lang.code).lower(), lang.code)


def sort_langs(langs: list[SubtitleLang]) -> list[SubtitleLang]:
    """Made by people before automatic ones; the user's own first, then the rest by name."""
    return sorted(langs, key=_order)


def _has_tracks(tracks: Any) -> bool:
    return isinstance(tracks, list) and any(isinstance(t, dict) and (t.get('url') or t.get('data'))
                                            for t in tracks)


def available_langs(info: dict[str, Any]) -> list[SubtitleLang]:
    """The languages worth showing on the info card.

    All subtitles made by people. Automatic captions only where no person-made one exists, and only
    the video's own language ('-orig') plus the user's (subtitle_preference): YouTube machine-translates them
    into a hundred languages, which would bury the useful ones."""
    manual = {code for code, tracks in (info.get('subtitles') or {}).items()
              if code not in NOT_SUBTITLES and _has_tracks(tracks)}
    langs = [SubtitleLang(c) for c in manual]
    manual_bases = {base_lang(c) for c in manual}
    auto = {code for code, tracks in (info.get('automatic_captions') or {}).items()
            if code not in NOT_SUBTITLES and _has_tracks(tracks)}
    orig_bases = {base_lang(c) for c in auto if c.endswith('-orig')}
    for code in auto:
        base = base_lang(code)
        if base in manual_bases:
            continue   # a person-made subtitle in that language is better
        if code.endswith('-orig') or (code in subtitle_preference() and base not in orig_bases):
            langs.append(SubtitleLang(code, auto=True))
    return sort_langs(langs)


def default_choice(langs: list[SubtitleLang], wanted: list[str] | tuple[str, ...]) -> list[str]:
    """Which of the offered languages to tick at first: the user's languages (e.g. ['hu', 'en']),
    exact code first, then the same language in another region ('en' matches 'en-US')."""
    chosen: list[str] = []
    for want in wanted:
        exact = [lang.code for lang in langs if lang.code.lower() == want.lower()]
        same = [lang.code for lang in langs if lang.base == base_lang(want)]
        pick = (exact or same)[:1]
        for code in pick:
            if code not in chosen:
                chosen.append(code)
    return chosen
