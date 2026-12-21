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
    settings.py (%APPDATA%\BlokiMusic; a régi BlokiToki- vagy MediaGrab-mappát egyszer átköltözteti)
    checks.py  ffmpeg_setup.py (SHA-256, biztonságos kicsomagolás)  system.py
  gui/             PySide6: main_window, pages, setup_dialog, tip_dialog, track_picker, theme, icons, workers
  assets/          app-ikon (icon.svg a vektoros forrás)
packaging/         blokimusic.iss (Inno Setup), build_windows.bat, test_installer.ps1, release-notes.md,
                   brand_assets.py (ikonok, telepítőképek, og.png egy vektoros forrásból), screenshots.py,
                   version_info.py (az exe terméknév- és verzióadatai, PyInstaller --version-file)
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
- **SignPath:** az aláírás a CI-ben kész; magától bekapcsol, ha a repóban beállítják a `SIGNPATH_ORGANIZATION_ID` változót és a `SIGNPATH_API_TOKEN` titkot. Kiadásonként két kérés megy (előbb `BlokiMusic.exe`, aztán a telepítő), mindkettőt a tulajdonos hagyja jóvá. A SignPath Foundation feltétele, hogy mindkét exe terméknéve `BlokiMusic`, termékverziója a kiadás verziója legyen (`packaging/version_info.py`, `blokimusic.iss`; az `.signpath/artifact-configuration.xml` ellenőrzi). Harmadik féltől származó DLL-t nem írunk alá. A jelentkezés még a régi néven és a régi repóval ment be, a SignPath-projekt repócíme a BlokiMusic-repó legyen. Az alapértelmezett projekt-slug `mediagrab` (felülírható: `SIGNPATH_PROJECT_SLUG`).
- **Weboldal:** Google Fonts nincs (saját betűk, OFL), egyetlen animáció, a sötét mód a rendszert követi + kapcsoló.
- **Jogi:** csak olyan tartalom letöltése, amihez a felhasználónak joga van; ez a README-ben és az oldalon is szerepel. Ne adj hozzá DRM-megkerülést.
- A felhőkörnyezet hálózata tiltja a YouTube-ot, Vimeót, archive.org-ot, github.io-t: valódi oldalas próbát Windowson a felhasználó végez.

## Dizájn

- Márkaszín: acélkék **`#80A2BC`** (RGB 128, 162, 188), a tulajdonos választása. Ez a fő gomb, a kiválasztott szegmens, a kijelölés és az ikon színe; rajta sötét szöveg (`#0B141C`, OLED-ben `#000000`).
- App-témák (`gui/theme.py`, a `Beállítások → Téma` azonnal vált):
  - **Sötét** (alapértelmezett): háttér `#0D1116`, oldalsáv `#12171D`, panel `#171D24`, szöveg `#E6ECF2`.
  - **Világos**: háttér `#F3F6F9`, panel `#FFFFFF`; vonalak, pipák, haladásjelző a sötétebb `#4A7290` (fehéren is legalább 3:1).
  - **OLED fekete**: háttér, oldalsáv, panel és mező mind `#000000`, a kártyákat keret választja el.
  - Siker `#3DD68C`, folyamatban `#F5A524`, hiba `#FF9B9B` (világosban sötétebb árnyalatok). Minden szövegpár legalább 4,5:1 (teszt: `test_sprint8_blokimusic.py`).
- Weboldal: ugyanaz a három téma (`data-theme`: light / dark / oled, `localStorage` `bm-theme`), a rendszer sötét módját követi, amíg a látogató nem választ. Betűk: Schibsted Grotesk + Atkinson Hyperlegible (saját tárhely). Borostyán `#F5A524` csak a haladásjelzőn. Balra zárt elrendezés, nincsenek csupa nagybetűs címkék és sablonkártyák.
- Ikon: két összekötött hangjegy, a fejük lekerekített „blokk” (Bloki + Music), sötét jel acélkék lapon. Módosítás csak a `packaging/brand_assets.py`-ban, utána futtasd újra.
- Név: mindenhol **BlokiMusic** (ragozva: BlokiMusicban, BlokiMusicot, BlokiMusichoz). A „Music” rész a feliratokban márkaszínű. A régi nevek (MediaGrab, BlokiToki) csak az átköltöztetési kódban, a telepítő takarításában és a régi kiadásokban maradhatnak.
