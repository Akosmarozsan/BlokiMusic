# US-34: the winget package really installs, is recognised and uninstalls (GitHub Actions Windows machine).
# The files name the published installer, so this downloads it from the release and checks its SHA-256.
param([Parameter(Mandatory = $true)][string]$Manifest, [Parameter(Mandatory = $true)][string]$Version)
$ErrorActionPreference = 'Stop'
$RegKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}_is1'

function Winget {
    Write-Host "== winget $args"
    # no progress bars in the log; the exit code decides
    & winget.exe @args --disable-interactivity | Where-Object { $_ -notmatch '[█▒]|^\s*[-\\|/]?\s*$' } | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "TESZT HIBA: winget $($args[0]): $LASTEXITCODE" }
}

# the machine's own winget may be too old to know the format of the files, and then it warns about every one
Install-Module Microsoft.WinGet.Client -Scope CurrentUser -Force
Repair-WinGetPackageManager -Latest -Force
Write-Host "winget $(winget.exe --version)"
Winget validate --manifest $Manifest
Winget settings --enable LocalManifestFiles
# Files on the disk are no trusted source for winget, so SmartScreen would ask about the unsigned installer and
# nobody is here to click. What comes from winget's own store is marked as trusted. Microsoft's own trial of a
# package sets the same on the test machine (winget-pkgs, Tools/SandboxTest.ps1).
$risk = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\Associations'
New-Item $risk -Force | Out-Null
New-ItemProperty $risk -Name ModRiskFileTypes -Value '.exe' -Force | Out-Null
# without --silent: what a user gets who only types the command
$install = Start-Process winget.exe -ArgumentList 'install', '--manifest', $Manifest, '--accept-package-agreements',
    '--accept-source-agreements', '--disable-interactivity' -NoNewWindow -PassThru
if (-not $install.WaitForExit(180000)) {
    # something waits for a click: say what is on the screen
    Get-Process | Where-Object { $_.MainWindowTitle -or $_.Name -match 'BlokiMusic|winget|smartscreen|consent' } |
        Format-Table Id, Name, StartTime, MainWindowTitle -AutoSize | Out-Host
    throw 'TESZT HIBA: a telepites 3 perc alatt sem ert veget'
}
if ($install.ExitCode -ne 0) { throw "TESZT HIBA: winget install: $($install.ExitCode)" }

if (-not (Test-Path $RegKey)) { throw 'TESZT HIBA: nincs eltavolitasi bejegyzes' }
$app = Get-ItemProperty $RegKey
$exe = Join-Path $app.InstallLocation 'BlokiMusic.exe'
if ($app.DisplayVersion -ne $Version) { throw "TESZT HIBA: a telepitett verzio $($app.DisplayVersion), nem $Version" }
if ($app.InstallLocation -notlike "$env:LOCALAPPDATA*") { throw "TESZT HIBA: nem a felhasznaloi mappaba telepult: $($app.InstallLocation)" }
$p = Start-Process $exe -ArgumentList '--self-test' -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "TESZT HIBA: self-test: $($p.ExitCode)" }

# found by the ProductCode of the files, not by its name
Winget uninstall --manifest $Manifest --silent --accept-source-agreements
for ($i = 0; $i -lt 60 -and ((Test-Path $exe) -or (Test-Path $RegKey)); $i++) { Start-Sleep 1 }
if ((Test-Path $exe) -or (Test-Path $RegKey)) { throw 'TESZT HIBA: az eltavolitas utan is megmaradt' }
Write-Host 'A WINGET-PROBA SIKERES'
