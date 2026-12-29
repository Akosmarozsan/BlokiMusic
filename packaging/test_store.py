"""US-36, run INSIDE the installed Store package by packaging/test_store.ps1: does the program work there?

    python packaging/test_store.py <file for the real path of the log>

Windows gives a package its own %APPDATA% and %LOCALAPPDATA%: what the program writes there goes to a private
folder. So FFmpeg is installed there the way the setup wizard does it, and real downloads are made with it.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from blokimusic.core import ffmpeg_setup, log, system  # noqa: E402
from blokimusic.core.settings import Settings, config_dir  # noqa: E402

assert system.store_app(), 'a program nem veszi eszre, hogy a Store csomagjaban fut'

s = Settings.load()
print('beállítások:', config_dir(), '| téma:', s.theme)
s.theme = 'light'
s.save()
assert Settings.load().theme == 'light'

log.start()
log.log_versions()
real = os.path.realpath(log.log_path())     # what "Napló megnyitása" hands to the text editor
print('napló:', log.log_path(), '->', real)
Path(sys.argv[1]).write_text(real, encoding='utf-8')

ffmpeg = ffmpeg_setup.install_ffmpeg()
print('FFmpeg:', ffmpeg.bin_dir, ffmpeg.version)
assert system.find_ffmpeg() == ffmpeg.bin_dir

# the downloads are made in the private folder too, like those for a slow drive (core/drive.py)
work = Path(os.environ['LOCALAPPDATA'], 'BlokiMusic', 'proba')
work.mkdir(parents=True)
tempfile.tempdir = str(work)
os.environ |= {'TMP': str(work), 'TEMP': str(work), 'PATH': ffmpeg.bin_dir + os.pathsep + os.environ['PATH']}
sys.exit(pytest.main(['-q', '-rs', '-p', 'no:cacheprovider', str(ROOT / 'tests' / 'test_sprint1_download.py')]))
