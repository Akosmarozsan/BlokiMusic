"""US-34: the winget package files of one published version, from the templates in packaging/winget.

python packaging/winget_manifest.py 2.9.0 BlokiMusic-Setup.exe 2026-12-28 dist/winget
"""
import hashlib
import re
import sys
from pathlib import Path


def main(version, setup, date, out):
    if not re.fullmatch(r'\d+\.\d+\.\d+', version) or not re.fullmatch(r'\d{4}-\d\d-\d\d', date):
        sys.exit(f'Hibás verzió vagy dátum: {version!r}, {date!r}')
    values = {'{VERSION}': version, '{DATE}': date,
              '{SHA256}': hashlib.sha256(Path(setup).read_bytes()).hexdigest().upper()}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for template in (Path(__file__).parent / 'winget').glob('*.yaml'):
        text = template.read_text(encoding='utf-8')
        for key, value in values.items():
            text = text.replace(key, value)
        (out / template.name).write_text(text, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main(*sys.argv[1:])
