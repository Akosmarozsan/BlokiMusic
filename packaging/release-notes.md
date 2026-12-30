**Telepítés:** töltsd le a `BlokiMusic-Setup.exe` fájlt, nyisd meg, és kattints a Tovább gombokra. Rendszergazdai jog nem kell.

Ha a Windows azt írja, hogy „A Windows megvédte a számítógépet”, kattints a „További információ”, majd a „Futtatás mindenképp” gombra. A program még nem rendelkezik fizetős digitális aláírással.

Újdonságok a 2.10.0 verzióban:
- **Angolul is (now in English):** a program minden felirata, hibaüzenete, dátuma és száma angolul is megvan. A Beállítások → Nyelv listában válthatsz; a váltás a következő indításkor lép életbe, és a futó letöltések megmaradnak.
- **Magától jó nyelven indul:** új telepítésnél a program a Windows nyelvét követi, magyar Windowson magyar, minden máson angol. Ha eddig is használtad a BlokiMusicot, frissítés után magyar marad.
- **Kétnyelvű telepítő:** a telepítő is a Windows nyelvén szól, külön kérdés nélkül.
- **Angol letöltőoldal:** https://akosmarozsan.github.io/BlokiMusic/en/
- **Magyar „Igen” és „Másolás”:** a kérdések gombjai és a szövegmezők jobb gombos menüje eddig angolul jelent meg, mostantól ezek is a program nyelvén vannak.
- **Javítva:** az első indítás ablakában (és a Beállítások rendszerellenőrzésében) a hosszú FFmpeg-útvonal alul-felül levágódott.

A 2.9.2 verzió újdonságai (közel száz valódi link próbáján talált hibák javítása):
- **Videa:** újra letölthető. A borítókép szokatlan címe állította meg az egész letöltést; mostantól egy hibás vagy használhatatlan borító miatt sehol nem vész el a videó vagy a zene.
- **YouTube-csatorna linkje:** a csatorna videói jönnek fel, és egyenként kiválaszthatók. Eddig a videók helyett a csatorna lapjai (Videók, Élő, Shorts) álltak a listában.
- **Pontosabb cím és előadó:** az archive.org felvételeinél az igazi szerző kerül a fájlba, a közvetlenül belinkelt zenefájl megtartja a saját címkéit, a TikTok-videókból mentett hang pedig nem „original sound” nevet kap.
- **SoundCloud-előzetes:** egyes dalokból a SoundCloud csak kb. 30 másodpercet ad ki, a teljes dal előfizetéshez kötött. Ezt a program mostantól már letöltés előtt kiírja, a sorban pedig sárgával „Kész, de csak előzetes” áll.
- **Egyenletes haladás:** a százalék egyszer megy 0-tól 100-ig akkor is, ha az oldal külön adja a képet és a hangot. Eddig 100% után újraindult.
- **Megmarad a sor:** egyes listák (például Instagram, archive.org) letöltése közben leállhatott a letöltési sor mentése, ez javítva.
- **Két érthetőbb hibaüzenet** az „Ismeretlen hiba” helyett, ha az oldal nem engedi megnyitni a tartalmat, vagy nincs rajta mit letölteni.

A 2.9.1 verzió újdonságai:
- **Látszó pipa:** a bekapcsolt jelölőnégyzetekben mostantól pipa van, a Beállításokban, a dalok és a linkek listájában is. Eddig csak a négyzet színe változott.
- **Rendezettebb táblázatok:** a Sor, a Listák és az Előzmények oszlopainak neve pontosan az adatok fölött áll, a hosszabb formátum (például „MP4 · Legjobb · felirat”) is kifér, és a táblázatok felső sarka is lekerekített.
- **Kis ablak:** a legkisebb méretben sem lóg ki vagy csúszik egymásra semmi. Az Előzményekben ilyenkor a formátum és a méret akkor látszik, ha az egeret a cím fölé viszed, a Sorban pedig a sebesség helyett a hátralévő idő marad kint.
- **Négyzetes borító:** az adatlapon a teljes borító látszik, nem csak a közepe, és a videók képe mellől eltűnt a vékony fekete csík.
- **Javítva:** ha egy lejátszási lista után hibás linket illesztettél be, a lista beállításai ott maradtak a képernyőn.

A 2.9.0 verzió újdonságai:
- **Több link egyszerre:** ha több linket illesztesz be (például egy üzenetből vagy jegyzetből), a program azonnal kilistázza őket, és a „Letöltés (10)” gomb mindet a sorba teszi, ugyanazokkal a beállításokkal. Amelyik nem kell, abból kiveheted a pipát. Ha a vágólapon több link van, azokat is egyszerre ajánlja fel.
- **Csak az új dalok egy listából:** a program megjegyzi, mi van már meg egy lejátszási listából. Ha újra beilleszted a linkjét, csak az újak vannak kipipálva, a többi mellett ott áll, hogy „már megvan”.
- **Új „Listák” oldal:** itt látszik minden letöltött lejátszási lista. Az „Új dalok” gomb megnézi a listát, és csak azt tölti le, ami azóta került bele, ugyanabba a mappába. A „Mindegyik megnézése” az összes listát végignézi. Amit a 2.9.0 előtt töltöttél le, azt a program még nem ismeri: a listát egyszer újra le kell tölteni, elég belőle egyetlen dal.
- **Hiányos videó nem „kész”:** ha egy videó néhány darabját az oldal nem adja ki, a sorban sárgával „Kész, de hiányos” áll, és rámutatva látszik, mennyi hiányzik.
- **Javítás:** ha letöltés közben pár másodpercre megszakadt az internet, egyes videókból észrevétlenül kimaradhatott egy részlet. Most a program ilyenkor vár, és újra kéri a hiányzó darabot. Az is javítva, hogy egy visszautasított darab után a folytatott fájl megsérülhetett.

A 2.8.1 verzió újdonságai:
- **Új logó:** a BlokiMusic logója mostantól egy acélkék pixelekből rajzolt kockafej. Ez látszik a programban, a tálcán, a Start menüben, az asztali parancsikonon, a telepítőben és a letöltőoldalon is. Minden más változatlan.

A 2.8.0 verzió újdonságai:
- **Gyors letöltés pendrive-ra, külső és hálózati meghajtóra:** ha a letöltési mappa lassabb meghajtón van, a program a gép gyorsabb meghajtóján készíti el a fájlt, és csak a készet másolja át. A sorban ilyenkor a „Másolás a mappába” felirat látszik. Beállítani nem kell semmit.
- **Ha közben betelik vagy kihúzod a meghajtót,** a kész fájl nem vész el: a Letöltések mappába kerül, és a program megírja, hová.
- **Több letöltés egyszerre, amíg gyorsabb:** ha sok letöltés vár, a program magától többet is indít a beállított számnál (legfeljebb 16-ot, a YouTube-ról a Spotify-linkekkel együtt 8-at), de csak akkor marad így, ha attól összesen gyorsabb. Ha egy oldal nem bírja, visszavesz, és az emiatt megszakadt letöltéseket magától újraindítja. A Beállításokban kikapcsolható.
- **Ha a YouTube robotnak nézi a programot,** 10 percig csak egy letöltés megy onnan, a többi oldal nem lassul.
- **Kevesebb lemezírás:** a címkék, a fejezetek és a borító egyszerre kerülnek a videóba, ezért egy régi merevlemezen is hamarabb kész.

A 2.7.0 verzió újdonságai:
- **A letöltési sor megmarad:** letöltés közben is nyugodtan bezárhatod a programot, kilépéskor nem kérdez semmit. A következő indításkor egy sáv szól, hogy hány letöltés maradt félbe, és a „Folytatás” gombbal onnan mennek tovább, ahol abbamaradtak. A „Később” gombbal szüneteltetve maradnak a Sor oldalon. Magától semmi nem indul el.
- **Áramszünet vagy Windows-újraindítás után is megvan a sor.** Ilyenkor a félkész fájl elölről indul, de a lejátszási listák már kész dalai megmaradnak.
- **Újraindítás motorfrissítés után:** a futó letöltések ekkor sem vesznek el, az újraindított program felajánlja a folytatásukat.
- **Két ablak:** ha a BlokiMusicot kétszer indítod el, a sort az elsőként indított ablak őrzi meg. A második ablak kilépéskor továbbra is rákérdez a futó letöltésekre.
- **Javítva, előzmények két ablaknál:** mindkét ablak letöltései megmaradnak az Előzményekben. Eddig az egyik ablak felülírhatta a másik bejegyzéseit.
- A be nem fejezett letöltések listája csak a gépeden, a beállítások mellett tárolódik.

A 2.6.0 verzió újdonságai:
- **Spotify-linkek:** dal, album, lejátszási lista és előadó linkje is beilleszthető, Spotify-bejelentkezés nélkül. A hang nem a Spotifyról jön: a program a Spotify nyilvános oldaláról csak a dalok adatait olvassa ki, és a megegyező felvételt keresi meg a YouTube-on. Ezt a letöltés előtt ki is írja.
- **Csak a biztosan egyező felvétel:** a címnek, az előadónak és a hossznak is egyeznie kell. Élő felvételt, remixet vagy karaokét csak akkor tölt le, ha a Spotifyon is az volt. Ha nincs biztos találat, nem tölt le mást helyette, hanem megmondja, melyik dal maradt ki.
- **Pontos zenei adatok:** a fájlba a Spotify címe, előadói, albuma, éve, sorszáma és borítója kerül. A megtalált felvételt letöltés előtt meg is nyithatod a YouTube-on.
- **Hosszú Spotify-listák:** belépés nélkül a Spotify egy listából legfeljebb 100 dalt mutat meg. A program kiírja, hány dal marad ki.
- **Javítva, kis ablak:** a legkisebb ablakméretben a zenei beállítások jelölőnégyzetei nem lógnak ki, hanem két sorba kerülnek.

A 2.5.0 verzió újdonságai:
- **Kitöltött zenei adatok:** elemzés után a cím, az előadó, az album, az év és a többi mezőben már az áll, ami a fájlba kerül. Letöltés előtt bármelyiket átírhatod vagy kiürítheted. Teljes lejátszási listánál a cím, az előadó és a sorszám számonként töltődik ki.
- **Tiszta cím és előadó:** a „| Official Video”-féle toldalék és az előadó neve nem marad a címben. Az élő, remix és akusztikus jelölés megmarad.
- **Valódi bitráta:** a formátum alatt látod, milyen a forrás hangja, a sor és az előzmények pedig a kész fájl valódi bitrátáját mutatják. Gyengébb forrásból a 320 kbps sem szól jobban, ezt a program most megmondja.
- **Borító fekete csíkok nélkül:** a régi, 4:3-as képkeretbe tett videók borítójáról lekerülnek a fekete sávok.
- **Kisebb FLAC:** veszteséges forrásból (ilyen a YouTube és a SoundCloud) 16 bites FLAC készül. Eddig 24 bites volt, ami nagyobb fájl, de nem szól jobban.
- **SoundCloud-lista:** a dalok választójában a címek állnak, nem számok.
- **Visszavonható törlés:** az előzmények törlése után a „Visszavonás” gomb visszahozza a listát, amíg az oldalon maradsz. A letöltött fájlokhoz a törlés sem nyúl.
- **Keresés ékezet nélkül:** az előzményekben az „eloado” az „Előadó”-t is megtalálja.
- **Görgetés:** az egér görgője az oldalt mozgatja, és nem írja át véletlenül a számokat és a listák értékét.
- **Az új letöltés látszik:** hosszú sorban a lista magától az új letöltéshez gördül.
- **Javítva, OPUS és OGG:** mono vagy régi felvételből 320 kbps-nál hibával megállt a letöltés.
- **Javítva, hibás adatok:** a feltöltő e-mail-címe nem kerül az előadó helyére, egy oldal egyetlen száma nem kap „(1)”-et a címe végére, és az ismeretlen kodekű videóra nem írja a program, hogy „Csak hang”.

A 2.4.0 verzió újdonságai:
- **Letöltőmotor frissítése egy gombbal:** ha egy oldal hirtelen nem működik, a Beállítások → Motor frissítése gomb letölti a legújabb yt-dlp-t, a telepített programban is. A program előbb ellenőrzi és kipróbálja az új motort, az „Újraindítás most” gomb után pedig már azt használja. Ha az új motor mégsem indul el, a program a beépítettel működik tovább, és ezt megírja.
- **Érthető hibaüzenetek:** minden hiba magyar mondattal jelenik meg, és a valódi okot mutatja. Mellette a „Részletek” gomb az eredeti hibaszöveget is megmutatja, onnan ki is másolható.
- **Napló:** a program a letöltések lépéseit és hibáit egy legfeljebb 1 MB-os fájlba írja, ezt a Beállításokból nyithatod meg. Jelszó és linkben lévő kulcs nem kerül bele, és a program nem küldi el sehova.
- **Tényleg az a formátum, amit választottál:** az MP4 H.264-es képpel és AAC-hanggal készül, ha a videó a kért méretben megvan így. Ha nincs (YouTube-on ilyen az 1440p és a 4K), a program letöltés előtt szól, és egy pipával kérheted az átkódolást; ez hosszú videónál sokáig tart. Lejátszási listánál nem szól előre.
- **Max. 30 fps:** a videó a kért méretben marad, és csak a képkockák száma csökken. Eddig 720p helyett 480p lett belőle, ha a 720p csak 60 fps-sel volt meg.
- **Álló videók (Shorts, TikTok):** az „1080p” most tényleg 1080×1920. Eddig 480×854 lett belőle.
- **Internet Archive:** a videói videóként jelennek meg, a minőséglista pedig a valóban létező méreteket mutatja.
- **Javítva, kilépés:** a program bezáráskor ritkán összeomlott, vagy a háttérben futva maradt, ha közben még dolgozott valamin.
- **Javítva, FFmpeg telepítése:** a „Mégse” a letöltés után, a kicsomagolás és a próba közben is leállítja a telepítést.

A 2.3.0 verzió újdonságai:
- **Több elem egyszerre egy listából:** egy lejátszási lista alapból 8 elemet tölt egymás mellett (eddig 3-at). A Beállításokban az új „Egy listából egyszerre” mezővel 1 és 8 között átállítható. Ha korábban a 3 helyett más számot választottál, a listáknál is az marad érvényben.
- **Gyorsabb kezdés YouTube-nál:** egy videó adatai hamarabb megjelennek, mert a program előbb a gyorsabb lekérdezéssel próbálkozik. Magától a teljes lekérdezésre vált, ha az nem ismeri a videót, vagy a YouTube közben visszautasítja a letöltést. A böngésző sütijeivel beállított letöltések a régi úton mennek.
- **Kevesebb kimaradt elem:** ha egy listából valami azért nem jön le, mert az oldal épp túlterhelt, a program a lista végén egyesével újra megpróbálja.
- **Gyorsabb nagy fájlok:** egy YouTube-videó alapból 8 kapcsolaton töltődik (eddig 4-en). Ha a Beállításokban más számot választottál, az marad.
- **Javítva, szünet utáni hibás fájl:** egy videó megsérülhetett, ha röviddel egymás után kétszer szüneteltetted, vagy ha a YouTube-letöltés a szünet után más számú kapcsolaton folytatódott. Néhány oldal darabokban érkező videójánál egyetlen szünet is elég volt hozzá. Ez a 2.2.0-ban is előfordulhatott.
- **Nincs hiányos YouTube-videó:** ha a YouTube egy videó néhány darabját visszautasítja, a program nem hagyja ki őket szó nélkül, hanem újra megpróbálja, és ha úgy sem megy, hibát jelez.
- **Pontos százalék:** a több kapcsolaton érkező YouTube-fájloknál a sor eddig jóval kevesebbet mutatott a valóságnál, és szünet után visszaugrott. Mostantól a fájl valódi méretéből számol.
- **Külön számlálók a sorban:** lejátszási listánál új „Elemek” oszlop mutatja, hány elem van kész, és hány töltődik éppen most (például „4 / 12 kész”, „6 töltődik most”). A várakozó lista már kezdés előtt kiírja, hány eleme van, a kész lista pedig azt, ha valami kimaradt.
- A hosszú címek a sorban „…” jellel végződnek, nem félbevágva.

A 2.2.0 verzió újdonságai:
- **Gyorsabb lejátszási listák:** egy listából több szám töltődik egyszerre, annyi, ahány szabad hely van a sorban. A sorszámok, az album és a mappa ugyanolyan, mint eddig. Ha egy szám nem érhető el, a többi attól még megérkezik, és a sor megmutatja, mi maradt ki.
- **Gyorsabb egyedi letöltések:** a program nem elemzi kétszer ugyanazt a linket, a YouTube-fájlok pedig több kapcsolaton, darabokban jönnek (Beállítások → Párhuzamos darabok; ha egy oldal emiatt hibát ad, állítsd 1-re).
- **Szünet és folytatás:** minden letöltés mellett „Szünet” gomb van, a sor tetején pedig „Összes szüneteltetése”. A folytatás onnan indul, ahol a letöltés abbamaradt. A program bezárásáig működik; kilépéskor a félkész letöltések törlődnek.
- **Állítható sorrend:** a várakozó letöltéseket a sor elején lévő pontoknál fogva húzhatod a helyükre. Jobb gombbal és a nyílbillentyűkkel is megy.
- Egyszerre legfeljebb 8 letöltés futhat (eddig 5), az alapérték 3 maradt.
- A „Mégse” a már futó átalakítást is azonnal leállítja (eddig végigvárta).
- Átmeneti hiba után az automatikus újrapróbálás nem kezdi elölről a fájlt, hanem folytatja.
- **Az eredeti hang:** a program mostantól nem a hangerő-kiegyenlített (DRC) vagy szinkronizált YouTube-hangsávot tölti le, ha annak kicsit nagyobb a bitrátája, hanem az eredetit.

A 2.1.1 verzió újdonságai (javítások a windowsos próba után):
- **Nem marad ki semmi csendben:** ha a mappában már van ugyanilyen nevű fájl, az új mellé kerül „Cím (2)” néven, a régi megmarad. Ugyanez igaz a feliratfájlokra és a borítóképre.
- **Bandcamp:** a letöltőmotor most böngészőként is tud kapcsolódni, ezért a Bandcamp számai és albumai is letölthetők.
- **YouTube:** a telepítő hozza a deno nevű JavaScript-futtatót, amire a yt-dlp-nek a YouTube-hoz szüksége van. Vele több formátum érhető el, és ritkább a hiba. A deno nem csatlakozik az internetre, és nem fér hozzá a fájljaidhoz.
- **MOV:** VP9 vagy AV1 kódolású videóból is elkészül a MOV, a kért felbontásban és borítóval. Ha a videó abban a méretben csak VP9-ben vagy AV1-ben van meg (YouTube-on ilyen a 4K), a program H.264-re kódolja át; ez hosszabb videónál sokáig tarthat. Ha egy átalakítás mégsem sikerül, a letöltött eredeti fájl a mappában marad, és az üzenet megmondja a nevét.
- **Újrapróbálás és „Újra” gomb:** átmeneti hibánál (például 403) a program egyszer magától újrapróbálja a letöltést, a sorban ilyenkor „Újrapróbálás…” látszik. A hibás vagy megszakított letöltés mellett „Újra” gomb van, ugyanazokkal a beállításokkal indítja újra.
- A sor második sorában elöl áll az állapot (Várakozik, Megszakítva, Kész), így szűk ablakban is látszik.
- Lejátszási lista letöltése után nem marad a mappában a lista borítóképe (`00 - <lista neve>.jpg`).
- A 403-as hibaüzenet már nem javasolja a motor frissítését.

A 2.1.0 verzió újdonságai:
- **Feliratok nyelv szerint:** az adatlapon látszik, milyen nyelvű feliratok vannak; a magyar és az angol elöl áll, és ezek vannak előre kipipálva. A feliratot kérheted külön `.srt` fájlként a videó mellé, a videóba ágyazva, vagy mindkét módon. A program megjegyzi, mit választottál.
- **Link a vágólapról:** ha kimásolsz egy videó- vagy zenelinket, és a BlokiMusicra váltasz, a program felajánlja. Egy kattintással beilleszti és elemzi; magától semmit nem tölt le, és ugyanazt a linket nem ajánlja fel kétszer.
- **Frissítés-értesítés:** ha új BlokiMusic jelenik meg, a program tetején egy sáv szól róla, a Letöltés gomb pedig a böngészőben letölti az új telepítőt. Naponta legfeljebb egyszer néz utána a GitHubon.
- A vágólap-ajánlat és a frissítés-értesítés is kikapcsolható: Beállítások → Értesítések és vágólap.
- WEBM-videóba is bekerül a felirat (eddig ott csendben elmaradt).

A 2.0.2 verzió újdonságai:
- **Új logó:** a BlokiMusic új arca egy acélkék pixelmozaik. Ezt látod a tálcán, a Start menüben, az asztali parancsikonon, a program oldalsávjában, a telepítőben és a letöltőoldalon is.
- Az ikon minden méretben éles: kicsiben a mozaik kockái tiszta képpontok, nagyban az eredeti mozaik látszik.
- A telepítő képei 100 és 250% közötti kijelzőskálázáson is élesek, nem nyúlnak el.

A 2.0.1 verzió újdonságai:
- Ha a program korábbi, 1.2.1-es verziójáról frissítesz, és nem állítottál be saját letöltési mappát, az új letöltések mostantól a `Letöltések\BlokiMusic` mappába kerülnek. A korábban letöltött fájlok a helyükön maradnak, a saját mappád pedig nem változik.
- A frissítést a régi 1.2.1-es verzióról minden kiadás előtt automatikus teszt ellenőrzi Windowson: parancsikonok, programmappa, beállítások, előzmények és eltávolítás.

A 2.0.0 verzió újdonságai:
- A program új neve: **BlokiMusic**, új ikonnal
- Új szín: acélkék (#80A2BC) a programban, a telepítőben és a letöltőoldalon
- Új téma: **OLED fekete** (valódi fekete háttér). A Beállításokban a Sötét, Világos és OLED fekete téma közül választhatsz, és azonnal átvált
- Lejátszási listából egyenként kipipálhatod, mely dalok töltődjenek le
- Frissítéskor a beállítások, az előzmények és a letöltött FFmpeg automatikusan átkerülnek az új mappába, a régi parancsikonok és programmappa eltűnnek

[Code signing policy](https://github.com/Akosmarozsan/BlokiMusic#code-signing-policy): Free code signing provided by SignPath.io, certificate by SignPath Foundation.
