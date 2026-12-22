"""Puts the pinned deno (US-41, JavaScript runtime for YouTube) into the built program folder.

    python packaging/get_deno.py dist/BlokiMusic/deno

Downloads deno's official release for this machine, checks its SHA-256 (blokimusic/core/deno_setup.py),
checks that it runs, and puts its MIT licence next to it. The installer then carries the folder;
BlokiMusic finds it there (core/system.py find_deno).
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from blokimusic.core.deno_setup import DENO_VERSION, install_deno  # noqa: E402

LICENSE = os.path.join(ROOT, 'packaging', 'third_party', 'deno-LICENSE.md')


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    target = os.path.abspath(argv[1])
    path = install_deno(target)
    shutil.copyfile(LICENSE, os.path.join(target, 'LICENSE.md'))
    print(f'deno {DENO_VERSION}: {path} ({os.path.getsize(path) // (1024 * 1024)} MB)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
