# Installer acceptance test (runs on the GitHub Actions Windows machine).
# US-22: per-user install + uninstall entry; US-23: desktop + Start menu shortcuts; US-24: app self-test.
param([Parameter(Mandatory = $true)][string]$Setup)
$ErrorActionPreference = 'Stop'
$AppId = '{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}_is1'
$RegKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$AppId"
$Desktop = Join-Path ([Environment]::GetFolderPath('Desktop')) 'BlokiMusic.lnk'
$StartMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'BlokiMusic.lnk'
$Shell = New-Object -ComObject WScript.Shell

function Step($text) { Write-Host "== $text" }
function Fail($text) { throw "TESZT HIBA: $text" }

function Install($tasks) {
    $log = Join-Path $env:RUNNER_TEMP "install-$([guid]::NewGuid()).log"
    $p = Start-Process $Setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/TASKS=$tasks", "/LOG=$log" -Wait -PassThru
    if ($p.ExitCode -ne 0) { Get-Content $log -Tail 40; Fail "telepito kilepesi kod: $($p.ExitCode)" }
    if (-not (Test-Path $RegKey)) { Fail 'nincs eltavolitasi bejegyzes (Alkalmazasok lista)' }
    $dir = (Get-ItemProperty $RegKey).InstallLocation
    $exe = Join-Path $dir 'BlokiMusic.exe'
    if (-not (Test-Path $exe)) { Fail "nincs telepitett exe: $exe" }
    if ($dir -notlike "$env:LOCALAPPDATA*") { Fail "nem a felhasznaloi mappaba telepult: $dir" }
    return $exe
}

function Uninstall($exe) {
    $cmd = (Get-ItemProperty $RegKey).UninstallString.Trim('"')
    Start-Process $cmd -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
    # the uninstaller hands over to a temp copy, so wait until the files are really gone
    for ($i = 0; $i -lt 60 -and ((Test-Path $exe) -or (Test-Path $RegKey)); $i++) { Start-Sleep 1 }
    if (Test-Path $exe) { Fail 'az exe az eltavolitas utan is megmaradt' }
    if (Test-Path (Join-Path (Split-Path $exe) 'deno\deno.exe')) { Fail 'a deno az eltavolitas utan is megmaradt' }
    if (Test-Path $RegKey) { Fail 'az eltavolitasi bejegyzes megmaradt' }
    if (Test-Path $StartMenu) { Fail 'a Start menu parancsikon megmaradt' }
    if (Test-Path $Desktop) { Fail 'az asztali parancsikon megmaradt' }
}

Step '1. telepites asztali ikonnal'
$exe = Install 'desktopicon'
foreach ($lnk in @($Desktop, $StartMenu)) {
    if (-not (Test-Path $lnk)) { Fail "hianyzo parancsikon: $lnk" }
    $target = $Shell.CreateShortcut($lnk).TargetPath
    if ($target -ne $exe) { Fail "rossz cel: $lnk -> $target" }
}
Write-Host "   telepitve: $exe; parancsikonok rendben"

Step '2. a telepitett program onellenorzese'
$out = Join-Path $env:RUNNER_TEMP 'selftest.txt'
$env:BLOKIMUSIC_SELFTEST_OUT = $out
$p = Start-Process $exe -ArgumentList '--self-test' -Wait -PassThru
if (Test-Path $out) { Get-Content $out }
if ($p.ExitCode -ne 0) { Fail "self-test kilepesi kod: $($p.ExitCode)" }
# US-41: deno (JavaScript-futtato a YouTube-hoz) a program mellett, a licencevel
$denoDir = Join-Path (Split-Path $exe) 'deno'
foreach ($f in 'deno.exe', 'LICENSE.md') {
    if (-not (Test-Path (Join-Path $denoDir $f))) { Fail "hianyzik: deno\$f" }
}
if ((Get-Content $out -Raw) -notmatch 'js deno \d') { Fail 'a program nem latja a denot' }

# US-59: az elso inditas a Windows nyelvet koveti: magyar Windowson magyar, minden mason angol
$language = if ((Get-UICulture).TwoLetterISOLanguageName -eq 'hu') { 'hu' } else { 'en' }
if (-not (Get-Content $out -Raw).Contains("language $language ")) { Fail "nem a Windows nyelven indul (vart: $language)" }

Step '3. eltavolitas'
# US-63: a munkamappa a felkesz letoltesekkel egyutt eltunik, a beallitasok maradnak
$work = Join-Path $env:LOCALAPPDATA 'BlokiMusic\munka'
New-Item -ItemType Directory -Force (Join-Path $work '.blokimusic-proba') | Out-Null
Set-Content (Join-Path $work '.blokimusic-proba\film.mp4.part') 'felkesz'
$kept = Join-Path $env:APPDATA 'BlokiMusic\eltavolitas-proba.txt'
New-Item -ItemType Directory -Force (Split-Path $kept) | Out-Null
Set-Content $kept 'marad'
Uninstall $exe
for ($i = 0; $i -lt 10 -and (Test-Path (Split-Path $work)); $i++) { Start-Sleep 1 }
if (Test-Path (Split-Path $work)) { Fail "a munkamappa az eltavolitas utan is megmaradt: $work" }
if (-not (Test-Path $kept)) { Fail 'az eltavolito a beallitasok mappajat is torolte' }
Remove-Item $kept

Step '4. telepites asztali ikon nelkul'
$exe = Install ''
if (Test-Path $Desktop) { Fail 'asztali ikon keszult, pedig nem kertuk' }
if (-not (Test-Path $StartMenu)) { Fail 'Start menu parancsikon hianyzik' }
Uninstall $exe

Write-Host 'MINDEN TELEPITO-TESZT SIKERES'
