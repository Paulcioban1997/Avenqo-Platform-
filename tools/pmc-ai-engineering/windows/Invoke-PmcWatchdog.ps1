<#
.SYNOPSIS
  One watchdog pass: probes services (8768-8771, MCP, Ollama, n8n, Docker per config) and restarts dead ones with
  backoff + attempt limits (see config "services"). Safe to run every 2 minutes; a lock prevents overlap.
#>
param([string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'), [switch]$DryRun)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$log = Join-Path $Root 'data\logs\watchdog.log'
$env:PMC_AI_CONFIG = Join-Path $Root 'config\pmc-ai.json'
$py = Get-PmcPython -Root $Root
Set-Location -LiteralPath (Join-Path $Root 'app')
$a = @('-m', 'pmc_ai', 'watchdog')
if ($DryRun) { $a += '--dry-run' }
$out = & $py @a 2>&1 | Out-String
Write-PmcLog -Message ("watchdog exit=$LASTEXITCODE " + ($out -replace "\s+", ' ')) -LogFile $log
exit 0
