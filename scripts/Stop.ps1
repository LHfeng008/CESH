. "$PSScriptRoot\common.ps1"
$ready = Join-Path $ProjectRoot 'logs\worker.ready'
if (!(Test-Path $ready)) { Write-Output 'Worker offline'; return }
[IO.File]::WriteAllText("$ProjectRoot\logs\worker.stop",'stop')
for ($i=0;$i -lt 60;$i++) {
    if (!(Test-Path $ready)) { Write-Output 'Worker stopped'; return }
    Start-Sleep -Seconds 1
}
throw 'Stop acknowledgement timed out. Inspect worker logs.'
