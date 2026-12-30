"""Sprint 21 (US-59): the program in English. Every text has its pair, and who gets which language."""
from __future__ import annotations

import ast
import datetime as dt
import json
import re
import string
import sys
from pathlib import Path

import pytest

from blokimusic.core import errors, lang
from blokimusic.core.english import EN
from blokimusic.core.lang import moment, number, system_language, tr, tr_parts, tr_title
from blokimusic.core.models import DownloadRequest, Mode
from blokimusic.core.options import subtitle_langs
from blokimusic.core.presets import qualities_for
from blokimusic.core.settings import Settings, human_size
from blokimusic.core.subtitles import available_langs, lang_label

ROOT = Path(__file__).parent.parent / 'blokimusic'
HUNGARIAN = re.compile('[áéíóöőúüűÁÉÍÓÖŐÚÜŰ]')

# Hungarian, but nobody reads it in the window
ENGINE_ROOM = {'trial.py': 'reasons for the log', 'deno_setup.py': 'only the build runs it'}
NOT_SHOWN = {
    ' formátum': 'log', 'kilépési kód ': 'log', 'Nem támogatott hangformátum címkézéshez: ': 'a mistake in the code',
    'frissített': 'the self-test line', 'beépített': 'the self-test line',
}


@pytest.fixture(autouse=True)
def _hungarian_again():
    yield
    lang.use('hu')


def _texts() -> tuple[dict[str, str], dict[str, str], set[str]]:
    """(what goes into tr(), the other Hungarian texts, every text) of the program, with the place of each."""
    keys: dict[str, str] = {}
    others: dict[str, str] = {}
    every: set[str] = set()
    for path in sorted(ROOT.rglob('*.py')):
        if path.name == 'english.py' or path.name in ENGINE_ROOM:
            continue
        tree = ast.parse(path.read_text(encoding='utf-8'))
        above = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            if isinstance(above[id(node)], ast.Expr):           # a docstring
                continue
            every.add(node.value)
            where, child, up = f'{path.name}:{node.lineno}', node, above[id(node)]
            while isinstance(up, ast.IfExp) and child is not up.test:     # tr('A' if x else 'B')
                child, up = up, above[id(up)]
            name = ast.unparse(up.func) if isinstance(up, ast.Call) else ''
            if (name == 'tr' and up.args and up.args[0] is child) or (name == 'pick' and child in up.args[1:]):
                keys.setdefault(node.value, where)
            elif HUNGARIAN.search(node.value) and not _in_log(node, above):
                others.setdefault(node.value, where)
    return keys, others, every


def _in_log(node: ast.AST, above: dict[int, ast.AST]) -> bool:
    while id(node) in above:
        node = above[id(node)]
        if isinstance(node, ast.Call) and ast.unparse(node.func).startswith('log.'):
            return True
    return False


def _plain(key) -> str:
    return key if isinstance(key, str) else key[0]


def _places(text: str) -> list[str]:
    return sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)


# -------------------------------------------------------------- every text has its English pair

def test_every_text_of_the_program_has_an_english_pair():
    keys, others, _ = _texts()
    have = {_plain(key) for key in EN}
    # a pattern that recognises Hungarian words in the title of a video is not a text
    missing = {text: where for text, where in (keys | others).items()
               if text not in have and text not in NOT_SHOWN and not re.search(r'\\[bs]', text)}
    assert len(keys) > 300
    assert missing == {}


def test_the_window_never_shows_a_text_past_tr():
    """In a function of gui/ every Hungarian text goes through tr(); tables above the functions are translated where shown."""
    have = {_plain(key) for key in EN}
    past = []
    for path in sorted((ROOT / 'gui').glob('*.py')):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        above = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or isinstance(above[id(node)], ast.Expr):
                continue
            if node.value not in have and not HUNGARIAN.search(node.value):
                continue
            around, up = [], node
            while (up := above.get(id(up))) is not None:
                around.append(up)
            calls = {ast.unparse(u.func) for u in around if isinstance(u, ast.Call)}
            if any(isinstance(u, ast.FunctionDef) for u in around) and not calls & {'tr', 'pick'} and not _in_log(node, above):
                past.append((path.name, node.value))
    assert past == [('queue_page.py', 'Legjobb')]           # describe_format(): what the history keeps


def test_no_english_pair_is_left_over():
    _, _, every = _texts()
    used = every | {part for text in every for part in text.split(' · ')}
    assert [key for key in EN if _plain(key) not in used] == []


def test_an_english_pair_has_the_same_places_and_no_hungarian():
    for key, pair in EN.items():
        for text in (pair,) if isinstance(pair, str) else pair:
            assert _places(text) == _places(_plain(key)), key
            assert text.strip() and (not HUNGARIAN.search(text)), key
        if not isinstance(pair, str):
            assert len(pair) == 2 and 'n' in _places(_plain(key)), key


def test_a_text_without_a_pair_would_be_found(monkeypatch):
    """The check itself works, and the program still says something."""
    monkeypatch.delitem(EN, 'Letöltési mappa')
    with pytest.raises(AssertionError, match='Letöltési mappa'):
        test_every_text_of_the_program_has_an_english_pair()
    lang.use('en')
    assert tr('Letöltési mappa') == 'Letöltési mappa'


# -------------------------------------------------------------- tr() and what belongs to a language

def test_tr_fills_the_places_and_picks_singular_and_plural():
    assert tr('Letöltési mappa') == 'Letöltési mappa'
    assert tr('Kész, {n} elem kimaradt', n=1) == 'Kész, 1 elem kimaradt'
    lang.use('en')
    assert tr('Letöltési mappa') == 'Download folder'
    assert tr('Kész, {n} elem kimaradt', n=1) == 'Done, 1 item left out'
    assert tr('Kész, {n} elem kimaradt', n=2) == 'Done, 2 items left out'
    assert tr('Letöltés') == 'Download' and tr('Letöltés', 'state') == 'Downloading'
    assert tr('Letöltés', language='hu') == 'Letöltés'
    assert tr_parts('MP4 · Legjobb · felirat') == 'MP4 · Best · subtitles'


def test_a_list_in_the_history_follows_the_language():
    """Found on the owner's computer: the title keeps the words of the day of the download."""
    for old in ('NCS {x} (2 / 5 elem)', 'NCS {x} (2 of 5 items)'):
        lang.use('en')
        assert tr_title(old) == 'NCS {x} (2 of 5 items)'
        lang.use('hu')
        assert tr_title(old) == 'NCS {x} (2 / 5 elem)'
    lang.use('en')
    assert tr_title('One item') == 'One item' and tr_title('A list (2 / 5)') == 'A list (2 / 5)'


def test_a_name_with_braces_stays_as_it_is():
    """The title of a video may hold { }: it is put in, never read as a place."""
    lang.use('en')
    assert tr('Hiba: {reason}', reason='{n} {x}') == 'Error: {n} {x}'


def test_numbers_and_dates():
    morning = dt.datetime(2026, 12, 3, 9, 5).timestamp()
    assert (number(1.5), human_size(1536), moment(morning)) == ('1,5', '1,5 KB', '2026.12.03. 09:05')
    lang.use('en')
    assert (human_size(1536), human_size(12), moment(morning)) == ('1.5 KB', '12 B', '2026-12-03 09:05')
    assert lang.day(2026, 12, 3) == '3 Dec 2026'


def test_errors_speak_english_and_keep_the_original_message():
    lang.use('en')
    text = errors.friendly_error('ERROR: [youtube] abc: Private video. Sign in if you have access')
    assert text.startswith('This is private.') and 'Settings' in text
    assert errors.friendly_error('ERROR: unable to download video data: HTTP Error 404: Not Found').startswith('Not found (404)')
    assert not HUNGARIAN.search(errors.friendly_error('ERROR: something never seen before'))


def test_labels_in_english():
    lang.use('en')
    assert qualities_for([720, 1080])[0][0] == 'Best (1080p)'
    assert lang_label('hu') == 'Hungarian' and lang_label('en-orig') == 'English (original)'


def test_an_english_user_gets_english_subtitles():
    """Hungarian ones are what a Hungarian wants; they stay choosable after the analysis."""
    info = {'subtitles': {'hu': [{'url': 'x'}], 'en': [{'url': 'x'}], 'de': [{'url': 'x'}]}}
    req = DownloadRequest(url='x', output_dir='x', mode=Mode.VIDEO)
    assert [s.code for s in available_langs(info)][:2] == ['hu', 'en']
    assert subtitle_langs(req)[0] == 'hu'
    lang.use('en')
    assert [s.code for s in available_langs(info)] == ['en', 'de', 'hu']
    assert all(code.startswith('en') for code in subtitle_langs(req)) and subtitle_langs(req)
    assert Settings().subtitle_langs == ['en']


# -------------------------------------------------------------- who gets which language

@pytest.mark.skipif(sys.platform == 'win32', reason='Windows is asked, not the environment')
@pytest.mark.parametrize('env, language', [('hu_HU.UTF-8', 'hu'), ('en_US.UTF-8', 'en'), ('de_DE.UTF-8', 'en'), ('', 'en')])
def test_first_start_follows_the_computer(tmp_path, monkeypatch, env, language):
    for name in ('LC_ALL', 'LC_MESSAGES'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('LANG', env)
    assert system_language() == language
    assert Settings.load(str(tmp_path / 'settings.json')).language == language


@pytest.mark.parametrize('number_, language', [(0x040E, 'hu'), (0x0409, 'en'), (0x0407, 'en')])
def test_windows_tells_its_language(monkeypatch, number_, language):
    import ctypes
    from types import SimpleNamespace
    monkeypatch.setattr(lang.sys, 'platform', 'win32')
    kernel = SimpleNamespace(GetUserDefaultUILanguage=lambda: number_)
    monkeypatch.setattr(ctypes, 'windll', SimpleNamespace(kernel32=kernel), raising=False)
    assert system_language() == language


def test_who_used_it_before_stays_hungarian(tmp_path, monkeypatch):
    monkeypatch.setenv('LC_ALL', 'en_US.UTF-8')
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps({'theme': 'oled'}), encoding='utf-8')
    assert Settings.load(str(path)).language == 'hu'


def test_the_choice_is_kept_and_a_wrong_one_is_not_believed(tmp_path, monkeypatch):
    monkeypatch.setenv('LC_ALL', 'hu_HU.UTF-8')
    path = str(tmp_path / 'settings.json')
    s = Settings.load(path)
    s.language = 'en'
    s.save(path)
    assert Settings.load(path).language == 'en'
    for wrong in ('xx', None, ['en']):
        Path(path).write_text(json.dumps({'language': wrong}), encoding='utf-8')
        assert Settings.load(path).language == 'hu'


def test_windows_tests_check_the_language_of_the_installed_program():
    """A new installation follows Windows, an update from the Hungarian program stays Hungarian."""
    scripts = ROOT.parent / 'packaging'
    assert "'language hu'" in (scripts / 'test_upgrade.ps1').read_text(encoding='utf-8-sig')
    assert 'Get-UICulture' in (scripts / 'test_installer.ps1').read_text(encoding='utf-8-sig')
