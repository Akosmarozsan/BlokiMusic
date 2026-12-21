"""US-12, US-13: settings persist, history kept and searchable."""
import json

from blokimusic.core.settings import History, Settings, human_size


def test_settings_roundtrip_and_defaults(tmp_path):
    p = str(tmp_path / 'cfg' / 'settings.json')
    assert Settings.load(p).video_format == 'mp4'          # missing file -> defaults
    s = Settings(output_dir='D:/Zene', video_format='mkv', max_height=1080, audio_format='flac',
                 max_parallel=4, cookies_browser='firefox')
    s.save(p)
    s2 = Settings.load(p)
    assert (s2.output_dir, s2.video_format, s2.max_height, s2.audio_format, s2.max_parallel,
            s2.cookies_browser) == ('D:/Zene', 'mkv', 1080, 'flac', 4, 'firefox')


def test_settings_tolerates_bad_and_unknown_values(tmp_path):
    p = tmp_path / 's.json'
    p.write_text(json.dumps({'max_parallel': 99, 'ismeretlen': 1, 'retries': -5}))
    s = Settings.load(str(p))
    assert s.max_parallel == 5 and s.retries == 0
    p.write_text('{nem json')
    assert Settings.load(str(p)).max_parallel == 3


def test_history_add_search_clear(tmp_path):
    f = tmp_path / 'song.mp3'
    f.write_bytes(b'x' * 2048)
    h = History(str(tmp_path / 'h.json'))
    h.add('Első dal', 'u1', 'YouTube', 'MP3', [str(f)])
    h.add('Második videó', 'u2', 'Vimeo', 'MKV', [])
    h2 = History(str(tmp_path / 'h.json'))
    assert [i['title'] for i in h2.items] == ['Második videó', 'Első dal']   # newest first
    assert h2.items[1]['size'] == 2048
    assert [i['title'] for i in h2.search('vimeo')] == ['Második videó']
    h2.clear()
    assert History(str(tmp_path / 'h.json')).items == []


def test_human_size():
    assert human_size(512) == '512 B' and human_size(1536) == '1,5 KB' and human_size(5 * 1024 ** 2) == '5,0 MB'
