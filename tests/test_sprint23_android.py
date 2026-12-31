"""Sprint 23: the Android trial reuses the core; QuickJS is accepted as a JavaScript runtime (US-81)."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from types import SimpleNamespace
from xml.etree import ElementTree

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
    assert r['steps'][2]['detail'] == f'3 formátum\na QuickJS nem futott\n{warning}'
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


ANDROID_NS = '{http://schemas.android.com/apk/res/android}'


def manifest():
    return ElementTree.fromstring(read('android', 'app', 'src', 'main', 'AndroidManifest.xml'))


def test_the_phone_gets_the_same_minimum_versions():
    asked = re.findall(r'install\("([^"]+)"\)', read('android', 'app', 'build.gradle.kts'))
    wanted = dict(re.findall(r'^([\w-]+)(?:\[.*\])?>=(\S+)$', read('requirements.txt'), re.M))
    del wanted['PySide6']                               # the desktop's window
    assert dict(re.fullmatch(r'([\w-]+)(?:\[.*\])?>=(\S+)', r).groups() for r in asked) == wanted


def test_the_app_asks_only_for_the_internet():
    root = manifest()
    assert [p.get(ANDROID_NS + 'name') for p in root.iter('uses-permission')] == ['android.permission.INTERNET']
    assert root.find('application').get(ANDROID_NS + 'allowBackup') == 'false'
    exported = [e for e in root.find('application') if e.get(ANDROID_NS + 'exported') == 'true']
    assert [e.get(ANDROID_NS + 'name') for e in exported] == ['.ProbaActivity']
    assert exported[0].find('intent-filter/category').get(ANDROID_NS + 'name') == 'android.intent.category.LAUNCHER'


def test_turning_the_phone_does_not_restart_the_screen():
    activity = manifest().find('application/activity')
    assert {'orientation', 'screenSize'} <= set(activity.get(ANDROID_NS + 'configChanges').split('|'))


def test_the_trial_has_its_own_id_and_versions():
    script = read('android', 'app', 'build.gradle.kts')
    assert re.search(r'applicationId = "[\w.]+\.proba"', script)
    assert re.search(r'\bminSdk = 24\b', script) and re.search(r'\btargetSdk = 36\b', script)


def test_the_trial_runs_on_virtual_phones():
    job = yaml.safe_load(read('.github', 'workflows', 'android.yml'))['jobs']['emulator']
    assert job['needs'] == 'native' and job['strategy']['fail-fast'] is False and job['timeout-minutes']
    assert [m['api'] for m in job['strategy']['matrix']['include']] == [24, 36]
    runner = next(s['with'] for s in job['steps'] if s.get('uses') == 'reactivecircus/android-emulator-runner@v2')
    assert runner['arch'] == 'x86_64' and 'connectedDebugAndroidTest -Pabi=x86_64' in runner['script']


def test_the_phone_test_logs_the_answer_under_its_tag():
    test = read('android', 'app', 'src', 'androidTest', 'java', 'io', 'github', 'akosmarozsan', 'blokimusic',
                'ProbaTest.kt')
    assert 'Log.i("PROBA"' in test


def test_the_test_tools_stay_out_of_the_app():
    script = read('android', 'app', 'build.gradle.kts')
    used = re.findall(r'(\w+)\("androidx\.[^"]+"\)', script)
    assert used and set(used) == {'androidTestImplementation'}


# --- the fix round after the branch review: what the owner's one screenful must say --------------------------------

def step_of(result, name):
    return next(s['detail'] for s in result['steps'] if s['name'] == name)


def qjs_run(native):
    """One run of the installed yt-dlp's own QuickJS method, with the app's libqjs.so."""
    from yt_dlp.extractor.youtube.jsc._builtin.quickjs import QuickJSJCP
    provider = SimpleNamespace(
        _QJS_MIN_RECOMMENDED=QuickJSJCP._QJS_MIN_RECOMMENDED, logger=SimpleNamespace(debug=log.debug),
        runtime_info=SimpleNamespace(name='quickjs-ng', version_tuple=(0, 18, 0),
                                     path=os.path.join(native, 'libqjs.so')))
    return QuickJSJCP._run_js_runtime(provider, 'x')


def complete_lookup(monkeypatch, does):
    """The sample stands in for a YouTube link; `does` is what its complete lookup does before it answers."""
    def analyse(self, url, playlist, cookies_browser, items=None, quick=None):
        if quick is False:
            does()
            return {'formats': [{}, {}]}
        return _analyse(self, url, playlist, cookies_browser, items, quick)
    monkeypatch.setattr(proba, 'is_youtube', lambda link: True)
    monkeypatch.setattr(Engine, '_analyse', analyse)


@needs_ffmpeg
def test_it_tells_whether_quickjs_ran(native, tmp_path, monkeypatch):
    from yt_dlp.extractor.youtube.jsc._builtin.quickjs import QuickJSJCP
    own = QuickJSJCP.__dict__['_run_js_runtime']       # a renamed method fails here
    complete_lookup(monkeypatch, lambda: None)
    assert step_of(json.loads(proba.run(native, str(tmp_path))), 'scripts') == '2 formátum\na QuickJS nem futott'

    complete_lookup(monkeypatch, lambda: qjs_run(native))
    detail = step_of(json.loads(proba.run(native, str(tmp_path))), 'scripts')
    assert re.fullmatch(r'2 formátum\nQuickJS: 1 futás, \d+,\d mp', detail), detail
    assert QuickJSJCP.__dict__['_run_js_runtime'] is own


@needs_ffmpeg
def test_a_quickjs_run_that_fails_is_counted_and_said(native, tmp_path, monkeypatch):
    def twice():
        qjs_run(native)
        with open(os.path.join(native, 'libqjs.so'), 'r+') as f:     # still tells its version, then fails
            script = f.read()
            f.seek(0)
            f.write(script.replace('#!/bin/sh\n', '#!/bin/sh\n[ "$1" = --script ] && exit 3\n'))
        with pytest.raises(Exception, match='returncode: 3'):
            qjs_run(native)
    complete_lookup(monkeypatch, twice)
    detail = step_of(json.loads(proba.run(native, str(tmp_path))), 'scripts')
    assert re.search(r'\nQuickJS: 2 futás, \d+,\d mp, ebből 1 hibával$', detail), detail


@needs_ffmpeg
def test_the_mp3_is_read_back(native, tmp_path, monkeypatch):
    detail = step_of(json.loads(proba.run(native, str(tmp_path))), 'download')
    assert re.fullmatch(r'\d+,\d MB, 0:03, 320 kbps, borító: van', detail), detail

    monkeypatch.setattr(proba, '_PAGE', re.sub(r'<meta property="og:image"[^>]*>| poster="[^"]*"', '', proba._PAGE))
    detail = step_of(json.loads(proba.run(native, str(tmp_path))), 'download')
    assert detail.endswith('320 kbps, borító: nincs'), detail


@needs_ffmpeg
def test_a_file_with_holes_is_said(native, tmp_path, monkeypatch):
    download = Engine.download

    def with_a_hole(self, req, *a, **kw):
        result = download(self, req, *a, **kw)
        result.incomplete = [('Próba Dal', 2)]
        return result
    monkeypatch.setattr(Engine, 'download', with_a_hole)
    detail = step_of(json.loads(proba.run(native, str(tmp_path))), 'download')
    assert detail.endswith('\nA fájl hiányos: az oldal nem adta oda az egészet.'), detail


@needs_ffmpeg
def test_a_list_is_not_downloaded(native, tmp_path, monkeypatch):
    monkeypatch.setattr(proba, '_PAGE', proba._PAGE.replace('</body>', '<video src="/song.m4a?2"></video></body>'))
    r = json.loads(proba.run(native, str(tmp_path)))
    assert not r['ok'] and r['error'] == 'Ez egy lejátszási lista linkje. Egyetlen videó linkjét add meg.'
    assert [s['name'] for s in r['steps']] == ['start', 'tools', 'lookup']
    assert not (tmp_path / 'ki').exists()


@needs_ffmpeg
def test_what_the_core_logs_comes_back(native, tmp_path, monkeypatch):
    def chatter():
        for n in range(300):
            log.info('sor %s', n)
        log.warning('lásd: https://example.com/v?token=titok123')
        log.debug('ez nem kell')
    complete_lookup(monkeypatch, chatter)
    before = log.level, list(log.handlers)
    r = json.loads(proba.run(native, str(tmp_path)))
    assert r['ok'], r['detail']
    assert (log.level, log.handlers) == before
    assert len(r['log']) == 200
    assert all(re.match(r'\d+\.\d s  ', line) for line in r['log'])
    text = '\n'.join(r['log'])
    assert 'Elkészült: ' in text and 'Elemzés: ' in text      # INFO lines of the steps after the scripts one
    assert 'token=…' in text and 'titok123' not in text and 'ez nem kell' not in text
    assert 'lásd: ' in step_of(r, 'scripts')                  # a warning of that step is in its detail too


@needs_ffmpeg
def test_the_state_file_follows_the_run(native, tmp_path, monkeypatch):
    seen = {}
    state = tmp_path / 'allapot.json'
    fetch_info = Engine.fetch_info

    def look(self, *a, **kw):
        seen['at start'] = json.loads(state.read_text(encoding='utf-8'))
        log.info('menet közben')
        seen['after a line'] = json.loads(state.read_text(encoding='utf-8'))
        return fetch_info(self, *a, **kw)
    monkeypatch.setattr(Engine, 'fetch_info', look)
    r = json.loads(proba.run(native, str(tmp_path)))
    assert r['ok'], r['detail']
    assert seen['at start']['now'] == 'lookup' and not seen['at start']['ok']
    assert [s['name'] for s in seen['at start']['steps']] == ['start', 'tools']
    assert seen['after a line']['log'][-1].endswith('menet közben')
    assert json.loads(state.read_text(encoding='utf-8')) == {**r, 'now': ''}
    assert not (tmp_path / 'allapot.json.tmp').exists()


@needs_ffmpeg
def test_a_run_cut_short_leaves_what_it_knew(native, tmp_path, monkeypatch):
    def killed(*a, **kw):
        raise KeyboardInterrupt             # nothing in proba catches it, as nothing catches a kill
    monkeypatch.setattr(Engine, 'download', killed)
    with pytest.raises(KeyboardInterrupt):
        proba.run(native, str(tmp_path))
    state = json.loads((tmp_path / 'allapot.json').read_text(encoding='utf-8'))
    assert state['now'] == 'download' and [s['name'] for s in state['steps']][:3] == ['start', 'tools', 'lookup']


@needs_ffmpeg
def test_a_state_file_that_cannot_be_written_does_not_stop_it(native, tmp_path):
    (tmp_path / 'allapot.json').mkdir()
    r = json.loads(proba.run(native, str(tmp_path)))
    assert r['ok'], r['detail']


def test_the_exit_code_is_always_told():
    done = subprocess.CompletedProcess([], -11, '', 'x\n' * 20 + 'last words\n')
    assert proba._last_lines(done).split('\n') == ['x'] * 9 + ['last words', 'exit code -11']
    assert proba._last_lines(subprocess.CompletedProcess([], 1, '', '')) == 'exit code 1'


@needs_ffmpeg
def test_a_stuck_encoder_keeps_its_words(native, tmp_path, monkeypatch):
    call = proba._call

    def stuck(command):
        if 'h264_mediacodec' in command:
            raise subprocess.TimeoutExpired(command, 60, stderr=b'frame= 0\nOMX is waiting\xff\n')
        return call(command)
    monkeypatch.setattr(proba, '_call', stuck)
    detail = step_of(json.loads(proba.run(native, str(tmp_path))), 'h264')
    assert 'timed out after 60 seconds' in detail and detail.endswith('frame= 0\nOMX is waiting�')


def test_the_workflow_wants_every_phone_test_to_have_run(tmp_path):
    job = yaml.safe_load(read('.github', 'workflows', 'android.yml'))['jobs']['emulator']
    script = next(s['run'] for s in job['steps'] if s.get('name') == 'Lefutott-e mindhárom teszt')
    if os.name == 'nt':
        pytest.skip('a Linux shell script')
    (tmp_path / 'android').mkdir()

    def passes(*ran):
        (tmp_path / 'android' / 'proba.txt').write_text(''.join(f'--- {t}, API 36 ---\n{{}}\n' for t in ran))
        return subprocess.run(['bash', '-e', '-c', script], cwd=tmp_path).returncode == 0

    assert passes('screen', 'core', 'youtube')
    assert not passes('screen', 'core') and not passes('core', 'youtube') and not passes()
