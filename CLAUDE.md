# CLAUDE.md – BlokiMusic

Útmutató Claude-nak (és minden közreműködőnek) ehhez a repóhoz. **Magyarul válaszolj**; a program felülete, a szövegek és a hibaüzenetek is magyarok. A kód azonosítói és a kódbeli megjegyzések maradhatnak angolul, ahogy eddig.

## Mi ez

A BlokiMusic ingyenes, nyílt forrású (MIT) asztali videó- és zeneletöltő, elsősorban Windowsra. Egy beillesztett linkből tölt le (yt-dlp, 1000+ oldal), választható minőségben és formátumban; a zenékbe borítót és teljes metaadatot ír. Telepítővel (Inno Setup) és egy letöltőoldallal (GitHub Pages, `docs/`) érkezik.

## Parancsok

```bash
python -m pip install -r requirements.txt pytest pyyaml playwright   # függőségek
python -m blokimusic                 # indítás (vagy start.sh / start_windows.bat)
python -m blokimusic --self-test     # build-ellenőrzés, a CI is ezt hívja
QT_QPA_PLATFORM=offscreen python -m pytest -rs        # teljes tesztcsomag
QT_QPA_PLATFORM=offscreen python -m pytest tests/test_sprint4_gui.py -k valami   # egy része
```

- A letöltési tesztek **helyi HTTP-szerverről** szolgálnak ki FFmpeg-gel generált mintákat (`tests/conftest.py`), internet nem kell. FFmpeg és ffprobe legyen a PATH-on, különben ezek a tesztek kimaradnak (skip).
- Linuxon/felhőben a GUI-tesztekhez: `apt-get install libegl1 libgl1 libxkbcommon0 libfontconfig1 libglib2.0-0 libdbus-1-3 ffmpeg`.
- A weboldal tesztje (`test_sprint6_site.py`) Playwrightot és Chrome-ot használ (`/usr/bin/google-chrome`).
- GUI-képernyőképhez offscreen Qt-ben a `MainWindow`-t `hide()`-dal zárd, ne `close()`-zal (a sor miatt lóg).

## Felépítés

```
blokimusic/
  __main__.py      indítás, --self-test, Windows AppUserModelID (BlokiMusic.BlokiMusic)
  core/            Qt-független mag, GUI nélkül tesztelhető
    presets.py  models.py  options.py (DownloadRequest -> yt-dlp opciók, tiszta függvény)
    info.py  engine.py  postprocess.py  tagger.py  queue.py
    settings.py (%APPDATA%\BlokiMusic, a régi MediaGrab-mappát átköltözteti)
    checks.py  ffmpeg_setup.py (SHA-256, biztonságos kicsomagolás)  system.py
  gui/             PySide6: main_window, pages, setup_dialog, tip_dialog, track_picker, theme, icons, workers
  assets/          app-ikon
packaging/         blokimusic.iss (Inno Setup), build_windows.bat, test_installer.ps1, release-notes.md
docs/              letöltőoldal (index.html, saját betűk, .nojekyll, robots.txt, sitemap.xml)
tests/             test_sprint<N>_<téma>.py – sprintenként
.github/workflows/ tests.yml (minden push/PR, Linux), release.yml (main, Windows-build + kiadás)
.signpath/         SignPath-aláírás konfigurációja
```

Szabály: az üzleti logika a `core/`-ba kerül, és ott tesztelhető GUI nélkül; a `gui/` csak megjelenít és szálakat indít (`workers.py`).

## Munkamód (a tulajdonos kérése)

1. **Scrum:** minden új funkció user story (`US-xx`) elfogadási feltételekkel, prioritással, story pontokkal; sprint, a végén review. A backlog és a következő sprintek a projekt `terv.md`-jében vannak.
2. **Előbb terv:** GUI-, weboldal- vagy telepítőváltozásnál előbb terv (vázlat/kép), átnézés, és csak utána build.
3. **Lépésenként tesztelj:** minden modulhoz automatikus teszt az új `tests/test_sprint<N>_*.py`-ban; a következő lépés csak zöld tesztek után jön. GUI-változást képernyőképpel is ellenőrizz.
4. **Definition of Done:** kód kész, tesztek zöldek, elfogadási feltételek ellenőrizve, GUI képernyőképen átnézve, README frissítve.
5. **Egyszerűség:** egy kattintás, varázsló, értelmes alapértékek. A dizájn ne legyen sablonos (színek lent).
6. **Git:** soha ne a `main`-re dolgozz; saját ágon, PR-ral. Commitüzenet magyarul is lehet.

## Kiadás

Verzió: `blokimusic/__init__.py` (`__version__`). Kiadáshoz emeld a verziót, írd meg a `packaging/release-notes.md`-t, és kerüljön a `main`-re (PR merge). A `release.yml` lefuttatja a teszteket, Windows-on megépíti a PyInstaller-mappát, `--self-test`, megépíti és **teszteli a telepítőt** (csendes telepítés, parancsikonok, indítás, eltávolítás), majd létrehozza a `v<verzió>` kiadást `BlokiMusic-Setup.exe`-vel. Meglévő kiadást nem ír felül. Git-címkét a Claude-környezet nem tud feltölteni, ezért indul a `main`-ről. A letöltőoldal JSON-LD-jében a verziónak egyeznie kell a programverzióval (teszt ellenőrzi).

## Korlátok – ne ígérd és ne próbáld megkerülni

- **SmartScreen:** kódból nem kapcsolható ki, és nem kerüljük meg. Aláírás (SignPath Foundation, jelentkezés beküldve) után is hírnév kell; azonnal csak Microsoft Store-ral tűnne el.
- **Tálcára rögzítés:** Windows 11-en csak a felhasználó teheti meg; ezért van az egyszeri tipp (`tip_dialog.py`).
- **Telepítő:** felhasználónkénti (`PrivilegesRequired=lowest`), az `AppId` GUID-ja **nem változhat** (a régi MediaGrab-telepítések frissítése ezen múlik).
- **SignPath:** az aláírás lépése a CI-ben kész; magától bekapcsol, ha a repóban beállítják a `SIGNPATH_ORGANIZATION_ID` változót és a `SIGNPATH_API_TOKEN` titkot. A SignPath projekt-slug `mediagrab` marad.
- **Weboldal:** Google Fonts nincs (saját betűk, OFL), egyetlen animáció, a sötét mód a rendszert követi + kapcsoló.
- **Jogi:** csak olyan tartalom letöltése, amihez a felhasználónak joga van; ez a README-ben és az oldalon is szerepel. Ne adj hozzá DRM-megkerülést.
- A felhőkörnyezet hálózata tiltja a YouTube-ot, Vimeót, archive.org-ot, github.io-t: valódi oldalas próbát Windowson a felhasználó végez.

## Dizájn

- App (sötét, alapértelmezett): háttér `#0E1014`, oldalsáv `#13161C`, panel `#181C24`, szöveg `#E7EAF0`, kiemelés `#4C8DFF`, siker `#3DD68C`, folyamatban `#F5A524`. Világos téma is van (`gui/theme.py`).
- Weboldal: papír `#EEF1F6`, tinta `#0E1A2B`, kobalt `#2F6FE4`, borostyán `#F5A524` (csak a haladásjelzőn), sötétben `#0F1726`. Balra zárt elrendezés, nincsenek csupa nagybetűs címkék és sablonkártyák.
- Név: mindenhol **BlokiMusic** (ragozva: BlokiMusicban, BlokiMusict). A „MediaGrab” név csak az átköltöztetési kódban és a régi kiadásokban maradhat.
