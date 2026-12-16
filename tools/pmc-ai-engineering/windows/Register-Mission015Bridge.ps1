<#
.SYNOPSIS
  Registers a current-user scheduled task for the mission015 bridge (loopback :8772 -> V4 :8773).
  Keeps ChatGPT on the existing OpenAI Secure MCP Tunnel -> n8n; does NOT publish 8772/8773/11434.
  Does not modify Install-PMC-V4 / Update-PmcAi. Use -WhatIf to preview. -Unregister to remove.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [switch]$Unregister,
    [switch]$ReplaceExisting,
    [string]$TaskPrefix = ''
)
. (Join-Path $PSScriptRoot 'Common.ps1')
$TaskPrefix = Get-PmcTaskPrefix -Root $Root -Explicit $TaskPrefix
$bridgeName = $TaskPrefix + '-Mission015-Bridge'
$scriptDir = Join-Path $Root 'app\windows'
# Prefer scripts shipped next to this file when registering from a checkout before Apply copies them.
if (-not (Test-Path -LiteralPath (Join-Path $scriptDir 'Start-Mission015Bridge.ps1'))) {
    $scriptDir = $PSScriptRoot
}
$ps = (Get-Command powershell.exe -ErrorAction SilentlyContinue)
$exe = if ($ps) { $ps.Source } else { 'powershell.exe' }

if ($Unregister) {
    if ($PSCmdlet.ShouldProcess($bridgeName, 'Unregister-ScheduledTask')) {
        Unregister-ScheduledTask -TaskName $bridgeName -Confirm:$false -ErrorAction SilentlyContinue
    }
    return
}

$bridgeArgs = '-NoProfile -NoLogo -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Root "{1}"' -f `
    (Join-Path $scriptDir 'Start-Mission015Bridge.ps1'), $Root
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$action = New-ScheduledTaskAction -Execute $exe -Argument $bridgeArgs
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Days 365) -MultipleInstances IgnoreNew -Hidden

if ((Get-ScheduledTask -TaskName $bridgeName -ErrorAction SilentlyContinue) -and -not $ReplaceExisting) {
    throw "Scheduled task '$bridgeName' already exists and was NOT touched. Pass -ReplaceExisting if you own it."
}
if ($PSCmdlet.ShouldProcess($bridgeName, 'Register-ScheduledTask')) {
    Register-ScheduledTask -TaskName $bridgeName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
}
Write-Host ("Registered $bridgeName. Start: Start-ScheduledTask -TaskName $bridgeName")
Write-Host 'Private ports only: 8772 bridge, 8773 V4, 11434 Ollama. Preserve OpenAI Secure MCP Tunnel -> :5678/mcp-server/http.'
