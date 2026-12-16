<#
.SYNOPSIS
  Starts the PMC AI MCP server. Loads DPAPI secrets into THIS process environment only (never to disk, never to argv).
  Binds 127.0.0.1; expose it to ChatGPT through your authenticated HTTPS tunnel.
  Uses pythonw + CREATE_NO_WINDOW so scheduled-task starts do not flash a console.
#>
param(
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [switch]$EmbeddedWorker,
    [switch]$UrlSecretPath
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$env:PMC_NO_CONSOLE = '1'
$log = Join-Path $Root 'data\logs\mcp.log'
$secretsDir = Join-Path $Root 'data\secrets'
$envMap = @{
    PMC_AI_CONFIG = (Join-Path $Root 'config\pmc-ai.json')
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
$env:PMC_AI_CONFIG = $envMap['PMC_AI_CONFIG']
$py = Get-PmcPythonW -Root $Root
$argsList = @('-m', 'pmc_ai', 'serve')
if ($EmbeddedWorker) { $argsList += '--embedded-worker' }
if ($UrlSecretPath) { $argsList += '--url-secret-path' }
Write-PmcLog -Message "Starting MCP (hidden): $py $($argsList -join ' ')" -LogFile $log
$app = Join-Path $Root 'app'
# Detach: no stdout pipes (would deadlock); CREATE_NO_WINDOW prevents flash.
$p = Start-PmcNoWindowProcess -FilePath $py -ArgumentList $argsList -WorkingDirectory $app -Environment $envMap
Write-PmcLog -Message ("MCP started pid=" + $p.Id) -LogFile $log
exit 0
