<div align="center">

<img src="blokimusic/assets/icon.png" alt="BlokiMusic logó" width="128">

# BlokiMusic

**Ingyenes, nyílt forrású videó- és zeneletöltő Windowsra – YouTube, SoundCloud, Vimeo és 1000+ oldal, MP3 borítóval és előadóval.**

*Free, open-source video & music downloader for Windows (yt-dlp GUI): YouTube, SoundCloud, Vimeo and 1000+ sites, MP3 with album art and artist tags. The program and its installer speak English and Hungarian: [download page in English](https://akosmarozsan.github.io/BlokiMusic/en/).*

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/GUI-PySide6%20%28Qt%29-41CD52?logo=qt&logoColor=white)
![yt-dlp](https://img.shields.io/badge/motor-yt--dlp-FF0000)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-80A2BC)
[![Tesztek](https://github.com/Akosmarozsan/BlokiMusic/actions/workflows/tests.yml/badge.svg)](https://github.com/Akosmarozsan/BlokiMusic/actions/workflows/tests.yml)
![Licenc](https://img.shields.io/badge/licenc-MIT-0D1620)

**[Letöltés Windowsra](https://github.com/Akosmarozsan/BlokiMusic/releases/latest/download/BlokiMusic-Setup.exe)** · [Letöltőoldal](https://akosmarozsan.github.io/BlokiMusic/) · [Hibabejelentés](https://github.com/Akosmarozsan/BlokiMusic/issues/new?template=hibabejelentes.yml)

<img src="docs/screenshots/letoltes-video.png" alt="BlokiMusic – letöltés videó módban" width="860">

</div>

---

## Tartalom

- [Funkciók](#funkciók)
- [Képernyők](#képernyők)
- [Témák: sötét, világos, OLED fekete](#témák-sötét-világos-oled-fekete)
- [Telepítés](#telepítés)
- [Beállító varázsló és FFmpeg](#beállító-varázsló-és-ffmpeg)
- [Kiadás és Windows-telepítő](#kiadás-és-windows-telepítő)
- [Fejlesztés és tesztek](#fejlesztés-és-tesztek)
- [Licenc](#licenc)
- [Code signing policy](#code-signing-policy)
- [Jogi megjegyzés](#jogi-megjegyzés)

## Funkciók

| | |
| --- | --- |
| 🌐 **Sok forrás** | Több mint 1000 oldal a [yt-dlp](https://github.com/yt-dlp/yt-dlp) motorral: YouTube, SoundCloud, Vimeo, TikTok, Bandcamp, X, Facebook, Twitch… A motor böngészőként is tud kapcsolódni (curl_cffi), a YouTube-hoz pedig a telepítő hozza a [deno](https://deno.com) JavaScript-futtatót |
| 🎧 **Spotify-linkek** | Dal, album, lejátszási lista és előadó linkje is beilleszthető, belépés nélkül. **A hang nem a Spotifyról jön:** a program a Spotify nyilvános oldaláról csak a dalok adatait olvassa ki (cím, előadó, album, borító), és minden dalhoz a teljesen megegyező felvételt keresi meg a YouTube-on, a cím, az előadó és a hossz alapján. Ha nincs ilyen, nem tölt le helyette mást, hanem megmondja. A megtalált felvétel letöltés előtt megnyitható. Hosszú listából a Spotify csak az első dalokat mutatja meg; a program kiírja, hány marad ki |
| 🎬 **Videó** | MP4 (H.264 képpel, ahol a választott méretben van ilyen; ha nincs, a program letöltés előtt szól, és kérésre átkódolja; a hang mindig AAC), MKV, WEBM, MOV (VP9/AV1 forrásból is, H.264-re kódolva), AVI · felbontás: Legjobb, 4K, 1440p, 1080p, 720p, 480p, 360p (a lista csak a létezőket mutatja, a valódi méretükkel) · „max. 30 fps”: a méret marad, a képkockaszám csökken · borító beágyazása |
| 💬 **Feliratok** | Az adatlapon látszik, milyen nyelvű feliratok vannak (a magyar és az angol elöl, angol programban az angol); nyelvenként kipipálhatók. Külön `.srt` fájlként a videó mellé (`Cím.hu.srt`), a videóba ágyazva (MP4, MKV, MOV, WEBM) vagy mindkettő; a választás megmarad |
| 🎵 **Zene** | MP3, M4A, FLAC, OPUS, OGG, WAV · 320 / 256 / 192 / 128 kbps. A program kiírja, milyen a forrás hangja, a sor és az előzmények pedig a kész fájl valódi bitrátáját mutatja, így nem ígér többet a forrásnál |
| 🏷️ **Metaadat** | Cím, előadó, album, albumelőadó, év, műfaj, sorszám, forrás-URL és beágyazott borító (négyzetesre vágva, fekete csíkok nélkül, igény szerint JPG-ként is). Elemzés után a mezőkben már az áll, ami a fájlba kerül, tiszta címmel (a „| Official Video”-féle toldalék és az előadó neve nélkül); letöltés előtt bármelyik átírható vagy kiüríthető. A közvetlenül belinkelt zenefájl a saját címkéit tartja meg |
| 🔗 **Több link egyszerre** | Tetszőleges szövegből beillesztve a program kilistázza a linkeket, és egy kattintással mindet a sorba teszi, közös beállításokkal. Amelyik nem kell, abból kivehető a pipa |
| 📃 **Lejátszási listák** | Elemszám kiírása, a dalok egyenként kipipálhatók (keresés, Mind / Egyik sem), saját mappa, `01 - …` sorszámozás, a lista neve lesz az album. YouTube-csatorna linkjéből a csatorna videói jönnek |
| 🆕 **Csak az új dalok** | A program megjegyzi, mit töltöttél már le egy lejátszási listából: ha újra beilleszted, csak az újak vannak kipipálva. A „Listák” oldalon egy gombbal letölthető, ami azóta került egy listába, vagy az összes lista egyszerre is megnézhető. Amit a 2.9.0-s verzió előtt töltöttél le, azt még nem ismeri |
| ⚡ **Gyors sor** | Egyszerre 1–8 letöltés, egy lejátszási listából pedig alapból 8 elem egymás mellett (mindkettő állítható). Ha attól gyorsabb, a program magától többet is indít (legfeljebb 16-ot, a YouTube-ról a Spotify-linkekkel együtt 8-at), és visszavesz, ha egy oldal nem bírja; ez a Beállításokban kikapcsolható. A sor külön mutatja, hány elem van kész, és hány töltődik éppen. Ami a listából elsőre nem jött le, azt a végén újra megpróbálja. Egy fájl több kapcsolaton, darabokban töltődik (YouTube, HLS, DASH) |
| 💾 **Lassú meghajtóra is gyorsan** | Ha a letöltési mappa pendrive-on, külső merevlemezen vagy hálózaton van, a program a gép gyorsabb meghajtóján dolgozik, és csak a kész fájlt másolja át. Ha közben betelik vagy kihúzod a meghajtót, a kész fájl megmarad a Letöltések mappában. Egyetlen meghajtón is kevesebbszer írja ki a videókat |
| ⏯️ **Szünet és sorrend** | Minden letöltés szüneteltethető és onnan folytatható, ahol abbamaradt (egyenként vagy mind egyszerre). A várakozók sorrendje húzással, jobb gombbal vagy a nyilakkal állítható |
| 💾 **A sor megmarad** | Bezárhatod a programot letöltés közben is: a következő indításkor egy kattintással onnan folytatja, ahol abbamaradt. Áramszünet vagy Windows-újraindítás után is megvan a sor; ilyenkor a félkész fájl elölről indul, a lista kész dalai megmaradnak |
| 🛡️ **Stabilitás** | 10 újrapróbálkozás, átmeneti hibánál (pl. 403) egy automatikus újraindítás, „Újra” gomb a hibás vagy megszakított letöltésnél, megszakítás után nem marad félkész fájl; ha egy videó darabjait az oldal nem adja ki, a sorban „Kész, de hiányos” áll, nem egyszerűen „Kész”; ha a SoundCloud egy dalból csak előzetest ad ki, az már letöltés előtt látszik, a sorban pedig „Kész, de csak előzetes” áll. Érthető hibaüzenetek a program nyelvén („Részletek” gombbal az eredeti szöveghez), napló a hibák kereséséhez, egy gombos motorfrissítés a telepített programban is |
| 📁 **Nem ír felül** | Ha a mappában már van ugyanilyen nevű fájl, az új mellé kerül `Cím (2).mp4` néven (a feliratfájlok és a borító is). Ha egy átalakítás nem sikerül, a letöltött eredeti megmarad |
| ✨ **Kényelem** | Ha kimásolsz egy videó- vagy zenelinket (vagy többet egyszerre), és a BlokiMusicra váltasz, a program felajánlja: egy kattintással beilleszti és elemzi (magától semmit nem tölt le). Ha új BlokiMusic jelenik meg, egy sáv szól róla, a Letöltés gomb a böngészőben letölti a telepítőt. Mindkettő kikapcsolható a Beállításokban |
| 🧰 **Beállító varázsló** | Első induláskor ellenőrzi a gépet, és egy kattintással letölti az FFmpeg-et (SHA-256 ellenőrzéssel) |
| 🌍 **Magyarul és angolul** | A telepítő és a program a Windows nyelvét követi: magyar Windowson magyar, minden máson angol. A **Beállítások → Nyelv** listában bármikor átváltható, a váltás a következő indításkor lép életbe. Aki korábban is használta, annál frissítés után magyar marad |
| ⚙️ **Beállítások** | Magyar vagy angol nyelv, sötét, világos és OLED fekete téma (azonnal vált), fájlnév-sablon, alapértelmezett formátumok, böngészős sütik korhatáros tartalomhoz |
| 🕘 **Előzmények** | A befejezett letöltések listája, kereséssel (ékezet nélkül is talál). Kis ablakban a formátum és a méret a cím fölé vitt egérre jelenik meg. A lista törlése egy kattintással visszavonható, a letöltött fájlokhoz nem nyúl |

## Képernyők

| Zene mód metaadatokkal | Letöltési sor |
| :---: | :---: |
| <img src="docs/screenshots/letoltes-zene.png" alt="Zene mód" width="420"> | <img src="docs/screenshots/sor.png" alt="Letöltési sor" width="420"> |

<p align="center"><img src="docs/screenshots/listak.png" alt="A letöltött lejátszási listák, „Új dalok” gombbal" width="640"><br><sub>Listák: egy gombbal csak az jön le, ami azóta került beléjük</sub></p>

<p align="center"><img src="docs/screenshots/beallito-varazslo.png" alt="Beállító varázsló" width="420"><br><sub>Beállító varázsló első induláskor</sub></p>

## Témák: sötét, világos, OLED fekete

A BlokiMusic színe az acélkék **#80A2BC** (RGB 128, 162, 188): ez a fő gomb, a kijelölés és az ikon színe mindhárom témában. A téma a **Beállítások → Téma** listában választható, és azonnal átvált, mentés nélkül is megmarad.

| Világos | OLED fekete |
| :---: | :---: |
| <img src="docs/screenshots/tema-vilagos.png" alt="Világos téma" width="420"> | <img src="docs/screenshots/tema-oled.png" alt="OLED fekete téma" width="420"> |

- **Sötét** (alapértelmezett): kékesszürke sötét háttér.
- **Világos**: világos háttér; a vékony vonalak és pipák a kék sötétebb árnyalatát (#4A7290) kapják, hogy fehéren is jól látsszanak.
- **OLED fekete**: valódi fekete (#000000) háttér. OLED-kijelzőn ezek a képpontok ki vannak kapcsolva, ez kíméli az akkumulátort, sötét szobában pedig kevésbé világít a képernyő. A kártyákat vékony keret választja el.

A letöltőoldalon ugyanez a három téma választható a jobb felső sarokban, mellette az oldal nyelve (magyar vagy angol).

## Telepítés

### Windows – a legegyszerűbb

**[⭳ BlokiMusic-Setup.exe letöltése](https://github.com/Akosmarozsan/BlokiMusic/releases/latest/download/BlokiMusic-Setup.exe)** – vagy a letöltőoldalon: **https://akosmarozsan.github.io/BlokiMusic/** ([angolul](https://akosmarozsan.github.io/BlokiMusic/en/))

Nyisd meg, és kattints a Tovább gombokra. A telepítő a Windows nyelvén szól (magyarul vagy angolul), rendszergazdai jog nem kell hozzá, asztali ikont is készít, és a Windows sötét vagy világos módját követi. Első indításkor a program a tálcára rögzítést is megmutatja.

> Ha a Windows azt írja: „A Windows megvédte a számítógépet”, kattints a **További információ**, majd a **Futtatás mindenképp** gombra. A program még nincs digitálisan aláírva; az ingyenes, nyílt forrású aláírás előkészítve: [CODE_SIGNING.md](CODE_SIGNING.md).

### Forrásból (Windows, macOS, Linux)

**Kell hozzá:** [Python 3.11+](https://www.python.org/downloads/). Az FFmpeg-et a program maga tölti le.

```bash
git clone https://github.com/Akosmarozsan/BlokiMusic.git
cd BlokiMusic
```

| Rendszer | Indítás |
| --- | --- |
| Windows | Dupla kattintás a `start_windows.bat`-ra (első indításkor telepíti a függőségeket) |
| macOS / Linux | `./start.sh` |
| Kézzel | `pip install -r requirements.txt`, majd `python -m blokimusic` |

## Beállító varázsló és FFmpeg

Első indításkor magától megnyílik. Később a **Beállítások → Rendszerellenőrzés** gombbal, vagy a figyelmeztető sáv **Telepítés most** gombjával hívható elő.

1. **Ellenőrzés:** letöltőmotor, FFmpeg és FFprobe (le is futtatja őket), a letöltési mappa írhatósága, internetkapcsolat.
2. **FFmpeg letöltése:** a yt-dlp [hivatalos buildje](https://github.com/yt-dlp/FFmpeg-Builds) a géphez illő változatban (Windows x64 / x86 / ARM64, Linux x64 / ARM64), haladásjelzővel. Megszakítható.
3. **Ellenőrzött telepítés:**
   - Az SHA-256 összeget a hivatalos listával veti össze; eltérés esetén nem telepít.
   - Csak a `bin` mappát csomagolja ki, kívülre semmit nem ír.
   - Telepítés előtt próbafuttatást végez.
   - Hiba után nem marad félkész fájl.
4. **Hova:** a felhasználói mappába (Windowson `%APPDATA%\BlokiMusic\ffmpeg\bin`), így rendszergazdai jog nem kell.

> macOS-re nincs hivatalos csomag, ott a varázsló a `brew install ffmpeg` parancsot mutatja.

### Deno (JavaScript-futtató a YouTube-hoz)

A yt-dlp a YouTube-hoz egy JavaScript-futtatót kér; nélküle kevesebb formátum érhető el, és több a hiba. A Windows-telepítő ezért a program mellé teszi a [deno](https://github.com/denoland/deno) rögzített verzióját (`deno\deno.exe`, MIT-licenc, a `deno\LICENSE.md` mellette). A build a hivatalos kiadást tölti le, és az SHA-256 összegét a `blokimusic/core/deno_setup.py`-ban rögzítettel veti össze (`packaging/get_deno.py`).

A yt-dlp a denót engedélyek nélkül futtatja: nem csatlakozhat az internetre, és nem fér hozzá a fájlokhoz, csak a YouTube lejátszójának feladványait oldja meg. Forrásból futtatva a program a PATH-on lévő denót használja, ha van (`deno --version` 2.3 vagy újabb).

### Motorfrissítés

A **Beállítások → Motor frissítése** gomb letölti a legújabb yt-dlp-t és a hozzá való yt-dlp-ejs-t a [PyPI](https://pypi.org/project/yt-dlp/)-ról (a yt-dlp hivatalos csomagtárából), a telepített programban is.

- Csak a gomb megnyomására indul; magától soha nem frissít.
- Az SHA-256 összeget a PyPI adatával veti össze, és ki is próbálja az új motort, mielőtt átváltana rá.
- Hova: a felhasználói mappába (Windowson `%APPDATA%\BlokiMusic\motor`), rendszergazdai jog nem kell. A következő indítástól ezt használja a program, ha újabb a beépítettnél; a letöltés után az **Újraindítás most** gomb egy kattintással újraindítja.
- Ha az új motor mégsem indul el, a program a beépítettel megy tovább, és ezt megírja.

### Napló

A program a letöltések lépéseit és hibáit a `%APPDATA%\BlokiMusic\naplo.txt` fájlba írja (legfeljebb 1 MB, az előző szakasz a `naplo-regi.txt`). A fájl a gépen marad, a program nem küldi el sehova. Jelszó, belépési kulcs és a letöltési linkek titkos része nem kerül bele. Megnyitás: **Beállítások → Napló megnyitása**, vagy egy hibánál a **Részletek** ablakából; ott az eredeti hibaüzenet is kimásolható. [Hibabejelentéshez](https://github.com/Akosmarozsan/BlokiMusic/issues/new?template=hibabejelentes.yml) érdemes csatolni; a bejelentés nyilvános, a naplóban pedig ott vannak a letöltött linkek és címek.

## Kiadás és Windows-telepítő

Egy `v*` címke (pl. `v2.0.0`) vagy egy main-ágra érkező push után a GitHub Actions előbb Linuxon lefuttatja a **teljes tesztcsomagot** (`tests.yml`, a GUI-teszteket offscreen Qt-vel). Csak ha ez zöld, egy Windows-gépen:

1. lefuttatja a gyors teszteket;
2. megépíti a `BlokiMusic.exe`-t (PyInstaller, terméknévvel és verzióval a fájl tulajdonságaiban), mellé teszi a denót, és lefuttatja az önellenőrzését (motor: curl_cffi, yt-dlp-ejs, deno), majd a motorfrissítést és a visszaállást is kipróbálja a kész programon (`packaging/test_motor.py`);
3. megépíti a `BlokiMusic-Setup.exe`-t (Inno Setup);
4. **teszteli a telepítőt**: csendes telepítés, eltávolítási bejegyzés, asztali és Start menü parancsikon a helyes céllal, a deno és licence a programmappában, a telepített program önellenőrzése, eltávolítás (a félkész letöltések munkamappájával együtt), majd ugyanez asztali ikon nélkül;
5. **teszteli a frissítést** a program korábbi nevén kiadott 1.2.1-es verziójáról (`packaging/test_upgrade.ps1`): a régi parancsikonok és programmappa eltűnnek, az újak BlokiMusic néven jönnek létre, a beállítások, az előzmények és a letöltött FFmpeg az első indításkor egyszer átkerülnek, eltávolítás után a beállítások megmaradnak;
6. csak ha minden sikeres, létrehozza a GitHub-kiadást a telepítővel;
7. az új kiadáshoz elkészíti a [winget](https://learn.microsoft.com/windows/package-manager/)-csomag leírását (`packaging/winget`), a Windows saját csomagkezelőjével telepíti, elindítja és eltávolítja a programot, majd beküldi az új verziót a winget [közös csomagtárába](https://github.com/microsoft/winget-pkgs) (`.github/workflows/winget.yml`). Ott a Microsoft ellenőrzi, és csak a jóváhagyása után telepíthető.

Ha a SignPath-aláírás be van kapcsolva ([CODE_SIGNING.md](CODE_SIGNING.md)), a program és a telepítő is aláírva kerül a kiadásba: a 2. lépés után a `BlokiMusic.exe`, a 4. után a telepítő megy aláírásra, mindkettőt a karbantartó hagyja jóvá a SignPath felületén.

A wingetbe küldéshez a repó **Settings → Secrets and variables → Actions** oldalán egy `WINGET_TOKEN` titok kell: „Tokens (classic)” típusú GitHub-kulcs, egyedül a `public_repo` joggal. Nélküle a próba lefut, a beküldés kimarad. Kiadás nélkül is indítható: **Actions → winget-csomag → Run workflow**.

Helyben: `packaging\build_windows.bat` (a telepítőhöz Inno Setup 6.6+ kell).

### Microsoft Store-csomag

A program még nincs a Microsoft Store-ban, de a csomagja (MSIX) már készíthető: **Actions → Microsoft Store-csomag → Run workflow** (`.github/workflows/store.yml`). A `packaging/store_package.py` a kész programból és a `packaging/store` leírásából állítja össze. Egy Windows-gép telepíti, a Start menüből elindítja, letölt vele, majd eltávolítja; egy másikon a Microsoft saját ellenőrzője (Windows App Certification Kit) nézi át. A csomagot a Store írja alá, beküldeni kézzel, a Partner Centerben kell.

A Store-ból telepített program nem keres új verziót a GitHubon, mert azt a Store frissíti. A beállításait a Windows külön mappában tartja, és a program eltávolításakor törli. Ha a gépen már ott vannak a telepítős változat beállításai, azokat használja tovább, és eltávolításkor azok megmaradnak.

## Fejlesztés és tesztek

```bash
pip install -r requirements.txt pytest
python -m pytest
```

A tesztek FFmpeg-gel készítenek mintavideókat és -zenéket, és helyi szerverről töltik le őket a valódi yt-dlp + FFmpeg lánccal. Az eredményt ffprobe-bal és mutagennel ellenőrzik. A GUI-teszt offscreen Qt-vel fut. Egy teszt ténylegesen letölti az FFmpeg-et a GitHubról; ez internet nélkül kihagyódik. A deno-tesztekhez (`BLOKIMUSIC_TEST_DENO=<a deno útvonala>`) a CI a rögzített linuxos denót tölti le (`python packaging/get_deno.py <mappa>`); nélküle kimaradnak. A letöltőoldal tesztjéhez `playwright` és Chrome kell, nélkülük kihagyódik.

A teljes csomag minden pushnál és pull requestnél lefut a GitHub Actionsben (`.github/workflows/tests.yml`, Ubuntu, `QT_QPA_PLATFORM=offscreen`). Linuxon a GUI-tesztekhez a `libegl1`, `libgl1`, `libxkbcommon0` és `libfontconfig1` csomag kell.

```
blokimusic/
├── core/        letöltés (engine, options, presets), metaadat (info, titles, tagger, cover, postprocess), valódi bitráta (quality),
│                sor (queue), a sor megőrzése (saved_queue), szünet és folytatás (job), párhuzamos lista (playlist),
│                darabolt letöltés (fragments), gyors YouTube-lekérdezés (youtube),
│                Spotify-link adatai (spotify), a dal keresése és azonosítása (songsearch, matching),
│                beállítások, rendszerellenőrzés (checks), FFmpeg-telepítő, deno (deno_setup)
└── gui/         főablak, oldalak, beállító varázsló, téma
tests/           sprintenkénti egység-, integrációs és GUI-tesztek
packaging/       Windows .exe build, telepítő, get_deno.py; brand_assets.py (ikonok, képek), screenshots.py (képernyőképek)
docs/            letöltőoldal és képernyőképek
```

Az ikonok és képek a logó mesterfájljából (`packaging/brand/BlokiMusic-banner.svg`) készülnek: `python packaging/brand_assets.py`. Kis méretben (160 képpont alatt) a mozaik kockái tiszta képpontok, nagyban az eredeti mozaik látszik. A képernyőképeket a valódi program készíti mintaadatokkal: `QT_QPA_PLATFORM=offscreen python packaging/screenshots.py`.

## Licenc

[MIT](LICENSE).

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

- Szerepek: szerző, ellenőrző és jóváhagyó: [Akosmarozsan](https://github.com/Akosmarozsan). Minden kiadás aláírását a jóváhagyó kézzel engedélyezi.
- Aláírt fájlok: `BlokiMusic.exe` (a program) és `BlokiMusic-Setup.exe` (a telepítő). A tanúsítvány a SignPath Foundation nevére szól, ezért a Windows kiadóként őket mutatja.
- Adatvédelem: a program nem gyűjt és nem küld személyes adatot vagy használati statisztikát. Hálózatot akkor használ, ha a felhasználó kéri (a megadott linkek letöltése, az FFmpeg letöltése a GitHubról, a „Motor frissítése” gombra a yt-dlp letöltése a PyPI-ról), valamint naponta legfeljebb egyszer lekéri a GitHubtól a legújabb BlokiMusic verziószámát; ez a kérés csak a program verzióját tartalmazza, és a Beállításokban kikapcsolható. A vágólap tartalma nem hagyja el a gépet. A be nem fejezett letöltések listája (link, cím, beállítások) csak a gépeden, a program beállításai mellett tárolódik, amíg el nem készülnek vagy meg nem szakítod őket. Részletek: [CODE_SIGNING.md](CODE_SIGNING.md#adatvédelem).
- Teljes szabályzat: [CODE_SIGNING.md](CODE_SIGNING.md).

## Jogi megjegyzés

Csak olyan tartalmat tölts le, amelyhez jogod van: saját anyagot, szabad licencűt, vagy amit a platform megenged. Egyes oldalak felhasználási feltételei tiltják a letöltést; ezért a felhasználó felel.

Ha egy oldal hirtelen nem működik, a **Beállítások → Motor frissítése** gomb letölti a legújabb yt-dlp-t; az újraindítás (**Újraindítás most**) után azt használja a program.
