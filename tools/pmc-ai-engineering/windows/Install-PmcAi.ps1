<#
.SYNOPSIS
  First-time install into %USERPROFILE%\PMC-AI-Engineering-V4 (layout: app\ config\ data\ venv\ backups\).
  Nothing is overwritten if it already exists. Run from a checkout of the repository.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Bundle,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSha256,
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [string]$Approve = ''
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
foreach ($d in @('config', 'data', 'data\logs', 'data\secrets', 'backups')) { New-Item -ItemType Directory -Force -Path (Join-Path $Root $d) | Out-Null }

$py = Get-PmcPython -Root $Root
$ver = & $py -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$ver -lt [version]'3.10') { throw "Python $ver found; 3.10+ required." }
if (-not (Test-Path -LiteralPath (Join-Path $Root 'venv'))) { & $py -m venv (Join-Path $Root 'venv') }

& (Join-Path $PSScriptRoot 'Update-PmcAi.ps1') -Bundle $Bundle -ExpectedSha256 $ExpectedSha256 -Root $Root -Approve $Approve -SkipTasks
if ($LASTEXITCODE -ne 0) { throw 'Install aborted (see messages above).' }

$cfg = Join-Path $Root 'config\pmc-ai.json'
if (-not (Test-Path -LiteralPath $cfg)) {
    $example = Read-TextTolerant -Path (Join-Path $Root 'app\config\pmc-ai.example.json')
    Write-Utf8NoBom -Path $cfg -Text $example
    Write-Host "Created $cfg - EDIT repos[...].path and models[] to match your PC before starting."
}
Write-Host ''
Write-Host 'Next steps (each is explicit, nothing starts by itself):'
Write-Host '  1. python -m pmc_ai set-owner-pin            (from Root\app, PIN for authorize_publish/deploy)'
Write-Host '  2. python -m pmc_ai token-create --name chatgpt --scopes read,write,approve   (token shown once; store it in your connector)'
Write-Host '  3. .\Set-PmcSecret.ps1 -Name PMC_GITHUB_TOKEN   (optional, read-only CI status for the deploy gate)'
Write-Host '  4. .\Register-PmcTasks.ps1'
Write-Host '  5. .\Run-Validation.ps1                      (the only way to learn what really works on this PC)'
