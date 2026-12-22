$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$url = 'http://127.0.0.1:8000'
function Test-Cesh {
    try {
        $status = Invoke-RestMethod "$url/api/health" -TimeoutSec 2
        $page = Invoke-WebRequest "$url/" -UseBasicParsing -TimeoutSec 2
        if ($status.version -ne '3.1' -or !$page.Content.Contains('id="root"')) { return $false }
        $asset = [regex]::Match($page.Content, 'src="(/assets/[^"]+\.js)"')
        if (!$asset.Success) { return $false }
        $bundle = Invoke-WebRequest ($url + $asset.Groups[1].Value) -UseBasicParsing -TimeoutSec 2
        return ($bundle.StatusCode -eq 200 -and $bundle.Content.Length -gt 0)
    } catch { return $false }
}
if (Test-Cesh) { Start-Process $url; exit 0 }
if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 8000 occupied by an incompatible service. Stop that service first.'
}
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$server = Start-Process -FilePath $python -ArgumentList '-m','uvicorn','app:app','--host','127.0.0.1','--port','8000' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput 'terminal.stdout.log' -RedirectStandardError 'terminal.stderr.log'
for ($i=0; $i -lt 20; $i++) {
    if (Test-Cesh) { Start-Process $url; exit 0 }
    if ($server.HasExited) { break }
    Start-Sleep -Milliseconds 500
}
throw 'CESH did not start. See terminal.stderr.log.'
