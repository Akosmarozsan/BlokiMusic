import pytest
from yt_dlp.utils import FormatSorter

from blokimusic.core.info import available_heights, parse_info, tags_from_info
from blokimusic.core.models import DownloadRequest, MediaInfo, Mode
from blokimusic.core.options import STEREO, build_ydl_opts, format_selector, format_sort, output_template
from blokimusic.core.presets import AUDIO_FORMATS, VIDEO_FORMATS, qualities_for
from blokimusic.core.titles import clean_title, split_artist_title


def req(**kw):
    return DownloadRequest(url='http://x', output_dir='/tmp/out', **kw)


def test_selector_best_and_limited():
    assert format_selector(req()) == f'bv*+({STEREO}/ba)/b'
    assert format_selector(req(max_height=720, max_fps=30)) == format_selector(req())     # no filters (US-47):
    assert format_sort(req(max_height=720))[0] == 'res:720' and format_sort(req())[0] == 'res'
    assert format_selector(req(mode=Mode.AUDIO, max_height=720)) == f'{STEREO}/ba/b'


@pytest.mark.parametrize('fmt', list(VIDEO_FORMATS))
def test_format_sort_fields_are_valid_for_ytdlp(fmt):
    # FormatSorter raises on unknown sort fields, so this proves yt-dlp accepts them
    # yt-dlp silently ignores unknown sort fields, so check against its own field table
    for item in format_sort(req(video_format=fmt, to_h264=True)) + format_sort(req(mode=Mode.AUDIO)):
        assert item.split(':')[0].lstrip('+') in FormatSorter.settings, item


def test_video_postprocessors_per_container():
    for key, vf in VIDEO_FORMATS.items():
        o = build_ydl_opts(req(video_format=key, embed_subtitles=True), '/tmp/t')
        keys = [p['key'] for p in o['postprocessors']]
        final = {'remux': 'FFmpegVideoRemuxer', 'convert': 'FFmpegVideoConvertor', 'own': 'BlokiVideo'}[vf.final_pp]
        assert final in keys
        assert next(p for p in o['postprocessors'] if p['key'] == final)[
            'container' if vf.final_pp == 'own' else 'preferedformat'] == key
        last = next((p for p in o['postprocessors'] if p['key'] == 'BlokiFinal'), {})     # tags and cover at once (US-65)
        assert ('EmbedThumbnail' in keys or last.get('cover', False)) == vf.embeds_thumbnail
        assert ('FFmpegEmbedSubtitle' in keys) == vf.embeds_subtitles
        assert o['merge_output_format'] == vf.merge
        assert keys.index('BlokiFinal' if last else 'FFmpegMetadata') > keys.index(final)


def test_audio_postprocessors_and_bitrate():
    o = build_ydl_opts(req(mode=Mode.AUDIO, audio_format='mp3', audio_bitrate=256), '/tmp/t')
    ex = next(p for p in o['postprocessors'] if p['key'] == 'BlokiAudio')
    assert ex['preferredcodec'] == 'mp3' and ex['preferredquality'] == '256'
    assert o['writethumbnail'] is True and 'merge_output_format' not in o
    o = build_ydl_opts(req(mode=Mode.AUDIO, audio_format='flac'), '/tmp/t')
    ex = next(p for p in o['postprocessors'] if p['key'] == 'BlokiAudio')
    assert ex['preferredquality'] is None
    assert next(p for p in build_ydl_opts(req(mode=Mode.AUDIO, audio_format='ogg'), '/t')['postprocessors']
                if p['key'] == 'BlokiAudio')['preferredcodec'] == 'vorbis'


def test_audio_codecs_exist_in_ytdlp():
    from yt_dlp.postprocessor.ffmpeg import ACODECS
    for af in AUDIO_FORMATS.values():
        assert af.codec in ACODECS and ACODECS[af.codec][0] == af.key


def test_stability_and_playlist_options():
    o = build_ydl_opts(req(retries=7, concurrent_fragments=3), '/tmp/t')
    assert o['retries'] == 7 and o['fragment_retries'] == 7
    assert o['concurrent_fragment_downloads'] == 3 and o['continuedl'] and o['noplaylist']
    o = build_ydl_opts(req(playlist=True, cookies_browser='Chrome'), '/tmp/t')
    assert o['noplaylist'] is False and o['cookiesfrombrowser'] == ('chrome',)
    assert output_template(req(playlist=True)).startswith('%(playlist_title')


def test_split_and_clean():
    assert split_artist_title('Queen - Bohemian Rhapsody (Official Video)') == ('Queen', 'Bohemian Rhapsody')
    assert split_artist_title('Csak egy cím') is None
    assert clean_title('Dal [Official Audio]') == 'Dal'


def test_tags_from_info_priority_and_overrides():
    info = {'title': 'Artist X - Song Y (Lyrics)', 'uploader': 'Some Channel', 'upload_date': '20240102',
            'webpage_url': 'https://site/v'}
    t = tags_from_info(info)
    assert (t['artist'], t['title'], t['year'], t['comment']) == ('Artist X', 'Song Y', '2024', 'https://site/v')
    t = tags_from_info({'title': 'Plain', 'uploader': 'Band - Topic', 'artist': '', 'track_number': 3})
    assert t['artist'] == 'Band' and t['track'] == '3'
    t = tags_from_info({'title': 'A - B', 'artist': 'Real'}, overrides={'album': 'LP', 'title': ''})
    assert t['artist'] == 'Real' and t['title'] == 'A - B' and t['album'] == 'LP'


def test_heights_and_quality_list():
    fmts = [{'height': 1080, 'vcodec': 'avc1'}, {'height': 720, 'vcodec': 'vp9'},
            {'height': 360, 'vcodec': 'avc1'}, {'vcodec': 'none', 'height': None}]
    assert available_heights(fmts) == [1080, 720, 360]
    labels = [h for _, h in qualities_for([1080, 720, 360])]
    assert labels == [None, 720, 360]      # 480p would give the 360p file (US-47)
    assert len(qualities_for([])) == 7


def test_parse_info_playlist_and_duration():
    mi = parse_info({'_type': 'playlist', 'title': 'L', 'entries': [{'id': 1}, {'id': 2}]}, 'u')
    assert mi.is_playlist and mi.entry_count == 2
    assert MediaInfo('u', 't', duration=252).duration_text == '4:12'
    assert MediaInfo('u', 't', duration=3725).duration_text == '1:02:05'
