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

## Szabályok

- Csak a fenti munkafolyamat által, ebből a repóból épített fájl kerül aláírásra.
- Minden aláírási kérést a karbantartó hagy jóvá a SignPath felületén.
- A karbantartó GitHub- és SignPath-fiókján kétlépcsős azonosítás (MFA) van bekapcsolva.
- Harmadik féltől származó fájlokat (pl. az első indításkor letöltött FFmpeg) nem írunk alá a projekt nevében.

## Adatvédelem

A program nem küld adatot a fejlesztőnek. Hálózatot csak a felhasználó által megadott linkek
letöltéséhez, illetve az FFmpeg letöltéséhez és ellenőrzéséhez (GitHub) használ.
