<#
.SYNOPSIS
  Install-PMC-V4.ps1 - single entry point to install PMC AI Engineering V4 NEXT TO an existing PMC install,
  without replacing, stopping or rewriting anything that already exists. DRY-RUN BY DEFAULT.

.DESCRIPTION
  Default (no -Apply): read-only. Detects the existing install, prerequisites, models, busy ports, scheduled-task
  collisions, adapters, n8n workflows, and prints a PASS / FAIL / NOT_RUN plan. Nothing is written (unless you
  pass -ReportPath).

  With -Apply: backs up concerned files, installs only what is missing, writes a journal that -Rollback can undo,
  imports n8n workflows WITHOUT overwriting existing ones, configures adapters through config\adapters.json,
  starts only the authorized services, runs Run-Validation.ps1 and writes a PASS/FAIL/NOT_RUN report.

  Hard rules enforced by code:
   - The existing install (-LegacyRoot), the Sandbox checkout (-SandboxRepoPath), DPAPI/secret files, Docker
     containers/networks and existing scheduled tasks/n8n workflows are NEVER written. Fingerprints before/after are compared.
   - A busy MCP port (8772 by default; 8768-8771 are only watched) never stops or replaces the old service: the owner
     (pid, name, redacted command line, healthz signature) is reported, and V4 uses a free alternative port that is
     written to config\pmc-ai.json (+ port-resolution.json, n8n URLs) and undone by -Rollback. An explicit -McpPort is never changed.
   - Nothing is downloaded. The app comes from a local bundle pinned by SHA-256. Optional prerequisite installers must
     be local files pinned by SHA-256 and are only run with -Apply -InstallPrereqs.
   - No secret is read, printed or written. DPAPI files are only fingerprinted, never decrypted.

.EXAMPLE
  # 1. Preview (changes nothing)
  .\Install-PMC-V4.ps1 -Bundle C:\Users\paulm\Downloads\pmc-ai-engineering-4.0.1.zip -ExpectedSha256 <64 hex from the CI job summary>
  # 2. Apply
  .\Install-PMC-V4.ps1 -Bundle ... -ExpectedSha256 ... -Apply
  # 3. Undo the last install (preview, then add -Apply)
  .\Install-PMC-V4.ps1 -Rollback
#>
[CmdletBinding()]
param(
    [switch]$Apply,
    [switch]$Rollback,
    [string]$Journal = 'latest',
    [string]$Root = '',
    [string]$LegacyRoot = '',
    [string]$SandboxRepoPath = '',
    [string]$Bundle = '',
    [string]$ExpectedSha256 = '',
    [int]$McpPort = 8772,
    [string]$TaskPrefix = 'PMC-V4',
    [string]$N8nContainer = 'n8n',
    [int]$N8nPort = 5678,
    [int]$OllamaPort = 11434,
    [string[]]$Start = @('mcp'),
    [string]$PrereqArtifacts = '',
    [switch]$InstallPrereqs,
    [switch]$SkipN8n,
    [switch]$SkipTasks,
    [switch]$SkipValidation,
    [switch]$ValidateOnSandbox,
    [string]$ReportPath = '',
    [int]$CommandTimeoutSec = 30
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding

# PMC_V4_PATH_OVERRIDE is discovery-only (Find-Executable / Get-FindExecutablePathEntries).
# Do NOT replace process Path with it: harness keeps System32 + real git/python on execution
# Path for cmd.exe children and InstallPrereqs, while override omits System32 docker.EXE.

$script:Steps = New-Object System.Collections.ArrayList
$script:Actions = New-Object System.Collections.ArrayList
$script:JournalPath = ''
$script:Stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
$script:Started = (Get-Date).ToString('o')
$script:Applying = [bool]$Apply
$script:ProtectedRoots = New-Object System.Collections.ArrayList
$script:PortResolution = $null
$script:ConfigPortUpdate = $false
$script:X04aRecorded = $false
$script:X05Recorded = $false
$script:X07McpRecorded = $false

# ----------------------------------------------------------------------------------------------------------------------
# Generic helpers
# ----------------------------------------------------------------------------------------------------------------------
function Test-IsWindows {
    if ($PSVersionTable.PSVersion.Major -lt 6) { return $true }
    return [bool](Get-Variable -Name IsWindows -ValueOnly -ErrorAction SilentlyContinue)
}

function Join-PathParts {
    param([Parameter(Mandatory)][string]$Base, [Parameter(ValueFromRemainingArguments)][string[]]$Parts)
    $p = $Base
    foreach ($x in $Parts) { $p = Join-Path $p $x }
    return $p
}

function Get-HomeDir {
    if ($env:USERPROFILE) { return $env:USERPROFILE }
    if ($env:HOME) { return $env:HOME }
    return [Environment]::GetFolderPath('UserProfile')
}

function Get-FullPath {
    param([Parameter(Mandatory)][string]$Path)
    return [System.IO.Path]::GetFullPath($Path)
}

function Test-PathUnder {
    param([string]$Path, [string]$Parent)
    if (-not $Path -or -not $Parent) { return $false }
    $a = (Get-FullPath $Path).TrimEnd('\', '/')
    $b = (Get-FullPath $Parent).TrimEnd('\', '/')
    $cmp = [System.StringComparison]::Ordinal
    if (Test-IsWindows) { $cmp = [System.StringComparison]::OrdinalIgnoreCase }
    if ($a.Equals($b, $cmp)) { return $true }
    return $a.StartsWith($b + [System.IO.Path]::DirectorySeparatorChar, $cmp) -or $a.StartsWith($b + '/', $cmp)
}

function Get-Prop {
    param($Object, [string]$Name, $Default = $null)
    if ($null -eq $Object) { return $Default }
    if ($Object -is [System.Collections.IDictionary]) {
        if ($Object.Contains($Name)) { return $Object[$Name] }
        return $Default
    }
    $p = $Object.PSObject.Properties[$Name]
    if ($p) { return $p.Value }
    return $Default
}

function Get-Sha256Text {
    param([Parameter(Mandatory)][string]$Text)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { return ([System.BitConverter]::ToString($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Text))).Replace('-', '')).ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Get-Sha256LfNormalized {
    # Same normalisation as scripts/make_bundle.py (CRLF -> LF) so a Windows checkout with autocrlf still matches.
    param([Parameter(Mandatory)][string]$Path)
    $bytes = [System.IO.File]::ReadAllBytes($Path)
    $out = New-Object System.IO.MemoryStream
    for ($i = 0; $i -lt $bytes.Length; $i++) {
        if ($bytes[$i] -eq 13 -and ($i + 1) -lt $bytes.Length -and $bytes[$i + 1] -eq 10) { continue }
        $out.WriteByte($bytes[$i])
    }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { return ([System.BitConverter]::ToString($sha.ComputeHash($out.ToArray())).Replace('-', '')).ToLowerInvariant() }
    finally { $sha.Dispose(); $out.Dispose() }
}

function Add-Step {
    param([string]$Id, [string]$Name, [ValidateSet('PASS', 'FAIL', 'NOT_RUN')][string]$Status, [string]$Detail = '', [switch]$Critical)
    $o = [pscustomobject]@{ id = $Id; name = $Name; status = $Status; detail = $Detail; critical = [bool]$Critical }
    [void]$script:Steps.Add($o)
    Write-Host ('[{0}] {1} {2} - {3}' -f $Status, $Id, $Name, $Detail)
}

function Test-HasCriticalFailure {
    foreach ($s in $script:Steps) { if ($s.status -eq 'FAIL' -and $s.critical) { return $true } }
    return $false
}

# --- Protected paths: every write goes through these wrappers -------------------------------------------------------
function Assert-WritablePath {
    param([Parameter(Mandatory)][string]$Path)
    foreach ($p in $script:ProtectedRoots) {
        if (Test-PathUnder -Path $Path -Parent $p) { throw "Refusing to write inside protected path: $Path (protected: $p)" }
    }
}

function New-DirSafe {
    param([Parameter(Mandatory)][string]$Path)
    Assert-WritablePath $Path
    if (Test-Path -LiteralPath $Path) { return }
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) { New-DirSafe -Path $parent }
    New-Item -ItemType Directory -Force -Path $Path | Out-Null
    Add-JournalAction @{ type = 'created_dir'; path = $Path }
}

function Write-FileSafe {
    param([Parameter(Mandatory)][string]$Path, [Parameter(Mandatory)][AllowEmptyString()][string]$Text)
    Assert-WritablePath $Path
    $existed = Test-Path -LiteralPath $Path
    if ($existed) { throw "Internal error: Write-FileSafe would overwrite $Path (use Update-FileSafe)." }
    $dir = Split-Path -Parent $Path
    if ($dir) { New-DirSafe -Path $dir }
    Write-Utf8NoBom -Path $Path -Text $Text
    Add-JournalAction @{ type = 'created_file'; path = $Path; sha256 = (Get-PmcFileHash256 -Path $Path) }
}

function Update-FileSafe {
    # Replaces a file only after copying the previous version into the backup folder.
    param([Parameter(Mandatory)][string]$Path, [Parameter(Mandatory)][AllowEmptyString()][string]$Text)
    Assert-WritablePath $Path
    $backup = Backup-OneFile -Path $Path -Category 'replaced'
    Write-Utf8NoBom -Path $Path -Text $Text
    Add-JournalAction @{ type = 'modified_file'; path = $Path; backup = $backup; sha256 = (Get-PmcFileHash256 -Path $Path) }
}

function Backup-OneFile {
    param([Parameter(Mandatory)][string]$Path, [string]$Category = 'files')
    $dest = Join-PathParts $script:BackupDir $Category ((Split-Path -Leaf $Path) + '.' + (Get-Sha256Text $Path).Substring(0, 8))
    $destDir = Split-Path -Parent $dest
    if (-not (Test-Path -LiteralPath $destDir)) { New-Item -ItemType Directory -Force -Path $destDir | Out-Null }
    Copy-Item -LiteralPath $Path -Destination $dest -Force
    return $dest
}

function Add-JournalAction {
    param([hashtable]$Action)
    if (-not $script:Applying -or -not $script:JournalPath) { return }
    [void]$script:Actions.Add([pscustomobject]$Action)
    Save-Journal
}

function Save-Journal {
    if (-not $script:JournalPath) { return }
    $doc = [ordered]@{
        schema = 1
        id = $script:JournalId
        started = $script:Started
        root = $script:RootDir
        legacy_root = $script:LegacyDir
        task_prefix = $TaskPrefix
        mcp_port = $script:EffectiveMcpPort
        backup_dir = $script:BackupDir
        fingerprints = [ordered]@{ legacy = (Get-Prop $script:Fingerprints 'legacy'); secret_like_files = $(if ($script:Fingerprints.Contains('secrets')) { $script:Fingerprints['secrets'].Count } else { 0 }) }
        actions = @($script:Actions)
    }
    Write-Utf8NoBom -Path $script:JournalPath -Text ($doc | ConvertTo-Json -Depth 8)
}

# --- Process execution with a hard timeout (frozen git / docker / ollama must never hang the installer) ----------------
function ConvertTo-QuotedArg {
    param([string]$Arg)
    if ($Arg -eq '') { return '""' }
    # Quote cmd metacharacters too: .cmd/.bat are launched via cmd.exe /c, and an unquoted
    # "{{.Names}}|{{.Image}}" is parsed as a pipe (breaks Get-DockerInventory -> Z04 NOT_RUN).
    if ($Arg -notmatch '[\s"|&<>^%()]') { return $Arg }
    $s = $Arg -replace '(\\*)"', '$1$1\"'
    $s = $s -replace '(\\+)$', '$1$1'
    return '"' + $s + '"'
}

function Get-ChildProcessIds {
    param([int]$ParentId)
    $ids = @()
    try {
        if (Test-IsWindows) { $ids = @(Get-CimInstance -ClassName Win32_Process -Filter ('ParentProcessId=' + $ParentId) -ErrorAction Stop | ForEach-Object { [int]$_.ProcessId }) }
        else { $pg = Find-Executable 'pgrep'; if ($pg) { $o = Invoke-Native -File $pg -ArgList @('-P', [string]$ParentId) -TimeoutSec 10; $ids = @($o.Out -split "\r?\n" | Where-Object { $_ -match '^\d+$' } | ForEach-Object { [int]$_ }) } }
    } catch { $ids = @() }
    return $ids
}

function Invoke-Native {
    param(
        [Parameter(Mandatory)][string]$File,
        [string[]]$ArgList = @(),
        [int]$TimeoutSec = 30,
        [string]$WorkDir = '',
        [hashtable]$EnvVars = @{}
    )
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    # ProcessStartInfo with UseShellExecute=false cannot launch .cmd/.bat directly on Windows.
    $argParts = @($ArgList | ForEach-Object { ConvertTo-QuotedArg $_ })
    if ($File -match '(?i)\.(cmd|bat)$') {
        $cmdExe = Join-Path $env:SystemRoot 'System32\cmd.exe'
        if (-not (Test-Path -LiteralPath $cmdExe)) { $cmdExe = 'cmd.exe' }
        $psi.FileName = $cmdExe
        $psi.Arguments = ((@('/d', '/c', (ConvertTo-QuotedArg $File)) + $argParts) -join ' ')
    } else {
        $psi.FileName = $File
        $psi.Arguments = ($argParts -join ' ')
    }
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.RedirectStandardInput = $true
    $psi.CreateNoWindow = $true
    if ($WorkDir) { $psi.WorkingDirectory = $WorkDir }
    $psi.EnvironmentVariables['GIT_TERMINAL_PROMPT'] = '0'
    $psi.EnvironmentVariables['GIT_OPTIONAL_LOCKS'] = '0'
    $psi.EnvironmentVariables['PYTHONUTF8'] = '1'
    foreach ($k in $EnvVars.Keys) { $psi.EnvironmentVariables[[string]$k] = [string]$EnvVars[$k] }
    $res = [pscustomobject]@{ ExitCode = -1; Out = ''; Err = ''; TimedOut = $false; Started = $false; Error = '' }
    $p = $null
    try { $p = [System.Diagnostics.Process]::Start($psi) } catch { $res.Error = $_.Exception.Message; return $res }
    $res.Started = $true
    try { $p.StandardInput.Close() } catch { }
    $so = $p.StandardOutput.ReadToEndAsync()
    $se = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit($TimeoutSec * 1000)) {
        $res.TimedOut = $true
        # Kill the whole tree: .cmd/.bat shims are launched via cmd.exe, and Kill() on cmd alone
        # leaves the Python child running (Windows CI hung for ~35m then job-timeout cancelled).
        try {
            if (Test-IsWindows) {
                $kill = Join-Path $env:SystemRoot 'System32\taskkill.exe'
                if (-not (Test-Path -LiteralPath $kill)) { $kill = 'taskkill.exe' }
                Start-Process -FilePath $kill -ArgumentList @('/PID', [string]$p.Id, '/T', '/F') -Wait -WindowStyle Hidden -ErrorAction SilentlyContinue | Out-Null
            } else {
                $p.Kill()
            }
        } catch { try { $p.Kill() } catch { } }
        try { [void]$p.WaitForExit(10000) } catch { }
        # Never block on Task.Result after a kill: orphan writers (inherited stdout) make .Result hang forever
        # and freeze Install-PMC-V4 mid-Apply on Windows CI.
        if ($so.Wait(3000)) { try { $res.Out = $so.Result } catch { } }
        if ($se.Wait(3000)) { try { $res.Err = $se.Result } catch { } }
        return $res
    }
    $p.WaitForExit()
    $res.ExitCode = $p.ExitCode
    $res.Out = $so.Result
    $res.Err = $se.Result
    return $res
}

function Test-UsableExecutableCandidate {
    param([Parameter(Mandatory)][string]$Candidate)
    if (-not (Test-Path -LiteralPath $Candidate)) { return $false }
    # Windows App Execution Aliases under WindowsApps are zero-byte reparse stubs; Test-Path is
    # true but they are not a real docker/ollama binary (and can sit on a host PATH leak).
    try {
        $full = Get-FullPath $Candidate
        if ($full -match '(?i)[\\/]WindowsApps[\\/]') { return $false }
        $item = Get-Item -LiteralPath $Candidate -Force -ErrorAction Stop
        if ($item.PSIsContainer) { return $false }
        if ($item.Length -eq 0) { return $false }
    } catch { return $false }
    return $true
}

function Get-FindExecutablePathEntries {
    # Prefer PMC_V4_PATH_OVERRIDE exclusively when set: on Windows the process $env:PATH can still
    # carry Machine/User Docker Desktop entries even after a harness intended a scrubbed Path.
    # Override is the single source of truth for hermetic CI and never searches Program Files,
    # registry App Paths, or DOCKER_HOST by itself.
    if ($env:PMC_V4_PATH_OVERRIDE) {
        return @($env:PMC_V4_PATH_OVERRIDE -split [IO.Path]::PathSeparator | Where-Object { $_ })
    }
    return @($env:PATH -split [IO.Path]::PathSeparator | Where-Object { $_ })
}

function Find-Executable {
    param([Parameter(Mandatory)][string]$Name)
    # Walk PATH in order (per-directory PATHEXT). Avoid Get-Command: on Windows it can prefer a
    # later docker.exe (Docker Desktop) over an earlier docker.cmd harness shim, and can also
    # resolve App Execution Aliases outside the harness PATH -> G03 FAIL / no A-docker / Z04 NOT_RUN.
    # Try each PATHEXT form in upper/lower case: Linux CI is case-sensitive (.CMD != .cmd).
    $exts = @()
    if ($env:PATHEXT) { $exts = @($env:PATHEXT -split ';' | Where-Object { $_ }) }
    if ($exts.Count -eq 0) { $exts = @('.COM', '.EXE', '.BAT', '.CMD') }
    foreach ($dir in @(Get-FindExecutablePathEntries)) {
        foreach ($ext in $exts) {
            $variants = @($ext, $ext.ToLowerInvariant(), $ext.ToUpperInvariant()) | Select-Object -Unique
            foreach ($variant in $variants) {
                $candidate = Join-Path $dir ($Name + $variant)
                if (Test-UsableExecutableCandidate $candidate) {
                    try { return (Get-FullPath $candidate) } catch { return $candidate }
                }
            }
        }
        $exact = Join-Path $dir $Name
        if (Test-UsableExecutableCandidate $exact) {
            try { return (Get-FullPath $exact) } catch { return $exact }
        }
    }
    return ''
}

function Get-FirstLine {
    param([string]$Text)
    if (-not $Text) { return '' }
    $l = ($Text -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -First 1)
    if ($null -eq $l) { return '' }
    $l = $l.Trim()
    if ($l.Length -gt 160) { $l = $l.Substring(0, 160) }
    return $l
}

function Get-FailDetail {
    <# Prefer the real failure line over a successful preamble such as "Bundle hash OK". #>
    param([string]$Text, [int]$MaxLen = 320)
    if (-not $Text) { return '' }
    $lines = @($Text -split "`r?`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($lines.Count -eq 0) { return '' }
    $hit = $lines | Where-Object {
        $_ -match '(?i)UPDATE FAILED|selftest failed|HASH MISMATCH|File hash mismatch|MANIFEST|Unsafe path|rolling back|Traceback|Error:|Exception|WinError|exit \d+'
    } | Select-Object -Last 1
    if (-not $hit) {
        $hit = ($lines | Where-Object { $_ -notmatch '(?i)^Bundle hash OK' } | Select-Object -Last 1)
    }
    if (-not $hit) { $hit = $lines[-1] }
    if ($hit.Length -gt $MaxLen) { $hit = $hit.Substring(0, $MaxLen) }
    return $hit
}

# --- Network ---------------------------------------------------------------------------------------------------------
function Get-ListeningPorts {
    $set = @{}
    try {
        foreach ($ep in [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()) { $set[[int]$ep.Port] = $true }
    } catch { }
    return $set
}

function Test-PortBusy {
    param([int]$Port)
    $l = Get-ListeningPorts
    if ($l.ContainsKey($Port)) { return $true }
    return (Test-TcpPort -Port $Port -TimeoutMs 800)
}

function Format-SafeCommandLine {
    # Command lines of foreign processes may carry secrets: values after secret-like flags and long token-like strings are masked.
    param([string]$Text)
    if (-not $Text) { return '' }
    $t = $Text
    $t = [regex]::Replace($t, '(?i)(--?[a-z0-9_.-]*(?:token|secret|passw(?:or)?d|pwd|key|auth|bearer|credential)[a-z0-9_.-]*)(\s+|=|:)("[^"]*"|''[^'']*''|\S+)', '$1$2[REDACTED]')
    $t = [regex]::Replace($t, '(?i)\b([a-z0-9_]*(?:token|secret|passw(?:or)?d|pwd|apikey|api_key|key)[a-z0-9_]*)=(\S+)', '$1=[REDACTED]')
    $t = [regex]::Replace($t, '\b[0-9a-fA-F]{32,}\b', '[REDACTED]')
    $t = [regex]::Replace($t, '(?=[A-Za-z0-9+/_\-]*[A-Z])(?=[A-Za-z0-9+/_\-]*[a-z])(?=[A-Za-z0-9+/_\-]*[0-9])[A-Za-z0-9+/_\-]{32,}={0,2}', '[REDACTED]')
    if ($t.Length -gt 240) { $t = $t.Substring(0, 240) + '...' }
    return $t
}

function Get-ProcListenerInode {
    # Non-Windows (cloud test host) only: socket inode of the first TCP listener on $Port, from /proc/net/tcp{,6}.
    param([int]$Port)
    $hex = '{0:X4}' -f $Port
    foreach ($f in @('/proc/net/tcp', '/proc/net/tcp6')) {
        if (-not (Test-Path -LiteralPath $f)) { continue }
        foreach ($line in @(Get-Content -LiteralPath $f | Select-Object -Skip 1)) {
            $c = @($line.Trim() -split '\s+')
            if ($c.Count -lt 10 -or $c[3] -ne '0A') { continue }
            $local = [string]$c[1]
            if ($local.Substring($local.LastIndexOf(':') + 1) -eq $hex) { return [string]$c[9] }
        }
    }
    return ''
}

function Get-PortOwnerInfo {
    # Read-only. Who listens on $Port: pid, process name, (redacted) command line. Never stops or signals anything.
    param([int]$Port)
    $o = [pscustomobject]@{ found = $false; pid = 0; name = ''; command_line = ''; note = '' }
    try {
        if (Test-IsWindows) {
            $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop | Select-Object -First 1
            if ($c) {
                $o.pid = [int]$c.OwningProcess
                $o.found = $true
                $pr = Get-Process -Id $o.pid -ErrorAction SilentlyContinue
                if ($pr) { $o.name = $pr.ProcessName }
                try { $w = Get-CimInstance -ClassName Win32_Process -Filter ('ProcessId=' + $o.pid) -ErrorAction Stop; if ($w) { $o.command_line = Format-SafeCommandLine ([string]$w.CommandLine) } } catch { $o.note = 'command line not readable (run as administrator to see it)' }
            }
        } else {
            $inode = Get-ProcListenerInode -Port $Port
            if ($inode) {
                $needle = 'socket:[' + $inode + ']'
                foreach ($d in @(Get-ChildItem -LiteralPath '/proc' -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^\d+$' })) {
                    $hit = $false
                    try {
                        foreach ($l in @(Get-ChildItem -LiteralPath (Join-Path $d.FullName 'fd') -Force -ErrorAction Stop)) {
                            if ([string]$l.Target -eq $needle) { $hit = $true; break }
                        }
                    } catch { continue }
                    if (-not $hit) { continue }
                    $o.found = $true
                    $o.pid = [int]$d.Name
                    try { $o.name = ([System.IO.File]::ReadAllText((Join-Path $d.FullName 'comm'))).Trim() } catch { }
                    try { $o.command_line = Format-SafeCommandLine (([System.IO.File]::ReadAllText((Join-Path $d.FullName 'cmdline'))).Replace([string][char]0, ' ').Trim()) } catch { }
                    break
                }
            }
        }
    } catch { $o.note = 'owner lookup failed: ' + (Get-FirstLine $_.Exception.Message) }
    if (-not $o.found -and -not $o.note) { $o.note = 'owner process not identifiable (insufficient rights, or the socket belongs to another user/container)' }
    return $o
}

function Format-PortOwner {
    param($Owner)
    # StrictMode: never assume .found on a non-info object (e.g. Get-PortOwner's string summary).
    if ($null -eq $Owner) { return 'owner unknown' }
    if (-not [bool](Get-Prop $Owner 'found' $false)) {
        $note = [string](Get-Prop $Owner 'note' '')
        return $(if ($note) { $note } else { 'owner unknown' })
    }
    $pidN = [int](Get-Prop $Owner 'pid' 0)
    $name = [string](Get-Prop $Owner 'name' '')
    $cmd = [string](Get-Prop $Owner 'command_line' '')
    return ('pid {0}, process {1}, command line: {2}' -f $pidN, $(if ($name) { $name } else { '?' }), $(if ($cmd) { $cmd } else { '(unavailable)' }))
}

function Get-PortOwner {
    param([int]$Port)
    $o = Get-PortOwnerInfo -Port $Port
    if ($o.found -and $o.name) { return ('{0} (pid {1})' -f $o.name, $o.pid) }
    return ''
}

function Get-HealthProbe {
    # identity: 'pmc-v4-mcp' (exact V4 healthz signature), 'pmc-service' (another PMC/AVENQO service answering a
    # healthz JSON with its own name), 'http-other', 'tcp-unknown'.
    param([int]$Port)
    $res = [pscustomobject]@{ identity = 'tcp-unknown'; service = '' }
    try {
        $r = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/healthz" -f $Port) -UseBasicParsing -TimeoutSec 3
        $j = $null
        $body = $r.Content
        if ($body -is [byte[]]) { $body = [System.Text.Encoding]::UTF8.GetString($body) }
        try { $j = $body | ConvertFrom-Json } catch { }
        $svc = ''
        if ($j) { $svc = [string](Get-Prop $j 'service' '') }
        $res.service = $svc
        if ($svc -eq 'pmc-ai-engineering') { $res.identity = 'pmc-v4-mcp' }
        elseif ($svc -match '(?i)^(pmc|avenqo)') { $res.identity = 'pmc-service' }
        else { $res.identity = 'http-other' }
    } catch {
        if ($_.Exception.PSObject.Properties['Response'] -and $_.Exception.Response) { $res.identity = 'http-other' }
    }
    return $res
}

function Get-HealthIdentity {
    param([int]$Port)
    return (Get-HealthProbe -Port $Port).identity
}

function Find-FreePort {
    param([int]$From, [int[]]$Avoid)
    for ($p = $From; $p -lt ($From + 60); $p++) {
        if ($Avoid -contains $p) { continue }
        if (-not (Test-PortBusy -Port $p)) { return $p }
    }
    return 0
}

# --- Fingerprints (prove that existing things were not modified) --------------------------------------------------------
function Get-TreeFingerprint {
    param([string]$Path, [int]$MaxFiles = 40000)
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return [pscustomobject]@{ exists = $false; files = 0; hash = '' } }
    $skip = @('venv', '.venv', 'node_modules', '__pycache__', '.git', 'models', '.cache')
    $sb = New-Object System.Text.StringBuilder
    $count = 0
    $stack = New-Object System.Collections.Stack
    $stack.Push((Get-Item -LiteralPath $Path))
    while ($stack.Count -gt 0 -and $count -lt $MaxFiles) {
        $d = $stack.Pop()
        $items = @()
        try { $items = @(Get-ChildItem -LiteralPath $d.FullName -Force -ErrorAction Stop | Sort-Object Name) } catch { continue }
        foreach ($i in $items) {
            if ($i.PSIsContainer) { if ($skip -notcontains $i.Name) { $stack.Push($i) } }
            else {
                $count++
                [void]$sb.Append($i.FullName.Substring($Path.Length)).Append('|').Append($i.Length).Append('|').Append($i.LastWriteTimeUtc.Ticks).Append("`n")
            }
        }
    }
    return [pscustomobject]@{ exists = $true; files = $count; hash = (Get-Sha256Text $sb.ToString()) }
}

function Test-SecretLikeName {
    param([string]$Name)
    return ($Name -match '(?i)(\.dpapi$|^\.env|secret|token|credential|passw|auth\.json|\.pem$|\.key$|\.pfx$|id_rsa|\.kdbx$)')
}

function Get-SecretFingerprints {
    # Name + size + sha256 of secret-looking files. Content is hashed in memory only; never read into logs.
    param([string[]]$Dirs, [int]$MaxDepth = 3)
    $out = @{}
    foreach ($d in $Dirs) {
        if (-not $d -or -not (Test-Path -LiteralPath $d)) { continue }
        $stack = New-Object System.Collections.Stack
        $stack.Push(@((Get-Item -LiteralPath $d), 0))
        while ($stack.Count -gt 0) {
            $pair = $stack.Pop()
            $dir = $pair[0]; $depth = $pair[1]
            $items = @()
            try { $items = @(Get-ChildItem -LiteralPath $dir.FullName -Force -ErrorAction Stop) } catch { continue }
            foreach ($i in $items) {
                if ($i.PSIsContainer) {
                    if ($depth -lt $MaxDepth -and @('venv', '.venv', 'node_modules', '.git', '__pycache__') -notcontains $i.Name) { $stack.Push(@($i, ($depth + 1))) }
                } elseif ((Test-SecretLikeName $i.Name) -and $i.Length -lt 5MB) {
                    try { $out[$i.FullName] = ('{0}:{1}' -f $i.Length, (Get-Sha256Text ($script:Salt + (Get-PmcFileHash256 -Path $i.FullName)))) } catch { $out[$i.FullName] = 'unreadable' }
                }
            }
        }
    }
    return $out
}

function Compare-Hashtable {
    param($A, $B)
    if ($A.Count -ne $B.Count) { return $false }
    foreach ($k in $A.Keys) { if (-not $B.ContainsKey($k) -or $B[$k] -ne $A[$k]) { return $false } }
    return $true
}

function Get-RepoState {
    # Read-only. GIT_OPTIONAL_LOCKS=0 so status never takes index.lock; every call has a timeout (frozen refs).
    param([string]$Path, [string]$Git)
    $st = [ordered]@{ exists = $false; is_git = $false; head = ''; branch = ''; dirty = 0; ahead = -1; locks = @(); frozen = $false; error = '' }
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return [pscustomobject]$st }
    $st.exists = $true
    $gitDir = Join-Path $Path '.git'
    if (-not (Test-Path -LiteralPath $gitDir)) { return [pscustomobject]$st }
    $st.is_git = $true
    if (Test-Path -LiteralPath $gitDir -PathType Container) {
        $locks = @()
        foreach ($f in @('index.lock', 'HEAD.lock', 'packed-refs.lock', 'shallow.lock', 'config.lock')) {
            if (Test-Path -LiteralPath (Join-Path $gitDir $f)) { $locks += $f }
        }
        $refs = Join-Path $gitDir 'refs'
        if (Test-Path -LiteralPath $refs) {
            foreach ($l in @(Get-ChildItem -LiteralPath $refs -Recurse -Filter '*.lock' -File -ErrorAction SilentlyContinue | Select-Object -First 10)) { $locks += ('refs/' + $l.Name) }
        }
        $st.locks = @($locks)
    }
    if (-not $Git) { $st.error = 'git not found'; return [pscustomobject]$st }
    $r = Invoke-Native -File $Git -ArgList @('-C', $Path, 'rev-parse', 'HEAD') -TimeoutSec $CommandTimeoutSec
    if ($r.TimedOut) { $st.frozen = $true; $st.error = "git did not answer within ${CommandTimeoutSec}s (frozen refs or lock?)"; return [pscustomobject]$st }
    if ($r.ExitCode -eq 0) { $st.head = $r.Out.Trim() } else { $st.error = (Get-FirstLine $r.Err) }
    $r = Invoke-Native -File $Git -ArgList @('-C', $Path, 'branch', '--show-current') -TimeoutSec $CommandTimeoutSec
    if ($r.TimedOut) { $st.frozen = $true; return [pscustomobject]$st }
    if ($r.ExitCode -eq 0) { $st.branch = $r.Out.Trim() }
    $r = Invoke-Native -File $Git -ArgList @('-C', $Path, 'status', '--porcelain', '--untracked-files=normal') -TimeoutSec $CommandTimeoutSec
    if ($r.TimedOut) { $st.frozen = $true; $st.error = "git status did not answer within ${CommandTimeoutSec}s (frozen refs or lock?)"; return [pscustomobject]$st }
    if ($r.ExitCode -eq 0) { $st.dirty = @($r.Out -split "`r?`n" | Where-Object { $_.Trim() }).Count }
    $r = Invoke-Native -File $Git -ArgList @('-C', $Path, 'rev-list', '--count', '@{u}..HEAD') -TimeoutSec $CommandTimeoutSec
    if ($r.ExitCode -eq 0 -and $r.Out.Trim() -match '^\d+$') { $st.ahead = [int]$r.Out.Trim() }
    return [pscustomobject]$st
}

function Get-DockerInventory {
    param([string]$Docker)
    $inv = [ordered]@{ ok = $false; containers = @(); networks = @() }
    if (-not $Docker) { return [pscustomobject]$inv }
    $a = Invoke-Native -File $Docker -ArgList @('ps', '-a', '--format', '{{.Names}}|{{.Image}}') -TimeoutSec $CommandTimeoutSec
    $b = Invoke-Native -File $Docker -ArgList @('network', 'ls', '--format', '{{.Name}}|{{.Driver}}') -TimeoutSec $CommandTimeoutSec
    if ($a.ExitCode -eq 0 -and $b.ExitCode -eq 0) {
        $inv.ok = $true
        $inv.containers = @($a.Out -split "`r?`n" | Where-Object { $_.Trim() } | Sort-Object)
        $inv.networks = @($b.Out -split "`r?`n" | Where-Object { $_.Trim() } | Sort-Object)
    }
    return [pscustomobject]$inv
}

# --- Ollama / models / adapters ---------------------------------------------------------------------------------------
function ConvertFrom-OllamaList {
    param([string]$Text)
    $names = @()
    $lines = @($Text -split "`r?`n" | Where-Object { $_.Trim() })
    foreach ($l in $lines) {
        if ($l -match '^\s*NAME\s+ID\b') { continue }
        $tok = ($l.Trim() -split '\s+')[0]
        if ($tok -match '^[A-Za-z0-9][A-Za-z0-9._\-/]*(:[A-Za-z0-9._\-]+)?$') { $names += $tok }
    }
    return @($names)
}

function New-ModelEntries {
    param([string[]]$Names, [bool]$CodexAvailable)
    $out = @()
    foreach ($n in $Names) {
        if ($n -match '(?i)embed|nomic|bge-|minilm') { continue }
        $tier = 'M'; $heavy = $false; $ctx = 8192
        if ($n -match '(?i)(\d+(?:\.\d+)?)b\b') {
            $sz = [double]$Matches[1]
            if ($sz -le 9) { $tier = 'S' } elseif ($sz -le 20) { $tier = 'M' } else { $tier = 'L'; $heavy = $true; $ctx = 16384 }
        }
        $e = [ordered]@{ name = $n; provider = 'ollama'; tier = $tier; ctx = $ctx }
        if ($heavy) { $e['heavy'] = $true }
        $out += [pscustomobject]$e
    }
    if ($CodexAvailable) { $out += [pscustomobject][ordered]@{ name = 'codex'; provider = 'codex'; tier = 'XL'; external = $true } }
    return @($out)
}

function Get-AdapterInfo {
    param([string]$Name, [string[]]$VersionArgs = @('--version'))
    $exe = Find-Executable $Name
    $info = [ordered]@{ available = $false; command = ''; version = ''; checked_at = (Get-Date).ToString('o') }
    if (-not $exe) { return [pscustomobject]$info }
    $r = Invoke-Native -File $exe -ArgList $VersionArgs -TimeoutSec $CommandTimeoutSec
    $info.command = $exe
    if ($r.Started -and -not $r.TimedOut -and $r.ExitCode -eq 0) { $info.available = $true; $info.version = (Get-FirstLine ($r.Out + $r.Err)) }
    elseif ($r.TimedOut) { $info.version = 'timeout' }
    return [pscustomobject]$info
}

# --- n8n -------------------------------------------------------------------------------------------------------------
function Get-N8nAccess {
    # Returns @{ mode = 'docker'|'local'|'none'; ... }
    param([string]$Docker)
    if ($Docker) {
        $r = Invoke-Native -File $Docker -ArgList @('ps', '--filter', ('name=^/?' + $N8nContainer + '$'), '--format', '{{.Names}}') -TimeoutSec $CommandTimeoutSec
        if ($r.ExitCode -eq 0 -and (($r.Out -split "`r?`n" | ForEach-Object { $_.Trim() }) -contains $N8nContainer)) {
            return [pscustomobject]@{ mode = 'docker'; detail = "container $N8nContainer is running" }
        }
        $r2 = Invoke-Native -File $Docker -ArgList @('ps', '-a', '--filter', ('name=^/?' + $N8nContainer + '$'), '--format', '{{.Names}}') -TimeoutSec $CommandTimeoutSec
        if ($r2.ExitCode -eq 0 -and (($r2.Out -split "`r?`n" | ForEach-Object { $_.Trim() }) -contains $N8nContainer)) {
            return [pscustomobject]@{ mode = 'none'; detail = "container $N8nContainer exists but is stopped (not started automatically)" }
        }
    }
    $n8n = Find-Executable 'n8n'
    if ($n8n) { return [pscustomobject]@{ mode = 'local'; detail = 'n8n command found on PATH'; exe = $n8n } }
    return [pscustomobject]@{ mode = 'none'; detail = 'no running n8n container and no n8n command' }
}

function Invoke-N8nCli {
    param($Access, [string]$Docker, [string[]]$CliArgs)
    if ($Access.mode -eq 'docker') { return (Invoke-Native -File $Docker -ArgList (@('exec', $N8nContainer, 'n8n') + $CliArgs) -TimeoutSec 120) }
    return (Invoke-Native -File $Access.exe -ArgList $CliArgs -TimeoutSec 120)
}

function Get-N8nWorkflowList {
    # Returns @{ ok; items = @(@{id;name}) }. Output format of `n8n list:workflow` is "<id>|<name>".
    param($Access, [string]$Docker)
    $res = [pscustomobject]@{ ok = $false; items = @(); error = '' }
    $r = Invoke-N8nCli -Access $Access -Docker $Docker -CliArgs @('list:workflow')
    if ($r.TimedOut) { $res.error = 'n8n list:workflow timed out'; return $res }
    if ($r.ExitCode -ne 0) { $res.error = (Get-FirstLine ($r.Err + $r.Out)); return $res }
    $items = @()
    foreach ($l in ($r.Out -split "`r?`n")) {
        $idx = $l.IndexOf('|')
        if ($idx -gt 0) { $items += [pscustomobject]@{ id = $l.Substring(0, $idx).Trim(); name = $l.Substring($idx + 1).Trim() } }
    }
    $res.ok = $true
    $res.items = @($items)
    return $res
}

function Get-WorkflowSources {
    # Workflows come from the hash-verified bundle when one is given, else from the checkout next to this script.
    $list = @()
    if ($Bundle -and (Test-Path -LiteralPath $Bundle) -and $script:BundleVerified) {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [System.IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $Bundle).Path)
        try {
            foreach ($e in $zip.Entries) {
                if ($e.FullName -like 'n8n/*.json') {
                    $sr = New-Object System.IO.StreamReader($e.Open(), (New-Object System.Text.UTF8Encoding($false)))
                    try { $list += [pscustomobject]@{ file = $e.Name; text = $sr.ReadToEnd(); origin = 'bundle' } } finally { $sr.Dispose() }
                }
            }
        } finally { $zip.Dispose() }
        return @($list)
    }
    $dir = Join-Path (Split-Path -Parent $PSScriptRoot) 'n8n'
    if (Test-Path -LiteralPath $dir) {
        foreach ($f in @(Get-ChildItem -LiteralPath $dir -Filter '*.json' -File | Sort-Object Name)) {
            $list += [pscustomobject]@{ file = $f.Name; text = (Read-TextTolerant -Path $f.FullName); origin = 'checkout' }
        }
    }
    return @($list)
}

# ----------------------------------------------------------------------------------------------------------------------
# Resolve parameters
# ----------------------------------------------------------------------------------------------------------------------
$homeDir = Get-HomeDir
if (-not $Root) { $Root = Join-Path $homeDir 'PMC-AI-Engineering-V4' }
if (-not $LegacyRoot) { $LegacyRoot = Join-Path $homeDir 'PMC-AI-Engineering' }
if (-not $SandboxRepoPath) { $SandboxRepoPath = Join-Path $homeDir 'Avenqo-Platform-' }
$script:RootDir = Get-FullPath $Root
$script:ScratchDir = Join-Path (Join-Path $script:RootDir 'data') 'validation-repo'
$script:LegacyDir = Get-FullPath $LegacyRoot
$script:SandboxDir = Get-FullPath $SandboxRepoPath
$script:BackupDir = Join-PathParts $script:RootDir 'backups' ('install-' + $script:Stamp)
$script:JournalId = 'install-' + $script:Stamp
$script:EffectiveMcpPort = $McpPort
$script:Fingerprints = [ordered]@{}
$script:BundleVerified = $false
$script:ExitCode = 0
$script:PyArgsPrefix = @()
$script:Salt = [guid]::NewGuid().ToString('N')

foreach ($p in @($script:LegacyDir, $script:SandboxDir, (Join-Path $homeDir 'AVENQO-Agent'))) { [void]$script:ProtectedRoots.Add($p) }

# ----------------------------------------------------------------------------------------------------------------------
# Report
# ----------------------------------------------------------------------------------------------------------------------
function Get-OverallStatus {
    $f = @($script:Steps | Where-Object { $_.status -eq 'FAIL' }).Count
    $n = @($script:Steps | Where-Object { $_.status -eq 'NOT_RUN' }).Count
    if ($f -gt 0) { return 'FAIL' }
    if ($n -gt 0) { return 'NOT_RUN' }
    return 'PASS'
}

function Write-FinalReport {
    param([string]$Mode)
    $overall = Get-OverallStatus
    $counts = [ordered]@{
        pass = @($script:Steps | Where-Object { $_.status -eq 'PASS' }).Count
        fail = @($script:Steps | Where-Object { $_.status -eq 'FAIL' }).Count
        not_run = @($script:Steps | Where-Object { $_.status -eq 'NOT_RUN' }).Count
    }
    $doc = [ordered]@{
        schema = 1
        mode = $Mode
        started = $script:Started
        finished = (Get-Date).ToString('o')
        computer = $env:COMPUTERNAME
        root = $script:RootDir
        legacy_root = $script:LegacyDir
        sandbox_repo = $script:SandboxDir
        mcp_port = $script:EffectiveMcpPort
        port_resolution = $script:PortResolution
        overall = $overall
        counts = $counts
        journal = $script:JournalPath
        steps = @($script:Steps)
    }
    $json = $doc | ConvertTo-Json -Depth 8
    $md = New-Object System.Text.StringBuilder
    [void]$md.AppendLine('# PMC V4 install report')
    [void]$md.AppendLine('')
    [void]$md.AppendLine(('Mode: {0} | Overall: {1} | PASS {2} / FAIL {3} / NOT_RUN {4}' -f $Mode, $overall, $counts.pass, $counts.fail, $counts.not_run))
    [void]$md.AppendLine('')
    [void]$md.AppendLine('| Status | Id | Check | Detail |')
    [void]$md.AppendLine('|---|---|---|---|')
    foreach ($s in $script:Steps) { [void]$md.AppendLine(('| {0} | {1} | {2} | {3} |' -f $s.status, $s.id, $s.name, ($s.detail -replace '\|', '/'))) }
    $targets = @()
    if ($ReportPath) { $targets += $ReportPath }
    if ($script:Applying -and (Test-Path -LiteralPath $script:RootDir)) {
        $repDir = Join-PathParts $script:RootDir 'data' 'install-reports'
        if (-not (Test-Path -LiteralPath $repDir)) { New-Item -ItemType Directory -Force -Path $repDir | Out-Null }
        $targets += (Join-Path $repDir ('install-' + $script:Stamp + '.json'))
    }
    foreach ($t in $targets) {
        $mdPath = [System.IO.Path]::ChangeExtension($t, '.md')
        if ($t -match '\.json$') {
            Assert-WritablePath $t
            Write-Utf8NoBom -Path $t -Text $json
            Write-Utf8NoBom -Path $mdPath -Text $md.ToString()
        } else {
            Assert-WritablePath $t
            Write-Utf8NoBom -Path $t -Text $md.ToString()
        }
        Write-Host "Report written: $t"
    }
    Write-Host ''
    Write-Host ('OVERALL: {0}  (PASS {1}, FAIL {2}, NOT_RUN {3})  mode={4}' -f $overall, $counts.pass, $counts.fail, $counts.not_run, $Mode)
    if ($Mode -like '*dry-run') { Write-Host 'DRY-RUN: nothing was changed. Add -Apply to perform the planned actions.' }
    return $overall
}

# ----------------------------------------------------------------------------------------------------------------------
# ROLLBACK
# ----------------------------------------------------------------------------------------------------------------------
function Invoke-RollbackMode {
    $backups = Join-Path $script:RootDir 'backups'
    $jpath = ''
    if ($Journal -and $Journal -ne 'latest') { $jpath = $Journal }
    elseif (Test-Path -LiteralPath $backups) {
        $cand = @(Get-ChildItem -LiteralPath $backups -Directory -Filter 'install-*' | Sort-Object Name -Descending)
        foreach ($c in $cand) {
            $j = Join-Path $c.FullName 'journal.json'
            if ((Test-Path -LiteralPath $j) -and -not (Test-Path -LiteralPath (Join-Path $c.FullName 'rolled-back.json'))) { $jpath = $j; break }
        }
    }
    if (-not $jpath -or -not (Test-Path -LiteralPath $jpath)) {
        Add-Step 'R00' 'Find install journal' 'FAIL' ("no journal found under $backups (nothing to roll back)") -Critical
        return
    }
    $j = (Read-TextTolerant -Path $jpath) | ConvertFrom-Json
    $jdir = Split-Path -Parent $jpath
    Add-Step 'R00' 'Find install journal' 'PASS' ("$jpath, {0} recorded action(s)" -f @($j.actions).Count)
    $aside = Join-Path $jdir ('rolled-back-' + $script:Stamp)
    $actions = @($j.actions)
    [array]::Reverse($actions)
    $mode = 'DRY-RUN'
    if ($Apply) { $mode = 'APPLY' }
    $i = 0
    foreach ($a in $actions) {
        $i++
        $t = [string]$a.type
        $id = 'R{0:D2}' -f $i
        switch ($t) {
            'process' {
                $pr = Get-Process -Id ([int]$a.pid) -ErrorAction SilentlyContinue
                $same = $false
                if ($pr) { try { $same = ([math]::Abs($pr.StartTime.ToUniversalTime().Ticks - [int64]$a.start_ticks) -lt 20000000) } catch { $same = $false } }
                if (-not $pr -or -not $same) { Add-Step $id "Stop MCP process $($a.pid)" 'PASS' 'process already gone (or pid reused by another program: not touched)' }
                elseif ($Apply) { Stop-Process -Id $pr.Id -Force; Add-Step $id "Stop MCP process $($a.pid)" 'PASS' 'stopped the MCP started by the installer' }
                else { Add-Step $id "Stop MCP process $($a.pid)" 'NOT_RUN' 'DryRun: would stop the MCP started by the installer' }
            }
            'task' {
                if (-not (Test-IsWindows) -or -not (Get-Command Get-ScheduledTask -ErrorAction SilentlyContinue)) { Add-Step $id "Unregister task $($a.name)" 'NOT_RUN' 'needs Windows (Task Scheduler)'; continue }
                $exists = Get-ScheduledTask -TaskName $a.name -ErrorAction SilentlyContinue
                if (-not $exists) { Add-Step $id "Unregister task $($a.name)" 'PASS' 'task already absent' }
                elseif ($Apply) { Stop-ScheduledTask -TaskName $a.name -ErrorAction SilentlyContinue; Unregister-ScheduledTask -TaskName $a.name -Confirm:$false; Add-Step $id "Unregister task $($a.name)" 'PASS' 'task created by this install removed' }
                else { Add-Step $id "Unregister task $($a.name)" 'NOT_RUN' 'DryRun: would unregister the task created by this install' }
            }
            'n8n_workflow' {
                Add-Step $id "n8n workflow '$($a.name)'" 'NOT_RUN' 'n8n has no delete command: it stays imported but INACTIVE. Delete it manually in the n8n UI if you do not want it.'
            }
            'app_swap' {
                $app = [string]$a.app
                if ($Apply) {
                    if (Test-Path -LiteralPath $app) {
                        New-Item -ItemType Directory -Force -Path $aside | Out-Null
                        Move-Item -LiteralPath $app -Destination (Join-Path $aside 'app-v4-installed')
                    }
                    if ($a.backup -and (Test-Path -LiteralPath ([string]$a.backup))) { Move-Item -LiteralPath ([string]$a.backup) -Destination $app; Add-Step $id 'Restore previous app\' 'PASS' "restored from $($a.backup); installed copy kept in $aside" }
                    else { Add-Step $id 'Remove app\ created by this install' 'PASS' "no previous app existed; installed copy moved to $aside" }
                } else { Add-Step $id 'Restore previous app\' 'NOT_RUN' 'DryRun: would move the installed app aside and restore the previous one (if any)' }
            }
            'modified_file' {
                $path = [string]$a.path
                if ($Apply) {
                    if ($a.backup -and (Test-Path -LiteralPath ([string]$a.backup))) { Copy-Item -LiteralPath ([string]$a.backup) -Destination $path -Force; Add-Step $id "Restore $path" 'PASS' 'previous content restored from backup' }
                    else { Add-Step $id "Restore $path" 'FAIL' 'backup copy missing; file left as is' }
                } else { Add-Step $id "Restore $path" 'NOT_RUN' 'DryRun: would restore the previous content from the backup' }
            }
            'created_file' {
                $path = [string]$a.path
                if (-not (Test-Path -LiteralPath $path)) { Add-Step $id "Remove $path" 'PASS' 'already absent'; continue }
                $now = Get-PmcFileHash256 -Path $path
                if ($now -ne [string]$a.sha256) { Add-Step $id "Remove $path" 'PASS' 'KEPT: file was edited after install (your changes are preserved)'; continue }
                if ($Apply) {
                    New-Item -ItemType Directory -Force -Path (Join-Path $aside 'files') | Out-Null
                    Move-Item -LiteralPath $path -Destination (Join-Path (Join-Path $aside 'files') ((Split-Path -Leaf $path) + '.' + (Get-Sha256Text $path).Substring(0, 8)))
                    Add-Step $id "Remove $path" 'PASS' "moved aside into $aside"
                } else { Add-Step $id "Remove $path" 'NOT_RUN' 'DryRun: would move this file (created by the install) aside' }
            }
            'created_tree' {
                $path = [string]$a.path
                if (-not (Test-Path -LiteralPath $path)) { Add-Step $id "Remove $path" 'PASS' 'already absent'; continue }
                if ($Apply) {
                    New-Item -ItemType Directory -Force -Path $aside | Out-Null
                    Move-Item -LiteralPath $path -Destination (Join-Path $aside (Split-Path -Leaf $path))
                    Add-Step $id "Remove $path" 'PASS' "moved aside into $aside"
                } else { Add-Step $id "Remove $path" 'NOT_RUN' 'DryRun: would move this directory (created by the install) aside' }
            }
            'created_dir' {
                $path = [string]$a.path
                if (-not (Test-Path -LiteralPath $path)) { continue }
                $left = @(Get-ChildItem -LiteralPath $path -Force -ErrorAction SilentlyContinue)
                $self = $false
                foreach ($l in $left) { if ((Get-FullPath $l.FullName) -eq (Get-FullPath $jdir) -or (Test-PathUnder -Path $jdir -Parent $l.FullName)) { $self = $true } }
                if ($left.Count -gt 0 -and -not ($self -and $left.Count -eq 1)) { Add-Step $id "Remove directory $path" 'PASS' 'KEPT: not empty (data, backups or your files live there)'; continue }
                if ($self) { Add-Step $id "Remove directory $path" 'PASS' 'KEPT: holds the install journal and backups (delete manually when you no longer need them)'; continue }
                if ($Apply) { Remove-Item -LiteralPath $path -Force; Add-Step $id "Remove directory $path" 'PASS' 'empty directory removed' }
                else { Add-Step $id "Remove directory $path" 'NOT_RUN' 'DryRun: would remove this empty directory' }
            }
            default { }
        }
    }
    # Existing things must still be exactly as before.
    $fp = Get-Prop $j 'fingerprints'
    if ($fp) {
        $leg = Get-Prop $fp 'legacy'
        if ($leg -and (Get-Prop $leg 'exists')) {
            $now = Get-TreeFingerprint -Path $script:LegacyDir
            if ($now.hash -eq (Get-Prop $leg 'hash')) { Add-Step 'R90' 'Existing PMC install unchanged' 'PASS' "$($now.files) file(s), fingerprint equal to pre-install" }
            else { Add-Step 'R90' 'Existing PMC install unchanged' 'FAIL' 'fingerprint differs from the pre-install snapshot (it may have changed for other reasons; compare with your own backup)' }
        }
    }
    if ($Apply -and $jdir -and (Test-Path -LiteralPath $jdir)) {
        Write-Utf8NoBom -Path (Join-Path $jdir 'rolled-back.json') -Text (([ordered]@{ rolled_back_at = (Get-Date).ToString('o') } | ConvertTo-Json))
    }
    $script:JournalPath = ''
}

# ----------------------------------------------------------------------------------------------------------------------
# MAIN
# ----------------------------------------------------------------------------------------------------------------------
$modeLabel = 'dry-run'
if ($Apply) { $modeLabel = 'apply' }
if ($Rollback) { $modeLabel = 'rollback-' + $modeLabel }
Write-Host ("PMC V4 installer - mode: {0} ({1})" -f $modeLabel, $(if ($Apply) { 'WILL CHANGE FILES under Root only' } else { 'read-only' }))
Add-Step 'I00' 'Platform / mode' 'PASS' ("PowerShell {0} on {1}; mode={2}" -f $PSVersionTable.PSVersion, $(if (Test-IsWindows) { 'Windows' } else { 'non-Windows (cloud test host)' }), $modeLabel)

if ($Rollback) {
    Invoke-RollbackMode
    $o = Write-FinalReport -Mode $modeLabel
    if ($o -eq 'FAIL') { exit 1 } else { exit 0 }
}

# --- I01 path safety ---------------------------------------------------------------------------------------------------
$pathBad = @()
foreach ($p in $script:ProtectedRoots) { if (Test-PathUnder -Path $script:RootDir -Parent $p) { $pathBad += $p } }
if (Test-PathUnder -Path $script:LegacyDir -Parent $script:RootDir) { $pathBad += $script:RootDir }
if ($pathBad.Count -gt 0) { Add-Step 'I01' 'Install Root is separate from existing work' 'FAIL' ("Root $($script:RootDir) overlaps protected path(s): " + ($pathBad -join ', ')) -Critical }
else { Add-Step 'I01' 'Install Root is separate from existing work' 'PASS' "Root=$($script:RootDir) (existing install and Sandbox checkout are never written)" }
if ($McpPort -lt 1024 -or $McpPort -gt 65535) { Add-Step 'I02' 'MCP port value' 'FAIL' "invalid port $McpPort" -Critical }

# --- I03 existing install detection ----------------------------------------------------------------------------------
$v4Manifest = Join-PathParts $script:RootDir 'app' 'MANIFEST.json'
$existingV4 = Test-Path -LiteralPath $v4Manifest
$existingV4Version = ''
if ($existingV4) { try { $existingV4Version = [string]((Read-TextTolerant -Path $v4Manifest) | ConvertFrom-Json).version } catch { } }
$legacyExists = Test-Path -LiteralPath $script:LegacyDir
$legacyInfo = [ordered]@{ files = 0; python = 0; ps1 = 0; missions = @() }
if ($legacyExists) {
    $fp = Get-TreeFingerprint -Path $script:LegacyDir
    $legacyInfo.files = $fp.files
    $names = @()
    $stack = New-Object System.Collections.Stack
    $stack.Push(@((Get-Item -LiteralPath $script:LegacyDir), 0))
    while ($stack.Count -gt 0) {
        $pair = $stack.Pop()
        $items = @()
        try { $items = @(Get-ChildItem -LiteralPath $pair[0].FullName -Force -ErrorAction Stop) } catch { continue }
        foreach ($i in $items) {
            if ($i.PSIsContainer) { if ($pair[1] -lt 4 -and @('venv', '.venv', 'node_modules', '.git', '__pycache__', 'models') -notcontains $i.Name) { $stack.Push(@($i, ($pair[1] + 1))) } }
            else { $names += $i.Name; if ($i.Extension -eq '.py') { $legacyInfo.python++ }; if ($i.Extension -eq '.ps1') { $legacyInfo.ps1++ } }
        }
    }
    foreach ($m in @('005', '010', '011', '012', '015', '016')) {
        $short = $m.TrimStart('0')
        $hit = @($names | Where-Object { $_ -match ('(?i)(mission[ _-]?0*' + $short + '(?!\d)|(^|[^0-9])M0*' + $short + '(?!\d))') })
        if ($hit.Count -gt 0) { $legacyInfo.missions += $m }
    }
}
$kind = 'fresh machine (no existing install)'
if ($existingV4) { $kind = "existing V4 install (version $existingV4Version): will be updated only if the bundle differs" }
elseif ($legacyExists) { $kind = 'existing PMC install found: preserved read-only; V4 installs next to it' }
$legacyDetail = ''
if ($legacyExists) { $legacyDetail = ("; legacy files={0}, python={1}, ps1={2}, mission files seen for: {3}" -f $legacyInfo.files, $legacyInfo.python, $legacyInfo.ps1, $(if ($legacyInfo.missions.Count) { $legacyInfo.missions -join ',' } else { 'none matched by name' })) }
Add-Step 'I03' 'Detect existing install' 'PASS' ($kind + $legacyDetail)

# --- Prerequisites ----------------------------------------------------------------------------------------------------
$git = Find-Executable 'git'
$gitVer = ''
if ($git) {
    $r = Invoke-Native -File $git -ArgList @('--version') -TimeoutSec $CommandTimeoutSec
    if ($r.TimedOut) { Add-Step 'G01' 'Git' 'FAIL' "git --version timed out after ${CommandTimeoutSec}s" -Critical }
    elseif ($r.ExitCode -eq 0) { $gitVer = Get-FirstLine $r.Out; Add-Step 'G01' 'Git' 'PASS' $gitVer }
    else { Add-Step 'G01' 'Git' 'FAIL' 'git found but not working' -Critical }
} else { Add-Step 'G01' 'Git' 'FAIL' 'git not found on PATH (install Git for Windows, then re-run)' -Critical }

$pyExe = ''
foreach ($cand in @('python', 'python3', 'py')) {
    $e = Find-Executable $cand
    if (-not $e) { continue }
    $pa = @('-c', 'import sys; print("%d.%d.%d" % sys.version_info[:3])')
    if ($cand -eq 'py') { $pa = @('-3') + $pa }
    $r = Invoke-Native -File $e -ArgList $pa -TimeoutSec $CommandTimeoutSec
    if ($r.ExitCode -eq 0 -and $r.Out.Trim() -match '^\d+\.\d+\.\d+$') {
        $pyExe = $e
        $script:PyArgsPrefix = @()
        if ($cand -eq 'py') { $script:PyArgsPrefix = @('-3') }
        $pyVer = $r.Out.Trim()
        break
    }
}
if (-not $pyExe) { Add-Step 'G02' 'Python 3.10+' 'FAIL' 'python not found or only the Microsoft Store stub (install Python 3.10+, then re-run)' -Critical }
elseif ([version]$pyVer -lt [version]'3.10') { Add-Step 'G02' 'Python 3.10+' 'FAIL' "found $pyVer, 3.10+ required" -Critical }
else { Add-Step 'G02' 'Python 3.10+' 'PASS' "Python $pyVer at $pyExe" }

$docker = Find-Executable 'docker'
$dockerOk = $false
if ($docker) {
    $r = Invoke-Native -File $docker -ArgList @('info', '--format', '{{.ServerVersion}}') -TimeoutSec $CommandTimeoutSec
    if ($r.ExitCode -eq 0) { $dockerOk = $true; Add-Step 'G03' 'Docker engine' 'PASS' ("server " + (Get-FirstLine $r.Out) + " via " + $docker) }
    elseif ($r.TimedOut) { Add-Step 'G03' 'Docker engine' 'FAIL' ("docker info timed out after ${CommandTimeoutSec}s via " + $docker + " (Docker Desktop frozen?)") }
    else { Add-Step 'G03' 'Docker engine' 'FAIL' ('docker found but the engine does not answer via ' + $docker + ' (start Docker Desktop)') }
} else { Add-Step 'G03' 'Docker engine' 'NOT_RUN' 'docker not found: n8n-in-Docker steps are skipped' }

$ollama = Find-Executable 'ollama'
$ollamaModels = @()
$ollamaOk = $false
if ($ollama) {
    $r = Invoke-Native -File $ollama -ArgList @('list') -TimeoutSec $CommandTimeoutSec
    if ($r.TimedOut) { Add-Step 'G04' 'Ollama' 'FAIL' "ollama list timed out after ${CommandTimeoutSec}s" }
    elseif ($r.ExitCode -eq 0) { $ollamaOk = $true; $ollamaModels = ConvertFrom-OllamaList $r.Out; Add-Step 'G04' 'Ollama' 'PASS' ("ollama list answered, {0} model(s)" -f $ollamaModels.Count) }
    else { Add-Step 'G04' 'Ollama' 'FAIL' ('ollama installed but not answering: ' + (Get-FirstLine ($r.Err + $r.Out))) }
} else { Add-Step 'G04' 'Ollama' 'NOT_RUN' 'ollama not found: no local model can be detected' }

if ($ollamaOk) {
    if ($ollamaModels.Count -gt 0) { Add-Step 'M01' 'Models really available (ollama list)' 'PASS' ($ollamaModels -join ', ') }
    else { Add-Step 'M01' 'Models really available (ollama list)' 'FAIL' 'Ollama answers but no model is installed (nothing is downloaded by this installer)' }
} else { Add-Step 'M01' 'Models really available (ollama list)' 'NOT_RUN' 'cannot list models without a working ollama' }

$n8nAccess = Get-N8nAccess -Docker $(if ($dockerOk) { $docker } else { '' })
$n8nHttp = Test-HttpOk -Url ("http://127.0.0.1:{0}/healthz" -f $N8nPort)
if ($n8nAccess.mode -ne 'none') { Add-Step 'G05' 'n8n' 'PASS' ("{0} ({1}); HTTP :{2} {3}" -f $n8nAccess.mode, $n8nAccess.detail, $N8nPort, $(if ($n8nHttp) { 'answers' } else { 'does not answer' })) }
else { Add-Step 'G05' 'n8n' 'NOT_RUN' ($n8nAccess.detail + '; workflow import skipped') }

# --- Prerequisite installers (local, hash-pinned only) ------------------------------------------------------------------
$prereqPlan = @()
if ($PrereqArtifacts) {
    if ($PrereqArtifacts -match '^[a-zA-Z][a-zA-Z0-9+.\-]*://') { Add-Step 'A00' 'Prerequisite artifacts' 'FAIL' 'URLs are refused: only local, hash-pinned files are allowed' -Critical }
    elseif (-not (Test-Path -LiteralPath $PrereqArtifacts)) { Add-Step 'A00' 'Prerequisite artifacts' 'FAIL' "file not found: $PrereqArtifacts" -Critical }
    else {
        $art = (Read-TextTolerant -Path $PrereqArtifacts) | ConvertFrom-Json
        $missing = @{ git = (-not $git); python = (-not $pyExe); docker = (-not $docker); ollama = (-not $ollama) }
        foreach ($k in @('git', 'python', 'docker', 'ollama')) {
            $entry = Get-Prop $art $k
            if (-not $entry) { continue }
            if (-not $missing[$k]) { continue }
            $f = [string](Get-Prop $entry 'file'); $h = ([string](Get-Prop $entry 'sha256')).ToLowerInvariant()
            if ($f -match '^[a-zA-Z][a-zA-Z0-9+.\-]*://' -or -not (Test-Path -LiteralPath $f) -or $h -notmatch '^[0-9a-f]{64}$') {
                Add-Step ('A-' + $k) "Prerequisite installer for $k" 'FAIL' 'must be an existing local file with a 64-hex sha256' -Critical; continue
            }
            $actual = Get-PmcFileHash256 -Path $f
            if ($actual -ne $h) { Add-Step ('A-' + $k) "Prerequisite installer for $k" 'FAIL' 'SHA-256 mismatch: refusing to run it' -Critical; continue }
            $prereqPlan += [pscustomobject]@{ name = $k; file = (Get-FullPath $f); args = @((Get-Prop $entry 'args' @())) }
            Add-Step ('A-' + $k) "Prerequisite installer for $k" 'PASS' 'local file, SHA-256 verified (runs only with -Apply -InstallPrereqs)'
        }
    }
}

# --- Ports --------------------------------------------------------------------------------------------------------------
$existingCfgPath = Join-PathParts $script:RootDir 'config' 'pmc-ai.json'
$existingCfg = $null
if (Test-Path -LiteralPath $existingCfgPath) { try { $existingCfg = (Read-TextTolerant -Path $existingCfgPath) | ConvertFrom-Json } catch { Add-Step 'C00' 'Existing V4 config readable' 'FAIL' 'config\pmc-ai.json exists but is not valid JSON; it will NOT be touched' -Critical } }
if ($existingCfg) {
    $cfgPort = [int](Get-Prop (Get-Prop $existingCfg 'ports') 'mcp' 0)
    if ($PSBoundParameters.ContainsKey('McpPort')) {
        if ($cfgPort -ne 0 -and $cfgPort -ne $McpPort) { Add-Step 'P00' 'MCP port matches existing V4 config' 'FAIL' "config\pmc-ai.json says $cfgPort, -McpPort says $McpPort; the existing config is never rewritten (edit it yourself or drop -McpPort)" -Critical }
    } elseif ($cfgPort -ne 0) { $script:EffectiveMcpPort = $cfgPort }
}
$mcpPortEff = $script:EffectiveMcpPort
$busyAll = Get-ListeningPorts
$reserved = @(8768, 8769, 8770, 8771)
$mcpIdentity = ''
foreach ($p in $reserved) {
    if (Test-PortBusy -Port $p) { Add-Step ("P$p") "Port $p (existing PMC service)" 'PASS' ("in use by an existing service {0}: preserved, only watched" -f (Get-PortOwner $p)) }
    else { Add-Step ("P$p") "Port $p (existing PMC service)" 'PASS' 'free now (V4 only watches this port, it never binds it)' }
}
if (Test-PortBusy -Port $mcpPortEff) {
    $probe = Get-HealthProbe -Port $mcpPortEff
    $mcpIdentity = $probe.identity
    $ownerInfo = Get-PortOwnerInfo -Port $mcpPortEff
    $ownerTxt = Format-PortOwner $ownerInfo
    if ($mcpIdentity -eq 'pmc-v4-mcp') { Add-Step 'P-MCP' "MCP port $mcpPortEff" 'PASS' ("already served by a PMC V4 MCP (kept; no second instance will be started); owner: {0}" -f $ownerTxt) }
    else {
        $kindTxt = switch ($mcpIdentity) {
            'pmc-service' { 'an existing PMC/AVENQO service (healthz service=' + $probe.service + ')' }
            'http-other' { 'an HTTP service that is not PMC (no PMC healthz signature)' }
            default { 'an unidentified TCP listener (no HTTP answer)' }
        }
        $alt = Find-FreePort -From ($mcpPortEff + 1) -Avoid $reserved
        $explicit = $PSBoundParameters.ContainsKey('McpPort')
        if ($explicit -or $alt -eq 0) {
            $why = 'an explicit -McpPort is never replaced automatically'
            if ($alt -eq 0) { $why = 'no free alternative port found in the next 60 ports' }
            Add-Step 'P-MCP' "MCP port $mcpPortEff" 'FAIL' ("CONFLICT: port {0} is used by {1}; owner: {2}. The old service was NOT stopped, disabled or modified, and V4 did not take its port ({3}). Re-run with -McpPort {4}" -f $mcpPortEff, $kindTxt, $ownerTxt, $why, $alt) -Critical
        } else {
            $script:PortResolution = [ordered]@{
                requested_port = $mcpPortEff; chosen_port = $alt; reason = 'requested MCP port is used by another service'
                occupant = [ordered]@{ identity = $mcpIdentity; service = $probe.service; pid = $ownerInfo.pid; process = $ownerInfo.name; command_line = $ownerInfo.command_line; note = $ownerInfo.note }
                old_service_touched = $false
            }
            $script:EffectiveMcpPort = $alt
            $script:ConfigPortUpdate = [bool]$existingCfg
            $mcpPortEff = $alt
            Add-Step 'P-MCP' "MCP port $($script:PortResolution.requested_port) -> $alt" 'PASS' ("CONFLICT on port {0}: used by {1}; owner: {2}. The old service is left running and untouched. V4 will use free port {3} instead; it is written to config\pmc-ai.json (and config\port-resolution.json, n8n workflow URLs) with -Apply, and undone by -Rollback." -f $script:PortResolution.requested_port, $kindTxt, $ownerTxt, $alt)
        }
    }
} else { Add-Step 'P-MCP' "MCP port $mcpPortEff" 'PASS' 'free' }

# --- Scheduled tasks ----------------------------------------------------------------------------------------------------
$taskNames = @(($TaskPrefix + '-MCP'), ($TaskPrefix + '-Watchdog'))
$tasksAvailable = (Test-IsWindows) -and [bool](Get-Command Get-ScheduledTask -ErrorAction SilentlyContinue)
$existingTasks = @()
$taskRegisterPlan = @()
if ($SkipTasks) {
    # Get-ScheduledTask (full enumeration) can stall for minutes on shared Windows runners; skip when unused.
    foreach ($tn in $taskNames) { $taskRegisterPlan += $tn; Add-Step ("T-$tn") "Scheduled task $tn" 'NOT_RUN' '-SkipTasks given' }
    Add-Step 'T00' 'Scheduled tasks' 'NOT_RUN' '-SkipTasks given (enumeration skipped)'
} elseif ($tasksAvailable) {
    $allTasks = @()
    try { $allTasks = @(Get-ScheduledTask -ErrorAction Stop | Where-Object { $_.TaskName -match '(?i)^(PMC|AVENQO|Antigravity)' }) } catch { }
    $existingTasks = @($allTasks | ForEach-Object { $_.TaskName })
    foreach ($tn in $taskNames) {
        if ($existingTasks -contains $tn) { Add-Step ("T-$tn") "Scheduled task $tn" 'PASS' 'already exists: left untouched' }
        else { $taskRegisterPlan += $tn; Add-Step ("T-$tn") "Scheduled task $tn" 'PASS' 'free name: would be registered' }
    }
    Add-Step 'T00' 'Existing PMC/AVENQO scheduled tasks' 'PASS' ("{0} found, never modified: {1}" -f $existingTasks.Count, ($existingTasks -join ', '))
} else { Add-Step 'T00' 'Scheduled tasks' 'NOT_RUN' 'needs Windows Task Scheduler (cannot be checked in this environment)' }

# --- Adapters -----------------------------------------------------------------------------------------------------------
$adapters = [ordered]@{
    opencode = (Get-AdapterInfo 'opencode')
    aider = (Get-AdapterInfo 'aider')
    codex = (Get-AdapterInfo 'codex')
}
foreach ($k in $adapters.Keys) {
    $a = $adapters[$k]
    if ($a.available) { Add-Step ("AD-$k") "Adapter $k" 'PASS' ("{0} ({1})" -f $a.command, $a.version) }
    else { Add-Step ("AD-$k") "Adapter $k" 'NOT_RUN' 'not installed: marked unavailable in adapters.json (nothing is installed from the internet)' }
}
Add-Step 'AD-v4' 'Adapter v4-engine' 'PASS' 'built into the bundle (structured edit engine), no external tool needed'

# --- Existing work: sandbox repo -----------------------------------------------------------------------------------------
$repoState = Get-RepoState -Path $script:SandboxDir -Git $git
if (-not $repoState.exists) { Add-Step 'S01' 'Sandbox repository checkout' 'NOT_RUN' "no checkout at $($script:SandboxDir): config keeps its placeholder path; pass -SandboxRepoPath to set it" }
elseif (-not $repoState.is_git) { Add-Step 'S01' 'Sandbox repository checkout' 'FAIL' "$($script:SandboxDir) exists but is not a git repository" }
elseif ($repoState.frozen) { Add-Step 'S01' 'Sandbox repository checkout' 'FAIL' ($repoState.error + '. Not touched; close tools holding the repo (Antigravity/IDE) or wait, then re-run') }
else {
    $lockTxt = ''
    if (@($repoState.locks).Count -gt 0) { $lockTxt = ' LOCK FILES PRESENT (never deleted by this installer): ' + (@($repoState.locks) -join ', ') + '.' }
    $stat = 'PASS'
    if (@($repoState.locks).Count -gt 0) { $stat = 'FAIL' }
    Add-Step 'S01' 'Sandbox repository checkout' $stat ("branch={0} head={1} uncommitted={2} unpushed-commits={3}. Local changes are preserved (V4 works in isolated worktrees).{4}" -f $repoState.branch, $(if ($repoState.head) { $repoState.head.Substring(0, [Math]::Min(8, $repoState.head.Length)) } else { '?' }), $repoState.dirty, $repoState.ahead, $lockTxt)
}

# --- Bundle (hash-pinned) ------------------------------------------------------------------------------------------------
$bundleManifest = $null
if ($Bundle) {
    if ($Bundle -match '^[a-zA-Z][a-zA-Z0-9+.\-]*://') { Add-Step 'B01' 'Bundle hash-pinned' 'FAIL' 'URLs are refused: download the artifact yourself and pass the local path' -Critical }
    elseif (-not (Test-Path -LiteralPath $Bundle)) { Add-Step 'B01' 'Bundle hash-pinned' 'FAIL' "bundle not found: $Bundle" -Critical }
    elseif ($ExpectedSha256 -notmatch '^[0-9a-fA-F]{64}$') { Add-Step 'B01' 'Bundle hash-pinned' 'FAIL' '-ExpectedSha256 (64 hex, from the CI job summary) is required with -Bundle' -Critical }
    else {
        $actual = Get-PmcFileHash256 -Path $Bundle
        if ($actual -ne $ExpectedSha256.ToLowerInvariant()) { Add-Step 'B01' 'Bundle hash-pinned' 'FAIL' "HASH MISMATCH expected=$($ExpectedSha256.ToLowerInvariant()) actual=$actual" -Critical }
        else {
            $script:BundleVerified = $true
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            $zip = [System.IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $Bundle).Path)
            try {
                $me = $zip.GetEntry('MANIFEST.json')
                if (-not $me) { throw 'MANIFEST.json missing' }
                $sr = New-Object System.IO.StreamReader($me.Open(), (New-Object System.Text.UTF8Encoding($false)))
                try { $bundleManifest = $sr.ReadToEnd() | ConvertFrom-Json } finally { $sr.Dispose() }
            } catch { $script:BundleVerified = $false; Add-Step 'B01' 'Bundle hash-pinned' 'FAIL' ("cannot read manifest: " + $_.Exception.Message) -Critical } finally { $zip.Dispose() }
            if ($script:BundleVerified) {
                Add-Step 'B01' 'Bundle hash-pinned' 'PASS' ("sha256 {0}.. matches; version {1}; {2} files" -f $actual.Substring(0, 12), $bundleManifest.version, @($bundleManifest.files.PSObject.Properties).Count)
                $badScripts = @()
                foreach ($f in @(Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.ps1' -File)) {
                    $declared = Get-Prop $bundleManifest.files ('windows/' + $f.Name)
                    if (-not $declared) { $badScripts += ($f.Name + ' (not in bundle)'); continue }
                    if ((Get-Sha256LfNormalized -Path $f.FullName) -ne $declared) { $badScripts += $f.Name }
                }
                if ($badScripts.Count -gt 0) { Add-Step 'B02' 'Installer scripts match the verified bundle' 'FAIL' ('differ from bundle: ' + ($badScripts -join ', ') + ' (use the checkout of the same commit as the bundle)') -Critical }
                else { Add-Step 'B02' 'Installer scripts match the verified bundle' 'PASS' 'every windows\*.ps1 next to this script equals the bundle copy' }
            }
        }
    }
} elseif ($existingV4) { Add-Step 'B01' 'Bundle hash-pinned' 'NOT_RUN' 'no -Bundle: the existing V4 app is kept as is' }
else { Add-Step 'B01' 'Bundle hash-pinned' 'NOT_RUN' 'no -Bundle given: the V4 app cannot be installed (pass -Bundle and -ExpectedSha256)' }

# --- n8n workflows: plan (no overwrite) -----------------------------------------------------------------------------------
$workflowPlan = @()
$n8nBefore = $null
if ($SkipN8n) { Add-Step 'N01' 'n8n workflows (no overwrite)' 'NOT_RUN' '-SkipN8n given' }
elseif ($n8nAccess.mode -eq 'none') { Add-Step 'N01' 'n8n workflows (no overwrite)' 'NOT_RUN' $n8nAccess.detail }
else {
    $n8nBefore = Get-N8nWorkflowList -Access $n8nAccess -Docker $docker
    if (-not $n8nBefore.ok) { Add-Step 'N01' 'n8n workflows (no overwrite)' 'FAIL' ('cannot list existing workflows, so nothing will be imported: ' + $n8nBefore.error) }
    else {
        $existingNames = @($n8nBefore.items | ForEach-Object { $_.name })
        $new = @(); $skip = @()
        foreach ($w in (Get-WorkflowSources)) {
            $wj = $w.text | ConvertFrom-Json
            $wn = [string](Get-Prop $wj 'name')
            if ($existingNames -contains $wn) { $skip += $wn } else { $new += $wn; $workflowPlan += [pscustomobject]@{ name = $wn; json = $wj } }
        }
        Add-Step 'N01' 'n8n workflows (no overwrite)' 'PASS' ("{0} existing workflow(s) untouched; would import {1} new ({2}); skipped because name exists: {3}" -f $existingNames.Count, $new.Count, ($new -join '; '), $(if ($skip.Count) { $skip -join '; ' } else { 'none' }))
    }
}

# --- Config plan ----------------------------------------------------------------------------------------------------------
function Set-ConfigMcpPort {
    # Changes only ports.mcp and the mcp service url of an existing config (same shape, same other values).
    param([string]$Text, [int]$Port)
    $cfg = $Text | ConvertFrom-Json
    $cfg.ports.mcp = $Port
    foreach ($s in @($cfg.services)) {
        if ($s.name -eq 'mcp') { $s.url = ('http://127.0.0.1:{0}/healthz' -f $Port) }
    }
    return ($cfg | ConvertTo-Json -Depth 20)
}

function New-V4ConfigText {
    param([string]$ExampleText)
    $cfg = $ExampleText | ConvertFrom-Json
    $cfg._comment = 'Generated by Install-PMC-V4.ps1 from the real machine state (ollama list, detected paths). No secrets belong in this file. Edit freely: the installer never rewrites an existing config.'
    $cfg.ports.mcp = $script:EffectiveMcpPort
    $cfg.providers.ollama.base_url = ('http://127.0.0.1:{0}' -f $OllamaPort)
    if ($repoState.exists -and $repoState.is_git) { $cfg.repos.'avenqo-sandbox'.path = $script:SandboxDir }
    $cfg.repos | Add-Member -NotePropertyName 'pmc-validation-scratch' -NotePropertyValue ([pscustomobject]@{
            path = $script:ScratchDir; base_ref = 'pmc-scratch-base'; integration_branch = 'pmc-scratch-integration'; github_repo = 'local/pmc-validation-scratch' }) -Force
    $codexOk = [bool]$adapters['codex'].available
    $cfg.models = @(New-ModelEntries -Names $ollamaModels -CodexAvailable $codexOk)
    if (-not $codexOk -and (Get-Prop $cfg.providers.external 'codex')) { $cfg.providers.external.PSObject.Properties.Remove('codex') }
    foreach ($s in @($cfg.services)) {
        if ($s.name -eq 'mcp') {
            $s.url = ('http://127.0.0.1:{0}/healthz' -f $script:EffectiveMcpPort)
            $s.restart = @('schtasks', '/Run', '/TN', ($TaskPrefix + '-MCP'))
        }
        if ($s.name -eq 'n8n') {
            $s.url = ('http://127.0.0.1:{0}/healthz' -f $N8nPort)
            $s.restart = @('docker', 'start', $N8nContainer)
        }
        if ($s.name -eq 'ollama') { $s.url = ('http://127.0.0.1:{0}/api/tags' -f $OllamaPort) }
    }
    return ($cfg | ConvertTo-Json -Depth 20)
}

$exampleCfgText = ''
$examplePathsTried = @((Join-PathParts $script:RootDir 'app' 'config' 'pmc-ai.example.json'), (Join-PathParts (Split-Path -Parent $PSScriptRoot) 'config' 'pmc-ai.example.json'))
foreach ($ep in $examplePathsTried) { if (-not $exampleCfgText -and (Test-Path -LiteralPath $ep)) { $exampleCfgText = Read-TextTolerant -Path $ep } }
if ($existingCfg) {
    $cfgModels = @((Get-Prop $existingCfg 'models' @()) | Where-Object { (Get-Prop $_ 'provider') -eq 'ollama' } | ForEach-Object { $_.name })
    $drift = @($cfgModels | Where-Object { $ollamaModels -notcontains $_ })
    if (-not $ollamaOk) { Add-Step 'C01' 'V4 config (existing, preserved)' 'NOT_RUN' 'existing config kept; model drift cannot be checked without ollama' }
    elseif ($drift.Count -gt 0) { Add-Step 'C01' 'V4 config (existing, preserved)' 'FAIL' ('existing config kept untouched, but these configured models are NOT installed: ' + ($drift -join ', ')) }
    else { Add-Step 'C01' 'V4 config (existing, preserved)' 'PASS' 'existing config kept untouched; its Ollama models are installed' }
} elseif ($exampleCfgText) {
    Add-Step 'C01' 'V4 config (to create)' 'PASS' ("would create config\pmc-ai.json: port {0}, {1} real model(s), task prefix {2}" -f $script:EffectiveMcpPort, @(New-ModelEntries -Names $ollamaModels -CodexAvailable ([bool]$adapters['codex'].available)).Count, $TaskPrefix)
} else { Add-Step 'C01' 'V4 config (to create)' 'NOT_RUN' 'example config not reachable before the bundle is installed' }

# ----------------------------------------------------------------------------------------------------------------------
# DRY-RUN ends here
# ----------------------------------------------------------------------------------------------------------------------
if (-not $Apply) {
    $planned = @(
        @('X01', 'Backup concerned files and configs'), @('X02', 'Install missing prerequisites from pinned local artifacts'),
        @('X03', 'Create venv and install app from the verified bundle'), @('X04', 'Create config\pmc-ai.json and adapters.json'),
        @('X05', 'Import new n8n workflows (inactive)'), @('X06', 'Register scheduled tasks'), @('X07', 'Start authorized services'), @('X08', 'Run Run-Validation.ps1')
    )
    foreach ($x in $planned) { Add-Step $x[0] $x[1] 'NOT_RUN' 'DryRun: not executed (pass -Apply)' }
    $o = Write-FinalReport -Mode 'dry-run'
    if ($o -eq 'FAIL') { exit 1 } else { exit 0 }
}

# ----------------------------------------------------------------------------------------------------------------------
# APPLY
# ----------------------------------------------------------------------------------------------------------------------
if (Test-HasCriticalFailure) {
    Add-Step 'X00' 'Preflight gate' 'FAIL' 'blocking problems above: nothing was changed' -Critical
    $o = Write-FinalReport -Mode 'apply-blocked'
    exit 1
}
if (-not $existingV4 -and -not $script:BundleVerified) {
    Add-Step 'X00' 'Preflight gate' 'FAIL' 'a verified -Bundle is required for a first install: nothing was changed' -Critical
    $o = Write-FinalReport -Mode 'apply-blocked'
    exit 1
}
Add-Step 'X00' 'Preflight gate' 'PASS' 'no blocking problem'

# Snapshots of everything that must stay untouched.
$secretDirs = @($script:LegacyDir, (Join-PathParts $script:RootDir 'data' 'secrets'), (Join-PathParts $homeDir '.config' 'opencode'), (Join-Path $homeDir '.codex'))
$script:Fingerprints = [ordered]@{
    legacy = (Get-TreeFingerprint -Path $script:LegacyDir)
    secrets = (Get-SecretFingerprints -Dirs $secretDirs)
    repo = $repoState
    docker = (Get-DockerInventory -Docker $(if ($dockerOk) { $docker } else { '' }))
    n8n_workflows = $(if ($n8nBefore -and $n8nBefore.ok) { @($n8nBefore.items) } else { @() })
}
$secretsBefore = $script:Fingerprints['secrets']

$rootExisted = Test-Path -LiteralPath $script:RootDir
New-Item -ItemType Directory -Force -Path (Join-Path $script:RootDir 'backups') -ErrorAction Stop | Out-Null
New-Item -ItemType Directory -Force -Path $script:BackupDir | Out-Null
$script:JournalPath = Join-Path $script:BackupDir 'journal.json'
if (-not $rootExisted) { [void]$script:Actions.Add([pscustomobject]@{ type = 'created_dir'; path = $script:RootDir }) }
Save-Journal

try {
    # X01 backup ------------------------------------------------------------------------------------------------------
    $backedUp = 0; $protectedSeen = 0
    $exts = @('.json', '.yml', '.yaml', '.toml', '.ini', '.cfg', '.ps1', '.psd1', '.xml', '.md', '.py', '.bat', '.cmd')
    $sources = @()
    if ($legacyExists) {
        $stack = New-Object System.Collections.Stack
        $stack.Push(@((Get-Item -LiteralPath $script:LegacyDir), 0))
        while ($stack.Count -gt 0) {
            $pair = $stack.Pop()
            $items = @()
            try { $items = @(Get-ChildItem -LiteralPath $pair[0].FullName -Force -ErrorAction Stop) } catch { continue }
            foreach ($i in $items) {
                if ($i.PSIsContainer) { if ($pair[1] -lt 2 -and @('venv', '.venv', 'node_modules', '.git', '__pycache__', 'models', 'data') -notcontains $i.Name) { $stack.Push(@($i, ($pair[1] + 1))) } }
                elseif ($exts -contains $i.Extension.ToLowerInvariant() -and $i.Length -lt 1MB) {
                    if (Test-SecretLikeName $i.Name) { $protectedSeen++ } else { $sources += $i.FullName }
                } elseif (Test-SecretLikeName $i.Name) { $protectedSeen++ }
            }
        }
    }
    foreach ($h in @('.aider.conf.yml', '.aider.model.settings.yml', (Join-PathParts '.config' 'opencode' 'opencode.json'), (Join-PathParts '.config' 'opencode' 'opencode.jsonc'), (Join-PathParts '.codex' 'config.toml'))) {
        $hp = Join-Path $homeDir $h
        if (Test-Path -LiteralPath $hp -PathType Leaf) { $sources += $hp }
    }
    foreach ($cf in @((Join-PathParts $script:RootDir 'config' 'pmc-ai.json'), (Join-PathParts $script:RootDir 'config' 'adapters.json'), (Join-PathParts $script:RootDir 'config' 'install-state.json'))) {
        if (Test-Path -LiteralPath $cf) { $sources += $cf }
    }
    $manifestLines = @()
    foreach ($s in $sources) {
        $dest = Backup-OneFile -Path $s -Category 'files'
        $manifestLines += [pscustomobject]@{ original = $s; backup = $dest; sha256 = (Get-PmcFileHash256 -Path $s) }
        $backedUp++
    }
    $taskXml = 0
    if ($tasksAvailable) {
        foreach ($tn in $existingTasks) {
            try { $xml = Export-ScheduledTask -TaskName $tn; $dst = Join-PathParts $script:BackupDir 'scheduled-tasks' ($tn + '.xml'); New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null; Write-Utf8NoBom -Path $dst -Text $xml; $taskXml++ } catch { }
        }
    }
    $inv = [ordered]@{ docker = $script:Fingerprints['docker']; n8n_workflows = $script:Fingerprints['n8n_workflows']; models = $ollamaModels; legacy_fingerprint = $script:Fingerprints['legacy']; files = $manifestLines; protected_not_copied = $protectedSeen }
    Write-Utf8NoBom -Path (Join-Path $script:BackupDir 'backup-manifest.json') -Text ($inv | ConvertTo-Json -Depth 8)
    Add-Step 'X01' 'Backup concerned files and configs' 'PASS' ("{0} config/script file(s) copied, {1} scheduled-task XML, docker/n8n/model inventory saved to {2}; {3} secret-like file(s) NOT copied (fingerprinted only)" -f $backedUp, $taskXml, $script:BackupDir, $protectedSeen)

    # X02 prerequisites -------------------------------------------------------------------------------------------------
    if ($InstallPrereqs -and $prereqPlan.Count -gt 0) {
        foreach ($pp in $prereqPlan) {
            $r = Invoke-Native -File $pp.file -ArgList @($pp.args) -TimeoutSec 1800
            if ($r.Started -and -not $r.TimedOut -and $r.ExitCode -eq 0) { Add-Step ('X02-' + $pp.name) "Install prerequisite $($pp.name)" 'PASS' 'pinned local installer finished (re-run the installer so PATH changes are seen)' }
            else { Add-Step ('X02-' + $pp.name) "Install prerequisite $($pp.name)" 'FAIL' ("installer exit={0} timedOut={1}" -f $r.ExitCode, $r.TimedOut) }
        }
    } else { Add-Step 'X02' 'Install missing prerequisites' 'NOT_RUN' 'no pinned prerequisite installer requested (-PrereqArtifacts + -InstallPrereqs)' }

    # X03 venv + app --------------------------------------------------------------------------------------------------------
    foreach ($d in @('config', 'data', (Join-Path 'data' 'logs'), (Join-Path 'data' 'secrets'))) { New-DirSafe -Path (Join-Path $script:RootDir $d) }
    $venv = Join-Path $script:RootDir 'venv'
    if (-not (Test-Path -LiteralPath $venv)) {
        $va = @($script:PyArgsPrefix) + @('-m', 'venv', $venv)
        $r = Invoke-Native -File $pyExe -ArgList $va -TimeoutSec 180
        $venvNote = 'venv created'
        if ($r.ExitCode -ne 0) {
            if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
            $r = Invoke-Native -File $pyExe -ArgList (@($script:PyArgsPrefix) + @('-m', 'venv', '--without-pip', $venv)) -TimeoutSec 180
            $venvNote = 'venv created without pip (ensurepip missing; V4 is stdlib-only and does not need pip)'
        }
        if ($r.ExitCode -ne 0) { throw ('venv creation failed: ' + (Get-FirstLine ($r.Err + $r.Out))) }
        Add-JournalAction @{ type = 'created_tree'; path = $venv }
        Add-Step 'X03a' 'Python virtual environment' 'PASS' $venvNote
    } else { Add-Step 'X03a' 'Python virtual environment' 'PASS' 'already exists: kept' }

    $appDir = Join-Path $script:RootDir 'app'
    # Idempotent re-apply: record X04a/X05 before app swap so a failed Update still reports them.
    $cfgPath = Join-PathParts $script:RootDir 'config' 'pmc-ai.json'
    $script:X04aRecorded = $false
    $script:X05Recorded = $false
    $script:X07McpRecorded = $false
    if ((Test-Path -LiteralPath $cfgPath) -and -not $script:ConfigPortUpdate) {
        Add-Step 'X04a' 'config\pmc-ai.json' 'PASS' 'exists: preserved byte for byte'
        $script:X04aRecorded = $true
    }
    if (-not $SkipN8n -and $n8nAccess.mode -ne 'none' -and $n8nBefore -and $n8nBefore.ok -and $workflowPlan.Count -eq 0) {
        Add-Step 'X05' 'Import n8n workflows' 'PASS' 'nothing to import: all workflow names already exist (left untouched)'
        $script:X05Recorded = $true
    }
    if ($script:BundleVerified) {
        $taskStopped = @()
        if ($tasksAvailable) {
            foreach ($tn in $taskNames) {
                if ($existingTasks -contains $tn) { Stop-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue; $taskStopped += $tn }
            }
        }
        # SkipTasks path starts MCP as a direct process. Windows locks PE files under app\ while
        # that process runs, so Update-PmcAi fails on re-apply. Stop our MCP on this port first;
        # X07 will restart it (or report already-running if a task still owns it).
        # IMPORTANT: use Get-PortOwnerInfo (object with .found/.pid/.command_line), NOT Get-PortOwner
        # (returns a display string). StrictMode throws XERR "property 'found' missing" on the string.
        # CommandLine is often unreadable without admin on Windows - healthz identity pmc-v4-mcp is
        # enough after scheduled tasks were paused above; still stop the owning PID.
        if ((Get-HealthIdentity -Port $mcpPortEff) -eq 'pmc-v4-mcp') {
            $mcpOwner = Get-PortOwnerInfo -Port $mcpPortEff
            $pidN = [int](Get-Prop $mcpOwner 'pid' 0)
            if ([bool](Get-Prop $mcpOwner 'found' $false) -and $pidN -gt 0) {
                foreach ($cid in @(Get-ChildProcessIds -ParentId $pidN)) {
                    try { Stop-Process -Id $cid -Force -ErrorAction SilentlyContinue } catch { }
                }
                try { Stop-Process -Id $pidN -Force -ErrorAction SilentlyContinue } catch { }
                $deadline = (Get-Date).AddSeconds(8)
                do {
                    Start-Sleep -Milliseconds 400
                    $mcpIdentity = Get-HealthIdentity -Port $mcpPortEff
                } while (($mcpIdentity -eq 'pmc-v4-mcp') -and ((Get-Date) -lt $deadline))
            }
        }
        # Idempotent re-apply: emit X07-mcp before Update so a failed/aborted Update still reports it.
        # Only if MCP is still answering (e.g. scheduled-task owned); process-started MCP was stopped above.
        if (($Start -contains 'mcp') -and ($mcpIdentity -eq 'pmc-v4-mcp')) {
            Add-Step 'X07-mcp' 'Start V4 MCP' 'PASS' 'already running: not restarted'
            $script:X07McpRecorded = $true
        }
        $beforeBackups = @()
        if (Test-Path -LiteralPath (Join-Path $script:RootDir 'backups')) { $beforeBackups = @(Get-ChildItem -LiteralPath (Join-Path $script:RootDir 'backups') -Directory -Filter 'app-*' | ForEach-Object { $_.Name }) }
        $hadApp = Test-Path -LiteralPath $appDir
        $phrase = 'APPLY-' + $ExpectedSha256.ToLowerInvariant().Substring(0, 8)
        $out = ''
        $upd = $null
        try {
            # Run Update in a child pwsh with a hard timeout. A bare `& script | Out-String` has no
            # timeout; a hung selftest on Windows held the whole Install-PMC-V4 Apply for 420s+.
            $updHost = (Get-Process -Id $PID).Path
            $updArgs = @(
                '-NoProfile', '-File', (Join-Path $PSScriptRoot 'Update-PmcAi.ps1'),
                '-Bundle', $Bundle, '-ExpectedSha256', $ExpectedSha256,
                '-Root', $script:RootDir, '-Approve', $phrase, '-SkipTasks', '-TaskPrefix', $TaskPrefix
            )
            # Idempotent re-apply with -SkipValidation: skip Update selftest (Install validation is the gate).
            if ($SkipValidation) { $updArgs += '-SkipSelfTest' }
            $updRun = Invoke-Native -File $updHost -ArgList $updArgs -TimeoutSec 120
            $out = [string]($updRun.Out + $updRun.Err)
            if ($updRun.TimedOut) {
                $upd = 1
                $out = 'Update-PmcAi.ps1 timed out after 120s (killed): ' + $out
            } elseif (-not $updRun.Started) {
                $upd = 1
                $out = 'Update-PmcAi.ps1 failed to start: ' + $updRun.Error
            } else {
                $upd = $updRun.ExitCode
            }
        } catch { $upd = 1; $out = $_.Exception.Message }
        foreach ($tn in $taskStopped) { Start-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue }
        $newBackup = ''
        if (Test-Path -LiteralPath (Join-Path $script:RootDir 'backups')) {
            foreach ($d in @(Get-ChildItem -LiteralPath (Join-Path $script:RootDir 'backups') -Directory -Filter 'app-*')) { if ($beforeBackups -notcontains $d.Name) { $newBackup = $d.FullName } }
        }
        if ($upd -ne 0) {
            Add-Step 'X03b' 'Install app from verified bundle' 'FAIL' ('Update-PmcAi.ps1 exit ' + $upd + ' (it rolled itself back): ' + (Get-FailDetail ($out -replace 'UPDATE FAILED', 'FAILED'))) -Critical
            throw 'app install failed'
        }
        $stg = Join-Path $script:RootDir 'staging'
        if ((Test-Path -LiteralPath $stg) -and @(Get-ChildItem -LiteralPath $stg -Force).Count -eq 0) { Remove-Item -LiteralPath $stg -Force }
        Add-JournalAction @{ type = 'app_swap'; app = $appDir; backup = $newBackup; had_app = $hadApp }
        Add-Step 'X03b' 'Install app from verified bundle' 'PASS' ("app installed/updated, previous app backup: {0}" -f $(if ($newBackup) { $newBackup } else { 'none (first install)' }))
    } else { Add-Step 'X03b' 'Install app from verified bundle' 'NOT_RUN' 'no -Bundle: existing V4 app kept' }

    # X04 config + adapters + state -------------------------------------------------------------------------------------------
    if ((Test-Path -LiteralPath $cfgPath) -and $script:ConfigPortUpdate) {
        $cfgText = Set-ConfigMcpPort -Text (Read-TextTolerant -Path $cfgPath) -Port $script:EffectiveMcpPort
        Update-FileSafe -Path $cfgPath -Text $cfgText
        Add-Step 'X04a' 'config\pmc-ai.json' 'PASS' ("exists: only ports.mcp and the mcp service url changed to {0} (port conflict, see P-MCP); previous copy backed up, restored by -Rollback" -f $script:EffectiveMcpPort)
        $script:X04aRecorded = $true
    }
    elseif ((Test-Path -LiteralPath $cfgPath) -and -not $script:X04aRecorded) {
        Add-Step 'X04a' 'config\pmc-ai.json' 'PASS' 'exists: preserved byte for byte'
        $script:X04aRecorded = $true
    }
    elseif (-not (Test-Path -LiteralPath $cfgPath)) {
        $ex = ''
        foreach ($ep in $examplePathsTried) { if (-not $ex -and (Test-Path -LiteralPath $ep)) { $ex = Read-TextTolerant -Path $ep } }
        if (-not $ex) { throw 'example config not found' }
        if (-not (Test-Path -LiteralPath $script:ScratchDir)) {
            New-DirSafe -Path $script:ScratchDir
            $gi = @('-c', 'user.name=PMC V4 installer', '-c', 'user.email=pmc-v4@localhost', '-c', 'commit.gpgsign=false')
            $null = Invoke-Native -File $git -ArgList @('init', '-q', $script:ScratchDir) -TimeoutSec 60
            $null = Invoke-Native -File $git -ArgList (@('-C', $script:ScratchDir) + $gi + @('checkout', '-q', '-b', 'pmc-scratch-base')) -TimeoutSec 60
            Write-FileSafe -Path (Join-Path $script:ScratchDir 'README.md') -Text ("PMC V4 validation scratch repository. Local only, no remote. Safe to delete.`n")
            $null = Invoke-Native -File $git -ArgList (@('-C', $script:ScratchDir) + $gi + @('add', '-A')) -TimeoutSec 60
            $null = Invoke-Native -File $git -ArgList (@('-C', $script:ScratchDir) + $gi + @('commit', '-q', '-m', 'scratch base')) -TimeoutSec 60
        }
        Write-FileSafe -Path $cfgPath -Text (New-V4ConfigText -ExampleText $ex)
        Add-Step 'X04a' 'config\pmc-ai.json' 'PASS' ("created with {0} real model(s), MCP port {1}" -f @(New-ModelEntries -Names $ollamaModels -CodexAvailable ([bool]$adapters['codex'].available)).Count, $script:EffectiveMcpPort)
    }
    $appPy = Get-PmcPython -Root $script:RootDir
    if (Test-Path -LiteralPath $appDir) {
        $chk = Invoke-Native -File $appPy -ArgList @('-c', 'from pmc_ai.config import load_config; c=load_config(); print(len(c["models"]), c["ports"]["mcp"])') -TimeoutSec 60 -WorkDir $appDir -EnvVars @{ PMC_AI_CONFIG = $cfgPath; PYTHONPATH = $appDir }
        if ($chk.ExitCode -eq 0) { Add-Step 'X04b' 'Config validates (pmc_ai.config.load_config)' 'PASS' ('models/port: ' + $chk.Out.Trim()) }
        else { Add-Step 'X04b' 'Config validates (pmc_ai.config.load_config)' 'FAIL' (Get-FirstLine ($chk.Err + $chk.Out)) }
    }

    if ($script:PortResolution) {
        $prDoc = [ordered]@{ schema = 1; written_by = 'Install-PMC-V4.ps1'; written_at = (Get-Date).ToString('o') }
        foreach ($k in $script:PortResolution.Keys) { $prDoc[$k] = $script:PortResolution[$k] }
        $prDoc['mcp_url'] = ('http://127.0.0.1:{0}/mcp' -f $script:EffectiveMcpPort)
        $prDoc['n8n_url'] = ('http://host.docker.internal:{0}/mcp' -f $script:EffectiveMcpPort)
        $prDoc['revert'] = 'Install-PMC-V4.ps1 -Rollback -Apply restores the previous config from the install backup and moves this file aside. The old service on the requested port was never stopped or changed.'
        $prPath = Join-PathParts $script:RootDir 'config' 'port-resolution.json'
        if (Test-Path -LiteralPath $prPath) { Update-FileSafe -Path $prPath -Text ($prDoc | ConvertTo-Json -Depth 6) } else { Write-FileSafe -Path $prPath -Text ($prDoc | ConvertTo-Json -Depth 6) }
        Add-Step 'X04d' 'MCP port resolution record' 'PASS' ("port {0} -> {1} recorded in config\port-resolution.json (reversible)" -f $script:PortResolution.requested_port, $script:EffectiveMcpPort)
    }

    $adPath = Join-PathParts $script:RootDir 'config' 'adapters.json'
    $adDoc = [ordered]@{ schema_version = 1; generated_by = 'Install-PMC-V4.ps1'; adapters = [ordered]@{} }
    $prevEnabled = @{}
    $adaptersExisted = Test-Path -LiteralPath $adPath
    if ($adaptersExisted) {
        try {
            $prev = (Read-TextTolerant -Path $adPath) | ConvertFrom-Json
            foreach ($pn in @((Get-Prop $prev 'adapters').PSObject.Properties)) { $prevEnabled[$pn.Name] = Get-Prop $pn.Value 'enabled' }
        } catch { }
    }
    $adDoc.adapters['v4-engine'] = [ordered]@{ kind = 'builtin'; enabled = $true; detected = [ordered]@{ available = $true; command = ''; version = 'bundled' } }
    foreach ($k in $adapters.Keys) {
        $en = [bool]$adapters[$k].available
        if ($prevEnabled.ContainsKey($k) -and $null -ne $prevEnabled[$k]) { $en = [bool]$prevEnabled[$k] }
        $adDoc.adapters[$k] = [ordered]@{ kind = 'cli'; enabled = $en; detected = $adapters[$k] }
    }
    $adDoc['ollama'] = [ordered]@{ base_url = ('http://127.0.0.1:{0}' -f $OllamaPort); models = @($ollamaModels) }
    $adText = $adDoc | ConvertTo-Json -Depth 8
    if ($adaptersExisted) { Update-FileSafe -Path $adPath -Text $adText; Add-Step 'X04c' 'config\adapters.json' 'PASS' 'merged: your enabled/disabled choices kept, detection refreshed, previous copy backed up' }
    else { Write-FileSafe -Path $adPath -Text $adText; Add-Step 'X04c' 'config\adapters.json' 'PASS' 'created (interface file read by the engine adapters)' }

    $statePath = Join-PathParts $script:RootDir 'config' 'install-state.json'
    $stateDoc = [ordered]@{ schema = 1; installed_by = 'Install-PMC-V4.ps1'; task_prefix = $TaskPrefix; mcp_port = $script:EffectiveMcpPort; installed_at = (Get-Date).ToString('o'); journal = $script:JournalPath; legacy_root = $script:LegacyDir }
    if (Test-Path -LiteralPath $statePath) { Update-FileSafe -Path $statePath -Text ($stateDoc | ConvertTo-Json -Depth 4) } else { Write-FileSafe -Path $statePath -Text ($stateDoc | ConvertTo-Json -Depth 4) }

    # X05 n8n import (never overwrite) -------------------------------------------------------------------------------------------
    if (-not $script:X05Recorded) {
    if ($SkipN8n -or $n8nAccess.mode -eq 'none' -or -not $n8nBefore -or -not $n8nBefore.ok) { Add-Step 'X05' 'Import n8n workflows' 'NOT_RUN' 'n8n unavailable or skipped (see N01)' }
    elseif ($workflowPlan.Count -eq 0) { Add-Step 'X05' 'Import n8n workflows' 'PASS' 'nothing to import: all workflow names already exist (left untouched)' }
    else {
        $tmp = Join-PathParts $script:BackupDir 'n8n-import'
        New-Item -ItemType Directory -Force -Path $tmp | Out-Null
        $imported = @(); $failed = @()
        foreach ($w in $workflowPlan) {
            $obj = $w.json
            if ($obj.PSObject.Properties['id']) { $obj.PSObject.Properties.Remove('id') }
            $obj.active = $false
            $fileName = ((Get-Sha256Text $w.name).Substring(0, 12) + '.json')
            $local = Join-Path $tmp $fileName
            $wfText = $obj | ConvertTo-Json -Depth 30
            if ($script:EffectiveMcpPort -ne 8772) { $wfText = $wfText -replace 'host\.docker\.internal:8772', ('host.docker.internal:' + $script:EffectiveMcpPort) }
            Write-Utf8NoBom -Path $local -Text $wfText
            if ($n8nAccess.mode -eq 'docker') {
                $remote = '/tmp/pmc-v4-' + $fileName
                $cp = Invoke-Native -File $docker -ArgList @('cp', $local, ($N8nContainer + ':' + $remote)) -TimeoutSec 60
                if ($cp.ExitCode -ne 0) { $failed += $w.name; continue }
                $im = Invoke-N8nCli -Access $n8nAccess -Docker $docker -CliArgs @('import:workflow', ('--input=' + $remote))
                [void](Invoke-Native -File $docker -ArgList @('exec', $N8nContainer, 'rm', '-f', $remote) -TimeoutSec 30)
            } else { $im = Invoke-N8nCli -Access $n8nAccess -Docker $docker -CliArgs @('import:workflow', ('--input=' + $local)) }
            if ($im.ExitCode -eq 0) { $imported += $w.name } else { $failed += $w.name }
        }
        $after = Get-N8nWorkflowList -Access $n8nAccess -Docker $docker
        $beforeIds = @($n8nBefore.items | ForEach-Object { $_.id })
        $lost = @($n8nBefore.items | Where-Object { $after.ok -and (@($after.items | ForEach-Object { $_.id }) -notcontains $_.id) })
        foreach ($nm in $imported) {
            $nid = ''
            if ($after.ok) { $m = @($after.items | Where-Object { $_.name -eq $nm -and $beforeIds -notcontains $_.id } | Select-Object -First 1); if ($m.Count) { $nid = $m[0].id } }
            Add-JournalAction @{ type = 'n8n_workflow'; name = $nm; id = $nid }
        }
        if ($lost.Count -gt 0) { Add-Step 'X05' 'Import n8n workflows' 'FAIL' ('a pre-existing workflow is missing after import: ' + (($lost | ForEach-Object { $_.name }) -join ', ')) }
        elseif ($failed.Count -gt 0) { Add-Step 'X05' 'Import n8n workflows' 'FAIL' ("imported {0}; FAILED: {1}; existing workflows intact" -f $imported.Count, ($failed -join '; ')) }
        else { Add-Step 'X05' 'Import n8n workflows' 'PASS' ("imported {0} new inactive workflow(s): {1}; all {2} pre-existing workflow(s) still present. Credentials must be created in the n8n UI." -f $imported.Count, ($imported -join '; '), $n8nBefore.items.Count) }
        if ($script:PortResolution -and $imported.Count -gt 0) { Add-Step 'X05b' 'n8n workflows use the resolved MCP port' 'PASS' ("imported workflows call host.docker.internal:{0}; pre-existing workflows keep their own URL (never rewritten)" -f $script:EffectiveMcpPort) }
    }
    }

    # X06 tasks ---------------------------------------------------------------------------------------------------------------
    if ($SkipTasks) { Add-Step 'X06' 'Register scheduled tasks' 'NOT_RUN' '-SkipTasks given' }
    elseif (-not $tasksAvailable) { Add-Step 'X06' 'Register scheduled tasks' 'NOT_RUN' 'needs Windows Task Scheduler' }
    elseif ($taskRegisterPlan.Count -eq 0) { Add-Step 'X06' 'Register scheduled tasks' 'PASS' 'both V4 tasks already exist: left untouched' }
    elseif ($taskRegisterPlan.Count -ne $taskNames.Count) { Add-Step 'X06' 'Register scheduled tasks' 'FAIL' ('only one of the two V4 tasks exists; not registering the other automatically. Existing: ' + (($taskNames | Where-Object { $taskRegisterPlan -notcontains $_ }) -join ',')) }
    else {
        try {
            & (Join-Path $PSScriptRoot 'Register-PmcTasks.ps1') -Root $script:RootDir -TaskPrefix $TaskPrefix 6>&1 | Out-Null
            foreach ($tn in $taskNames) { Add-JournalAction @{ type = 'task'; name = $tn } }
            Add-Step 'X06' 'Register scheduled tasks' 'PASS' ('registered ' + ($taskNames -join ', '))
        } catch { Add-Step 'X06' 'Register scheduled tasks' 'FAIL' $_.Exception.Message }
    }

    # The MCP loads its token list at startup, so the validation token must exist BEFORE the MCP is started.
    $validationToken = [Environment]::GetEnvironmentVariable('PMC_VALIDATION_TOKEN')
    $validationTokenNote = ''
    if (-not $SkipValidation -and -not $validationToken) {
        if ($mcpIdentity -eq 'pmc-v4-mcp') { $validationTokenNote = 'MCP already running (it loads tokens only at startup): set $env:PMC_VALIDATION_TOKEN to a valid token, or restart the MCP, then run Run-Validation.ps1' }
        elseif (Test-Path -LiteralPath $appDir) {
            $tokRes = Invoke-Native -File $appPy -ArgList @('-m', 'pmc_ai', 'token-create', '--name', ('install-validation-' + $script:Stamp), '--scopes', 'read,write,orchestrate') -TimeoutSec 60 -WorkDir $appDir -EnvVars @{ PMC_AI_CONFIG = $cfgPath }
            $validationToken = (Get-FirstLine $tokRes.Out)
            if ($tokRes.ExitCode -ne 0 -or -not $validationToken) { $validationToken = $null; $validationTokenNote = 'could not create a validation token' }
            else { Add-JournalAction @{ type = 'token'; name = ('install-validation-' + $script:Stamp) } }
        } else { $validationTokenNote = 'app not installed' }
    }

    # X07 start authorized services -------------------------------------------------------------------------------------------
    $mcpUp = $false
    if ($Start -contains 'ollama') {
        if ($ollama -and -not (Test-PortBusy -Port $OllamaPort)) { Start-Process -FilePath $ollama -ArgumentList 'serve' | Out-Null; Add-Step 'X07-ollama' 'Start Ollama (authorized)' 'PASS' 'ollama serve started' }
        else { Add-Step 'X07-ollama' 'Start Ollama (authorized)' 'NOT_RUN' 'already listening or not installed: not touched' }
    }
    if ($Start -contains 'n8n') {
        $dockerStopped = $docker -and $dockerOk
        if ($dockerStopped -and -not $n8nHttp) { $r = Invoke-Native -File $docker -ArgList @('start', $N8nContainer) -TimeoutSec 60; Add-Step 'X07-n8n' 'Start n8n container (authorized)' $(if ($r.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) ("docker start $N8nContainer exit " + $r.ExitCode) }
        else { Add-Step 'X07-n8n' 'Start n8n container (authorized)' 'NOT_RUN' 'already answering or docker unavailable: not touched' }
    }
    if ($Start -contains 'mcp') {
        if ($script:X07McpRecorded) { $mcpUp = $true }
        elseif ($mcpIdentity -eq 'pmc-v4-mcp') { $mcpUp = $true; Add-Step 'X07-mcp' 'Start V4 MCP' 'PASS' 'already running: not restarted' }
        elseif (-not (Test-Path -LiteralPath $appDir)) { Add-Step 'X07-mcp' 'Start V4 MCP' 'NOT_RUN' 'app not installed' }
        elseif (Test-PortBusy -Port $mcpPortEff) { Add-Step 'X07-mcp' 'Start V4 MCP' 'FAIL' "port $mcpPortEff became busy during the install: not starting" }
        else {
            $started = $false
            $proc = $null
            if ($tasksAvailable -and ($existingTasks -contains $taskNames[0] -or $taskRegisterPlan.Count -gt 0) -and -not $SkipTasks) {
                try { Start-ScheduledTask -TaskName $taskNames[0]; $started = $true } catch { }
            }
            if (-not $started) {
                $hostExe = (Get-Process -Id $PID).Path
                $logDir = Join-PathParts $script:RootDir 'data' 'logs'
                if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Force -Path $logDir | Out-Null }
                $so = Join-Path $logDir 'mcp-start.out.log'; $se = Join-Path $logDir 'mcp-start.err.log'
                # -EmbeddedWorker: tick the queue in-process so Run-Validation missions complete without n8n.
                $sa = @('-NoProfile', '-File', (Join-PathParts $appDir 'windows' 'Start-PmcAi.ps1'), '-Root', $script:RootDir, '-EmbeddedWorker') | ForEach-Object { ConvertTo-QuotedArg $_ }
                $sp = @{ FilePath = $hostExe; ArgumentList = $sa; PassThru = $true; RedirectStandardOutput = $so; RedirectStandardError = $se }
                if (Test-IsWindows) { $sp['WindowStyle'] = 'Hidden' }
                $proc = Start-Process @sp
                Add-JournalAction @{ type = 'process'; pid = $proc.Id; name = $proc.ProcessName; start_ticks = $proc.StartTime.ToUniversalTime().Ticks }
            }
            $deadline = (Get-Date).AddSeconds(40)
            while ((Get-Date) -lt $deadline -and -not $mcpUp) { Start-Sleep -Milliseconds 800; if ((Get-HealthIdentity -Port $mcpPortEff) -eq 'pmc-v4-mcp') { $mcpUp = $true } }
            if ($mcpUp -and $proc) {
                $layer = @($proc.Id); $desc = @()
                for ($depth = 0; $depth -lt 3; $depth++) {
                    $next = @(); foreach ($lp in $layer) { $next += @(Get-ChildProcessIds -ParentId $lp) }
                    $desc += $next; $layer = $next
                }
                foreach ($cid in $desc) {
                    $cp = Get-Process -Id $cid -ErrorAction SilentlyContinue
                    if ($cp) { try { Add-JournalAction @{ type = 'process'; pid = $cp.Id; name = $cp.ProcessName; start_ticks = $cp.StartTime.ToUniversalTime().Ticks } } catch { } }
                }
            }
            if ($mcpUp) { Add-Step 'X07-mcp' 'Start V4 MCP' 'PASS' ("healthz on 127.0.0.1:{0} identifies pmc-ai-engineering" -f $mcpPortEff) }
            else { Add-Step 'X07-mcp' 'Start V4 MCP' 'FAIL' ("no V4 healthz on port $mcpPortEff within 40s; see $($script:RootDir)\data\logs\mcp.log") }
        }
    } else { Add-Step 'X07-mcp' 'Start V4 MCP' 'NOT_RUN' "'mcp' not in -Start" }

    # X08 validation --------------------------------------------------------------------------------------------------------------
    if ($SkipValidation) { Add-Step 'X08' 'Run-Validation.ps1' 'NOT_RUN' '-SkipValidation given' }
    elseif (-not $mcpUp) { Add-Step 'X08' 'Run-Validation.ps1' 'NOT_RUN' 'MCP is not running' }
    else {
        $cfgNow = ''
        if (Test-Path -LiteralPath $cfgPath) { $cfgNow = Read-TextTolerant -Path $cfgPath }
        if (-not $validationToken) { Add-Step 'X08' 'Run-Validation.ps1' 'NOT_RUN' $validationTokenNote }
        elseif (-not $ValidateOnSandbox -and $cfgNow -notmatch 'pmc-validation-scratch') { Add-Step 'X08' 'Run-Validation.ps1' 'NOT_RUN' 'the existing config has no pmc-validation-scratch repo; missions would run in your Sandbox repository (new branch and worktree in its .git). Add that repo alias to the config or pass -ValidateOnSandbox' }
        else {
            $env:PMC_VALIDATION_TOKEN = $validationToken
            $validationToken = $null
            # Child pwsh + hard timeout: a bare `& script | Out-String` has no cap (MissionTimeoutSec
            # defaults to 900s). CLI `ollama list` shims can report models while HTTP :11434 is down.
            $ollamaHttp = Test-HttpOk -Url ("http://127.0.0.1:{0}/api/tags" -f $OllamaPort)
            $valHost = (Get-Process -Id $PID).Path
            $valArgs = @(
                '-NoProfile', '-File', (Join-Path $PSScriptRoot 'Run-Validation.ps1'),
                '-Root', $script:RootDir,
                '-BaseUrl', ('http://127.0.0.1:{0}' -f $mcpPortEff),
                '-MissionTimeoutSec', '120'
            )
            if (-not $ValidateOnSandbox) { $valArgs += @('-Repo', 'pmc-validation-scratch') }
            if ($ollamaModels.Count -eq 0 -or -not $ollamaHttp) { $valArgs += '-SkipModel' }
            $valOut = ''
            try {
                $valRun = Invoke-Native -File $valHost -ArgList $valArgs -TimeoutSec 240 -EnvVars @{ PMC_VALIDATION_TOKEN = [string]$env:PMC_VALIDATION_TOKEN }
                $valOut = [string]($valRun.Out + $valRun.Err)
                if ($valRun.TimedOut) { $valOut = 'Run-Validation.ps1 timed out after 240s (killed): ' + $valOut }
                elseif (-not $valRun.Started) { $valOut = 'Run-Validation.ps1 failed to start: ' + $valRun.Error }
            } catch { $valOut = 'ERROR: ' + $_.Exception.Message }
            finally { Remove-Item Env:PMC_VALIDATION_TOKEN -ErrorAction SilentlyContinue }
            $vdir = Join-PathParts $script:RootDir 'data' 'validation'
            $vfile = $null
            if (Test-Path -LiteralPath $vdir) { $vfile = Get-ChildItem -LiteralPath $vdir -Filter 'validation-*.json' -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1 }
            if ($vfile) {
                $vj = (Read-TextTolerant -Path $vfile.FullName) | ConvertFrom-Json
                foreach ($vr in @($vj.results)) { Add-Step ('X08-' + $vr.id) ('Validation: ' + $vr.name) $vr.status ([string]$vr.evidence) }
                Add-Step 'X08' 'Run-Validation.ps1' $(if ([int]$vj.failed -eq 0) { 'PASS' } else { 'FAIL' }) ("ran; {0} passed, {1} failed, {2} not run; report {3}" -f $vj.passed, $vj.failed, $vj.not_run, $vfile.FullName)
            } else { Add-Step 'X08' 'Run-Validation.ps1' 'FAIL' ('no validation report produced: ' + (Get-FirstLine $valOut)) }
        }
    }
} catch {
    Add-Step 'XERR' 'Install aborted' 'FAIL' ($_.Exception.Message + '. Nothing already existing was modified. Undo what was created with: Install-PMC-V4.ps1 -Rollback -Apply') -Critical
}

# --- Z: existing work must be untouched ----------------------------------------------------------------------------------------
if ($script:Fingerprints.Count -gt 0) {
    $legAfter = Get-TreeFingerprint -Path $script:LegacyDir
    $legBefore = $script:Fingerprints['legacy']
    if (-not $legBefore.exists) { Add-Step 'Z01' 'Existing PMC install unchanged' 'PASS' 'no existing install was present' }
    elseif ($legAfter.hash -eq $legBefore.hash) { Add-Step 'Z01' 'Existing PMC install unchanged' 'PASS' ("{0} file(s): size+mtime fingerprint identical before/after" -f $legAfter.files) }
    else { Add-Step 'Z01' 'Existing PMC install unchanged' 'FAIL' 'fingerprint differs (a running legacy service may have written logs; compare with backup-manifest.json)' }
    $secretsAfter = Get-SecretFingerprints -Dirs $secretDirs
    $secretRoot = Join-PathParts $script:RootDir 'data' 'secrets'
    $changed = @($secretsBefore.Keys | Where-Object { -not $secretsAfter.ContainsKey($_) -or $secretsAfter[$_] -ne $secretsBefore[$_] })
    Add-Step 'Z02' 'DPAPI / credential files unchanged' $(if ($changed.Count -eq 0) { 'PASS' } else { 'FAIL' }) ("{0} secret-like file(s) fingerprinted (content never printed); changed: {1}" -f $secretsBefore.Count, $changed.Count)
    $repoAfter = Get-RepoState -Path $script:SandboxDir -Git $git
    if (-not $repoState.exists) { Add-Step 'Z03' 'Sandbox checkout (incl. unpublished local changes) unchanged' 'NOT_RUN' 'no checkout present' }
    elseif ($repoAfter.head -eq $repoState.head -and $repoAfter.dirty -eq $repoState.dirty -and $repoAfter.branch -eq $repoState.branch) { Add-Step 'Z03' 'Sandbox checkout (incl. unpublished local changes) unchanged' 'PASS' ("head/branch/uncommitted count identical ({0} uncommitted)" -f $repoAfter.dirty) }
    else { Add-Step 'Z03' 'Sandbox checkout (incl. unpublished local changes) unchanged' 'FAIL' 'head, branch or uncommitted count changed' }
    $dBefore = $script:Fingerprints['docker']
    if ($dBefore.ok) {
        $dAfter = Get-DockerInventory -Docker $docker
        $same = ($dAfter.ok -and (($dAfter.containers -join ';') -eq ($dBefore.containers -join ';')) -and (($dAfter.networks -join ';') -eq ($dBefore.networks -join ';')))
        Add-Step 'Z04' 'Docker containers and isolated networks unchanged' $(if ($same) { 'PASS' } else { 'FAIL' }) ("{0} container(s), {1} network(s) before; set identical after: {2}" -f @($dBefore.containers).Count, @($dBefore.networks).Count, $same)
    } else { Add-Step 'Z04' 'Docker containers and isolated networks unchanged' 'NOT_RUN' 'docker not available' }
}

$o = Write-FinalReport -Mode 'apply'
if ($o -eq 'FAIL') { exit 1 } else { exit 0 }
