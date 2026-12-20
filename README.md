# MediaGrab

Asztali videó- és zeneletöltő (Windows, macOS, Linux). A yt-dlp motorra épül, ezért több mint 1000 oldalról tölt le: YouTube, SoundCloud, Vimeo, TikTok, Bandcamp, X, Facebook, Twitch és még sok más.

## Mit tud

- **Videó:** MP4, MKV, WEBM, MOV, AVI. A minőség választható (Legjobb, 4K, 1440p, 1080p, 720p, 480p, 360p); a lista csak a ténylegesen elérhető felbontásokat mutatja. Van max. 30 fps opció, felirat- és borítóbeágyazás.
- **Zene:** MP3, M4A, FLAC, OPUS, OGG, WAV. A bitráta 320 / 256 / 192 / 128 kbps lehet (FLAC-nál és WAV-nál veszteségmentes).
- **Teljes metaadat a zenében:** cím, előadó, album, albumelőadó, év, műfaj, sorszám és forrás-URL, valamint beágyazott borító (négyzetesre vágva, igény szerint külön JPG-ként is). Minden mező automatikusan kitöltődik, de letöltés előtt átírható. Az „Előadó – Cím” formájú címeket szétválasztja, a „(Official Video)” jellegű toldásokat levágja.
- **Lejátszási listák:** az elemzés kiírja az elemszámot, és bekapcsolja a „Teljes lejátszási lista” opciót. Kikapcsolva csak az az egy videó töltődik le. A lista saját mappába kerül, `01 - …`, `02 - …` sorszámmal. Zenénél a lista neve lesz az album, a sorrend pedig a számsorszám.
- **Stabilitás:** párhuzamos letöltési sor (1–5), darabolt letöltés, 10 újrapróbálkozás, folytatás, megszakítás (félkész fájl nem marad), érthető magyar hibaüzenetek, egy gombos motorfrissítés.
- **Beállítások és előzmények:** a beállításokat és az előzményeket JSON-ban menti a felhasználói mappába. Van sötét és világos téma, választható fájlnév-sablon, és korhatáros tartalomhoz a böngésző sütijei is használhatók.

## Telepítés és indítás

1. Telepítsd a **Python 3.11+**-t (python.org; Windowson pipáld be: *Add to PATH*).
2. Telepítsd az **FFmpeg**-et. Windowson: `winget install ffmpeg`, macOS-en: `brew install ffmpeg`. Nélküle a program elindul, de figyelmeztet, és nem tud összefűzni vagy konvertálni.
3. Indítás:
   - Windows: kattints duplán a `start_windows.bat`-ra (első indításkor telepíti a függőségeket).
   - macOS / Linux: `./start.sh`
   - vagy kézzel: `pip install -r requirements.txt`, majd `python -m mediagrab`

### Egyetlen .exe Windowsra

Futtasd a `build_windows.bat`-ot. Az eredmény a `dist\MediaGrab\MediaGrab.exe`. Ha az `ffmpeg.exe`-t és az `ffprobe.exe`-t a `dist\MediaGrab\ffmpeg\` mappába másolod, a program telepített FFmpeg nélkül is működik, és így egyben továbbadható.

## Tesztek

```
pip install pytest
python -m pytest
```

A tesztek internet nélkül futnak: FFmpeg-gel mintavideókat és -zenéket készítenek (HLS-t 360p és 720p változattal, valamint lejátszási listát), majd egy helyi szerverről a valódi yt-dlp + FFmpeg lánccal töltik le őket. Minden formátum kimenetét ffprobe-bal, a címkéket és a borítót mutagennel olvassák vissza. A GUI-teszt offscreen Qt-vel végigmegy az elemzés → letöltés → sor → előzmények úton, és képernyőképeket ment a `screens/` mappába.

## Felépítés

```
mediagrab/core/   presets, models, options (yt-dlp opciók), info, engine (letöltés),
                  tagger + postprocess (címkék, borító), queue (sor), settings, system
mediagrab/gui/    theme (stílus), workers (háttérszálak), pages (4 oldal), main_window
tests/            sprintenkénti egység- és integrációs tesztek
```

## Jogi megjegyzés

Csak olyan tartalmat tölts le, amelyhez jogod van: saját anyagot, szabad licencűt, vagy amit a platform megenged. Egyes oldalak felhasználási feltételei tiltják a letöltést; ezekért a felhasználó felel.

## Ha egy oldal hirtelen nem működik

Az oldalak gyakran változnak. Ilyenkor a **Beállítások → Motor frissítése** gomb a legújabb yt-dlp-t telepíti, utána indítsd újra a programot. Az .exe változatban a motort új build frissíti.
