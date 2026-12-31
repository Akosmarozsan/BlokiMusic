"""Sprint 23: the Android trial reuses the core; QuickJS is accepted as a JavaScript runtime (US-81)."""
import json
import os
import re
import shutil
import sys
import threading

import pytest
import yaml
from mutagen.id3 import ID3

from blokimusic.core.engine import Engine, _QuietLogger
from blokimusic.core.errors import BlokiMusicError
from blokimusic.core.log import log
from blokimusic.core.system import js_runtimes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'android', 'app', 'src', 'main', 'python'))
import proba  # noqa: E402

FF, FFPROBE = shutil.which('ffmpeg'), shutil.which('ffprobe')
needs_ffmpeg = pytest.mark.skipif(not (FF and FFPROBE), reason='ffmpeg missing')
_analyse = Engine._analyse


@pytest.fixture
def native(tmp_path_factory):
    """The app's native library folder, made of this computer's programs."""
    if os.name == 'nt':
        pytest.skip('the parts of the phone app are Unix programs')
    folder = tmp_path_factory.mktemp('native')
    shutil.copy(FF, folder / 'libffmpeg.so')
    shutil.copy(FFPROBE, folder / 'libffprobe.so')
    (folder / 'libqjs.so').write_text('#!/bin/sh\necho "QuickJS-ng version 0.18.0"\n')
    (folder / 'libqjs.so').chmod(0o755)
    return str(folder)


def refuse_when_not_quick(self, url, playlist, cookies_browser, items=None, quick=None):
    if quick is False:
        raise BlokiMusicError('Nem megy.')
    return _analyse(self, url, playlist, cookies_browser, items, quick)


def test_the_engine_takes_quickjs_too():
    assert js_runtimes('/x/lib/arm64/libqjs.so') == {'quickjs': {'path': '/x/lib/arm64/libqjs.so'}}
    assert js_runtimes('/x/deno') == {'deno': {'path': '/x/deno'}}
    assert js_runtimes('') == js_runtimes(None) == {'deno': {}}


@needs_ffmpeg
def test_the_sample_becomes_an_mp3_with_cover(native, tmp_path):
    r = json.loads(proba.run(native, str(tmp_path)))
    assert r['ok'], r['detail']
    assert [s['name'] for s in r['steps']] == ['start', 'tools', 'lookup', 'download', 'h264']
    tags = ID3(r['files'][0])
    assert (str(tags['TIT2']), str(tags['TPE1'])) == ('Próba Dal', 'Teszt Előadó')
    assert tags.getall('APIC')[0].data


@needs_ffmpeg
def test_it_can_be_run_again(native, tmp_path):
    first, second = (json.loads(proba.run(native, str(tmp_path), ' \n')) for _ in range(2))
    assert first['ok'] and second['ok'] and first['files'] != second['files']


@needs_ffmpeg
def test_an_error_is_a_sentence(native, tmp_path):
    r = json.loads(proba.run(native, str(tmp_path), 'http://127.0.0.1:9/x'))
    assert not r['ok'] and r['error'] == 'Nem érem el az oldalt. Nézd meg, van-e internetkapcsolat.'
    assert 'Unable to download' in r['detail'] and 'Traceback' not in r['error']


@needs_ffmpeg
def test_a_failed_script_lookup_does_not_stop_it(native, tmp_path, monkeypatch):
    monkeypatch.setattr(proba, 'is_youtube', lambda link: True)      # the sample stands in for a YouTube link
    monkeypatch.setattr(Engine, '_analyse', refuse_when_not_quick)   # raises BlokiMusicError('Nem megy.') for quick=False
    r = json.loads(proba.run(native, str(tmp_path)))
    assert r['ok'] and [s['name'] for s in r['steps']][2:4] == ['scripts', 'lookup']
    assert 'Nem megy.' in r['steps'][2]['detail']


@needs_ffmpeg
def test_a_missing_part_is_named(native, tmp_path):
    os.remove(os.path.join(native, 'libqjs.so'))
    r = json.loads(proba.run(native, str(tmp_path)))
    assert not r['ok'] and r['error'] == 'Hiányzik az app egyik része: libqjs.so'


@needs_ffmpeg
def test_a_part_that_does_not_start_is_named(native, tmp_path):
    with open(os.path.join(native, 'libqjs.so'), 'wb') as f:
        f.write(b'\x7fELF, but not a program')
    r = json.loads(proba.run(native, str(tmp_path)))
    assert not r['ok'] and r['error'] == 'Nem indul el az app egyik része: libqjs.so'
    assert r['detail'] and [s['name'] for s in r['steps']] == ['start', 'tools']


@needs_ffmpeg
def test_an_unexpected_failure_is_a_sentence_too(native, tmp_path, monkeypatch):
    def break_down(*a, **kw):
        raise RuntimeError('boom')
    monkeypatch.setattr(Engine, 'fetch_info', break_down)
    r = json.loads(proba.run(native, str(tmp_path)))
    assert not r['ok'] and r['error'] == 'A próba váratlan hibával leállt.'
    assert 'Traceback' in r['detail'] and 'boom' in r['detail']
    assert [s['name'] for s in r['steps']] == ['start', 'tools', 'lookup']
    assert r['steps'][-1]['seconds'] >= 0 and r['steps'][-1]['detail'] == 'boom'
    assert not [t for t in threading.enumerate() if t.name == 'sample-server']


@needs_ffmpeg
def test_the_encoder_failure_says_why(native, tmp_path):
    r = json.loads(proba.run(native, str(tmp_path)))       # only an Android build of FFmpeg has this encoder
    assert r['steps'][-1]['name'] == 'h264'
    assert "Unknown encoder 'h264_mediacodec'" in r['steps'][-1]['detail']      # FFmpeg says more after this line


@needs_ffmpeg
def test_the_warnings_of_the_script_lookup_are_kept(native, tmp_path, monkeypatch):
    warning = 'n challenge solving failed: Some formats may be missing'

    def warn_when_not_quick(self, url, playlist, cookies_browser, items=None, quick=None):
        if quick is False:
            _QuietLogger().warning(warning)                 # as yt-dlp does: it warns and gives the rest
            return {'formats': [{}, {}, {}]}
        return _analyse(self, url, playlist, cookies_browser, items, quick)

    monkeypatch.setattr(proba, 'is_youtube', lambda link: True)
    monkeypatch.setattr(Engine, '_analyse', warn_when_not_quick)
    handlers = list(log.handlers)
    r = json.loads(proba.run(native, str(tmp_path)))
    assert r['ok'], r['detail']
    assert r['steps'][2]['name'] == 'scripts'
    assert r['steps'][2]['detail'] == f'3 formátum\n{warning}'
    assert log.handlers == handlers


def read(*parts):
    with open(os.path.join(os.path.dirname(__file__), '..', *parts), encoding='utf-8') as f:
        return f.read()


def test_every_source_has_its_hash():
    script = read('android', 'native', 'build.sh')
    urls = re.findall(r'https://[^\s\'"]+', script)
    assert len(urls) == 6 and re.findall(r'\b[0-9a-f]{64} +(https://[^\s\'"]+)', script) == urls


def test_ffmpeg_stays_lgpl():
    script = read('android', 'native', 'build.sh')
    assert '--enable-gpl' not in script and '--enable-nonfree' not in script


def test_the_android_workflow_only_reads():
    text = read('.github', 'workflows', 'android.yml')
    wf = yaml.safe_load(text)
    on = wf.get('on', wf.get(True))             # YAML 1.1 reads the bare key as True
    assert wf['permissions'] == {'contents': 'read'}
    assert not any('permissions' in job for job in wf['jobs'].values())
    assert 'secrets.' not in text and 'releases' not in text
    assert 'push' not in on
    assert {'android/**', 'blokimusic/core/**', '.github/workflows/android.yml'} <= set(on['pull_request']['paths'])
