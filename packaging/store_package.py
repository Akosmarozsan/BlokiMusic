"""US-36: the Microsoft Store package (MSIX) from the built program.

    python packaging/store_package.py dist\\BlokiMusic dist\\BlokiMusic.msix

Adds the manifest and the icons to the program's folder and packs it with the tools of the Windows SDK. The
package is not signed: the Store does that. (packaging/test_store.ps1 signs a copy of its own for the trial.)
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'packaging' / 'store'
SDK = Path(r'C:\Program Files (x86)\Windows Kits\10\bin')

# From Partner Center (Product identity, Store ID 9NGZ87559ZJJ). The first two never change; the third has to be the
# publisher name of the account, letter for letter, or the Store refuses the package.
IDENTITY = {'{NAME}': 'Marozsnkos.BlokiMusic', '{PUBLISHER}': 'CN=7148B8D8-96BE-495F-AFC1-DCAC275810AC',
            '{PUBLISHER_NAME}': 'MazsiAkos'}

TASKBAR = (16, 20, 24, 32, 40, 48, 64, 256)     # px; Windows picks the closest


def version() -> str:
    text = (ROOT / 'blokimusic' / '__init__.py').read_text(encoding='utf-8')
    return re.search(r'__version__ = "(\d+\.\d+\.\d+)"', text)[1]


def add_files(program: Path) -> None:
    """The manifest and the icons, next to BlokiMusic.exe."""
    if not (program / 'BlokiMusic.exe').is_file():
        sys.exit(f'Nincs benne BlokiMusic.exe: {program}')
    text = (SOURCE / 'AppxManifest.xml').read_text(encoding='utf-8')
    for key, value in (IDENTITY | {'{VERSION}': version()}).items():
        text = text.replace(key, value)
    (program / 'AppxManifest.xml').write_text(text, encoding='utf-8')
    icons = program / 'store'
    icons.mkdir(exist_ok=True)
    for image in SOURCE.glob('*.png'):
        shutil.copy(image, icons)
    assets = ROOT / 'blokimusic' / 'assets'
    for n in TASKBAR:
        # without the "unplated" one Windows puts the icon on a coloured square on the taskbar
        for form in ('', '_altform-unplated', '_altform-lightunplated'):
            shutil.copy(assets / ('icon.png' if n == 256 else f'icon-{n}.png'),
                        icons / f'Square44x44Logo.targetsize-{n}{form}.png')


def tool(name: str) -> str:
    found = sorted(SDK.glob(f'10.*/x64/{name}.exe'), key=lambda p: [int(x) for x in p.parts[-3].split('.')])
    if not found:
        sys.exit(f'Nincs meg a Windows SDK eszköze: {name}.exe')
    return str(found[-1])


def pack(program: Path, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        # the list of the icons in every size (resources.pri), made from the icons alone: a folder of the program
        # called "hu" would count as a translation
        images, config = Path(tmp, 'images'), Path(tmp, 'priconfig.xml')
        shutil.copytree(program / 'store', images / 'store')
        run(tool('makepri'), 'createconfig', '/cf', config, '/dq', 'hu-HU', '/o')
        # as it is, it would put the sizes into packages of their own
        config.write_text(re.sub(r'<packaging>.*?</packaging>', '', config.read_text(encoding='utf-8-sig'), flags=re.S),
                          encoding='utf-8')
        run(tool('makepri'), 'new', '/pr', images, '/cf', config, '/mn', program / 'AppxManifest.xml',
            '/of', program / 'resources.pri', '/o')
    out.parent.mkdir(parents=True, exist_ok=True)
    run(tool('makeappx'), 'pack', '/o', '/h', 'SHA256', '/d', program, '/p', out)


def run(*cmd) -> None:
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors='replace')
    if p.returncode:
        sys.exit(f'{Path(cmd[0]).name}: {p.returncode}\n{p.stdout[-3000:]}{p.stderr[-3000:]}')


if __name__ == '__main__':
    folder, msix = map(Path, sys.argv[1:])
    add_files(folder)
    pack(folder, msix)
    print(f'{msix}: BlokiMusic {version()}, {msix.stat().st_size / 2**20:.0f} MB')
