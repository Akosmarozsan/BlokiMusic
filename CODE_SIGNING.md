# Kódaláírási szabályzat (Code signing policy)

A BlokiMusic Windows-telepítőjét (`BlokiMusic-Setup.exe`) a GitHub Actions építi ebből a nyilvános
repóból (`.github/workflows/release.yml`), GitHub által üzemeltetett gépen. Aláírás csak e
folyamat végén, az összes teszt sikeres lefutása után történik.

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).
*(Ez a sor a SignPath Foundation programba való felvétel után érvényes; addig a kiadások aláíratlanok.)*

## Szerepek

| Szerep | Ki |
| --- | --- |
| Szerző, karbantartó, jóváhagyó | [Akosmarozsan](https://github.com/Akosmarozsan) |
| Közreműködő | Bárki, pull requesten keresztül; a `main` ágra csak a karbantartó tölthet fel |

## Mit írunk alá

| Fájl | Mi ez |
| --- | --- |
| `BlokiMusic.exe` | a program; aláírva kerül a telepítőbe |
| `BlokiMusic-Setup.exe` | a telepítő, ezt töltik le a felhasználók |

Mindkettő tulajdonságaiban a terméknév `BlokiMusic`, a termékverzió a kiadás verziója
(`blokimusic/__init__.py`); a SignPath aláírás előtt ezt ellenőrzi (`.signpath/artifact-configuration.xml`).
A tanúsítvány a SignPath Foundation nevére szól, ezért a Windows kiadóként „SignPath Foundation”-t ír.

## Szabályok

- Csak a fenti munkafolyamat által, ebből a repóból épített fájl kerül aláírásra.
- Minden aláírási kérést a karbantartó hagy jóvá a SignPath felületén (kiadásonként kettőt: a programot és a telepítőt).
- A karbantartó GitHub- és SignPath-fiókján kétlépcsős azonosítás (MFA) van bekapcsolva.
- Harmadik féltől származó fájlokat (a programmappában lévő Python- és Qt-könyvtárakat, a program
  mellé tett `deno\deno.exe`-t, az első indításkor letöltött FFmpeg-et, a később frissített
  yt-dlp-t) nem írunk alá a projekt nevében.

## Adatvédelem

A program nem gyűjt és nem küld személyes adatot vagy használati statisztikát, a fejlesztőnek sem.
Hálózatot a felhasználó által megadott linkek letöltéséhez (a megadott oldal), az FFmpeg letöltéséhez és
ellenőrzéséhez (GitHub), a motorfrissítéshez (PyPI), valamint a frissítés-értesítéshez (GitHub) használ. A motort
csak a „Motor frissítése” gombra frissíti: ekkor a `pypi.org`-ról lekéri a yt-dlp legújabb verziószámát, és
a `files.pythonhosted.org`-ról letölti a yt-dlp-t és a yt-dlp-ejs-t; más adatot nem küld.
A frissítés-értesítéshez naponta legfeljebb egyszer lekéri a GitHub Releases API-tól
(`api.github.com/repos/Akosmarozsan/BlokiMusic/releases/latest`) a legújabb verziószámot. Ez a kérés
csak a program verzióját tartalmazza (`User-Agent: BlokiMusic/<verzió>`); a GitHub a szokásos
kapcsolatadatokat, például az IP-címet látja. Kikapcsolható: Beállítások → Értesítések és vágólap.
A vágólapot a program csak helyben nézi meg (link-ajánlat), a tartalma nem hagyja el a gépet.
A be nem fejezett letöltések listáját (link, cím, beállítások) csak a gépen, a beállítások mellett tárolja.
A napló (`naplo.txt` a program beállításai mellett) csak a gépen van, a program nem küldi el.
A YouTube-hoz használt deno JavaScript-futtatót a yt-dlp engedélyek nélkül indítja: nem csatlakozhat
az internetre, és nem fér hozzá a fájlokhoz.

## Bekapcsolás (a karbantartó teendői, a SignPath elfogadása után)

1. A SignPath-projekt adatai ennek a repónak a címére mutassanak: `https://github.com/Akosmarozsan/BlokiMusic`.
2. A SignPath GitHub App legyen telepítve erre a repóra.
3. A SignPath-projekt alapértelmezett artifact configurationje: a `.signpath/artifact-configuration.xml` tartalma.
4. GitHub → Settings → Secrets and variables → Actions:
   - **Variables:** `SIGNPATH_ORGANIZATION_ID` (a SignPath-szervezet azonosítója); ha a SignPath-projekt
     vagy a signing policy slugja más, `SIGNPATH_PROJECT_SLUG`, illetve `SIGNPATH_POLICY_SLUG`.
   - **Secrets:** `SIGNPATH_API_TOKEN` (a SignPath CI-felhasználójának API-tokenje).
5. Új kiadás (verzióemelés a `main`-en): a CI két aláírási kérést küld, mindkettőt jóvá kell hagyni a
   SignPath felületén. Kérésenként legfeljebb 60 percet vár; ha lejár, a futás a GitHub Actions
   oldalán újraindítható (Re-run jobs). A már meglévő kiadásokat a CI nem írja felül, ezért az első
   aláírt telepítő a következő verzióval jön.
