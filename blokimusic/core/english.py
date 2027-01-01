"""The English pair of every Hungarian text the program shows (US-59); lang.tr() looks them up.

(one, more): the singular and the plural, decided by {n}. A (text, sense) key: the same Hungarian text means
something else there. The {places} are the same on both sides, and nothing here may stay unused.
"""
from __future__ import annotations

EN: dict[str | tuple[str, str], str | tuple[str, str]] = {
    # ---- checks.py, setup_dialog.py: the first start
    'Letöltőmotor': 'Download engine',
    'A yt-dlp nincs telepítve.': 'yt-dlp is not installed.',
    'Nem található – videó összefűzéshez és konvertáláshoz kell': 'Not found – needed to join and convert videos',
    'Nem található – az FFmpeg csomaggal együtt érkezik': 'Not found – it comes with the FFmpeg package',
    'Letöltési mappa': 'Download folder',
    '{path} – írható': '{path} – writable',
    '{path} – nem írható. Válassz másik mappát a Beállításokban.': '{path} – not writable. Choose another folder in Settings.',
    'Internetkapcsolat': 'Internet connection',
    'GitHub elérhető': 'GitHub is reachable',
    'A GitHub nem érhető el – az FFmpeg letöltéséhez internet kell.': 'GitHub cannot be reached – downloading FFmpeg needs the internet.',
    'BlokiMusic – Első beállítás': 'BlokiMusic – First-time setup',
    'Üdv a BlokiMusicban!': 'Welcome to BlokiMusic!',
    'Mielőtt elkezded, ellenőrizzük, hogy minden készen áll-e.': 'Before you start, let’s check that everything is ready.',
    '1 · Ellenőrzés': '1 · Check',
    '3 · Kész': '3 · Done',
    'Ellenőrzés folyamatban…': 'Checking…',
    'Letöltsük az FFmpeg-et?': 'Download FFmpeg?',
    'A yt-dlp hivatalos buildje ({asset}). SHA-256-tal ellenőrizzük, és a saját felhasználói mappádba telepítjük – '
    'rendszergazdai jog nem kell.':
        'yt-dlp’s official build ({asset}). It is checked with SHA-256 and installed in your own user folder – no '
        'administrator rights needed.',
    'FFmpeg letöltése': 'Download FFmpeg',
    'FFmpeg kézi telepítése szükséges': 'FFmpeg has to be installed by hand',
    'Ehhez a rendszerhez nincs hivatalos csomag. Telepítsd ezzel a paranccsal, majd kattints az Újraellenőrzésre:':
        'There is no official package for this system. Install it with this command, then click Check again:',
    'Kész – indulhat': 'Done – let’s start',
    'Minden rendben!': 'All good!',
    'A BlokiMusic használatra kész.': 'BlokiMusic is ready to use.',
    'Még van teendő': 'Not quite ready yet',
    'Nézd meg a pirossal jelölt sorokat (pl. válassz írható letöltési mappát).':
        'Look at the lines marked in red (for example, choose a writable download folder).',
    'Kihagyás': 'Skip',
    'Újraellenőrzés': 'Check again',
    'Kapcsolódás…': 'Connecting…',
    'FFmpeg telepítése': 'Installing FFmpeg',
    'Ez néhány percig tarthat. Közben nyugodtan várj, a program magától halad.':
        'This may take a few minutes. Just wait, it goes on by itself.',
    'kb. {seconds} mp van hátra': 'about {seconds} s left',
    'Telepítve.': 'Installed.',
    'Telepítve: {version}': 'Installed: {version}',
    'Vissza az ellenőrzéshez': 'Back to the check',
    'Kézi telepítés: {command}': 'Install by hand: {command}',
    'A telepítés nem sikerült – a gépen nem maradt félkész fájl.': 'The installation failed – no half-finished file was left on the computer.',
    'Megszakítás…': 'Cancelling…',
    'Váratlan hiba: {reason}': 'Unexpected error: {reason}',

    # ---- ffmpeg_setup.py
    'Letöltés a GitHubról': 'Download from GitHub',
    'SHA-256 ellenőrzés a hivatalos listával': 'SHA-256 check against the official list',
    'Kicsomagolás (csak a bin mappa)': 'Unpacking (the bin folder only)',
    'Futtatási próba (ffmpeg -version, ffprobe -version)': 'Test run (ffmpeg -version, ffprobe -version)',
    'Kész': 'Done',
    'Telepítsd az FFmpeg-et a rendszered csomagkezelőjével.': 'Install FFmpeg with the package manager of your system.',
    'A kapcsolat megszakadt letöltés közben. Próbáld újra.': 'The connection was lost during the download. Try again.',
    'A letöltés nem sikerült (HTTP {code}).': 'The download failed (HTTP {code}).',
    'Nincs internetkapcsolat, vagy a GitHub nem érhető el. Próbáld újra később, vagy telepítsd kézzel.':
        'There is no internet connection, or GitHub cannot be reached. Try again later, or install it by hand.',
    'A letöltést megszakítottad.': 'You cancelled the download.',
    'A letöltött fájl hiányos. Próbáld újra.': 'The downloaded file is incomplete. Try again.',
    'Gyanús fájlnév a csomagban; a telepítés leállt.': 'Suspicious file name in the package; the installation was stopped.',
    'A letöltött csomag sérült. Próbáld újra.': 'The downloaded package is damaged. Try again.',
    'Hiányzik: {file}': 'Missing: {file}',
    'A(z) {file} nem indul el ezen a gépen.': '{file} does not start on this computer.',
    'A(z) {file} hibásan fut (kód: {code}).': '{file} does not run properly (code: {code}).',
    'A telepítést megszakítottad.': 'You cancelled the installation.',
    'Ehhez a rendszerhez nincs hivatalos FFmpeg-csomag. Telepítsd kézzel: {command}':
        'There is no official FFmpeg package for this system. Install it by hand: {command}',
    'A hivatalos ellenőrzőlista nem tartalmazza a csomagot; a telepítés leállt.':
        'The official checksum list does not contain the package; the installation was stopped.',
    'A letöltött fájl ellenőrzőösszege nem egyezik – lehet sérült vagy hamisított. Nem telepítettük.':
        'The checksum of the downloaded file does not match – it may be damaged or forged. It was not installed.',
    'A csomagból hiányzik az ffmpeg vagy az ffprobe.': 'ffmpeg or ffprobe is missing from the package.',

    # ---- engine.py, lists.py
    'Adj meg egy linket.': 'Enter a link.',
    'Nem sikerült adatot olvasni a linkről.': 'Could not read anything from the link.',
    'Nem tudok írni a letöltési mappába: {folder}': 'Cannot write to the download folder: {folder}',
    'Az átalakítás nem sikerült, de a letöltött eredeti fájl megmaradt a mappában: {file}':
        'The conversion failed, but the original file was kept in the folder: {file}',
    'Az átalakítás nem sikerült, az eredeti fájl megmaradt.': 'The conversion failed, the original file was kept.',
    'A lista üres, nincs mit letölteni.': 'The playlist is empty, there is nothing to download.',
    'A kész fájlt nem sikerült ide átmásolni: {folder} ({reason}).': 'The finished file could not be copied to {folder} ({reason}).',
    'a meghajtó nem érhető el': 'the drive cannot be reached',
    'megtelt a meghajtó': 'the drive is full',
    'ez a meghajtó valószínűleg nem tárol 4 GB-nál nagyobb fájlt': 'this drive probably cannot store files larger than 4 GB',
    'Itt van: {file}': 'It is here: {file}',
    'Ezen a linken már nem ugyanaz a lista van.': 'This link no longer leads to the same playlist.',
    '{artist} – legnépszerűbb dalok': '{artist} – top songs',

    # ---- errors.py
    'Ismeretlen hiba történt, a letöltés nem sikerült.': 'An unknown error occurred, the download failed.',
    'Az átalakítás nem sikerült.': 'The conversion failed.',
    'A letöltés nem hozott létre fájlt.': 'The download did not produce a file.',
    'Betelt a lemez. Szabadíts fel helyet, vagy válassz másik mentési mappát.': 'The disk is full. Free up some space, or choose another folder to save to.',
    'Nem tudok írni a mentési mappába. Válassz másikat, vagy nézd meg, nincs-e megnyitva a fájl.':
        'Cannot write to the folder you save to. Choose another one, or check whether the file is open somewhere.',
    'Az FFmpeg nem található. A Beállításokban a „Rendszerellenőrzés” letölti.': 'FFmpeg was not found. “System check” in Settings downloads it.',
    'Ehhez bejelentkezés kell. Jelentkezz be az oldalra a böngésződben, majd a Beállításokban válaszd ki azt a böngészőt a sütikhez.':
        'This needs a login. Sign in to the site in your browser, then choose that browser for the cookies in Settings.',
    'A tartalom nem érhető el ebben az országban.': 'This content is not available in this country.',
    'A szerver a fájl egy részét újrapróbálás után sem adta oda. Próbáld újra kicsit később.':
        'The server did not hand over a part of the file, even when asked again. Try again a little later.',
    'Ehhez a dalhoz nem találtunk biztosan ugyanolyan felvételt a YouTube-on, ezért nem töltöttük le.':
        'No recording on YouTube is certain to be the same as this song, so it was not downloaded.',
    'Ezt a Spotify belépés nélkül nem mutatja meg. A lejátszási listát a Spotifyban lehet nyilvánossá tenni.':
        'Spotify does not show this without a login. You can make the playlist public in Spotify.',
    'Ezen a linken a Spotify nem mutat semmit. Nézd meg, jó-e a link.': 'Spotify shows nothing at this link. Check that the link is right.',
    'A Spotify oldala megváltozott, ezért a dal adatait most nem tudjuk kiolvasni.':
        'Spotify’s page has changed, so the details of the song cannot be read right now.',
    'A Spotifyról dal, album és lejátszási lista linkje használható.': 'From Spotify you can use the link of a song, an album or a playlist.',
    'Ez a link nem támogatott, vagy nem médiát tartalmaz.': 'This link is not supported, or there is no media in it.',
    'Érvénytelen link.': 'This is not a valid link.',
    'Nem tudom kiolvasni a böngésző sütijeit. Zárd be a böngészőt, és próbáld újra, vagy válassz másikat a Beállításokban '
    '(a Firefox szokott működni).':
        'Cannot read the cookies of the browser. Close the browser and try again, or choose another one in Settings '
        '(Firefox usually works).',
    'A YouTube most túl sok kérést lát erről a gépről. Várj néhány percet, és próbáld újra; segít, ha a Beállításokban '
    'kevesebb elem jön egyszerre.':
        'YouTube sees too many requests from this computer right now. Wait a few minutes and try again; it helps to '
        'download fewer items at once (see Settings).',
    'Korhatáros tartalom: a Beállításokban válassz böngészőt a sütikhez.': 'Age-restricted content: choose a browser for the cookies in Settings.',
    'Ezt csak a csatorna támogatói nézhetik meg. Ha te is az vagy, a Beállításokban válassz böngészőt a sütikhez.':
        'Only members of the channel can watch this. If you are one, choose a browser for the cookies in Settings.',
    'Ez egy privát tartalom. Ha neked látható, a Beállításokban válassz böngészőt a sütikhez.':
        'This is private. If you are allowed to see it, choose a browser for the cookies in Settings.',
    'Ezt a tartalmat jelszó védi, ezért nem tölthető le.': 'This is protected by a password, so it cannot be downloaded.',
    'Másolásvédett (DRM) tartalom, ezért nem tölthető le.': 'This is copy-protected (DRM), so it cannot be downloaded.',
    'Ez a tartalom még nem indult el. Próbáld újra, amikor már látható.': 'This has not started yet. Try again when it can be watched.',
    'Az oldal most ellenőrzi a látogatóit, és nem engedi be a programot. Ez többnyire elmúlik; próbáld újra később.':
        'The site is checking its visitors right now and does not let the program in. This usually passes; try again later.',
    'Ez az oldal csak böngészőnek válaszol, és most nem sikerült annak látszani. Próbáld újra kicsit később.':
        'This site answers only to browsers, and it did not take the program for one this time. Try again a little later.',
    'Az oldal nem engedi megnyitni ezt a tartalmat erről az internetkapcsolatról. Lehet, hogy törölték, vagy csak máshonnan érhető el.':
        'The site does not let this be opened from this internet connection. It may have been removed, or it may be available only from elsewhere.',
    'Ezen a linken nem találtam letölthető videót vagy zenét.': 'There is no video or music to download at this link.',
    'Ez a tartalom nem érhető el: törölték, letiltották, vagy rossz a link.':
        'This is not available: it was removed or blocked, or the link is wrong.',
    'A tartalom nem található (404). Nézd meg, jó-e a link.': 'Not found (404). Check that the link is right.',
    'Az oldal most túl sok kérést kap erről a gépről (429). Várj néhány percet, és próbáld újra.':
        'The site is getting too many requests from this computer right now (429). Wait a few minutes and try again.',
    'A szerver megtagadta a hozzáférést (403), újrapróbálás után is. Próbáld újra kicsit később.':
        'The server refused access (403), even when asked again. Try again a little later.',
    'Az oldal szervere most hibát ad. Próbáld újra kicsit később.': 'The server of the site has a problem right now. Try again a little later.',
    'A kért formátum nem érhető el ennél a tartalomnál.': 'The format you chose is not available for this.',
    'Nem érem el az oldalt. Nézd meg, van-e internetkapcsolat.': 'The site cannot be reached. Check your internet connection.',
    'Nem sikerült biztonságos kapcsolatot létesíteni az oldallal. Nézd meg, jó-e a gép dátuma és órája, és nem szól-e bele '
    'vírusirtó vagy proxy.':
        'Could not make a secure connection to the site. Check the date and time of the computer, and whether an antivirus '
        'or a proxy gets in the way.',
    'A kapcsolat megszakadt. Próbáld újra.': 'The connection was lost. Try again.',
    'A letöltés nem sikerült (hálózati hiba). Próbáld újra kicsit később.': 'The download failed (network error). Try again a little later.',
    'A program nem tudta értelmezni az oldalt; lehet, hogy az oldal megváltozott. Segíthet a Beállításokban a „Motor frissítése”.':
        'The program could not make sense of the site; the site may have changed. “Update engine” in Settings may help.',
    'Az oldal ezt válaszolta: „{answer}”': 'The site answered: “{answer}”',

    # ---- motor.py: updating the engine
    'frissített': 'updated',
    'beépített': 'built in',
    'A frissített letöltőmotor ({new}) nem indult el, ezért a program a beépítettel ({old}) működik tovább.':
        'The updated download engine ({new}) did not start, so the program goes on with the built-in one ({old}).',
    'A PyPI válasza hiányos vagy szokatlan, ezért a motor nem frissült. Próbáld újra később.':
        'PyPI gave an incomplete or unusual answer, so the engine was not updated. Try again later.',
    'Nincs internetkapcsolat, vagy a PyPI (a letöltőmotor hivatalos forrása) nem érhető el. Próbáld újra később.':
        'There is no internet connection, or PyPI (the official source of the download engine) cannot be reached. Try again later.',
    'A legújabb letöltőmotorhoz ({version}) már új BlokiMusic kell. Frissítsd a programot a letöltőoldalról.':
        'The latest download engine ({version}) needs a newer BlokiMusic. Update the program from the download page.',
    'Frissítés: a legújabb motor keresése…': 'Update: looking for the latest engine…',
    'Frissítés: yt-dlp {version} letöltése…': 'Update: downloading yt-dlp {version}…',
    'Frissítés: yt-dlp {version} ellenőrzése…': 'Update: checking yt-dlp {version}…',
    'Frissítés: yt-dlp {version} kicsomagolása…': 'Update: unpacking yt-dlp {version}…',
    'Frissítés: yt-dlp {version} kipróbálása…': 'Update: trying out yt-dlp {version}…',
    'Frissítés: yt-dlp {version} kész.': 'Update: yt-dlp {version} is ready.',
    'Gyanús fájlnév van a motor csomagjában, ezért nem használom.': 'There is a suspicious file name in the engine’s package, so it will not be used.',
    'A motor csomagja szokatlanul nagy, ezért nem használom.': 'The engine’s package is unusually large, so it will not be used.',
    'A letöltött motor sérült. Próbáld újra.': 'The downloaded engine is damaged. Try again.',
    'A letöltött motor ellenőrzőösszege nem egyezik; nem használom.': 'The checksum of the downloaded engine does not match; it will not be used.',
    'Az új letöltőmotor ezzel a BlokiMusickal nem működik, ezért a mostani megmarad. Nézd meg, van-e új BlokiMusic.':
        'The new download engine does not work with this BlokiMusic, so the present one stays. Check whether there is a new BlokiMusic.',
    'A frissítést megszakítottad.': 'You cancelled the update.',
    'A motort nem sikerült a helyére tenni. Nézd meg, van-e szabad hely a lemezen.':
        'The engine could not be put in its place. Check whether there is free space on the disk.',

    # ---- formats.py, presets.py, quality.py, subtitles.py, sites.py
    '{size}p-ben': 'At {size}p',
    'Ebben a videóban': 'In this video',
    '{where} csak {codec} van, ezt nem minden tévé és telefon játssza le.': '{where} there is only {codec}, which not every TV and phone can play.',
    'H.264-ben legfeljebb {size}p.': 'In H.264 the largest is {size}p.',
    '{where} csak {codec} van, a MOV-ba viszont H.264 kell: a program átkódolja, hosszú videónál ez sokáig tart.':
        '{where} there is only {codec}, but MOV needs H.264: it will be converted, which takes long for a long video.',
    '{where} csak {fps:.0f} fps van: a program átszámolja {wanted}-ra, hosszú videónál ez sokáig tart.':
        '{where} there is only {fps:.0f} fps: it will be converted to {wanted}, which takes long for a long video.',
    'AVI (Xvid, újrakódolva)': 'AVI (Xvid, re-encoded)',
    'FLAC (veszteségmentes)': 'FLAC (lossless)',
    'WAV (veszteségmentes)': 'WAV (lossless)',
    'Legjobb': 'Best',
    'Legjobb ({size}p)': 'Best ({size}p)',
    'A forrás hangja változtatás nélkül kerül a fájlba ({kbps} kbps), a bitráta itt nem számít.':
        'The sound of the source goes into the file unchanged ({kbps} kbps), the bitrate does not matter here.',
    'A forrás {kbps} kbps-os {codec}: a {format} ennél nem szól jobban, csak nagyobb.':
        'The source is {kbps} kbps {codec}: {format} does not sound better than that, it is only larger.',
    'A forrás {kbps} kbps-os {codec}: nagyobb bitrátától nem szól jobban.':
        'The source is {kbps} kbps {codec}: a higher bitrate does not make it sound better.',
    'forrás: {kbps} kbps': 'source: {kbps} kbps',
    'Weboldal': 'Website',
    'eredeti': 'original',
    '(automatikus)': '(automatic)',
    'magyar': 'Hungarian', 'angol': 'English', 'német': 'German', 'francia': 'French', 'spanyol': 'Spanish',
    'olasz': 'Italian', 'portugál': 'Portuguese', 'holland': 'Dutch', 'lengyel': 'Polish', 'cseh': 'Czech',
    'szlovák': 'Slovak', 'román': 'Romanian', 'horvát': 'Croatian', 'szerb': 'Serbian', 'szlovén': 'Slovenian',
    'bolgár': 'Bulgarian', 'ukrán': 'Ukrainian', 'orosz': 'Russian', 'görög': 'Greek', 'török': 'Turkish',
    'svéd': 'Swedish', 'finn': 'Finnish', 'norvég': 'Norwegian', 'dán': 'Danish', 'észt': 'Estonian', 'lett': 'Latvian',
    'litván': 'Lithuanian', 'japán': 'Japanese', 'koreai': 'Korean', 'kínai': 'Chinese', 'arab': 'Arabic',
    'héber': 'Hebrew', 'hindi': 'Hindi', 'indonéz': 'Indonesian', 'vietnámi': 'Vietnamese', 'thai': 'Thai',
    'perzsa': 'Persian',

    # ---- main_window.py, notices.py
    'Letöltés': 'Download',
    'Sor': 'Queue',
    'Listák': 'Playlists',
    'Előzmények': 'History',
    'Beállítások': 'Settings',
    'FFmpeg: rendben': 'FFmpeg: OK',
    'FFmpeg: hiányzik': 'FFmpeg: missing',
    'FFmpeg megtalálva': 'FFmpeg found',
    'FFmpeg nem található': 'FFmpeg not found',
    '⚠  Az FFmpeg nem található – nélküle nem lehet videót és hangot összefűzni vagy konvertálni.':
        '⚠  FFmpeg was not found – without it, video and sound cannot be joined or converted.',
    'Telepítés most': 'Install now',
    'Letöltve: yt-dlp {version}. A BlokiMusic újraindítása után ezt használja.': 'Downloaded: yt-dlp {version}. BlokiMusic uses it after a restart.',
    'Már a legújabb letöltőmotor fut (yt-dlp {version}).': 'You already have the latest download engine (yt-dlp {version}).',
    'A motor nem frissült.': 'The engine was not updated.',
    'Újraindítás': 'Restart',
    'Kilépés': 'Exit',
    'A sorban még van félbehagyott vagy futó letöltés. Megszakítod őket és újraindítod a programot?':
        'There are unfinished or running downloads in the queue. Cancel them and restart the program?',
    'A sorban még van félbehagyott vagy futó letöltés. Megszakítod őket és kilépsz?':
        'There are unfinished or running downloads in the queue. Cancel them and exit?',
    'Megjelent a BlokiMusic {version}.': 'BlokiMusic {version} is out.',
    'Jelenleg: {version}. A beállításaid és az előzményeid megmaradnak.': 'You have {version}. Your settings and history are kept.',
    'Később': 'Later',
    'Elrejti most; a következő indításkor újra szól, amíg nem frissítesz.': 'Hides it for now; it comes back at the next start until you update.',
    'A telepítő letöltése elindult a böngészőben. Ha kész, futtasd, és kövesd a lépéseit; a beállításaid megmaradnak.':
        'Your browser is downloading the installer. When it is done, run it and follow its steps; your settings are kept.',
    'Bezárás': 'Close',
    'Folytatás': 'Resume',
    'Onnan folytatja, ahol abbahagyta': 'Goes on from where it stopped',
    'Szüneteltetve maradnak a Sor oldalon': 'They stay paused on the Queue page',
    '{n} letöltés félbemaradt.': ('{n} download was left unfinished.', '{n} downloads were left unfinished.'),
    'és még {count}': 'and {count} more',
    'Visszavonás': 'Undo',
    '<b>A hang nem a Spotifyról jön.</b> A program minden dalhoz a teljesen megegyező felvételt keresi meg a YouTube-on, '
    'a cím, az előadó és a hossz alapján, és azt tölti le. Ha nincs ilyen, nem tölt le helyette mást.':
        '<b>The sound does not come from Spotify.</b> For every song the program looks for the very same recording on '
        'YouTube, by title, artist and length, and downloads that. If there is none, it downloads nothing else instead.',
    'Beillesztés és elemzés': 'Paste and analyze',
    'Beillesztés': 'Paste',
    'Nem kérem': 'No, thanks',
    'Ajánlat bezárása': 'Close the offer',
    '{n} link': ('{n} link', '{n} links'),
    'A vágólapon': 'On the clipboard',
    'Link a vágólapon': 'Link on the clipboard',

    # ---- pages.py: Letöltés
    'Illessz be egy linket YouTube-ról, Spotifyról, SoundCloudról vagy bármely más támogatott oldalról: videót, zenét, '
    'teljes lejátszási listát, vagy egyszerre több linket is.':
        'Paste a link from YouTube, Spotify, SoundCloud or any other supported site: a video, a song, a whole playlist, '
        'or several links at once.',
    'Elemzés': 'Analyze',
    'Elemzés…': 'Analyzing…',
    'Részletek': 'Details',
    'Az eredeti hibaüzenet és a napló': 'The original error message and the log',
    'Felirat: {languages}': 'Subtitles: {languages}',
    'Megegyező felvétel a {site}-ról.': 'Matching recording from {site}.',
    'A {site} ebből a listából csak {n} dalt mutat meg, a többi {missing} kimarad.':
        ('{site} shows only {n} song of this playlist, the other {missing} are left out.',
         '{site} shows only {n} songs of this playlist, the other {missing} are left out.'),
    'Csak előzetes: a {site} ebből a dalból kb. 30 másodpercet ad ki, a teljes dal előfizetéshez kötött.':
        'Preview only: {site} gives about 30 seconds of this song, the full song needs a subscription.',
    'A megtalált felvétel megnyitása': 'Open the recording that was found',
    'Videó': 'Video',
    'Csak hang (zene)': 'Audio only (music)',
    'Teljes lejátszási lista': 'Whole playlist',
    'Teljes lejátszási lista ({n} elem)': ('Whole playlist ({n} item)', 'Whole playlist ({n} items)'),
    'Bekapcsolva a lista összes eleme letöltődik, saját mappába, sorszámozva.\n'
    'Kikapcsolva csak a linkben szereplő egy videó / szám.':
        'On: every item of the playlist is downloaded, numbered, into a folder of its own.\nOff: only the one video or song in the link.',
    'Mentés ide:': 'Save to:',
    'Tallózás…': 'Browse…',
    'Mentési mappa': 'Folder to save to',
    'Max. 30 fps': 'Max. 30 fps',
    'Formátum': 'Format',
    'Minőség': 'Quality',
    'Képkocka': 'Frame rate',
    'Átkódolás H.264-re: mindenhol lejátszható lesz, de hosszú videónál sokáig tart':
        'Convert to H.264: plays everywhere, but takes long for a long video',
    'Borítókép beágyazása': 'Embed the thumbnail',
    'Feliratok': 'Subtitles',
    'Nincs': 'None',
    'A videóba': 'In the video',
    'Külön .srt fájl': 'Separate .srt file',
    'Mindkettő': 'Both',
    'Ebbe a formátumba nem lehet feliratot ágyazni; a külön .srt fájl működik.': 'This format cannot hold subtitles; a separate .srt file works.',
    'Több linknél a magyar és az angol felirat, ha van.': 'With several links: English subtitles, if there are any.',
    'A nyelvet az elemzés után választhatod; addig a magyar és az angol, ha van.':
        'You can choose the language after the analysis; until then English, if there is any.',
    'Lejátszási listánál a magyar és az angol felirat, ha van.': 'With a playlist: English subtitles, if there are any.',
    'Ehhez a videóhoz nincs felirat.': 'This video has no subtitles.',
    '+{count} további': '+{count} more',
    '+{count} további ({picked} kijelölve)': '+{count} more ({picked} selected)',
    'Hangformátum': 'Audio format',
    'Bitráta': 'Bitrate',
    'Borító a forrásból': 'Cover from the source',
    'Borító a forrásból · 1:1 vágva': 'Cover from the source · cropped 1:1',
    'Nincs borító': 'No cover',
    'Metaadatok': 'Tags',
    '– automatikusan kitöltve, átírhatók': '– filled in automatically, you can change them',
    'Borító beágyazása': 'Embed the cover',
    'Négyzetes borító': 'Square cover',
    'Borító külön JPG-ként': 'Cover as a separate JPG',
    '„Előadó – Cím” szétválasztása': 'Split “Artist – Title”',
    'Cím': 'Title', 'Előadó': 'Artist', 'Album': 'Album', 'Albumelőadó': 'Album artist', 'Év': 'Year', 'Műfaj': 'Genre',
    'Sorszám': 'Track number',
    'számonként kitöltve': 'filled in song by song',
    'nincs adat': 'no data',
    'automatikus': 'automatic',
    'Lejátszási lista · {n} elem': ('Playlist · {n} item', 'Playlist · {n} items'),
    'Legjobb elérhető: {quality}': 'Best available: {quality}',
    'Csak hang': 'Audio only',
    'Felbontás ismeretlen': 'Resolution unknown',
    'Mindegyik külön kerül a sorba, az itt választott beállításokkal. A címük a letöltés elején jelenik meg. Ha valamelyik '
    'egy lejátszási lista, az egész lista letöltődik.':
        'Each goes into the queue on its own, with the settings chosen here. Their titles appear when their downloads start. '
        'If one of them is a playlist, the whole playlist is downloaded.',
    'Több linket nem kell elemezni, a „Letöltés” mindet a sorba teszi.': 'Several links need no analysis, “Download” puts them all in the queue.',
    '{n} új dal a legutóbbi letöltés óta, {have} már megvan.':
        ('{n} new song since the last download, you have {have} already.', '{n} new songs since the last download, you have {have} already.'),
    '{n} új videó a legutóbbi letöltés óta, {have} már megvan.':
        ('{n} new video since the last download, you have {have} already.', '{n} new videos since the last download, you have {have} already.'),
    'Nincs új dal a listában, {have} már megvan.': 'No new songs in the playlist, you have {have} already.',
    'Nincs új videó a listában, {have} már megvan.': 'No new videos in the playlist, you have {have} already.',
    'Letöltés ({n})': 'Download ({n})',
    'Jelölj ki legalább egy elemet a listából.': 'Select at least one item of the list.',
    'Hozzáadva a sorhoz.': 'Added to the queue.',
    '{n} link hozzáadva a sorhoz.': ('{n} link added to the queue.', '{n} links added to the queue.'),
    '{title} ({picked} / {n} elem)': ('{title} ({picked} of {n} item)', '{title} ({picked} of {n} items)'),

    # ---- track_picker.py
    'Keresés a listában…': 'Search the list…',
    'Keresés a lejátszási listában': 'Search the playlist',
    'Mind': 'All',
    'Egyik sem': 'None',
    'A látható (keresésnek megfelelő) elemek kijelölése': 'Selects the items shown (those that match the search)',
    'A látható (keresésnek megfelelő) elemek kijelölésének törlése': 'Deselects the items shown (those that match the search)',
    'Csak az újak': 'New ones only',
    'Csak az marad kijelölve, ami a legutóbbi letöltés óta került a listába':
        'Leaves only those selected that were added to the playlist since the last download',
    'Lejátszási lista elemei': 'Items of the playlist',
    'már megvan': 'you have it',
    '{picked} / {total} kiválasztva': '{picked} of {total} selected',

    # ---- queue_page.py
    'Letöltési sor': 'Download queue',
    'A sor üres.': 'The queue is empty.',
    'Minden letöltés leállt.': 'All downloads have stopped.',
    'Összes szüneteltetése': 'Pause all',
    'Összes folytatása': 'Resume all',
    'Befejezettek törlése': 'Clear finished',
    'Elemek': 'Items', 'Haladás': 'Progress', 'Művelet': 'Action',
    'felirat': 'subtitles',
    'Várakozik': 'Waiting',
    ('Letöltés', 'state'): 'Downloading',
    'Feldolgozás': 'Processing',
    'Szünetel': 'Paused',
    'Hiba': 'Error',
    'Megszakítva': 'Cancelled',
    'Szüneteltetés…': 'Pausing…',
    'Újrapróbálás…': 'Trying again…',
    'Másolás a mappába': 'Copying to the folder',
    'Várakozik, mert az oldal most túlterhelt': 'Waiting, the site is too busy right now',
    'Várakozik, {place}. a sorban': 'Waiting, number {place} in line',
    'Kész, de hiányos': 'Done, but incomplete',
    'Kész, de csak előzetes': 'Done, but only a preview',
    '{count} hiányos': '{count} incomplete',
    '{count} csak előzetes': '{count} preview only',
    'Kész, {n} elem kimaradt': ('Done, {n} item left out', 'Done, {n} items left out'),
    'Hiba: {reason}': 'Error: {reason}',
    '{title}: {n} darab hiányzik': ('{title}: {n} piece is missing', '{title}: {n} pieces are missing'),
    'Hiányos, mert az oldal nem adta ki minden darabját:': 'Incomplete, because the site did not hand over every piece of it:',
    'Csak előzetes, mert az oldal a teljes dalt nem adja ki:': 'Preview only, because the site does not give the full song:',
    'Kimaradt:': 'Left out:',
    '{n} elem': ('{n} item', '{n} items'),
    '{ready} / {count} kész': '{ready} of {count} done',
    '{count} töltődik most': '{count} downloading',
    '{count} kimaradt': '{count} left out',
    'még {time}': '{time} left',
    'Szünet': 'Pause',
    'Mégse': 'Cancel',
    'Újra': 'Retry',
    'Mappa': 'Folder',
    'A letöltés megáll, a félkész fájl megmarad': 'The download stops, the half-finished file is kept',
    'A letöltés megszakítása, a félkész fájl törlése': 'Cancels the download and deletes the half-finished file',
    'A letöltött fájl mappájának megnyitása': 'Opens the folder of the downloaded file',
    'Újraindítás ugyanazokkal a beállításokkal': 'Starts it again with the same settings',
    'Fogd meg és húzd a helyére. Billentyűzettel: fel és le nyíl.': 'Drag it to its place. On the keyboard: the up and down arrows.',
    'Sorrend módosítása': 'Change the order',
    'Legelsőnek': 'Move to the top',
    'Feljebb': 'Move up',
    'Lejjebb': 'Move down',
    'Legutolsónak': 'Move to the end',
    '{count} fut': '{count} running',
    '{count} elem egyszerre': '{count} items at once',
    '{count} várakozik': '{count} waiting',
    '{count} szünetel': '{count} paused',
    '{count} kész': '{count} done',
    '{count} hibás': '{count} failed',
    'összesen {speed}': '{speed} in total',

    # ---- lists_page.py
    'Lista': 'Playlist', 'Forrás': 'Source', 'Megvan': 'You have', 'Legutóbb': 'Last time',
    'A letöltött lejátszási listák. Egy gombbal csak az jön le, ami azóta került beléjük.':
        'The playlists you have downloaded. One button gets only what was added to them since.',
    'Mindegyik megnézése': 'Check all',
    'Végignézi a listákat, és ami új bennük, azt a sorba teszi': 'Goes through the playlists and puts what is new in the queue',
    'Itt jelennek meg a letöltött lejátszási listák.\nAmit a 2.9.0-s verzió előtt töltöttél le, azt a program még nem ismeri.':
        'The playlists you download appear here.\nThe program does not know those you downloaded before version 2.9.0.',
    '{n} dal': ('{n} song', '{n} songs'),
    '{n} videó': ('{n} video', '{n} videos'),
    'Új dalok': 'New songs',
    'Új videók': 'New videos',
    'Megnézi a listát, és csak azt tölti le, ami a legutóbbi letöltés óta került bele,\nugyanabba a mappába és ugyanazokkal a beállításokkal.':
        'Checks the playlist and downloads only what was added since the last download,\ninto the same folder and with the same settings.',
    'Keresés…': 'Checking…',
    'Ez a lista már a sorban van: {title}.': 'This playlist is in the queue already: {title}.',
    '{place} / {count} lista: {title}…': 'Playlist {place} of {count}: {title}…',
    'Új dalok keresése: {title}…': 'Looking for new songs: {title}…',
    'Új videók keresése: {title}…': 'Looking for new videos: {title}…',
    'Nincs új dal ebben a listában: {title}.': 'No new songs in this playlist: {title}.',
    'Nincs új videó ebben a listában: {title}.': 'No new videos in this playlist: {title}.',
    'Mind megvan ({count}).': 'You have all of it ({count}).',
    '{title} ({n} új dal)': ('{title} ({n} new song)', '{title} ({n} new songs)'),
    '{title} ({n} új videó)': ('{title} ({n} new video)', '{title} ({n} new videos)'),
    '{n} új dal a sorba került: {title}.': ('{n} new song was put in the queue: {title}.', '{n} new songs were put in the queue: {title}.'),
    '{n} új videó a sorba került: {title}.': ('{n} new video was put in the queue: {title}.', '{n} new videos were put in the queue: {title}.'),
    '{n} új elem került a sorba {lists} listából.':
        ('{n} new item was put in the queue. Playlists with something new: {lists}.',
         '{n} new items were put in the queue. Playlists with something new: {lists}.'),
    'Nem találtam újat a listákban.': 'There is nothing new in the playlists.',
    '{n} lista már a sorban van.': ('{n} playlist is in the queue already.', '{n} playlists are in the queue already.'),
    'Nem sikerült megnézni: {titles}.': 'Could not be checked: {titles}.',

    # ---- left_out_dialog.py
    'Ami kimaradt': 'What was left out',
    'Kimaradtak': 'Left out',
    'Mely elemek nem jöttek le, és miért': 'Which items were not downloaded, and why',
    '{n} elem nem jött le': ('{n} item was not downloaded', '{n} items were not downloaded'),
    'Az egész lista a vágólapra kerül, a linkekkel együtt': 'Copies the whole list, with the links',
    'Ezek újra': 'Retry these',
    'Csak ezeket próbálja meg letölteni még egyszer': 'Tries to download only these once more',

    # ---- convert_page.py, shrink.py
    'Konverter': 'Converter',
    'Kisebb fájlt készít a már letöltött zenékből.': 'Makes the music you have already downloaded smaller.',
    'Mappa:': 'Folder:',
    'Zenék mappája': 'Music folder',
    'Borítókép törlése': 'Remove the cover',
    'Adatok törlése (cím, előadó, album, év…)': 'Remove the tags (title, artist, album, year…)',
    'Hangminőség': 'Sound quality',
    'Nem változik': 'Unchanged',
    'Az adatok nélkül a lejátszó csak a fájl nevét mutatja. A hang nem változik.':
        'Without the tags your player shows only the file name. The sound stays the same.',
    'Az adatok megmaradnak: a lejátszó továbbra is mutatja a címet és az előadót.':
        'The tags are kept: your player still shows the title and the artist.',
    'A kisebb hangminőség nem hozható vissza. A FLAC- és WAV-fájlokból MP3 lesz.':
        'Lower quality cannot be undone. FLAC and WAV files become MP3.',
    'Keresés a zenék között…': 'Search your music…',
    'Keresés a zenék között': 'Search your music',
    'Zenék': 'Music',
    'kép: {size}': 'cover: {size}',
    'nincs kép': 'no cover',
    '{n} zene: {before} helyett kb. {after}': ('{n} song: about {after} instead of {before}', '{n} songs: about {after} instead of {before}'),
    'Kb. {size} szabadul fel ({percent}%).': 'Frees about {size} ({percent}%).',
    'Itt nincs mit kisebbre venni.': 'There is nothing to make smaller here.',
    'Konvertálás': 'Convert',
    'a borítókép': 'the cover',
    'az adatok': 'the tags',
    'az eredeti hangminőség': 'the original sound quality',
    '{n} zenéből végleg eltűnik: {what}. Ezt nem lehet visszavonni.\n\nMehet?':
        ('{n} song will lose for good: {what}. This cannot be undone.\n\nGo ahead?',
         '{n} songs will lose for good: {what}. This cannot be undone.\n\nGo ahead?'),
    'Kész: {n} zene kisebb lett': ('Done: {n} song is smaller now', 'Done: {n} songs are smaller now'),
    '{size} szabadult fel.': '{size} freed.',
    '{n} fájl nem lett kisebb': ('{n} file was not made smaller', '{n} files were not made smaller'),
    'Ez a fájl sérült, vagy nem zene.': 'This file is damaged, or it is not music.',

    # ---- pages.py: Előzmények
    'A befejezett letöltések listája, a legújabb elöl.': 'Your finished downloads, the newest first.',
    'Keresés cím vagy forrás szerint': 'Search by title or source',
    'Keresés': 'Search',
    'Lista törlése': 'Clear the list',
    'Méret': 'Size', 'Dátum': 'Date',
    'Nincs találat erre: „{words}”.': 'Nothing found for “{words}”.',
    'Még nincs befejezett letöltés.': 'No finished downloads yet.',
    '<b>Az előzmények törölve ({n} letöltés).</b> A letöltött fájlok megmaradtak.':
        ('<b>History cleared ({n} download).</b> The downloaded files were kept.',
         '<b>History cleared ({n} downloads).</b> The downloaded files were kept.'),

    # ---- pages.py: Beállítások; theme.py
    'Általános': 'General',
    'Alapértelmezett mappa': 'Default folder',
    'Fájlnév-sablon': 'File name template',
    'yt-dlp sablon, pl. %(artist,uploader)s - %(title)s': 'A yt-dlp template, e.g. %(artist,uploader)s - %(title)s',
    'Egyszerre futó letöltések': 'Downloads at once',
    'A sorból ennyi letöltés indul egyszerre.': 'This many downloads of the queue run at the same time.',
    'Egy listából egyszerre': 'Playlist items at once',
    'Egy lejátszási lista ennyi elemét tölti egymás mellett. Ha a sorban más is fut, a lista kevesebbet kap.':
        'This many items of one playlist download side by side. When something else is running too, the playlist gets fewer.',
    'Több is futhat egyszerre, ha attól gyorsabb (legfeljebb {top})': 'Run more at once when that is faster (up to {top})',
    'A fenti két számról indul. Ha egy oldal nem bírja, magától visszavesz. A YouTube-ról legfeljebb {most} megy egyszerre.':
        'It starts from the two numbers above and slows down by itself when a site cannot keep up. YouTube gets at most {most} at once.',
    'Téma': 'Theme',
    'Sötét': 'Dark', 'Világos': 'Light', 'OLED fekete': 'OLED black',
    'Az OLED fekete téma valódi fekete hátteret használ: OLED-kijelzőn kíméli az akkumulátort, sötét szobában pedig kevésbé világít.':
        'The OLED black theme has a truly black background: it saves battery on an OLED screen and glows less in a dark room.',
    'Nyelv (Language)': 'Language (Nyelv)',
    'A BlokiMusic a következő indításkor vált magyarra. A letöltések megmaradnak.':
        'BlokiMusic switches to Hungarian the next time it starts. Your downloads are kept.',
    'A BlokiMusic a következő indításkor vált angolra. A letöltések megmaradnak.':
        'BlokiMusic switches to English the next time it starts. Your downloads are kept.',
    'Újraindítás most': 'Restart now',
    'Értesítések és vágólap': 'Notifications and clipboard',
    'Új BlokiMusic-verzió keresése induláskor (naponta egyszer, a GitHubról)': 'Look for a new BlokiMusic at start (once a day, on GitHub)',
    'A vágólapon lévő link felajánlása, amikor az ablakra váltasz': 'Offer the link on the clipboard when you switch to the window',
    'A vágólap tartalmát csak a BlokiMusic nézi meg, semmi nem megy belőle tovább.':
        'Only BlokiMusic looks at the clipboard, nothing on it is passed on.',
    'Stabilitás': 'Reliability',
    'Újrapróbálkozások': 'Retries',
    'Párhuzamos darabok': 'Parallel pieces',
    'Ennyi kapcsolaton jön egy-egy fájl (YouTube, HLS, DASH). Ha egy oldal emiatt hibát ad, állítsd 1-re.':
        'Each file comes over this many connections (YouTube, HLS, DASH). If a site gives errors because of it, set it to 1.',
    'Sütik böngészőből': 'Cookies from browser',
    'Korhatáros vagy bejelentkezéshez kötött tartalomhoz: a böngésződ sütijeit használja.':
        'For age-restricted content or content behind a login: uses the cookies of your browser.',
    'Motor frissítése': 'Update engine',
    'Letölti a legújabb yt-dlp-t a PyPI-ról. Akkor segít, ha egy oldal hirtelen nem működik.':
        'Downloads the latest yt-dlp from PyPI. It helps when a site suddenly stops working.',
    'Rendszerellenőrzés': 'System check',
    'Megnyitja a beállító varázslót: ellenőrzés és FFmpeg-letöltés.': 'Opens the setup wizard: checks and FFmpeg download.',
    'Napló megnyitása': 'Open log',
    'Mentés': 'Save',
    'Beállítások mentve.': 'Settings saved.',

    # ---- error_dialog.py, tip_dialog.py
    'BlokiMusic – a hiba részletei': 'BlokiMusic – error details',
    'Az eredeti hibaüzenet (általában angol):': 'The original error message:',
    'Az eredeti hibaüzenet': 'The original error message',
    'Másolás': 'Copy',
    'Másolva': 'Copied',
    'Az utolsó letöltések minden lépése és hibája. Jelszó és link-kulcs nem kerül bele.':
        'Every step and error of the last downloads, in Hungarian. Passwords and link keys are left out.',
    'BlokiMusic – tipp': 'BlokiMusic – tip',
    'Tűzd ki a tálcára': 'Pin it to the taskbar',
    '1.  Kattints jobb gombbal a BlokiMusic ikonjára lent a tálcán.\n2.  Válaszd: „Rögzítés a tálcán”.':
        '1.  Right-click the BlokiMusic icon on the taskbar below.\n2.  Choose “Pin to taskbar”.',
    'A Windows nem engedi, hogy a programok maguktól a tálcára kerüljenek, ezért ezt egy kattintással neked kell megtenned.':
        'Windows does not let programs pin themselves to the taskbar, so this click has to be yours.',
    'Rendben': 'OK',
}
