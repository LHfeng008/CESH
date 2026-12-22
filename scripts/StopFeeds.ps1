. "$PSScriptRoot\common.ps1"
Set-Content -LiteralPath "$ProjectRoot\logs\feeds.stop" -Value 'stop'
for ($i=0;$i -lt 45;$i++) {
    if (!(Test-Path "$ProjectRoot\logs\feeds.ready")) { Write-Output 'No ready collector'; return }
    Start-Sleep -Seconds 1
}
throw 'Collector has not acknowledged stop; inspect current log.'
