<#
.SYNOPSIS
  Starts the local mission015 bridge (:8772 -> V4 :8773). ChatGPT stays on the existing
  n8n Secure MCP Tunnel; this process is PRIVATE (127.0.0.1 only).
  Loads DPAPI secrets into THIS process environment only (never argv, never chat).
  Cursor Local is NOT required - use Register-Mission015Bridge.ps1 for a logon task.
#>
param(
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [int]$Port = 8772,
    [string]$Upstream = ''
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$log = Join-Path $Root 'data\logs\mission015-bridge.log'
$secretsDir = Join-Path $Root 'data\secrets'
if (Test-Path -LiteralPath $secretsDir) {
    foreach ($f in Get-ChildItem -LiteralPath $secretsDir -Filter '*.dpapi') {
        $name = [System.IO.Path]::GetFileNameWithoutExtension($f.Name)
        try { Set-Item -Path ("Env:" + $name) -Value (Unprotect-PmcSecret -Path $f.FullName) }
        catch { Write-PmcLog -Message "Could not decrypt $name (wrong Windows user?)" -Level 'WARN' -LogFile $log }
    }
}
if (-not $env:PMC_MISSION015_TOKEN) {
    Write-PmcLog -Message 'PMC_MISSION015_TOKEN missing (set via Set-PmcSecret.ps1). Refusing to start.' -Level 'ERROR' -LogFile $log
    exit 2
}
if (-not $env:PMC_V4_MCP_BEARER) {
    $env:PMC_V4_MCP_BEARER = $env:PMC_MISSION015_TOKEN
}
if ($Upstream) { $env:PMC_V4_MCP_URL = $Upstream }
elseif (-not $env:PMC_V4_MCP_URL) { $env:PMC_V4_MCP_URL = 'http://127.0.0.1:8773' }

$py = Get-PmcPython -Root $Root
$argsList = @('-m', 'pmc_ai', 'bridge-mission015', '--host', '127.0.0.1', '--port', "$Port")
Write-PmcLog -Message ("Starting mission015 bridge on 127.0.0.1:$Port -> $($env:PMC_V4_MCP_URL)/mcp (tokens not logged)") -LogFile $log
Set-Location -LiteralPath (Join-Path $Root 'app')
& $py @argsList 2>&1 | ForEach-Object { Write-PmcLog -Message "$_" -LogFile $log }
exit $LASTEXITCODE
