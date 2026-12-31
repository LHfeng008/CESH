param([Parameter(Mandatory)][ValidateSet('Install','Uninstall','Check')][string]$Action)
$ErrorActionPreference='Stop'
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
if ($identity.User.Value -ne (Get-Content -LiteralPath "$PSScriptRoot\state\phase2b\operator.sid" -Raw).Trim()){throw 'Unexpected operator'}
$name='CESH-2B-Local'
$path=(Resolve-Path -LiteralPath "$PSScriptRoot\Start-CESH.cmd").Path
$task=Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction SilentlyContinue
if($task -and ($task.Actions.Execute -ne $path -or $task.Description -ne 'CESH local operator 2B')){throw 'Task name already in use by a different owner'}
if($Action -eq 'Check'){if($task){$task.State}else{'Not installed'};return}
if($Action -eq 'Install' -and !$task){
    if(Get-ScheduledTask | Where-Object {$_.Actions.Execute -contains $path}){throw 'Existing startup task'}
    $trigger=New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
    $principal=New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
    $cmd=New-ScheduledTaskAction -Execute $path -WorkingDirectory $PSScriptRoot
    Register-ScheduledTask -TaskName $name -TaskPath '\' -Trigger $trigger -Principal $principal -Action $cmd -Description 'CESH local operator 2B'
}
if($Action -eq 'Uninstall' -and $task){Unregister-ScheduledTask -TaskPath '\' -TaskName $name -Confirm:$false}

