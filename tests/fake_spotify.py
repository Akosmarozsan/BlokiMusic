"""Spotify's public pages and YouTube's two searches, made up here: the same structure, invented songs."""
from __future__ import annotations

import html
import json
import os
import random
import re
import shutil
import string

from range_server import RangeServer
from yt_dlp.extractor.youtube import YoutubeIE
from yt_dlp.extractor.youtube._tab import YoutubeTabBaseInfoExtractor
from yt_dlp.utils import ExtractorError

from blokimusic.core import spotify

NBSP = '\xa0'


def spotify_id(name: str) -> str:
    return ''.join(random.Random(name).choices(string.ascii_letters + string.digits, k=22))


def _length(seconds: float) -> str:
    return f'{int(seconds) // 60}:{int(seconds) % 60:02d}'


class FakeSpotify:
    """`songs`, `lists`: what the pages show. `music`, `videos`: what YouTube's searches find.
    `asked`: paths of the Spotify pages asked for; `searched`: (client, query)."""

    def __init__(self, root, media_root: str, monkeypatch):
        os.makedirs(root)
        for name in ('song.m4a', 'cover.jpg'):
            if os.path.isfile(src := os.path.join(media_root, name)):
                shutil.copy(src, root)
        self.songs, self.lists, self.music, self.videos = {}, {}, [], []
        self.asked, self.searched, self.opened, self.cookies, self.names = [], [], [], [], set()
        self.gone, self.quick_fails, self.no_descriptions = set(), set(), 0
        self.site = RangeServer(root)
        self.url = self.site.url
        self._serve, self.site.serve = self.site.serve, self._answer
        monkeypatch.setattr(spotify._SpotifyBase, '_PAGES', self.url)
        monkeypatch.setattr(YoutubeTabBaseInfoExtractor, '_download_ytcfg', lambda ie, client, video_id: {})
        monkeypatch.setattr(YoutubeTabBaseInfoExtractor, '_extract_response', lambda ie, **kw: self._search(**kw))
        monkeypatch.setattr(YoutubeIE, '_real_extract', lambda ie, url: self._video(ie, url))

    def close(self):
        self.site.close()

    # ---- what there is
    def song(self, title, artists, length=200.4, album='Album', year='2011-03-04', number=3, explicit=False,
             youtube=True, **found):
        """A song on Spotify, and (with `youtube`) the same recording on YouTube Music. Returns its link."""
        artists = [artists] if isinstance(artists, str) else artists
        sid = spotify_id(title + artists[0])
        self.songs[sid] = {'id': sid, 'title': title, 'artists': artists, 'length': length, 'album': album,
                           'date': year, 'number': number, 'explicit': explicit}
        if youtube:
            self.recording(**({'title': title, 'artists': artists, 'length': length, 'album': album} | found))
        return f'https://open.spotify.com/track/{sid}'

    def recording(self, title, artists, length, album='Album', vid=None, explicit=False, **more):
        vid = vid or f'dal{len(self.music):08d}'
        self.music.append({'id': vid, 'title': title, 'artists': artists, 'length': length, 'album': album,
                           'explicit': explicit, **more})
        return vid

    def list(self, kind, name, links, by='Valaki', total=None, date=None):
        lid = spotify_id(kind + name)
        self.lists[lid] = {'kind': kind, 'name': name, 'songs': [link[-22:] for link in links], 'by': by,
                           'total': total, 'date': date}
        return f'https://open.spotify.com/{kind}/{lid}'

    # ---- Spotify
    def _image(self, size):
        return {'url': f'{self.url}/image/ab67616d0000{size}0123456789', 'maxWidth': {'4851': 64, '1e02': 300}[size]}

    def _embed(self, kind, item_id):
        images = {'visualIdentity': {'image': [self._image('1e02'), self._image('4851')]}}
        if kind == 'track' and (s := self.songs.get(item_id)):
            return {'type': 'track', 'name': s['title'], 'title': s['title'], 'uri': f'spotify:track:{item_id}',
                    'artists': [{'name': a, 'uri': 'spotify:artist:x'} for a in s['artists']],
                    'releaseDate': {'isoString': s['date'] + 'T00:00:00Z'} if s['date'] else None, 'duration': int(s['length'] * 1000),
                    'isPlayable': True, 'isExplicit': s['explicit'], **images}
        if (li := self.lists.get(item_id)) and li['kind'] == kind:
            rows = [self.songs[i] if i in self.songs else i for i in li['songs']]
            return {'type': kind, 'name': li['name'], 'title': li['name'], 'subtitle': li['by'], 'releaseDate': None,
                    'trackList': [{'uri': f'spotify:track:{s["id"]}', 'title': s['title'], 'entityType': 'track',
                                   'subtitle': f',{NBSP}'.join(s['artists']), 'duration': int(s['length'] * 1000),
                                   'isPlayable': True, 'isExplicit': s['explicit']} if isinstance(s, dict) else
                                  {'uri': f'spotify:episode:{s}', 'title': 'Egy adás', 'subtitle': 'Műsor'}
                                  for s in rows], **images}
        return None

    def _tags(self, kind, item_id):
        if kind == 'track':
            s = self.songs[item_id]
            return {'og:title': s['title'], 'music:album:track': s['number'], 'music:release_date': s['date'],
                    'og:description': f'{", ".join(s["artists"])} · {s["album"]} · Song · {s["date"][:4]}',
                    'og:image': self._image('1e02')['url'].replace('1e02', 'b273')}
        li = self.lists[item_id]
        total = li['total'] or len(li['songs'])
        return {'og:description': f'{li["by"]} · album · {li["date"][:4]} · {total} songs' if kind == 'album' else
                f'Playlist · {li["by"]} · {total} items', 'og:image': self._image('1e02')['url'],
                **({'music:release_date': li['date']} if kind == 'album' else {'music:song_count': total})}

    def _answer(self, h, body=True):
        path = h.path.split('?')[0]
        if path.startswith('/image/'):
            h.path = '/cover.jpg'
        if not (m := re.fullmatch(r'/(embed/)?(track|album|playlist|artist)/(\w{22})', path)):
            return self._serve(h, body)
        self.asked.append(path)
        self.cookies.append(h.headers.get('Cookie'))
        self.names.add(h.headers.get('User-Agent'))
        if m[1]:
            entity = self._embed(m[2], m[3])
            props = {'state': {'data': {'entity': entity}}} if entity else {'status': 404, 'title': 'Not Found'}
            page = ('<!DOCTYPE html><html><body><script id="__NEXT_DATA__" type="application/json">'
                    f'{json.dumps({"props": {"pageProps": props}})}</script></body></html>')
        elif 'Mozilla' in h.headers.get('User-Agent', ''):       # a browser gets the program that draws the page, without tags
            page = '<!DOCTYPE html><html><head><meta property="og:site_name" content="Spotify"/></head></html>'
        elif self.no_descriptions:
            h.send_response(self.no_descriptions)
            h.send_header('Content-Length', '0')
            return h.end_headers()
        else:
            page = '<!DOCTYPE html><html><head>' + ''.join(
                f'<meta {"name" if k.startswith("music") else "property"}="{k}" content="{html.escape(str(v))}"/>'
                for k, v in self._tags(m[2], m[3]).items()) + '</head></html>'
        data = page.encode()
        h.send_response(200)
        h.send_header('Content-Type', 'text/html; charset=utf-8')
        h.send_header('Content-Length', str(len(data)))
        h.end_headers()
        h.wfile.write(data)

    # ---- YouTube
    def _search(self, query, default_client='web', **_):
        self.searched.append((default_client, query['query']))
        words = set(re.findall(r'\w+', query['query'].lower()))

        def fits(r):
            return words & set(re.findall(r'\w+', f'{r["title"]} {" ".join(r.get("artists", ()))}'.lower()))
        if default_client == 'web_music':
            shelf = {'musicShelfRenderer': {'contents': [
                {'musicResponsiveListItemRenderer': _music_row(r)} for r in self.music if fits(r)]}}
            return {'contents': {'tabbedSearchResultsRenderer': {'tabs': [{'tabRenderer': {'content': {
                'sectionListRenderer': {'contents': [shelf]}}}}]}}}
        found = [{'videoRenderer': {
            'videoId': r['id'], 'title': {'runs': [{'text': r['title']}]}, 'lengthText': {'simpleText': _length(r['length'])},
            'ownerText': {'runs': [{'text': r['channel'], 'navigationEndpoint': {'browseEndpoint': {'browseId': 'UC' + 'x' * 22}}}]},
            **r.get('more', {})}} for r in self.videos if fits(r)]
        return {'contents': {'twoColumnSearchResultsRenderer': {'primaryContents': {'sectionListRenderer': {
            'contents': [{'itemSectionRenderer': {'contents': found}}]}}}}}

    def _video(self, ie, url):
        vid = url.split('v=')[1]
        quick = 'visionos' in ie._configuration_arg('player_client')
        self.opened.append((vid, 'gyors' if quick else 'teljes'))
        if vid in self.gone or (quick and vid in self.quick_fails):
            raise ExtractorError('Video unavailable', expected=True, video_id=vid)
        return {'id': vid, 'title': 'A YouTube szerinti cím (Official Audio)', 'uploader': 'Valaki - Topic', 'duration': 3,
                'artists': ['YouTube-előadó'], 'album': 'YouTube-album', 'track': 'YouTube-szám', 'release_year': 1999,
                'upload_date': '20200102', 'webpage_url': url,
                'thumbnail': f'{self.url}/nincs.jpg', 'thumbnails': [{'url': f'{self.url}/nincs.jpg', 'preference': 50}],
                'formats': [{'format_id': '140', 'ext': 'm4a', 'url': f'{self.url}/song.m4a?v={vid}', 'vcodec': 'none',
                             'acodec': 'mp4a.40.2', 'abr': 129}]}


def _run(text, browse_id=None):
    return {'text': text, **({'navigationEndpoint': {'browseEndpoint': {'browseId': browse_id}}} if browse_id else {})}


def _music_row(r):
    line = []
    for n, artist in enumerate(r['artists']):
        if n:
            line.append(_run(' & ' if n == len(r['artists']) - 1 else ', '))
        line.append(_run(artist, None if r.get('unlinked') else f'UC{n:022d}'))
    if r['album']:
        line += [_run(' • '), _run(r['album'], 'MPREb_x')]
    line += [_run(' • '), _run(_length(r['length']))]
    column = 'musicResponsiveListItemFlexColumnRenderer'
    return {
        'playlistItemData': {'videoId': r['id']},
        'flexColumns': [{column: {'text': {'runs': [_run(r['title'])]}}}, {column: {'text': {'runs': line}}},
                        {column: {'text': {'runs': [_run('1.2B plays')]}}}],
        **({'badges': [{'musicInlineBadgeRenderer': {'icon': {'iconType': 'MUSIC_EXPLICIT_BADGE'}}}]} if r['explicit'] else {}),
        **({'musicItemRendererDisplayPolicy': 'MUSIC_ITEM_RENDERER_DISPLAY_POLICY_GREY_OUT'} if r.get('grey') else {}),
    }
