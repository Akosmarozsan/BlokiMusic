"""Small helpers for text that is compared or shown."""
from __future__ import annotations

import re
import unicodedata

_CJK = '\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af'
WIDE_COMMA = rf'(?<![{_CJK}\s])\s*，\s*'          # not in Chinese or Japanese text, where it belongs


def fold(text: str) -> str:
    """For comparing: no accents, no capitals ('Jéja' -> 'jeja')."""
    return ''.join(c for c in unicodedata.normalize('NFKD', text or '') if not unicodedata.combining(c)).casefold()


def plain_commas(text: str) -> str:
    """yt-dlp writes a comma inside a name as a wide one ('，')."""
    return re.sub(WIDE_COMMA, ', ', text or '').strip()
