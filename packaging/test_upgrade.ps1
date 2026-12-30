# Update test (runs on the GitHub Actions Windows machine), US-28:
# the released MediaGrab 1.2.1 is installed with a desktop icon and settings, then the new BlokiMusic
# setup updates it silently. Old shortcuts and the old program folder must go, the new shortcuts come
# with the BlokiMusic name, settings and history move to %APPDATA%\BlokiMusic on the first start and
# only then, and uninstalling leaves the settings in place.
param(
    [Parameter(Mandatory = $true)][string]$OldSetup,
    [Parameter(Mandatory = $true)][string]$Setup,
    [Parameter(Mandatory = $true)][string]$Version
)
$ErrorActionPreference = 'Stop'
# it deletes the BlokiMusic and MediaGrab settings of the user it runs as, so only on a CI machine
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Ez a teszt csak a GitHub Actions gepen futhat (torli a beallitasokat).' }

$AppId = '{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}_is1'
$UninstallRoot = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall'
$RegKey = "$UninstallRoot\$AppId"
$DesktopDir = [Environment]::GetFolderPath('Desktop')
$ProgramsDir = [Environment]::GetFolderPath('Programs')
$OldDir = Join-Path $env:LOCALAPPDATA 'Programs\MediaGrab'
$OldCfg = Join-Path $env:APPDATA 'MediaGrab'
$NewCfg = Join-Path $env:APPDATA 'BlokiMusic'
$OldLinks = @((Join-Path $DesktopDir 'MediaGrab.lnk'), (Join-Path $ProgramsDir 'MediaGrab.lnk'))
$NewDesktop = Join-Path $DesktopDir 'BlokiMusic.lnk'
$NewStart = Join-Path $ProgramsDir 'BlokiMusic.lnk'
$Shell = New-Object -ComObject WScript.Shell
$Utf8 = New-Object System.Text.UTF8Encoding($false)   # no BOM: Python's json.load refuses one

function Step($text) { Write-Host "== $text" }
function Fail($text) { throw "FRISSITES-TESZT HIBA: $text" }

function Run-Setup($exe, [string[]]$extra) {
    $log = Join-Path $env:RUNNER_TEMP "upgrade-$([guid]::NewGuid()).log"
    $argv = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=$log") + $extra
    $p = Start-Process $exe -ArgumentList $argv -Wait -PassThru
    if ($p.ExitCode -ne 0) { Get-Content $log -Tail 40; Fail "$exe kilepesi kod: $($p.ExitCode)" }
    if (-not (Test-Path $RegKey)) { Fail 'nincs eltavolitasi bejegyzes' }
    return Get-ItemProperty $RegKey
}

function Write-Json($path, $data) {
    New-Item -ItemType Directory -Force -Path (Split-Path $path) | Out-Null
    [IO.File]::WriteAllText($path, (ConvertTo-Json -InputObject $data -Depth 5), $Utf8)
}

function Read-Json($path) {
    if (-not (Test-Path $path)) { Fail "hianyzik: $path" }
    return Get-Content $path -Raw -Encoding UTF8 | ConvertFrom-Json
}

function Self-Test($exe, $name) {
    $out = Join-Path $env:RUNNER_TEMP "$name.txt"
    $env:BLOKIMUSIC_SELFTEST_OUT = $out
    $p = Start-Process $exe -ArgumentList '--self-test' -Wait -PassThru
    $line = if (Test-Path $out) { Get-Content $out -Raw -Encoding UTF8 } else { '' }
    Write-Host "   $line"
    if ($p.ExitCode -ne 0) { Fail "self-test kilepesi kod: $($p.ExitCode)" }
    return $line
}

function Check-Link($lnk, $exe) {
    if (-not (Test-Path $lnk)) { Fail "hianyzo parancsikon: $lnk" }
    $target = $Shell.CreateShortcut($lnk).TargetPath
    if ($target -ne $exe) { Fail "rossz cel: $lnk -> $target" }
}

Step '0. tiszta kiindulas'
if (Test-Path $RegKey) { Fail 'mar van telepitett program (az elozo teszt nem takaritott)' }
foreach ($dir in @($OldCfg, $NewCfg)) { if (Test-Path $dir) { Remove-Item $dir -Recurse -Force } }

Step '1. a regi MediaGrab 1.2.1 telepitese asztali ikonnal'
$reg = Run-Setup $OldSetup @('/TASKS=desktopicon')
if ($reg.DisplayName -ne 'MediaGrab' -or $reg.DisplayVersion -ne '1.2.1') {
    Fail "nem a MediaGrab 1.2.1 telepult: $($reg.DisplayName) $($reg.DisplayVersion)"
}
$oldExe = Join-Path $OldDir 'MediaGrab.exe'
foreach ($lnk in $OldLinks) { Check-Link $lnk $oldExe }
Write-Host "   telepitve: $oldExe"

Step '2. a regi program beallitasai, elozmenyei es FFmpeg-mappaja (az 1.2.1 formatumaban)'
$oldSettings = [ordered]@{
    output_dir = (Join-Path $HOME 'Downloads\MediaGrab'); filename_template = '%(artist)s - %(title)s'
    max_parallel = 2; theme = 'light'; video_format = 'mkv'; max_height = 1080; audio_format = 'flac'
    audio_bitrate = 256; embed_subtitles = $true; embed_thumbnail = $true; square_cover = $false
    save_cover_jpg = $true; split_artist_title = $true; retries = 7; concurrent_fragments = 4
    cookies_browser = ''; last_mode = 'audio'; setup_done = $true; taskbar_tip_shown = $true
}
Write-Json (Join-Path $OldCfg 'settings.json') $oldSettings
$item = [ordered]@{ title = 'Regi letoltes'; url = 'https://example.com/zene'; site = 'Example'; format = 'FLAC'
                    files = @('C:\Zene\regi.flac'); size = 1234; time = 1766000000 }
Write-Json (Join-Path $OldCfg 'history.json') @($item)
Write-Json (Join-Path $OldCfg 'ffmpeg\marker.json') @{ ffmpeg = 'regi' }

Step '3. frissites a BlokiMusic telepitovel (csendben, feladatlista nelkul: a regi valasztas marad)'
$reg = Run-Setup $Setup @()
if ($reg.DisplayName -ne 'BlokiMusic') { Fail "a bejegyzes neve: $($reg.DisplayName)" }
$language = $reg.'Inno Setup: Language'        # the old installer was Hungarian, so is its update (US-60)
if ($language -ne 'hu') { Fail "a frissites nyelve: $language, vart: hu" }
if ($reg.DisplayVersion -ne $Version) { Fail "a bejegyzes verzioja: $($reg.DisplayVersion), vart: $Version" }
$named = @(Get-ChildItem $UninstallRoot | Get-ItemProperty | Where-Object { $_.DisplayName -in @('MediaGrab', 'BlokiMusic') })
if ($named.Count -ne 1) { Fail "$($named.Count) bejegyzes az Alkalmazasok listajaban (1 kell)" }
$dir = $reg.InstallLocation
$exe = Join-Path $dir 'BlokiMusic.exe'
if (-not (Test-Path $exe)) { Fail "nincs telepitett exe: $exe" }
if ((Split-Path $dir.TrimEnd('\') -Leaf) -ne 'BlokiMusic') { Fail "nem az uj mappaba telepult: $dir" }
if (Test-Path $OldDir) { Fail "a regi programmappa megmaradt: $OldDir" }
foreach ($lnk in $OldLinks) { if (Test-Path $lnk) { Fail "a regi parancsikon megmaradt: $lnk" } }
Check-Link $NewStart $exe
Check-Link $NewDesktop $exe     # the old install had a desktop icon, so the update makes one too
if (Test-Path $NewCfg) { Fail 'a telepito mar letrehozta a beallitasmappat (az elso inditas dolga)' }
Write-Host "   frissitve: $exe; regi parancsikonok es mappa torolve, uj parancsikonok rendben"

Step '4. elso inditas: a beallitasok es az elozmenyek atkoltoznek'
$line = Self-Test $exe 'upgrade-first'
if (Test-Path $OldCfg) { Fail 'a regi beallitasmappa megmaradt' }
$s = Read-Json (Join-Path $NewCfg 'settings.json')
foreach ($key in @('theme', 'max_parallel', 'video_format', 'max_height', 'audio_format', 'audio_bitrate',
                   'filename_template', 'last_mode', 'setup_done', 'taskbar_tip_shown', 'save_cover_jpg')) {
    if ($s.$key -ne $oldSettings[$key]) { Fail "elveszett beallitas: $key = $($s.$key), vart: $($oldSettings[$key])" }
}
$h = @(Read-Json (Join-Path $NewCfg 'history.json'))
if ($h.Count -ne 1 -or $h[0].title -ne 'Regi letoltes') { Fail "elveszett elozmeny: $($h.Count) elem" }
if (-not (Test-Path (Join-Path $NewCfg 'ffmpeg\marker.json'))) { Fail 'az FFmpeg-mappa nem koltozott at' }
# language hu: aki eddig hasznalta, annak magyar marad, barmilyen nyelvu a Windows (US-59)
foreach ($want in @('theme light', 'language hu', 'history 1', "settings $NewCfg", 'Downloads\BlokiMusic')) {
    if (-not $line.Contains($want)) { Fail "az onellenorzes nem ezt latja: '$want'" }
}
Write-Host '   beallitasok, elozmenyek, FFmpeg atkoltozve; a letoltesi mappa az uj nev szerinti'

Step '5. masodik inditas: nem koltoztet ujra (egy kesobb elokerulo regi mappa marad)'
Write-Json (Join-Path $OldCfg 'settings.json') @{ theme = 'oled' }
$line = Self-Test $exe 'upgrade-second'
if (-not (Test-Path (Join-Path $OldCfg 'settings.json'))) { Fail 'a masodik inditas is koltoztetett' }
if ((Read-Json (Join-Path $NewCfg 'settings.json')).theme -ne 'light') { Fail 'a masodik inditas felulirta a beallitasokat' }
if (-not $line.Contains('theme light')) { Fail 'a masodik inditas mas beallitasokat olvasott' }
Remove-Item $OldCfg -Recurse -Force

Step '6. eltavolitas: a program es minden parancsikon eltunik, a beallitasok maradnak'
$cmd = $reg.UninstallString.Trim('"')
Start-Process $cmd -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
for ($i = 0; $i -lt 60 -and ((Test-Path $exe) -or (Test-Path $RegKey)); $i++) { Start-Sleep 1 }
if (Test-Path $exe) { Fail 'az exe az eltavolitas utan is megmaradt' }
if (Test-Path $RegKey) { Fail 'az eltavolitasi bejegyzes megmaradt' }
foreach ($lnk in @($NewDesktop, $NewStart) + $OldLinks) { if (Test-Path $lnk) { Fail "parancsikon maradt: $lnk" } }
if (-not (Test-Path (Join-Path $NewCfg 'settings.json'))) { Fail 'az eltavolitas torolte a beallitasokat' }
if (Test-Path (Join-Path $NewCfg 'ffmpeg')) { Fail 'a letoltott FFmpeg az eltavolitas utan is megmaradt' }
Remove-Item $NewCfg -Recurse -Force

Write-Host 'MINDEN FRISSITES-TESZT SIKERES (MediaGrab 1.2.1 -> BlokiMusic)'
