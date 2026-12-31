[CmdletBinding(SupportsShouldProcess,ConfirmImpact='High')]
param()
$ErrorActionPreference='Stop'
$dest=Join-Path $PSScriptRoot 'state/phase2c1/power'
$marker=Join-Path $dest 'active.json'
$info=Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
$original=([guid]::Parse($info.original)).ToString()
$clone=([guid]::Parse($info.clone)).ToString()
$backup=Join-Path $dest ($clone+'.pow')
if((Get-FileHash -LiteralPath $backup).Hash -ne $info.hash){throw 'Backup hash mismatch'}
if(!$PSCmdlet.ShouldProcess($original,'Re-activate the untouched original scheme')){return}
$all=powercfg.exe /list | Out-String
if($LASTEXITCODE -ne 0){throw 'Cannot enumerate plans'}
if($all -notmatch [regex]::Escape($original)){
    powercfg.exe /import $backup $original
    if($LASTEXITCODE -ne 0){throw 'Cannot import backup'}
}
powercfg.exe /setactive $original
if($LASTEXITCODE -ne 0){throw 'Cannot reactivate original'}
$active=powercfg.exe /getactivescheme|Out-String
if($active -notmatch [regex]::Escape($original)){throw 'Verification failed'}
Rename-Item -LiteralPath $marker -NewName ($clone+'.restored.json')
