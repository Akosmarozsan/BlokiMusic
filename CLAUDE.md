# CLAUDE.md – BlokiMusic

Útmutató Claude-nak (és minden közreműködőnek) ehhez a repóhoz. **Magyarul válaszolj**; a program felülete, a szövegek és a hibaüzenetek a kódban magyarok, az angol párjuk külön fájlban van (lásd: Nyelvek). A kód azonosítói és a kódbeli megjegyzések maradhatnak angolul, ahogy eddig.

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
    titles.py (tiszta cím, előadó és cím szétválasztása)  text.py (ékezet nélküli keresés, széles vessző)
    quality.py (valódi bitráta a sorhoz és az előzményekhez)  cover.py (fekete csíkok levágása; `BlokiCoverPP` (US-75): letöltés előtt valódi JPG-t csinál a
                borítóból, vagy eldobja, így hibás kép nem állíthat meg letöltést)
    audiopp.py (veszteséges forrásból 16 bites FLAC; mono és régi hanghoz olyan bitráta, amelyet az Opus és a Vorbis elfogad;
                a közvetlenül belinkelt fájl saját címkéi: `OWN_TAGS`, US-77)
    job.py (szünet/folytatás állapota)  playlist.py (lista elemei egymás mellett; listák listájából egy: `one_list`)
    spotify.py (Spotify-link: a dal adatai a Spotify nyilvános beágyazott oldaláról és a dal oldalának leírásából, belépés és
                süti nélkül; a hang mindig YouTube-ról jön, a Spotify védett hangjához nem nyúlunk; `MARK`: ezek az adatok
                pontosak, nem kell tisztítani őket; `Known`: egy dalhoz mindig ugyanaz a felvétel)
    songsearch.py (dal keresése: előbb a YouTube Music dalai, aztán a YouTube videói)
    matching.py (biztosan ugyanaz a felvétel-e: cím, előadó, hossz; élő, remix, karaoke nem jó; kétes esetben inkább semmi)
    links.py (linkek egy szövegben: `all_links`, US-70; a vágólap ajánlata). Több linknél a `DownloadRequest.playlist` None: hogy lista-e,
                azt a letöltés eleje deríti ki
    lists.py (US-71: lists.json az előzmények mellett: melyik listából mi van már meg, és mit hagyott ki a felhasználó szándékosan; ami nem
                sikerült, az új marad; zene és videó külön; törölt fájl vagy előzmény nem számít)
    sites.py (egyes oldalak adatai: SoundCloud-lista dalcímei, e-mail-cím nem lehet előadó, az oldalak neve a felületen;
                ismeretlen végű borítócím, amitől a yt-dlp leállna; SoundCloud-előzetes: `is_preview`, a `Job.holes`-ban `PREVIEW`, US-78)
    fragments.py (YouTube darabokban; javítja a yt-dlp darabszámlálóját, enélkül a folytatott fájl sérülhet;
                a félkész fájl darabolását a mellette lévő .pieces őrzi; a HLS-listát folytatáskor is elejétől olvastatja,
                különben a bevezető darab, a kulcs és a bájthelyek elcsúsznak; lyuk csak a legutolsó próbán
                maradhat a fájlban, és megszámolja (US-58: `Job.holes`, `Task.incomplete`); a valódi százalékot is ez számolja, a yt-dlp becslése téves;
                külön kép és hang egy közös százalék: `of_all`, US-79)
    youtube.py (gyors YouTube-lekérdezés a deno-rejtvény nélküli lejátszóval; ha nem ismeri a videót, vagy a YouTube 403-mal
                visszautasítja a darabjait, jön a teljes; egyetlen videónál az infókártya alatt a háttérben készül;
                a félkész fájl azzal a lekérdezéssel folytatódik, amelyikkel elkezdődött: `Job.quick`;
                csatorna linkjéből a Videók lapja: `channel_videos`, US-76)
    conversion.py (a „Mégse” a futó FFmpeget is leállítja)
    saved_queue.py (US-35: queue.json, a be nem fejezett letöltések minden változás után; a queue.lock miatt csak az elsőként
                indított program őrzi; a temp mappában a „fut” fájl jelzi, hogy a letöltést nem rendben állították le,
                és azonnal felírja a lista kész elemeit;
                amit Windowson még nem lehet törölni, mert a leállított program FFmpegje írja, azt később törli: `leftover`;
                kilépéskor nincs kérdés, indításkor a `ResumeBar` ajánlja fel a folytatást)
    drive.py (US-63: ha a letöltési mappa lassabb meghajtón van, a munka a %LOCALAPPDATA%\BlokiMusic\munka mappában folyik; a
                meghajtó fajtája számít, nem mérés)  files.py (carry: meghajtónként egyszerre egy, folytatható másolás; a kész, de még
                át nem másolt fájl a `Job.ready`-ben van, szünet és kilépés után onnan megy tovább)
    pace.py (US-64: hány letöltés fusson; csak akkor marad több, ha attól összesen gyorsabb, két bajba jutott letöltés után felez;
                YouTube-ról (a Spotify-linkeknél is onnan jön a hang) legfeljebb 8, robotellenőrzés után (elemzéskor is: `Engine.on_robot`) 10 percig csak 1, a többi
                oldal nem lassul. A sor `auto` kapcsolója, a Beállításokban a „Több is futhat egyszerre…” jelölő)
    finalpp.py (US-65: címkék, fejezetek és borító egyszerre a videóba; a tartalomjegyzéknek előre hagy helyet, hiba esetén a
                yt-dlp régi lépései jönnek)
    videopp.py (saját yt-dlp lépések: MP4/MOV a megígért kodekkel, kevesebb képkocka, MOV-címkeblokk)
    formats.py (letöltés előtt megmondja, milyen méret, fps és kodek lesz a fájlban)
    errors.py (minden hibaszöveg egy helyen: angol nyers szöveg -> magyar mondat; a nyers a `detail`-ben marad)
    log.py (naplo.txt, legfeljebb 1 MB; jelszó, token és link-kulcs nélkül; csak a `main()` indítja)
    motor.py (a frissített yt-dlp a %APPDATA%\BlokiMusic\motor mappából; yt_dlp-t NEM importálhat, mert előtte fut;
              restart(): az „Újraindítás most”, a `main()` hívja, amikor az ablak már bezárult)
    trial.py (`BlokiMusic --motor-proba <mappa> <válaszfájl>`: elindul-e a letöltött motor)
    settings.py (%APPDATA%\BlokiMusic; a régi BlokiToki- vagy MediaGrab-mappát egyszer átköltözteti; a `History` minden
                változtatás előtt újraolvassa a history.json-t, mert egy másik ablak vagy a még záródó program is írhatja)
    checks.py  ffmpeg_setup.py (SHA-256, biztonságos kicsomagolás)  system.py
    lang.py (US-59: `tr()`, a gép nyelve, számok és dátumok)  english.py (minden szöveg angol párja)
  gui/             PySide6: main_window, pages, queue_page, lists_page („Listák”, a menüben a harmadik, a `stack`-ben az utolsó), tag_fields, setup_dialog, error_dialog (a „Részletek” ablaka),
                   tip_dialog, track_picker, notices, widgets, theme, icons, workers (Job.failed: magyar mondat + nyers szöveg)
  assets/          app-ikon (icon.svg, icon-<méret>.png, icon.ico; mind generált), chevron-*.svg (a listák és számmezők nyilai),
                   check-dark.svg, check-white.svg (a jelölőnégyzetek pipája; a világos témában fehér)
packaging/         blokimusic.iss (Inno Setup), build_windows.bat, test_installer.ps1, release-notes.md,
                   test_motor.py (motorcsere és visszaállás a kész exében, a CI futtatja),
                   hooks/ (PyInstaller: minden Python-alapmodul bekerül, mert egy későbbi yt-dlp mást is használhat),
                   brand/BlokiMusic-banner.svg (a logó mesterfájlja, a tulajdonos lapjával, ne szerkeszd),
                   brand_assets.py (ikonok, telepítőképek, og.png, og-en.png és github-card.png a mesterfájlból), screenshots.py,
                   winget/ + winget_manifest.py (US-34: a winget-csomag leírása; az azonosító `BlokiMusic.BlokiMusic`, nem változhat),
                   test_winget.ps1 (telepítés és eltávolítás wingettel, a winget.yml futtatja a megjelent kiadással),
                   store/ + store_package.py (US-36: Microsoft Store-csomag, MSIX; a név és a kiadó a Partner Centerből
                   való, egyezniük kell; az Application Id nem változhat), test_store.ps1 + test_store.py (próba a telepített
                   csomagban), test_store_cert.ps1 (a Microsoft ellenőrzője),
                   version_info.py (az exe terméknév- és verzióadatai, PyInstaller --version-file)
docs/              letöltőoldal (index.html magyarul, en/index.html angolul, saját betűk, .nojekyll, robots.txt, sitemap.xml)
tests/             test_sprint<N>_<téma>.py – sprintenként
.github/workflows/ tests.yml (minden push/PR, Linux), release.yml (main, Windows-build + kiadás), winget.yml (új kiadás után: próba, beküldés),
                   store.yml (Store-csomag építése és próbája; semmit nem küld be)
.github/ISSUE_TEMPLATE/ hibabejelentes.yml (US-73, a hibabejelentő űrlap; a program gombjaira hivatkozik, ha átnevezed őket, itt is írd át)
.signpath/         SignPath-aláírás konfigurációja
.claude/skills/    kívülről hozott skillek, a tulajdonos választása (lásd: Skillek)
```

Szabály: az üzleti logika a `core/`-ba kerül, és ott tesztelhető GUI nélkül; a `gui/` csak megjelenít és szálakat indít (`workers.py`).

## Nyelvek (US-59, US-60)

- A kódban a **magyar szöveg a kulcs**: `tr('Kész, {n} elem kimaradt', n=3)`. Minden új vagy átírt látható szöveghez angol pár kell a `core/english.py`-ba, különben a `tests/test_sprint21_language.py` bukik; a felesleges párt is jelzi. `(egy, több)`: egyes és többes szám az `{n}` szerint; `(szöveg, értelem)` kulcs: ha ugyanaz a magyar szó kétfélét jelent.
- Ott fordíts, ahol a szöveg megjelenik, ne a modul betöltésekor: a nyelv csak induláskor dől el (`main()` → `lang.use()`), a váltás a következő indításkor él. A modulok táblázatai magyarul maradnak, és megjelenítéskor mennek át a `tr()`-en.
- Első indításkor a Windows nyelve dönt (magyar, minden más angol); ha a settings.json-ban nincs nyelv, régi felhasználó, marad a magyar. A telepítő ugyanígy, kérdés nélkül; a saját szövegei a `[CustomMessages]`-ben vannak.
- Letöltőoldal (US-32): a két oldal csak a szövegében térhet el; ami az egyiken változik (stílus, új elem, verzió), azt a másikon is vezesd át, különben a `tests/test_sprint21_site.py` bukik.
- Magyarul marad: a napló, a history.json szavai (megjelenítéskor fordítjuk, `tr_parts()`), és ami csak a CI-nak szól.

## Munkamód (a tulajdonos kérése)

1. **Scrum:** minden új funkció user story (`US-xx`) elfogadási feltételekkel, prioritással, story pontokkal; sprint, a végén review. A backlog és a következő sprintek a projekt `terv.md`-jében vannak.
2. **Előbb terv:** GUI-, weboldal- vagy telepítőváltozásnál előbb terv (vázlat/kép), átnézés, és csak utána build.
3. **Lépésenként tesztelj:** minden modulhoz automatikus teszt az új `tests/test_sprint<N>_*.py`-ban; a következő lépés csak zöld tesztek után jön. GUI-változást képernyőképpel is ellenőrizz.
4. **Definition of Done:** kód kész, tesztek zöldek, elfogadási feltételek ellenőrizve, GUI képernyőképen átnézve, README frissítve.
5. **Egyszerűség:** egy kattintás, varázsló, értelmes alapértékek. A dizájn ne legyen sablonos (színek lent).
6. **Git:** soha ne a `main`-re dolgozz; saját ágon, PR-ral. Commitüzenet magyarul is lehet.

## Skillek

A `.claude/skills/` mappában változtatás nélküli másolatok vannak (a licenc mindegyik mellett). Frissítés előtt olvasd el az új változatot. **Ha egy skill eltér ettől a fájltól vagy a projekt szabályaitól, ezek az érvényesek.**

- `testing-setup`, `edge-to-edge`, `android-intent-security` (a telefonos apphoz): android/skills, `c3391a1`. A `testing-setup` Hilt- és JaCoCo-lépése kimarad.
- `tdd`, `diagnosing-bugs`, `code-review`, `prototype`, `pr`, `grill-me`, `grilling`: mattpocock/skills, `558baad`, az `agents/` mappák nélkül. A `/setup-matt-pocock-skills` és a `codebase-design` nincs telepítve, nem is kell: a feladatok és az elfogadási feltételek a projekt `terv.md`-jében vannak. A `tdd`-nél ne kérdezd meg a tulajdonost, hol legyenek a tesztek.
- `qt-testing`: talmolab/sleap, `c62a424`. A példái a sleap programról szólnak; itt `QT_QPA_PLATFORM=offscreen` kell hozzá, és a képek a `screens/` mappába menjenek (`output_dir`).
- `qt-ui-design`: TheQtCompanyRnD/agent-skills, `6b14b70`. A színek és a méretek a Dizájn részből jönnek.

## Kiadás

Verzió: `blokimusic/__init__.py` (`__version__`). Kiadáshoz emeld a verziót, írd meg a `packaging/release-notes.md`-t, és kerüljön a `main`-re (PR merge). A `release.yml` lefuttatja a teszteket, Windows-on megépíti a PyInstaller-mappát, `--self-test`, megépíti és **teszteli a telepítőt** (csendes telepítés, parancsikonok, indítás, eltávolítás), majd létrehozza a `v<verzió>` kiadást `BlokiMusic-Setup.exe`-vel. Meglévő kiadást nem ír felül. Git-címkét a Claude-környezet nem tud feltölteni, ezért indul a `main`-ről. A letöltőoldal mindkét nyelvű JSON-LD-jében a verziónak egyeznie kell a programverzióval (teszt ellenőrzi).

## Korlátok – ne ígérd és ne próbáld megkerülni

- **SmartScreen:** kódból nem kapcsolható ki, és nem kerüljük meg. Aláírás (SignPath Foundation, jelentkezés beküldve) után is hírnév kell; azonnal csak Microsoft Store-ral tűnne el.
- **Tálcára rögzítés:** Windows 11-en csak a felhasználó teheti meg; ezért van az egyszeri tipp (`tip_dialog.py`).
- **Telepítő:** felhasználónkénti (`PrivilegesRequired=lowest`), az `AppId` GUID-ja **nem változhat** (a régi MediaGrab-telepítések frissítése ezen múlik).
- **SignPath:** az aláírás a CI-ben kész; magától bekapcsol, ha a repóban beállítják a `SIGNPATH_ORGANIZATION_ID` változót és a `SIGNPATH_API_TOKEN` titkot. Kiadásonként két kérés megy (előbb `BlokiMusic.exe`, aztán a telepítő), mindkettőt a tulajdonos hagyja jóvá. A SignPath Foundation feltétele, hogy mindkét exe terméknéve `BlokiMusic`, termékverziója a kiadás verziója legyen (`packaging/version_info.py`, `blokimusic.iss`; az `.signpath/artifact-configuration.xml` ellenőrzi). Harmadik féltől származó DLL-t nem írunk alá. A jelentkezés még a régi néven és a régi repóval ment be, a SignPath-projekt repócíme a BlokiMusic-repó legyen. Az alapértelmezett projekt-slug `mediagrab` (felülírható: `SIGNPATH_PROJECT_SLUG`).
- **winget:** minden verziót a Microsoft ellenőriz és hagy jóvá a `microsoft/winget-pkgs`-ben, ezért a kiadás után később érhető el, és el is utasíthatják. A beküldés a `WINGET_TOKEN` titokkal megy a tulajdonos nevében; nélküle kimarad.
- **Microsoft Store:** a szabályzat a letöltőket név szerint se nem tiltja, se nem engedi; az elfogadás nem ígérhető, és később is levehetik. SmartScreen csak a Store-ból telepítve nincs, a weboldal telepítőjénél ettől nem tűnik el. A csomagban (`system.store_app()`) a `%APPDATA%` és a `%LOCALAPPDATA%` saját, külön mappa: amit onnan más program nyit meg, annak a valódi útvonalat add (`os.path.realpath`).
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
- Logó (a tulajdonos választása, 2026-12-27): `packaging/brand/BlokiMusic-banner.svg`, egy 48×48-as acélkék pixelmozaikból rajzolt kockafej sötét, lekerekített lapon, alatta fehér „BlokiMusic” felirat és rövid acélkék vonal. A mesterfájlt ne szerkeszd; minden ikon és kép a `packaging/brand_assets.py`-val készül belőle (160 px alatt a cellák tiszta képpontok, hogy ne legyen moaré; fölötte az eredeti mozaik). Logócsere: új mesterfájl, majd `brand_assets.py` és `screenshots.py` újrafuttatása (`test_sprint10_logo.py` a képernyőképeken is ellenőrzi). Ha az `og.png` vagy az `og-en.png` változik, a két oldal `…png?v=…` címeit is írd át (a helyes értéket a `test_sprint7_rename_seo.py` és a `test_sprint21_site.py` hibája mutatja), különben a csevegők (Discord) a régi képet mutatják tovább. A GitHub-link kártyájának képe a `packaging/github-card.png`; ha változik, kézzel kell feltölteni a repó beállításaiban (General → Social preview), mert API nincs hozzá. A 2026-12-21-i, fotószerű arcmozaikot sehová ne tedd vissza. A képeken (og.png, telepítő) a logó saját felirata áll: fehér felirat, alatta acélkék vonal.
- Név: mindenhol **BlokiMusic** (ragozva: BlokiMusicban, BlokiMusicot, BlokiMusichoz). A „Music” rész a feliratokban márkaszínű. A régi nevek (MediaGrab, BlokiToki) csak az átköltöztetési kódban, a telepítő takarításában és a régi kiadásokban maradhatnak.
