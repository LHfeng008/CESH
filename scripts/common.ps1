$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
Set-Location -LiteralPath $ProjectRoot
