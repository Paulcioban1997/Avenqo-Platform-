<#
.SYNOPSIS
  Stores a secret encrypted with Windows DPAPI (current user) under <Root>\data\secrets\<Name>.dpapi.
  The value is typed at a hidden prompt: it never appears in history, logs, argv or the repository.
.EXAMPLE
  .\Set-PmcSecret.ps1 -Name PMC_GITHUB_TOKEN     # fine-grained token: contents:read + checks:read only
#>
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Z][A-Z0-9_]{2,60}$')][string]$Name,
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4')
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$secret = Read-Host -AsSecureString -Prompt "Value for $Name (hidden)"
if ($secret.Length -lt 8) { throw 'Secret looks too short; aborting.' }
$path = Join-Path (Join-Path (Join-Path $Root 'data') 'secrets') ($Name + '.dpapi')
Protect-PmcSecret -Secret $secret -Path $path
Write-Host "Stored DPAPI-protected secret at $path (only this Windows user on this PC can decrypt it)."
