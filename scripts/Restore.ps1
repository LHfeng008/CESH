param([Parameter(Mandatory)][string]$Source,[Parameter(Mandatory)][string]$Target)
. "$PSScriptRoot\common.ps1"
& $Python -m cesh restore $Source $Target
exit $LASTEXITCODE
