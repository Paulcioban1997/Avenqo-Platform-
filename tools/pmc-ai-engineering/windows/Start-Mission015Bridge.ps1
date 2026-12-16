<#
.SYNOPSIS
  Starts the local mission015 bridge (:8772 -> V4 :8773). ChatGPT stays on the existing
  n8n Secure MCP Tunnel; this process is PRIVATE (127.0.0.1 only).
  Loads DPAPI secrets into THIS process environment only (never argv, never chat).
  Uses pythonw + CREATE_NO_WINDOW (no console flash). Cursor Local NOT required.
#>
param(
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [int]$Port = 8772,
    [string]$Upstream = ''
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$env:PMC_NO_CONSOLE = '1'
$log = Join-Path $Root 'data\logs\mission015-bridge.log'
$secretsDir = Join-Path $Root 'data\secrets'
$envMap = @{
    PMC_NO_CONSOLE = '1'
    PYTHONUTF8 = '1'
    PYTHONIOENCODING = 'utf-8'
}
if (Test-Path -LiteralPath $secretsDir) {
    foreach ($f in Get-ChildItem -LiteralPath $secretsDir -Filter '*.dpapi') {
        $name = [System.IO.Path]::GetFileNameWithoutExtension($f.Name)
        try {
            $val = (Unprotect-PmcSecret -Path $f.FullName).Trim()
            if ($val.ToLowerInvariant().StartsWith('bearer ')) { $val = $val.Substring(7).Trim() }
            Set-Item -Path ("Env:" + $name) -Value $val
            $envMap[$name] = $val
        }
        catch { Write-PmcLog -Message "Could not decrypt $name (wrong Windows user?)" -Level 'WARN' -LogFile $log }
    }
}
if (-not $env:PMC_MISSION015_TOKEN) {
    Write-PmcLog -Message 'PMC_MISSION015_TOKEN missing (set via Set-PmcSecret.ps1). Refusing to start.' -Level 'ERROR' -LogFile $log
    exit 2
}
if (-not $env:PMC_V4_MCP_BEARER) {
    Write-PmcLog -Message 'PMC_V4_MCP_BEARER missing; refusing to fall back to edge token (keep distinct).' -Level 'ERROR' -LogFile $log
    exit 2
}
if ($env:PMC_V4_MCP_BEARER -eq $env:PMC_MISSION015_TOKEN) {
    Write-PmcLog -Message 'WARN: PMC_V4_MCP_BEARER equals PMC_MISSION015_TOKEN (allowed by code fallback; prefer distinct).' -Level 'WARN' -LogFile $log
}
if ($Upstream) { $env:PMC_V4_MCP_URL = $Upstream; $envMap['PMC_V4_MCP_URL'] = $Upstream }
elseif (-not $env:PMC_V4_MCP_URL) { $env:PMC_V4_MCP_URL = 'http://127.0.0.1:8773'; $envMap['PMC_V4_MCP_URL'] = 'http://127.0.0.1:8773' }
else { $envMap['PMC_V4_MCP_URL'] = $env:PMC_V4_MCP_URL }

# Refuse to start if legacy Mission015 owns the port (016 conflict); kill legacy only.
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -and ($_.CommandLine -match 'pmc_mission_015\.py')
} | ForEach-Object {
    Write-PmcLog -Message ("Stopping legacy pmc_mission_015.py pid=" + $_.ProcessId) -Level 'WARN' -LogFile $log
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 1

$py = Get-PmcPythonW -Root $Root
$argsList = @('-m', 'pmc_ai', 'bridge-mission015', '--host', '127.0.0.1', '--port', "$Port")
Write-PmcLog -Message ("Starting mission015 bridge (hidden) on 127.0.0.1:$Port -> $($env:PMC_V4_MCP_URL)/mcp") -LogFile $log
$app = Join-Path $Root 'app'
$p = Start-PmcNoWindowProcess -FilePath $py -ArgumentList $argsList -WorkingDirectory $app -Environment $envMap
Write-PmcLog -Message ("bridge started pid=" + $p.Id) -LogFile $log
exit 0
