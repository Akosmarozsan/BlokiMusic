# US-36: the Microsoft Store package really installs, starts, downloads and leaves nothing behind (GitHub Actions
# Windows machine). Windows only installs a signed package; the Store signs the real one, here a throwaway
# certificate does it on a copy.
param([Parameter(Mandatory = $true)][string]$Package, [Parameter(Mandatory = $true)][string]$Screens)
$ErrorActionPreference = 'Stop'
$Repo = Split-Path $PSScriptRoot
$Python = (Get-Command python).Source
$Settings = Join-Path $env:APPDATA 'BlokiMusic\settings.json'
New-Item -ItemType Directory -Force $Screens | Out-Null

function Step($text) { Write-Host "== $text" }
function Fail($text) { throw "TESZT HIBA: $text" }

function Install {
    Add-AppxPackage $Signed
    $script:App = Get-AppxPackage $Identity.Name
    if (-not $App) { Fail 'a csomag nem telepult' }
    $script:Exe = Join-Path $App.InstallLocation 'BlokiMusic.exe'
    $script:Private = Join-Path $env:LOCALAPPDATA "Packages\$($App.PackageFamilyName)"
    Write-Host "   $($App.PackageFullName)"
}

function Uninstall {
    Remove-AppxPackage $App.PackageFullName
    for ($i = 0; $i -lt 60 -and ((Test-Path $Exe) -or (Test-Path $Private)); $i++) { Start-Sleep 1 }
    if (Get-AppxPackage $Identity.Name) { Fail 'a csomag az eltavolitas utan is megmaradt' }
    if (Test-Path $Exe) { Fail "az exe az eltavolitas utan is megmaradt: $Exe" }
    if (Test-Path $Private) { Fail "a csomag sajat mappaja az eltavolitas utan is megmaradt: $Private" }
}

# Runs the lines of a batch file inside the package, as if the program itself had started them.
function InPackage([string]$name, [int]$seconds, [string[]]$lines) {
    $bat, $out, $done = 'bat', 'out.txt', 'done.txt' | ForEach-Object { Join-Path $env:RUNNER_TEMP "$name.$_" }
    Remove-Item $out, $done -ErrorAction SilentlyContinue
    @('@echo off', "cd /d $Repo", 'set PYTHONUTF8=1', "call :work >""$out"" 2>&1",
      "(echo %ERRORLEVEL%)>""$done""", 'exit /b', ':work') + $lines + 'exit /b %ERRORLEVEL%' | Set-Content $bat -Encoding ascii
    Invoke-CommandInDesktopPackage -PackageFamilyName $App.PackageFamilyName -AppId BlokiMusic `
        -Command cmd.exe -Args "/c ""$bat""" -PreventBreakaway
    for ($i = 0; $i -lt $seconds -and -not (Test-Path $done); $i++) { Start-Sleep 1 }
    if (Test-Path $out) { Get-Content $out -Encoding utf8 | Out-Host }
    if (-not (Test-Path $done)) { Fail "${name}: $seconds masodperc alatt sem ert veget" }
    Start-Sleep 1
    $code = "$(Get-Content $done)".Trim()
    if ($code -ne '0') { Fail "${name}: kilepesi kod $code" }
}

function SelfTest([string]$name) {
    $line = Join-Path $env:RUNNER_TEMP "$name-line.txt"
    InPackage $name 120 "set BLOKIMUSIC_SELFTEST_OUT=$line", "start """" /wait ""$Exe"" --self-test"
    $text = Get-Content $line -Encoding utf8 -Raw
    Write-Host "   $text"
    if ($text -notmatch 'store igen') { Fail 'a program nem veszi eszre, hogy a Store csomagjabol fut' }
    if ($text -notmatch 'js deno \d') { Fail 'a program nem latja a denot' }
    return $text
}

# Starts it the way a user does, from the Start menu, and takes a picture of the screen.
function StartMenu([string]$picture) {
    Start-Process "shell:AppsFolder\$($App.PackageFamilyName)!BlokiMusic"
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep 1
        $p = Get-Process BlokiMusic -ErrorAction SilentlyContinue | Where-Object MainWindowTitle
        if ($p) { break }
    }
    if (-not $p) { Fail 'a program a Start menubol nem indult el' }
    if ($p.Path -ne $Exe) { Fail "nem a csomag programja indult: $($p.Path)" }
    Start-Sleep 5
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $size = [Windows.Forms.Screen]::PrimaryScreen.Bounds.Size
    $image = [Drawing.Bitmap]::new($size.Width, $size.Height)
    [Drawing.Graphics]::FromImage($image).CopyFromScreen(0, 0, 0, 0, $size)
    $image.Save((Join-Path $Screens "$picture.png"))
    Write-Host "   ablak: $($p.MainWindowTitle)"
    $p.Refresh()
    if ($p.HasExited) { Fail 'a program magatol kilepett' }
    Stop-Process $p -Force
    $p.WaitForExit()
}

Step '1. alairas es telepites tiszta gepre'
if (Test-Path (Split-Path $Settings)) { Fail 'a gepen mar van BlokiMusic-beallitas' }
$Signed = Join-Path $env:RUNNER_TEMP 'proba.msix'
Copy-Item $Package $Signed
# the name and the publisher in the package; the certificate must carry the same publisher
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead($Signed)
$reader = New-Object IO.StreamReader $zip.GetEntry('AppxManifest.xml').Open()
$Identity = ([xml]$reader.ReadToEnd()).Package.Identity
$zip.Dispose()
$cert = New-SelfSignedCertificate -Type Custom -Subject $Identity.Publisher -KeyUsage DigitalSignature `
    -CertStoreLocation Cert:\CurrentUser\My -TextExtension '2.5.29.37={text}1.3.6.1.5.5.7.3.3', '2.5.29.19={text}'
$signtool = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\10.*\x64\signtool.exe' | Select-Object -Last 1
& $signtool.FullName sign /fd SHA256 /sha1 $cert.Thumbprint $Signed
if ($LASTEXITCODE) { Fail "signtool: $LASTEXITCODE" }
$cer = Join-Path $env:RUNNER_TEMP 'proba.cer'
Export-Certificate -Cert $cert -FilePath $cer | Out-Null
Import-Certificate $cer -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
Install

Step '2. inditas a Start menubol'
StartMenu '1-elso-inditas'

Step '3. a program onellenorzese'
SelfTest 'onellenorzes' | Out-Null

Step '4. letoltes a csomagban (FFmpeg a beallito varazslo modjan, valodi letoltesek)'
$log = Join-Path $env:RUNNER_TEMP 'naplo-helye.txt'
InPackage 'letoltes' 600 """$Python"" packaging\test_store.py ""$log"""
$real = Get-Content $log -Encoding utf8
if (-not (Test-Path $real)) { Fail "a naplot mas program nem talalja itt: $real" }
if (Test-Path (Split-Path $Settings)) { Fail 'a csomag a kozos beallitasmappaba is irt' }

Step '5. motorfrissites a csomagban'
InPackage 'motor' 300 'mkdir "%LOCALAPPDATA%\BlokiMusic\motorproba"', 'set TMP=%LOCALAPPDATA%\BlokiMusic\motorproba',
    'set TEMP=%TMP%', """$Python"" packaging\test_motor.py ""$Exe"""

Step '6. eltavolitas'
Uninstall

Step '7. aki eddig a weboldalrol telepitette: a beallitasai megmaradnak'
New-Item -ItemType Directory -Force (Split-Path $Settings) | Out-Null
Set-Content $Settings '{"theme": "oled", "setup_done": true, "taskbar_tip_shown": true}' -Encoding ascii
Install
if ((SelfTest 'regi-beallitas') -notmatch 'theme oled') { Fail 'a Store csomagja nem latja a mar meglevo beallitasokat' }
StartMenu '2-regi-beallitasokkal'
Uninstall
if ((Get-Content $Settings -Raw | ConvertFrom-Json).theme -ne 'oled') { Fail 'a telepitos valtozat beallitasai megvaltoztak' }

Write-Host 'A STORE-CSOMAG PROBAJA SIKERES'
