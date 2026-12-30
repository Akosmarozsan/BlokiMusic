"""Sprint 21 (US-60): the installer in Hungarian and in English, and what the shops say about the languages."""
from __future__ import annotations

import re
from pathlib import Path

PACKAGING = Path(__file__).parent.parent / 'packaging'
ISS = (PACKAGING / 'blokimusic.iss').read_text(encoding='utf-8-sig')


def _section(name: str) -> str:
    return ISS.split(f'\n[{name}]\n')[1].split('\n[')[0]


def test_installer_follows_windows_and_does_not_ask():
    languages = re.findall(r'^Name: "(\w+)"; MessagesFile: "(.+)"$', _section('Languages'), re.M)
    # the first one is what a Windows that is neither gets
    assert languages == [('en', 'compiler:Default.isl'), ('hu', 'compiler:Languages\\Hungarian.isl')]
    assert re.search(r'^ShowLanguageDialog=no$', ISS, re.M)
    assert 'UsePreviousLanguage' not in ISS and 'LanguageDetectionMethod' not in ISS        # as they are: yes, uilanguage


def test_every_text_of_ours_is_in_both_languages():
    texts = dict(re.findall(r'^(\w+\.\w+)=(.+)$', _section('CustomMessages'), re.M))
    names = {name.split('.')[1] for name in texts}
    assert set(texts) == {f'{language}.{name}' for language in ('en', 'hu') for name in names}
    assert set(re.findall(r'\{cm:(\w+)\}', ISS)) == names
    assert texts['hu.DesktopIcon'] == 'Ikon létrehozása az asztalon' and texts['en.DesktopIcon'] == 'Create a desktop icon'
    # nothing is written past them
    for section in ('Tasks', 'Run'):
        for text in re.findall(r'(?:Group)?Description: "([^"]+)"', _section(section)):
            assert re.fullmatch(r'\{cm:\w+\}', text), text


def test_windows_test_installs_in_both_languages():
    script = (PACKAGING / 'test_installer.ps1').read_text(encoding='utf-8-sig')
    assert "Install 'desktopicon' $WindowsLanguage" in script
    assert '"/LANG=$OtherLanguage"' in script and "'Inno Setup: Language'" in script
    assert "$language -ne 'hu'" in (PACKAGING / 'test_upgrade.ps1').read_text(encoding='utf-8-sig')


def test_no_shop_calls_the_program_hungarian_only():
    for path in (PACKAGING / 'winget').glob('*.yaml'):
        text = path.read_text(encoding='utf-8')
        assert 'Hungarian interface' not in text and 'interface is in Hungarian' not in text and 'magyar felülettel' not in text
