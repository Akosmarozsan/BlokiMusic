"""US-36: how much memory does the finished program need? The Store's page asks for it, so it is measured.

    python packaging/measure_memory.py <results folder> <what to start>

Starts the finished program, puts downloads into its queue (queue.json, as if they had been left there the last
time) and presses its "Folytatás" button. Meanwhile it adds up, 5 times a second, the memory of the program and of
everything it started (FFmpeg, deno). The media come from a server on this machine.

own        private working set: what Task Manager shows next to a program
all        whole working set: with the parts of Windows' own files that several programs share
promised   private bytes: what Windows has to keep for them in the memory or in the page file
taken      so much less free memory the whole machine had than before the program was started
"""
from __future__ import annotations

import base64
import functools
import gzip
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import psutil  # noqa: E402

from blokimusic.core import ffmpeg_setup, system  # noqa: E402
from blokimusic.core.models import DownloadRequest, Mode, Status  # noqa: E402
from blokimusic.core.queue import Task  # noqa: E402
from blokimusic.core.saved_queue import SavedQueue  # noqa: E402
from blokimusic.core.settings import Settings, config_dir  # noqa: E402

WINDOWS = os.name == 'nt'
MB, GB = 1 << 20, 1 << 30
EVERY = 0.2         # s
QUICK = bool(os.environ.get('MEMORIA_GYORS'))       # short media, to try this script itself


def say(text: str) -> None:
    print(time.strftime('%H:%M:%S'), text, flush=True)


# ---- the media ------------------------------------------------------------------------------
def make_media(folder: Path, ffmpeg: str) -> None:
    def make(name: str, *args: str) -> None:
        began = time.monotonic()
        subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', *args, str(folder / name)], check=True)
        say(f'  {name}: {(folder / name).stat().st_size / MB:.1f} MB, {time.monotonic() - began:.0f} s')

    def picture(size: str, rate: int, seconds: float) -> list[str]:
        return ['-f', 'lavfi', '-i', f'testsrc2=size={size}:rate={rate}:duration={seconds},noise=alls=12:allf=t,format=yuv420p']

    seconds = 1 if QUICK else 12
    sound = ['-f', 'lavfi', '-i', f'sine=frequency=440:duration={seconds}', '-shortest', '-c:a', 'libopus', '-b:a', '128k']
    vp9 = ['-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '8', '-row-mt', '1', '-tile-columns', '3']
    av1 = ['-c:v', 'libsvtav1', '-preset', '12']
    make('cover.jpg', *picture('1280x720', 1, 1), '-frames:v', '1')
    make('song.m4a', '-f', 'lavfi', '-i', f'sine=frequency=523:duration={10 if QUICK else 240}', '-c:a', 'aac', '-b:a', '160k')
    make('fullhd.webm', *picture('1920x1080', 30, seconds), *sound, *vp9, '-b:v', '5M')
    make('4k-vp9.webm', *picture('3840x2160', 60, seconds), *sound, *vp9, '-b:v', '30M')
    make('4k-av1.webm', *picture('3840x2160', 60, seconds), *sound, *av1, '-b:v', '25M')
    make('8k-av1.webm', *picture('7680x4320', 30, seconds / 2), *sound, *av1, '-b:v', '60M')
    # pieces of about 10 MB, as large as those of YouTube
    make('4k.ts', *picture('3840x2160', 30, seconds), '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30',
         '-b:v', '80M', '-minrate', '80M', '-maxrate', '80M', '-bufsize', '80M', '-x264-params', 'nal-hrd=cbr')
    hls = folder / 'hls'
    hls.mkdir()
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(folder / '4k.ts'), '-c', 'copy', '-f', 'hls',
                    '-hls_time', '1', '-hls_playlist_type', 'vod', '-hls_segment_filename', str(hls / 'seg%03d.ts'),
                    str(hls / 'index.m3u8')], check=True)
    pieces = [p.stat().st_size / MB for p in hls.glob('seg*.ts')]
    say(f'  hls: {len(pieces)} pieces, {min(pieces):.1f}-{max(pieces):.1f} MB')
    if not QUICK:                               # the same pieces again and again: a video of a gigabyte
        head, body = (hls / 'index.m3u8').read_text().split('#EXTINF', 1)
        body = '#EXTINF' + body.replace('#EXT-X-ENDLIST', '').rstrip() + '\n'
        (hls / 'index.m3u8').write_text(head + (body + '#EXT-X-DISCONTINUITY\n') * 5 + body + '#EXT-X-ENDLIST\n')
    for i in range(20):
        (folder / f'song{i}.html').write_text(
            f'<!doctype html><html><head><title>Előadó {i} - Dal {i}</title><meta property="og:title" content="Előadó {i} - Dal {i}">'
            '<meta property="og:image" content="/cover.jpg"></head><body><video poster="/cover.jpg" src="/song.m4a"></video></body></html>',
            encoding='utf-8')


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve(folder: Path) -> str:
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(folder)))
    httpd.daemon_threads = True
    httpd.handle_error = lambda *a: None
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{httpd.server_address[1]}'


# ---- the memory -----------------------------------------------------------------------------
class Meter:
    """Watches the program and everything it started."""

    def __init__(self, root: psutil.Process, free_before: int, short: bool):
        self.root, self.free_before, self.short = root, free_before, short
        self.rows: list[dict] = []
        self.peaks: dict[int, tuple[str, int, int]] = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(EVERY):
            row = {'t': time.monotonic(), 'own': 0, 'all': 0, 'promised': 0, 'ffmpeg': 0, 'ffmpeg_own': 0, 'main_own': 0,
                   'taken': self.free_before - psutil.virtual_memory().available, 'swap': psutil.swap_memory().used}
            try:
                them = [self.root, *self.root.children(recursive=True)]
            except psutil.Error:
                continue
            for p in them:
                try:
                    m, name = (p.memory_info() if self.short else p.memory_full_info()), p.name().lower()
                except psutil.Error:
                    continue
                own = getattr(m, 'uss', m.rss)
                row['own'] += own
                row['all'] += m.rss
                row['promised'] += getattr(m, 'private', own)
                if name.startswith('ffmpeg'):
                    row['ffmpeg'] += 1
                    row['ffmpeg_own'] += own
                if p == self.root:
                    row['main_own'] = own
                # Windows remembers the highest value itself, also what happened between two looks
                self.peaks[p.pid] = (name, getattr(m, 'peak_wset', m.rss), getattr(m, 'peak_pagefile', own))
            self.rows.append(row)

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()

    def summary(self, since: float = 0.0) -> dict:
        rows = [r for r in self.rows if r['t'] >= since]
        most = lambda key: max(r[key] for r in rows)       # noqa: E731
        average = sorted(r['own'] for r in rows)[len(rows) // 2]
        biggest = max((p for p in self.peaks.values() if p[0].startswith('ffmpeg')), key=lambda p: p[1], default=('', 0, 0))
        return {'looks': len(rows), 'seconds': round(rows[-1]['t'] - rows[0]['t']), 'own_median': average, 'own': most('own'),
                'all': most('all'), 'promised': most('promised'), 'taken': most('taken'), 'swap': most('swap') - rows[0]['swap'],
                'main_own': most('main_own'), 'ffmpeg_own': most('ffmpeg_own'), 'ffmpeg_at_once': most('ffmpeg'),
                'one_ffmpeg_peak': biggest[1], 'one_ffmpeg_promised': biggest[2]}


class LessMemory:
    """Takes so much memory away that Windows and the programs have `gigabytes` altogether, as in a smaller machine."""

    CODE = ('import ctypes, sys, time\n'
            'k = ctypes.WinDLL("kernel32", use_last_error=True)\n'
            'k.VirtualAlloc.restype = ctypes.c_void_p\n'
            'k.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32]\n'
            'k.VirtualLock.argtypes = [ctypes.c_void_p, ctypes.c_size_t]\n'
            'k.SetProcessWorkingSetSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]\n'
            'k.GetCurrentProcess.restype = ctypes.c_void_p\n'
            'want, got, step = int(sys.argv[1]), 0, 64 << 20\n'
            'if not k.SetProcessWorkingSetSize(k.GetCurrentProcess(), want + (64 << 20), want + (128 << 20)): print("size", ctypes.get_last_error())\n'
            'while got + step <= want:\n'
            '    p = k.VirtualAlloc(None, step, 0x3000, 4)\n'
            '    if not p or not k.VirtualLock(p, step): print("lock", ctypes.get_last_error()); break\n'
            '    got += step\n'
            'print(got, flush=True)\n'
            'time.sleep(36000)\n')

    def __init__(self, gigabytes: float):
        self._p = None
        total = psutil.virtual_memory().total
        want = int(total - gigabytes * GB)
        self._p = subprocess.Popen([sys.executable, '-c', self.CODE, str(want)], stdout=subprocess.PIPE, text=True)
        while not (line := self._p.stdout.readline().strip()).isdigit():
            say(f'  lock: {line}')
            if self._p.poll() is not None:
                raise SystemExit('TESZT HIBA: a memória nem zárolható')
        self.left = total - int(line)
        time.sleep(10)
        say(f'  {total / GB:.2f} GB helyett {self.left / GB:.2f} GB maradt, ebből szabad {psutil.virtual_memory().available / GB:.2f} GB')

    def close(self) -> None:
        self._p.kill()
        self._p.wait()
        time.sleep(5)


# ---- the program ----------------------------------------------------------------------------
def powershell(script: str) -> str:
    done = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand',
                           base64.b64encode(('$ProgressPreference = "SilentlyContinue"\n' + script).encode('utf-16-le')).decode()],
                          capture_output=True, text=True, errors='replace', timeout=120)
    return (done.stdout + done.stderr).strip()


def start(what: str) -> psutil.Process:
    if not WINDOWS:                             # only to try this script: the program from the source, without a screen
        code = ('import sys\nfrom PySide6.QtCore import QTimer\nfrom blokimusic.gui import main_window as m\n'
                'old = m.MainWindow.__init__\n'
                'def new(self, *a, **k):\n    old(self, *a, **k)\n    QTimer.singleShot(4000, self.resume_bar.go_btn.click)\n'
                'm.MainWindow.__init__ = new\nfrom blokimusic.__main__ import main\nsys.exit(main())')
        return psutil.Process(subprocess.Popen([sys.executable, '-c', code], cwd=ROOT).pid)
    before = {p.pid for p in psutil.process_iter()}
    os.startfile(what)
    for _ in range(600):
        for p in psutil.process_iter(['name']):
            if p.pid not in before and p.info['name'] == 'BlokiMusic.exe':
                return p
        time.sleep(0.1)
    raise SystemExit('TESZT HIBA: a program nem indult el')


def go_on(pid: int) -> None:
    """Presses "Folytatás" on the bar at the top, the way a screen reader does: no mouse is needed."""
    if not WINDOWS:
        return
    for _ in range(10):
        out = powershell(
            'Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes\n'
            '$a = [Windows.Automation.AutomationElement]\n'
            f'$w = $a::RootElement.FindFirst("Children", (New-Object Windows.Automation.PropertyCondition $a::ProcessIdProperty, {pid}))\n'
            'if (-not $w) { "nincs ablak"; exit }\n'
            '$b = $w.FindFirst("Descendants", (New-Object Windows.Automation.PropertyCondition $a::NameProperty, "Folytatás"))\n'
            'if (-not $b) { "nincs gomb"; exit }\n'
            '$b.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()\n"ok"')
        if out == 'ok':
            return
        say(f'  gomb: {out}')
        time.sleep(3)
    raise SystemExit('TESZT HIBA: a Folytatás gomb nem nyomható meg')


def probe(ffprobe: str, path: Path) -> str:
    out = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'stream=codec_name,width,height,nb_frames', '-of', 'csv=p=0', str(path)],
                         capture_output=True, text=True)
    return ' '.join(out.stdout.split()) or out.stderr.strip()


def measure(name: str, what: str, requests: list[DownloadRequest], folder: Path, idle: float, limit: float, short: bool) -> dict:
    say(f'== {name}')
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    queue = Path(config_dir(), 'queue.json')
    queue.unlink(missing_ok=True)
    if requests:
        saved = SavedQueue()
        assert saved.save([Task(r, r.url.rsplit('/', 1)[-1], status=Status.PAUSED) for r in requests])
        saved.close()
        if saved._held:
            saved._held.close()
    time.sleep(3)
    free = psutil.virtual_memory().available
    root = start(what)
    meter = Meter(root, free, short)
    began = time.monotonic()
    time.sleep(idle)
    result = {'name': name, 'free_before': free, 'idle': meter.summary(began + idle / 2)}
    if requests:
        went = time.monotonic()
        go_on(root.pid)
        while queue.exists():
            time.sleep(0.5)
            if not root.is_running():
                raise SystemExit(f'TESZT HIBA: {name}: a program kilépett')
            if time.monotonic() - went > limit:
                say(f'  {limit:.0f} s alatt sem lett kész')
                result['unfinished'] = True
                break
        result |= {'work': meter.summary(went), 'took': round(time.monotonic() - went, 1)}
        ffprobe = shutil.which('ffprobe') or ffmpeg_setup.exe(system.find_ffmpeg(), 'ffprobe')
        files = [p for p in folder.rglob('*') if p.is_file() and p.suffix in ('.mp4', '.mp3')]
        result |= {'wanted': len(requests), 'files': len(files), 'first': ' | '.join(sorted({probe(ffprobe, f) for f in files}))}
    time.sleep(1)
    meter.stop()
    result['peaks'] = sorted(meter.peaks.values(), key=lambda p: -p[1])[:6]
    first = meter.rows[0]['t']
    result['rows'] = [[round(r['t'] - first, 1), r['own'] // MB, r['main_own'] // MB, r['ffmpeg_own'] // MB, r['ffmpeg']] for r in meter.rows]
    for p in [*root.children(recursive=True), root]:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs([root], timeout=20)
    for part in ('idle', 'work'):
        if part in result:
            s = result[part]
            say(f'  {part}: ' + ', '.join(f'{k} {v / MB:.0f} MB' if v > 10_000 or k.endswith(('own', 'peak', 'promised')) else f'{k} {v}'
                                          for k, v in s.items()))
    say('  ' + ', '.join(f'{k} {result[k]}' for k in ('took', 'wanted', 'files', 'first', 'unfinished') if k in result))
    if result.get('files') != result.get('wanted'):
        say('  HIÁNYZIK FÁJL')
    return result


def threads(out: Path, ffmpeg: str, media: Path) -> None:
    """One conversion as FFmpeg would do it on a processor with more cores: by itself it takes 1.5 threads per
    core for H.264 and one per core (16 at most) for reading. The command is the one of core/videopp.py."""
    from blokimusic.core.videopp import _h264
    for name in ('4k-vp9.webm', '4k-av1.webm'):
        for cores in (0, 2, 4, 6, 8, 12, 16, 24):
            read, write = (['-threads', str(min(cores + 1, 16))], ['-threads:v', str(cores * 3 // 2), '-filter_threads', str(cores)]) if cores else ([], [])
            target = out / 'szal.mp4'
            p = psutil.Popen([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', *read, '-i', str(media / name), *_h264(0), *write,
                              '-c:a', 'aac', str(target)])
            began, most, promised = time.monotonic(), 0, 0
            while p.poll() is None:
                try:
                    m = p.memory_info()
                    most, promised = max(most, getattr(m, 'peak_wset', m.rss)), max(promised, getattr(m, 'peak_pagefile', m.vms))
                except psutil.Error:
                    break
                time.sleep(0.05)
            say(f'  SZÁL {name} {cores or "magától"} mag: csúcs {most / MB:.0f} MB, lefoglalt {promised / MB:.0f} MB, '
                f'{time.monotonic() - began:.0f} s, kód {p.wait()}')
            target.unlink(missing_ok=True)


def main(out: Path, what: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS if WINDOWS else 0)       # it must see everything in time
    if not system.find_ffmpeg() or WINDOWS:
        ffmpeg_setup.install_ffmpeg()                       # the same one the setup wizard installs
    ffmpeg = ffmpeg_setup.exe(system.find_ffmpeg(), 'ffmpeg')
    version = subprocess.run([ffmpeg, '-version'], capture_output=True, text=True).stdout.splitlines()[0]
    memory = psutil.virtual_memory()
    machine = {'cpu': os.cpu_count(), 'total': memory.total, 'used': memory.total - memory.available, 'system': sys.getwindowsversion()[:3]
               if WINDOWS else sys.platform, 'ffmpeg': version, 'swap': psutil.swap_memory().total}
    say(json.dumps(machine))
    work = Path(tempfile.mkdtemp(dir=os.environ.get('MEMORIA_MUNKA')))
    media = work / 'media'
    media.mkdir()
    say(f'média ide: {media}')
    make_media(media, ffmpeg)
    url, target = serve(media), work / 'kesz'
    Settings(output_dir=str(target), setup_done=True, taskbar_tip_shown=True, check_updates=False, clipboard_links=False).save()

    def video(name: str, h264: bool = False) -> DownloadRequest:
        return DownloadRequest(f'{url}/{name}', str(target), to_h264=h264, concurrent_fragments=8,
                               filename_template='%(title)s %(epoch>%H%M%S%f)s')

    def songs(count: int) -> list[DownloadRequest]:
        return [DownloadRequest(f'{url}/song{i}.html', str(target), mode=Mode.AUDIO, concurrent_fragments=8) for i in range(count)]

    def copies(name: str, count: int, h264: bool = False) -> list[DownloadRequest]:
        """The same file under several names: each download needs its own."""
        stem, suffix = name.rsplit('.', 1)
        made = []
        for i in range(count):
            other = f'{stem}-{i}.{suffix}' if '/' not in name else f'{stem}{i}.{suffix}'
            if not (media / other).exists():
                shutil.copyfile(media / name, media / other)
            made.append(video(other, h264))
        return made

    # name, requests, how often, memory of the machine (GB, None = all of it)
    plan = [
        ('nyugalom', [], 2, None),
        ('10 zene MP3-ba, borítóval', songs(10), 2, None),
        ('1 full HD videó átalakítása H.264-re', [video('fullhd.webm', True)], 2, None),
        ('1 db 4K videó letöltése, átalakítás nélkül', copies('hls/index.m3u8', 1), 2, None),
        ('16 db 4K videó letöltése, átalakítás nélkül', copies('hls/index.m3u8', 16), 1, None),
        ('1 db 4K60 VP9 átalakítása H.264-re', copies('4k-vp9.webm', 1, True), 3, None),
        ('1 db 4K60 AV1 átalakítása H.264-re', copies('4k-av1.webm', 1, True), 3, None),
        ('3 db 4K60 VP9 átalakítása egyszerre', copies('4k-vp9.webm', 3, True), 1, None),
        ('8 db 4K60 VP9 átalakítása egy sorban', copies('4k-vp9.webm', 8, True), 1, None),
        ('1 db 8K30 AV1 átalakítása H.264-re', copies('8k-av1.webm', 1, True), 1, None),
    ]
    if os.environ.get('MEMORIA_2'):
        threads(out, ffmpeg, media)
        hard = [('3 db 4K60 VP9 átalakítása egyszerre', copies('4k-vp9.webm', 3, True)),
                ('8 db 4K60 VP9 átalakítása egy sorban', copies('4k-vp9.webm', 8, True)),
                ('1 db 8K30 AV1 átalakítása', copies('8k-av1.webm', 1, True))]
        plan = [(f'{gb or 16} GB-os gépen: {name}', requests, 1, gb) for gb in (None, 8, 6, 4) for name, requests in hard]
    elif WINDOWS:
        plan += [(f'{gb} GB-os gépen: {name}', requests, 1, gb) for gb in (4, 8) for name, requests in (
            ('10 zene MP3-ba', songs(10)),
            ('1 db 4K60 VP9 átalakítása', copies('4k-vp9.webm', 1, True)),
            ('3 db 4K60 VP9 átalakítása egyszerre', copies('4k-vp9.webm', 3, True)))]
    results = []
    for name, requests, times, gigabytes in plan:
        less = LessMemory(gigabytes) if gigabytes else None
        try:
            for i in range(1 if QUICK else times):
                results.append(measure(name + (f' ({i + 1}.)' if times > 1 else ''), what, requests, target,
                                       idle=6 if QUICK else 60 if not requests else 20, limit=1800, short=bool(gigabytes)))
                (out / 'memoria.json').write_text(json.dumps({'machine': machine, 'results': results}, ensure_ascii=False), encoding='utf-8')
        finally:
            if less:
                less.close()
    log = Path(config_dir(), 'naplo.txt')
    if log.exists():
        shutil.copyfile(log, out / 'naplo.txt')
    shutil.rmtree(work, ignore_errors=True)
    # the log of the run is the only thing that can be read from everywhere
    packed = base64.b64encode(gzip.compress((out / 'memoria.json').read_bytes())).decode()
    print('\n'.join('ADAT ' + packed[i:i + 2000] for i in range(0, len(packed), 2000)))
    say('KÉSZ')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    main(Path(sys.argv[1]), sys.argv[2])
