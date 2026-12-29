# US-36: Microsoft's own check of a package before it is sent in (Windows App Certification Kit, part of the SDK).
# The Store runs the same one. Only what it calls required decides; the rest is information (the unsigned files,
# for one: the Store signs the whole package).
param([Parameter(Mandatory = $true)][string]$Package, [Parameter(Mandatory = $true)][string]$Report)
$ErrorActionPreference = 'Stop'
$kit = 'C:\Program Files (x86)\Windows Kits\10\App Certification Kit\appcert.exe'
if (-not (Test-Path $kit)) { throw "Nincs meg: $kit" }
$Report = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Report)
& $kit reset | Out-Host
& $kit test -appxpackagepath (Resolve-Path $Package).Path -reportoutputpath $Report | Out-Host
if (-not (Test-Path $Report)) { throw "TESZT HIBA: nem keszult jelentes (appcert: $LASTEXITCODE)" }
[xml]$xml = Get-Content $Report -Encoding utf8
$bad = 0
foreach ($test in $xml.SelectNodes('//TEST')) {
    $result = "$($test.RESULT.InnerText)".Trim()
    $optional = $test.OPTIONAL -eq 'TRUE'
    Write-Host ('{0,-8} {1}{2}' -f $result, $test.NAME, $(if ($optional) { ' (nem kotelezo)' }))
    if ($result -notin 'PASS', 'NOT_RUN') {
        $test.SelectNodes('.//MESSAGE') | Select-Object -First 15 | ForEach-Object { Write-Host "           $($_.TEXT)" }
    }
    if ($result -eq 'FAIL' -and -not $optional) { $bad++ }
}
Write-Host "Osszesitve: $($xml.REPORT.OVERALL_RESULT)"
if ($bad) { throw "TESZT HIBA: $bad kotelezo ellenorzes nem sikerult" }
