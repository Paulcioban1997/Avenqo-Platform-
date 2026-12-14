<#
.SYNOPSIS
  Registers Windows scheduled tasks (current user, least privilege, no admin needed):
    PMC-AI-MCP       at logon, restarts on failure (3 times, 1 min apart)
    PMC-AI-Watchdog  every 2 minutes
  Use -WhatIf to preview. Use -Unregister to remove.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [switch]$EmbeddedWorker,
    [switch]$Unregister
)
. (Join-Path $PSScriptRoot 'Common.ps1')
$scriptDir = Join-Path $Root 'app\windows'
$ps = (Get-Command powershell.exe -ErrorAction SilentlyContinue)
$exe = if ($ps) { $ps.Source } else { 'powershell.exe' }
$names = @('PMC-AI-MCP', 'PMC-AI-Watchdog')

if ($Unregister) {
    foreach ($n in $names) {
        if ($PSCmdlet.ShouldProcess($n, 'Unregister-ScheduledTask')) { Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue }
    }
    return
}

$worker = ''
if ($EmbeddedWorker) { $worker = ' -EmbeddedWorker' }
$mcpArgs = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Root "{1}"{2}' -f (Join-Path $scriptDir 'Start-PmcAi.ps1'), $Root, $worker
$wdArgs = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Root "{1}"' -f (Join-Path $scriptDir 'Invoke-PmcWatchdog.ps1'), $Root
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited

$mcpAction = New-ScheduledTaskAction -Execute $exe -Argument $mcpArgs
$mcpTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$mcpSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Days 365) -MultipleInstances IgnoreNew

$wdAction = New-ScheduledTaskAction -Execute $exe -Argument $wdArgs
$wdTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 2)
$wdSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew

if ($PSCmdlet.ShouldProcess('PMC-AI-MCP', 'Register-ScheduledTask')) {
    Register-ScheduledTask -TaskName 'PMC-AI-MCP' -Action $mcpAction -Trigger $mcpTrigger -Settings $mcpSettings -Principal $principal -Force | Out-Null
}
if ($PSCmdlet.ShouldProcess('PMC-AI-Watchdog', 'Register-ScheduledTask')) {
    Register-ScheduledTask -TaskName 'PMC-AI-Watchdog' -Action $wdAction -Trigger $wdTrigger -Settings $wdSettings -Principal $principal -Force | Out-Null
}
Write-Host 'Registered. Start now with: Start-ScheduledTask -TaskName PMC-AI-MCP'
