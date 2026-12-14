# Shared helpers for PMC AI Engineering Windows scripts.
# ASCII only on purpose: Windows PowerShell 5.1 reads BOM-less files as ANSI, so any non-ASCII
# character here could be corrupted. Files are written by this repo as UTF-8 without BOM.
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

function Initialize-PmcEncoding {
    try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
    $OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
}

function Write-Utf8NoBom {
    param([Parameter(Mandatory)][string]$Path, [Parameter(Mandatory)][AllowEmptyString()][string]$Text)
    $dir = Split-Path -Parent $Path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    [System.IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($false)))
}

function Read-TextTolerant {
    # Reads text and strips a UTF-8 BOM if one is present (PowerShell 5.1 Set-Content -Encoding UTF8 adds one).
    param([Parameter(Mandatory)][string]$Path)
    $bytes = [System.IO.File]::ReadAllBytes($Path)
    $start = 0
    if ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF) { $start = 3 }
    return [System.Text.Encoding]::UTF8.GetString($bytes, $start, $bytes.Length - $start)
}

function Write-PmcLog {
    param([string]$Message, [string]$Level = 'INFO', [string]$LogFile)
    $line = '{0} [{1}] {2}' -f (Get-Date).ToString('yyyy-MM-ddTHH:mm:ssK'), $Level, $Message
    Write-Host $line
    if ($LogFile) {
        $dir = Split-Path -Parent $LogFile
        if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
        [System.IO.File]::AppendAllText($LogFile, $line + [Environment]::NewLine, (New-Object System.Text.UTF8Encoding($false)))
    }
}

function Test-TcpPort {
    param([string]$HostName = '127.0.0.1', [Parameter(Mandatory)][int]$Port, [int]$TimeoutMs = 1500)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect($HostName, $Port, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne($TimeoutMs, $false)) { return $false }
        $client.EndConnect($iar)
        return $client.Connected
    } catch { return $false } finally { $client.Close() }
}

function Test-HttpOk {
    param([Parameter(Mandatory)][string]$Url, [int]$TimeoutSec = 5)
    try {
        $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec $TimeoutSec
        return ([int]$r.StatusCode -ge 200 -and [int]$r.StatusCode -lt 400)
    } catch { return $false }
}

# --- DPAPI (Windows only; CurrentUser scope: only this Windows account on this PC can decrypt) ---
function Protect-PmcSecret {
    param([Parameter(Mandatory)][System.Security.SecureString]$Secret, [Parameter(Mandatory)][string]$Path)
    $enc = ConvertFrom-SecureString -SecureString $Secret
    Write-Utf8NoBom -Path $Path -Text $enc
}

function Unprotect-PmcSecret {
    param([Parameter(Mandatory)][string]$Path)
    $enc = (Read-TextTolerant -Path $Path).Trim()
    $sec = ConvertTo-SecureString -String $enc
    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { return [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Get-PmcPython {
    param([string]$Root)
    $venv = Join-Path $Root 'venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venv) { return $venv }
    $venvNix = Join-Path $Root 'venv/bin/python'
    if (Test-Path -LiteralPath $venvNix) { return $venvNix }
    foreach ($name in @('python', 'python3', 'py')) {
        $c = Get-Command $name -ErrorAction SilentlyContinue
        if ($c) { return $c.Source }
    }
    throw 'Python 3.10+ not found. Install it from the Microsoft Store or python.org, then re-run.'
}

function Get-PmcFileHash256 {
    param([Parameter(Mandatory)][string]$Path)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $fs = [System.IO.File]::OpenRead($Path)
    try { return ([System.BitConverter]::ToString($sha.ComputeHash($fs)).Replace('-', '')).ToLowerInvariant() }
    finally { $fs.Close(); $sha.Dispose() }
}
