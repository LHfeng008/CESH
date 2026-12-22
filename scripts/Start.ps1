. "$PSScriptRoot\common.ps1"
& $Python -m cesh init
if ($LASTEXITCODE) { throw 'Migration failed' }
$folder = Join-Path $ProjectRoot 'logs'
[void][IO.Directory]::CreateDirectory($folder)
$tag = [guid]::NewGuid().ToString('N')
$env:CESH_START_TAG = $tag
$worker = Start-Process $Python -ArgumentList '-m','cesh','serve' -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput "$folder\$tag.out.log" -RedirectStandardError "$folder\$tag.err.log"
while (!$worker.HasExited) {
    if ((Get-Content "$folder\worker.ready" -ErrorAction SilentlyContinue) -eq $tag) { Write-Output "CESH ready PID $($worker.Id)"; return }
    Start-Sleep -Milliseconds 200
}
throw "Worker exited. See logs/$tag.err.log"
