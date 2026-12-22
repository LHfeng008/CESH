. "$PSScriptRoot\common.ps1"
& $Python -m cesh init
if ($LASTEXITCODE) { throw 'Migration failed' }
$tag=[guid]::NewGuid().ToString('N')
$folder=Join-Path $ProjectRoot 'logs'
[void][IO.Directory]::CreateDirectory($folder)
$proc=Start-Process $Python -ArgumentList '-m','cesh.feeds.service' -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardError "$folder\feeds-$tag.err" -RedirectStandardOutput "$folder\feeds-$tag.out" -PassThru
Start-Sleep -Seconds 2
if ($proc.HasExited) { throw "Collector exited. See logs/feeds-$tag.err" }
Write-Output "Collector started. PID $($proc.Id)"
