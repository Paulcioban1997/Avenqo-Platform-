<#
.SYNOPSIS
  One-command, hash-verified, human-approved local update of PMC AI Engineering (code only: config\ and data\ are never touched).
.DESCRIPTION
  1. SHA-256 of the bundle must equal -ExpectedSha256 (take it from the CI job summary / PR, NOT from the same download).
  2. Every file inside is checked against MANIFEST.json; path traversal and extra files are rejected.
  3. You see what changes and must type APPROVAL (APPLY-<first 8 hex of the hash>) - or pass it via -Approve.
  4. The current app\ is backed up, swapped, self-tested; on any failure it is rolled back automatically.
.EXAMPLE
  .\Update-PmcAi.ps1 -Bundle .\pmc-ai-engineering-4.0.0.zip -ExpectedSha256 <64 hex>
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Bundle,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSha256,
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [string]$Approve = '',
    [switch]$SkipSelfTest,
    [switch]$SkipTasks,
    [string]$TaskPrefix = ''
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$TaskPrefix = Get-PmcTaskPrefix -Root $Root -Explicit $TaskPrefix
Add-Type -AssemblyName System.IO.Compression.FileSystem

$expected = $ExpectedSha256.ToLowerInvariant()
if (-not (Test-Path -LiteralPath $Bundle)) { throw "Bundle not found: $Bundle" }
$actual = Get-PmcFileHash256 -Path $Bundle
if ($actual -ne $expected) { throw "HASH MISMATCH. expected=$expected actual=$actual. Nothing was changed." }
Write-Host "Bundle hash OK: $actual"

$stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
$staging = Join-Path $Root ("staging\" + $stamp)
$appDir = Join-Path $Root 'app'
$backupDir = Join-Path $Root ("backups\app-" + $stamp)
New-Item -ItemType Directory -Force -Path $staging | Out-Null

$zip = [System.IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $Bundle).Path)
try {
    foreach ($e in $zip.Entries) {
        if ($e.FullName.EndsWith('/')) { continue }
        $n = $e.FullName
        if ($n.StartsWith('/') -or $n.Contains('..') -or $n.Contains(':') -or $n.Contains('\')) { throw "Unsafe path in bundle: $n" }
        $dest = Join-Path $staging $n
        $destDir = Split-Path -Parent $dest
        if (-not (Test-Path -LiteralPath $destDir)) { New-Item -ItemType Directory -Force -Path $destDir | Out-Null }
        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($e, $dest, $true)
    }
} finally { $zip.Dispose() }

$manifestPath = Join-Path $staging 'MANIFEST.json'
if (-not (Test-Path -LiteralPath $manifestPath)) { throw 'MANIFEST.json missing from bundle.' }
$manifest = (Read-TextTolerant -Path $manifestPath) | ConvertFrom-Json
$declared = @{}
foreach ($p in $manifest.files.PSObject.Properties) { $declared[$p.Name] = $p.Value }
foreach ($name in $declared.Keys) {
    $f = Join-Path $staging $name
    if (-not (Test-Path -LiteralPath $f)) { throw "Manifest file missing in bundle: $name" }
    if ((Get-PmcFileHash256 -Path $f) -ne $declared[$name]) { throw "File hash mismatch inside bundle: $name" }
}
$onDisk = Get-ChildItem -LiteralPath $staging -Recurse -File | ForEach-Object { $_.FullName.Substring($staging.Length + 1).Replace('\', '/') } | Where-Object { $_ -ne 'MANIFEST.json' }
foreach ($f in $onDisk) { if (-not $declared.ContainsKey($f)) { throw "File not declared in manifest: $f" } }
Write-Host ("Manifest OK: {0} files, version {1}" -f $declared.Count, $manifest.version)

$installedFiles = @{}
$oldManifestPath = Join-Path $appDir 'MANIFEST.json'
$oldVersion = '(none)'
if (Test-Path -LiteralPath $oldManifestPath) {
    $old = (Read-TextTolerant -Path $oldManifestPath) | ConvertFrom-Json
    $oldVersion = $old.version
    foreach ($p in $old.files.PSObject.Properties) { $installedFiles[$p.Name] = $p.Value }
}
$added = @($declared.Keys | Where-Object { -not $installedFiles.ContainsKey($_) })
$changed = @($declared.Keys | Where-Object { $installedFiles.ContainsKey($_) -and $installedFiles[$_] -ne $declared[$_] })
$removed = @($installedFiles.Keys | Where-Object { -not $declared.ContainsKey($_) })
Write-Host ("Installed: {0}  ->  New: {1}" -f $oldVersion, $manifest.version)
Write-Host ("  added={0} changed={1} removed={2}" -f $added.Count, $changed.Count, $removed.Count)
foreach ($x in ($changed + $added | Select-Object -First 40)) { Write-Host "   ~ $x" }
foreach ($x in ($removed | Select-Object -First 20)) { Write-Host "   - $x" }

$phrase = 'APPLY-' + $expected.Substring(0, 8)
if ($Approve -eq '') { $Approve = Read-Host "Type $phrase to install (anything else aborts)" }
if ($Approve -ne $phrase) {
    Remove-Item -LiteralPath $staging -Recurse -Force
    Write-Host 'Not approved. Nothing was changed.'
    exit 2
}

$tasks = @()
if (-not $SkipTasks -and (Get-Command Get-ScheduledTask -ErrorAction SilentlyContinue)) {
    foreach ($t in @(($TaskPrefix + '-MCP'), ($TaskPrefix + '-Watchdog'))) {
        $st = Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
        if ($st) { $tasks += $t; Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue; Disable-ScheduledTask -TaskName $t | Out-Null }
    }
}

$hadApp = Test-Path -LiteralPath $appDir
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backupDir) | Out-Null
try {
    if ($hadApp) { Move-Item -LiteralPath $appDir -Destination $backupDir }
    Move-Item -LiteralPath $staging -Destination $appDir
    if (-not $SkipSelfTest) {
        $py = Get-PmcPython -Root $Root
        Push-Location -LiteralPath $appDir
        try {
            $out = & $py -m pmc_ai selftest 2>&1 | Out-String
            if ($LASTEXITCODE -ne 0) { throw "selftest failed: $out" }
            Write-Host ($out.Trim())
        } finally { Pop-Location }
    }
    Write-Host "UPDATE OK. Backup of previous version: $backupDir"
} catch {
    Write-Host "UPDATE FAILED: $($_.Exception.Message) - rolling back" -ForegroundColor Red
    if (Test-Path -LiteralPath $appDir) { Remove-Item -LiteralPath $appDir -Recurse -Force }
    if ($hadApp -and (Test-Path -LiteralPath $backupDir)) { Move-Item -LiteralPath $backupDir -Destination $appDir }
    foreach ($t in $tasks) { Enable-ScheduledTask -TaskName $t | Out-Null }
    exit 1
}
foreach ($t in $tasks) { Enable-ScheduledTask -TaskName $t | Out-Null; Start-ScheduledTask -TaskName $t }
exit 0
