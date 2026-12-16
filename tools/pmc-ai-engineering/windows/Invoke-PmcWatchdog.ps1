<#
.SYNOPSIS
  One watchdog pass: probes services (8768-8771, MCP, Ollama, n8n, Docker per config) and restarts dead ones with
  backoff + attempt limits (see config "services"). Safe to run every 2 minutes; a lock prevents overlap.
  Runs with no console window (pythonw + PMC_NO_CONSOLE + log redirect).
#>
param([string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'), [switch]$DryRun)
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$env:PMC_NO_CONSOLE = '1'
$log = Join-Path $Root 'data\logs\watchdog.log'
$outLog = Join-Path $Root 'data\logs\watchdog-last.out.log'
$errLog = Join-Path $Root 'data\logs\watchdog-last.err.log'
$env:PMC_AI_CONFIG = Join-Path $Root 'config\pmc-ai.json'
$py = Get-PmcPythonW -Root $Root
$app = Join-Path $Root 'app'
$a = @('-m', 'pmc_ai', 'watchdog')
if ($DryRun) { $a += '--dry-run' }
try {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $py
    $psi.Arguments = ($a | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
    $psi.WorkingDirectory = $app
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.EnvironmentVariables['PMC_AI_CONFIG'] = $env:PMC_AI_CONFIG
    $psi.EnvironmentVariables['PMC_NO_CONSOLE'] = '1'
    $psi.EnvironmentVariables['PYTHONUTF8'] = '1'
    $psi.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    [void]$p.Start()
    $stdout = $p.StandardOutput.ReadToEnd()
    $stderr = $p.StandardError.ReadToEnd()
    $p.WaitForExit(240000) | Out-Null
    $code = $p.ExitCode
    [System.IO.File]::WriteAllText($outLog, $stdout, (New-Object System.Text.UTF8Encoding($false)))
    [System.IO.File]::WriteAllText($errLog, $stderr, (New-Object System.Text.UTF8Encoding($false)))
    $snip = (($stdout + ' ' + $stderr) -replace '\s+', ' ')
    if ($snip.Length -gt 500) { $snip = $snip.Substring(0, 500) }
    Write-PmcLog -Message ("watchdog exit=$code " + $snip) -LogFile $log
} catch {
    Write-PmcLog -Message ("watchdog error: " + $_.Exception.Message) -Level 'ERROR' -LogFile $log
}
exit 0
