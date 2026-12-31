[CmdletBinding(SupportsShouldProcess,ConfirmImpact='High')]
param()
$ErrorActionPreference='Stop'
function Invoke-CeshPower {
    $result = & powercfg.exe @args
    if ($LASTEXITCODE -ne 0) { throw "powercfg failed $LASTEXITCODE" }
    $result
}
$original=[regex]::Match((Invoke-CeshPower /getactivescheme | Out-String),'[0-9a-fA-F-]{36}').Value
$original=([guid]::Parse($original)).ToString()
$dest=Join-Path $PSScriptRoot 'state/phase2c1/power'
$marker=Join-Path $dest 'active.json'
if(Test-Path -LiteralPath $marker){throw 'Backup already pending. Restore the original plan first.'}
if(!$PSCmdlet.ShouldProcess($original,'Clone plan and disable AC sleep and hibernate on clone only')){return}
New-Item -Type Directory -Force -Path $dest | Out-Null
$clone=[guid]::NewGuid().ToString()
$backup=Join-Path $dest ($clone+'.pow')
Invoke-CeshPower /export $backup $original
$info=@{original=$original;clone=$clone;hash=(Get-FileHash -LiteralPath $backup).Hash}
$info|ConvertTo-Json|Set-Content -LiteralPath $marker -Encoding UTF8
Invoke-CeshPower /duplicatescheme $original $clone
Invoke-CeshPower /changename $clone 'CESH Always On AC'
Invoke-CeshPower /setacvalueindex $clone SUB_SLEEP STANDBYIDLE 0
Invoke-CeshPower /setacvalueindex $clone SUB_SLEEP HIBERNATEIDLE 0
Invoke-CeshPower /setactive $clone
