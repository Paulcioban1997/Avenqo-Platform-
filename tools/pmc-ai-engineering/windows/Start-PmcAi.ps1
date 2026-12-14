<#
.SYNOPSIS
  Starts the PMC AI MCP server. Loads DPAPI secrets into THIS process environment only (never to disk, never to argv).
  Binds 127.0.0.1; expose it to ChatGPT through your authenticated HTTPS tunnel.
#>
param(
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [switch]$EmbeddedWorker,
    [switch]$UrlSecretPath
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$log = Join-Path $Root 'data\logs\mcp.log'
$secretsDir = Join-Path $Root 'data\secrets'
if (Test-Path -LiteralPath $secretsDir) {
    foreach ($f in Get-ChildItem -LiteralPath $secretsDir -Filter '*.dpapi') {
        $name = [System.IO.Path]::GetFileNameWithoutExtension($f.Name)
        try { Set-Item -Path ("Env:" + $name) -Value (Unprotect-PmcSecret -Path $f.FullName) }
        catch { Write-PmcLog -Message "Could not decrypt $name (wrong Windows user?)" -Level 'WARN' -LogFile $log }
    }
}
$env:PMC_AI_CONFIG = Join-Path $Root 'config\pmc-ai.json'
$py = Get-PmcPython -Root $Root
$argsList = @('-m', 'pmc_ai', 'serve')
if ($EmbeddedWorker) { $argsList += '--embedded-worker' }
if ($UrlSecretPath) { $argsList += '--url-secret-path' }
Write-PmcLog -Message "Starting MCP: $py $($argsList -join ' ')" -LogFile $log
Set-Location -LiteralPath (Join-Path $Root 'app')
& $py @argsList 2>&1 | ForEach-Object { Write-PmcLog -Message "$_" -LogFile $log }
exit $LASTEXITCODE
