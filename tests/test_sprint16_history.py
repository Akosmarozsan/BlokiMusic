"""US-35: at an immediate restart the old program is still closing while the new one has started, and two windows can
be open for long. The history of the one must not disappear when the other writes its own."""
import json
import os
import time

import pytest

from blokimusic.core import settings
from blokimusic.core.settings import HISTORY_LIMIT, History


@pytest.fixture
def path(tmp_path) -> str:
    return str(tmp_path / 'history.json')


def _add(h: History, *titles: str) -> None:
    for t in titles:
        h.add(t, f'u-{t}', 'YouTube', 'MP3', [])


def _titles(h: History) -> list[str]:
    return [i['title'] for i in h.items]


def _written(path: str) -> list[str]:
    with open(path, encoding='utf-8') as f:
        return [i['title'] for i in json.load(f)]


@pytest.fixture
def refused(monkeypatch):
    """The next errors that writing the file gives."""
    errors, real = [], settings._atomic_write

    def write(*a):
        if errors:
            raise errors.pop()
        real(*a)
    monkeypatch.setattr(settings, '_atomic_write', write)
    return errors


def test_two_programs_keep_each_others_entries(path):
    old, new = History(path), History(path)
    _add(old, 'a')
    _add(new, 'b')
    _add(old, 'c')
    assert _written(path) == _titles(old) == ['c', 'b', 'a']
    new.reload()
    assert _titles(new) == ['c', 'b', 'a']


def test_what_the_other_program_cleared_stays_cleared(path):
    old = History(path)
    _add(old, 'a', 'b')
    new = History(path)
    old.clear()
    _add(new, 'c')
    assert _written(path) == ['c']


def test_clearing_can_bring_back_the_entries_of_the_other_program_too(path):
    old, new = History(path), History(path)
    _add(old, 'a')
    removed = new.clear()
    assert _written(path) == []
    _add(old, 'b')
    new.restore(removed)
    assert _written(path) == ['b', 'a']


def test_a_refused_write_is_tried_again(path, refused):
    """Windows refuses to replace a file while a virus scanner reads it."""
    h = History(path)
    refused += [PermissionError(13, 'Access is denied')] * 3
    _add(h, 'a')
    assert _written(path) == ['a']


def test_an_entry_that_cannot_be_written_comes_with_the_next_one(path, refused):
    """...and does not stop the closing of the window, which writes the last entries."""
    h = History(path)
    _add(h, 'a')
    refused.append(OSError(28, 'No space left on device'))
    t = time.monotonic()
    _add(h, 'b')
    assert _titles(h) == ['b', 'a'] and _written(path) == ['a'] and time.monotonic() - t < 0.5
    _add(History(path), 'c')
    _add(h, 'd')
    assert _written(path) == ['d', 'b', 'c', 'a']


@pytest.mark.parametrize('text', ['', '{"a": 1}', '[{"title": "a"', None])
def test_a_file_that_became_unreadable_does_not_empty_the_list(path, text):
    h = History(path)
    _add(h, 'a')
    if text is None:
        os.remove(path)
    else:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
    _add(h, 'b')
    assert _written(path) == ['b', 'a']


def test_the_limit_holds_for_both(path):
    old, new = History(path), History(path)
    old.items = [{'title': str(n)} for n in range(HISTORY_LIMIT)]
    old.save()
    _add(new, 'a')
    assert len(new.items) == HISTORY_LIMIT and _written(path)[:2] == ['a', '0']
