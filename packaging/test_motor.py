"""US-42 on the built program: does BlokiMusic.exe start with an engine from the user's folder?

    python packaging/test_motor.py dist\\BlokiMusic\\BlokiMusic.exe      (or: python -m blokimusic)

The installed program keeps its modules in one archive, so this cannot be known from the source alone.
Takes the installed yt-dlp under a very high version number, makes it use every module of Python, and
checks: the trial run accepts it, the program starts with it, and falls back to the built-in one when it is
damaged. Uses its own temporary settings folder; the real settings are not touched.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

VERSION = '2099.1.1'
# opens a browser when imported, prints a poem; and programs of their own, no engine needs them
NOT_NEEDED = {'antigravity', 'this', 'ensurepip', 'idlelib', 'lib2to3', 'pydoc_data', 'tkinter', 'turtle', 'turtledemo',
              'venv'}
INSIDE = ['concurrent.futures.process', 'email.mime.multipart', 'importlib.resources', 'logging.config',
          'logging.handlers', 'unittest.mock', 'urllib.robotparser', 'wsgiref.simple_server', 'xml.sax.saxutils']


def python_modules() -> list[str]:
    """A later yt-dlp may use any module of Python, also one that nothing in the program uses today."""
    return [n for n in sorted(sys.stdlib_module_names) if not n.startswith('_') and n not in NOT_NEEDED
            and _imports(n)] + INSIDE


def _imports(name: str) -> bool:
    """False for the modules of other systems: Windows has a pty.py too, but it does not work there."""
    try:
        importlib.import_module(name)
    except ImportError:
        return False
    return True


def run(cmd: list[str], env: dict[str, str]) -> int:
    return subprocess.run(cmd, env=env, timeout=300).returncode


def self_test(cmd: list[str], env: dict[str, str], out: str) -> str:
    code = run([*cmd, '--self-test'], env | {'BLOKIMUSIC_SELFTEST_OUT': out})
    with open(out, encoding='utf-8') as f:
        line = f.read().strip()
    print(line)
    assert code == 0, f'önellenőrzés: {code}'
    return line


def main(cmd: list[str]) -> None:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as base:
        env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'} | {'APPDATA': base, 'XDG_CONFIG_HOME': base}
        out = os.path.join(base, 'kimenet.txt')
        built_in = re.search(r'yt-dlp (\S+)', self_test(cmd, env, out))[1]

        root = os.path.join(base, 'BlokiMusic', 'motor')
        folder = os.path.join(root, VERSION)
        for name in ('yt_dlp', 'yt_dlp_ejs'):
            src = os.path.dirname(importlib.util.find_spec(name).origin)
            shutil.copytree(src, os.path.join(folder, name), ignore=shutil.ignore_patterns('__pycache__'))
        path = os.path.join(folder, 'yt_dlp', 'version.py')
        with open(path, encoding='utf-8') as f:
            text = re.sub(r"(__version__ = )'[^']*'", rf"\1'{VERSION}'", f.read())
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text + f'\nimport {", ".join(python_modules())}\n')

        code = run([*cmd, '--motor-proba', folder, out], env)
        with open(out, encoding='utf-8') as f:
            answer = f.read()
        print('próba:', code, answer)
        assert (code, answer) == (0, 'OK')

        with open(os.path.join(root, 'motor.json'), 'w', encoding='utf-8') as f:
            json.dump({'version': VERSION}, f)
        line = self_test(cmd, env, out)
        assert f'yt-dlp {VERSION} ' in line and 'motor frissített' in line, 'nem a frissített motorral indult'

        with open(os.path.join(folder, 'yt_dlp', 'YoutubeDL.py'), 'w', encoding='utf-8') as f:
            f.write('import egy_modul_ami_nincs\n')
        line = self_test(cmd, env, out)
        assert f'yt-dlp {built_in} ' in line and 'nem indult el' in line, 'nem váltott vissza a beépítettre'
        assert not os.path.exists(folder), 'a hibás motor ott maradt'
    print('A motorfrissítés a kész programban is működik.')


if __name__ == '__main__':
    main(sys.argv[1:])
