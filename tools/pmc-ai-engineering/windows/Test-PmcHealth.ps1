<#
.SYNOPSIS
  Read-only health check of the PMC AI Engineering stack. Prints JSON, exit 0 = all healthy, 3 = something down.
#>
param(
    [int[]]$ServicePorts = @(8768, 8769, 8770, 8771),
    [int]$McpPort = 0,
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [int]$OllamaPort = 11434,
    [int]$N8nPort = 5678,
    [switch]$SkipDocker
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding

# The installer may have chosen another MCP port after a conflict: the single source of truth is config\pmc-ai.json.
if ($McpPort -eq 0) {
    $McpPort = 8772
    $cfgFile = Join-Path $Root 'config\pmc-ai.json'
    if (Test-Path -LiteralPath $cfgFile) {
        try { $cfgPort = [int]((Read-TextTolerant -Path $cfgFile) | ConvertFrom-Json).ports.mcp; if ($cfgPort -gt 0) { $McpPort = $cfgPort } } catch { }
    }
}

$checks = @()
foreach ($p in $ServicePorts) {
    $checks += [pscustomobject]@{ name = "pmc-service-$p"; ok = (Test-TcpPort -Port $p) }
}
$checks += [pscustomobject]@{ name = "mcp-$McpPort"; ok = (Test-HttpOk -Url "http://127.0.0.1:$McpPort/healthz") }
$checks += [pscustomobject]@{ name = "ollama-$OllamaPort"; ok = (Test-HttpOk -Url "http://127.0.0.1:$OllamaPort/api/tags") }
$checks += [pscustomobject]@{ name = "n8n-$N8nPort"; ok = (Test-HttpOk -Url "http://127.0.0.1:$N8nPort/healthz") }
if (-not $SkipDocker) {
    $dockerOk = $false
    $d = Get-Command docker -ErrorAction SilentlyContinue
    if ($d) {
        try { & docker info --format '{{.ServerVersion}}' 2>$null | Out-Null; $dockerOk = ($LASTEXITCODE -eq 0) } catch { $dockerOk = $false }
    }
    $checks += [pscustomobject]@{ name = 'docker'; ok = $dockerOk }
}
$allOk = -not ($checks | Where-Object { -not $_.ok })
[pscustomobject]@{ healthy = [bool]$allOk; checked_at = (Get-Date).ToString('o'); checks = $checks } | ConvertTo-Json -Depth 4
if ($allOk) { exit 0 } else { exit 3 }
