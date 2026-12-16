<#
.SYNOPSIS
  Option A (preferred): overwrite ONLY PMC_MISSION015_TOKEN from your clipboard
  (copy the Value from n8n credential "PMC Autonomous Developer 015" first).
  Does NOT touch PMC_V4_MCP_BEARER (must stay a distinct V4 MCP pmc_ bearer).
  Never prints the secret. Never sends it to chat.
#>
[CmdletBinding()]
param(
    [string]$Root = 'C:\Users\paulm\PMC-AI-Engineering-V4'
)
. (Join-Path $Root 'app\windows\Common.ps1')
Initialize-PmcEncoding
$clip = Get-Clipboard -Raw
if ([string]::IsNullOrWhiteSpace($clip) -or $clip.Trim().Length -lt 8) {
    throw 'Clipboard empty/short. In n8n: Credentials -> PMC Autonomous Developer 015 -> copy Value, then re-run this script.'
}
$val = $clip.Trim()
if ($val.ToLowerInvariant().StartsWith('bearer ')) { $val = $val.Substring(7).Trim() }
Set-Clipboard -Value ''   # clear clipboard ASAP
$sec = ConvertTo-SecureString $val -AsPlainText -Force
$path = Join-Path $Root 'data\secrets\PMC_MISSION015_TOKEN.dpapi'
Protect-PmcSecret -Secret $sec -Path $path
$sec = $null; $val = $null
Write-Host "Stored DPAPI: $path (PMC_V4_MCP_BEARER left unchanged — distinct upstream bearer)."
# Kill orphans (legacy V3 + duplicate bridges) then start one clean process
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'pmc_mission_015\.py|bridge-mission015' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
$task = 'PMC-V4-Mission015-Bridge'
Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
Start-Process -FilePath 'powershell.exe' -ArgumentList @(
    '-NoProfile','-ExecutionPolicy','Bypass','-WindowStyle','Hidden',
    '-File', (Join-Path $Root 'app\windows\Start-Mission015Bridge.ps1'),
    '-Root', $Root
) -WindowStyle Hidden
Start-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
Write-Host "Bridge restarted clean. Run: & '$Root\app\windows\Prove-Mission015Bridge.ps1'"
