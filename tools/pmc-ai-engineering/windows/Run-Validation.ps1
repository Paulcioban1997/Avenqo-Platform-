<#
.SYNOPSIS
  The ONLY authority on what really works on THIS PC. Runs real checks against your running stack and writes
  data\validation\validation-<timestamp>.json. Every step ends PASS, FAIL or NOT_RUN. Nothing is simulated.
  It never authorizes a deploy, never touches Production/FISQORA, never prints tokens.
.EXAMPLE
  $env:PMC_VALIDATION_TOKEN = '<token with read,write,orchestrate>'   # current session only
  .\Run-Validation.ps1 -Repo avenqo-sandbox -QaProfile docs-only
  .\Run-Validation.ps1 -AllowDisruptive      # also kills Ollama to prove the watchdog restarts it
  .\Run-Validation.ps1 -RealPublish          # asks for owner PIN, pushes the validation branch (never deploys)
#>
[CmdletBinding()]
param(
    [string]$Root = (Join-Path $env:USERPROFILE 'PMC-AI-Engineering-V4'),
    [string]$BaseUrl = 'http://127.0.0.1:8772',
    [string]$TokenEnv = 'PMC_VALIDATION_TOKEN',
    [string]$Repo = 'avenqo-sandbox',
    [string]$QaProfile = 'docs-only',
    [string]$N8nWebhook = '',
    [int]$MissionTimeoutSec = 900,
    [switch]$AllowDisruptive,
    [switch]$RealPublish,
    [switch]$SkipModel
)
. (Join-Path $PSScriptRoot 'Common.ps1')
Initialize-PmcEncoding
$results = New-Object System.Collections.ArrayList
$token = [Environment]::GetEnvironmentVariable($TokenEnv)
if (-not $token) { throw "Set `$env:$TokenEnv to an MCP token first (create with: python -m pmc_ai token-create --name validation --scopes read,write,orchestrate)." }

function Add-Result([string]$Id, [string]$Name, [string]$Status, [string]$Evidence) {
    [void]$results.Add([pscustomobject]@{ id = $Id; name = $Name; status = $Status; evidence = $Evidence })
    Write-Host ('[{0}] {1} {2} - {3}' -f $Status, $Id, $Name, $Evidence)
}

function Invoke-Mcp {
    param([string]$Method, $Params = @{}, [string]$Tok = $token, [switch]$ReturnStatus)
    $body = @{ jsonrpc = '2.0'; id = 1; method = $Method; params = $Params } | ConvertTo-Json -Depth 20 -Compress
    $headers = @{}
    if ($Tok) { $headers['Authorization'] = "Bearer $Tok" }
    try {
        # Local MCP should answer quickly; 120s hid wedged workers and burned Install's Apply budget on Windows CI.
        $r = Invoke-WebRequest -Uri "$BaseUrl/mcp" -Method Post -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) -ContentType 'application/json; charset=utf-8' -Headers $headers -UseBasicParsing -TimeoutSec 30
        if ($ReturnStatus) { return [int]$r.StatusCode }
        return ($r.Content | ConvertFrom-Json)
    } catch {
        $code = 0
        if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
        if ($ReturnStatus) { return $code }
        throw
    }
}

function Invoke-Tool([string]$Name, $ToolArgs = @{}) {
    $r = Invoke-Mcp -Method 'tools/call' -Params @{ name = $Name; arguments = $ToolArgs }
    if ($r.PSObject.Properties.Name -contains 'error') { throw "tool $Name error: $($r.error.message)" }
    $text = $r.result.content[0].text
    if ($r.result.isError) { throw "tool $Name rejected: $text" }
    return ($text | ConvertFrom-Json)
}

function Wait-Mission([string]$Id, [string[]]$Until, [int]$TimeoutSec) {
    $end = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $end) {
        try { [void](Invoke-Tool 'orchestrator_tick') } catch { }
        $p = Invoke-Tool 'mission_progress' @{ mission_id = $Id }
        if ($Until -contains $p.status) { return $p }
        Start-Sleep -Seconds 3
    }
    return (Invoke-Tool 'mission_progress' @{ mission_id = $Id })
}

# V01 pmc services
$down = @()
foreach ($p in 8768, 8769, 8770, 8771) { if (-not (Test-TcpPort -Port $p)) { $down += $p } }
if ($down.Count -eq 0) { Add-Result 'V01' 'PMC services 8768-8771 listening' 'PASS' 'all 4 ports accept TCP' }
else { Add-Result 'V01' 'PMC services 8768-8771 listening' 'FAIL' ("closed ports: " + ($down -join ',')) }

# V02 MCP auth
try {
    $h = Invoke-WebRequest -Uri "$BaseUrl/healthz" -UseBasicParsing -TimeoutSec 5
    $noTok = Invoke-Mcp -Method 'tools/list' -Tok '' -ReturnStatus
    $badTok = Invoke-Mcp -Method 'tools/list' -Tok 'pmc_definitely_wrong' -ReturnStatus
    $okTok = Invoke-Mcp -Method 'tools/list' -ReturnStatus
    if ($noTok -eq 401 -and $badTok -eq 401 -and $okTok -eq 200) { Add-Result 'V02' 'MCP up and authenticated' 'PASS' 'no token=401, bad token=401, valid token=200' }
    else { Add-Result 'V02' 'MCP up and authenticated' 'FAIL' "no=$noTok bad=$badTok ok=$okTok" }
} catch { Add-Result 'V02' 'MCP up and authenticated' 'FAIL' $_.Exception.Message }

# V03 allowlist, no exec surface
try {
    $tools = (Invoke-Mcp -Method 'tools/list').result.tools
    $names = @($tools | ForEach-Object { $_.name })
    $bad = @($names | Where-Object { $_ -match 'exec|shell|command|cmd|powershell|bash|eval' })
    $props = @($tools | ForEach-Object { @($_.inputSchema.properties.PSObject.Properties | ForEach-Object { $_.Name }) } | Where-Object { $_ -match 'command|argv|cmd|shell|script' })
    if ($bad.Count -eq 0 -and $props.Count -eq 0) { Add-Result 'V03' 'No arbitrary-exec tool exposed' 'PASS' ("{0} tools visible to this token" -f $names.Count) }
    else { Add-Result 'V03' 'No arbitrary-exec tool exposed' 'FAIL' (($bad + $props) -join ',') }
} catch { Add-Result 'V03' 'No arbitrary-exec tool exposed' 'FAIL' $_.Exception.Message }

# V04 models
$installed = @()
try {
    $m = Invoke-Tool 'list_models'
    $installed = @($m.models | Where-Object { $_.installed -eq $true } | ForEach-Object { $_.name })
    if ($m.installed_known -and $installed.Count -gt 0) { Add-Result 'V04' 'Ollama reachable, models installed' 'PASS' ('installed (configured): ' + ($installed -join ', ')) }
    else { Add-Result 'V04' 'Ollama reachable, models installed' 'FAIL' 'Ollama unreachable or no configured model is installed (run: ollama list; fix models[] in config)' }
} catch { Add-Result 'V04' 'Ollama reachable, models installed' 'FAIL' $_.Exception.Message }

# V05 deterministic mission end to end (queue -> worktree -> edit engine -> QA -> review -> preview)
$stamp = (Get-Date).ToString('yyyyMMddHHmmss')
$mid = $null
try {
    $edits = @{ edits = @(@{ op = 'create'; path = "docs/pmc-validation-$stamp.md"; content = "# PMC validation probe`nCreated by Run-Validation.ps1 on $stamp. Safe to delete.`n" }) }
    $sub = Invoke-Tool 'submit_mission' @{ title = "validation probe $stamp"; goal = 'Create a harmless docs probe file'; repo = $Repo; qa_profile = $QaProfile; edits = $edits; commit_message = "docs: pmc validation probe $stamp" }
    $mid = $sub.mission_id
    $p = Wait-Mission $mid @('READY_FOR_REVIEW', 'FAILED', 'CANCELLED') $MissionTimeoutSec
    $qa = Invoke-Tool 'qa_results' @{ mission_id = $mid }
    $diff = Invoke-Tool 'mission_diff' @{ mission_id = $mid }
    if ($p.status -eq 'READY_FOR_REVIEW' -and $qa.qa.passed -and $qa.review.passed -and $diff.diff -match 'pmc-validation') { Add-Result 'V05' 'Mission e2e: queue->worktree->edit->QA->review->preview' 'PASS' "mission $mid head $($p.head_sha)" }
    else { Add-Result 'V05' 'Mission e2e: queue->worktree->edit->QA->review->preview' 'FAIL' "status=$($p.status) error=$($p.last_error)" }
} catch { Add-Result 'V05' 'Mission e2e: queue->worktree->edit->QA->review->preview' 'FAIL' $_.Exception.Message }

# V06 model-driven mission (Ollama -> structured edit -> engine)
if ($SkipModel -or $installed.Count -eq 0) { Add-Result 'V06' 'Local-model mission (Ollama -> edit engine)' 'NOT_RUN' 'skipped or no installed model' }
else {
    try {
        $s = Invoke-Tool 'submit_mission' @{ title = "llm probe $stamp"; goal = "Create the new file docs/pmc-llm-probe-$stamp.md with exactly one line: 'PMC LLM probe OK'."; repo = $Repo; qa_profile = $QaProfile; size = 'S'; files_hint = @('README.md') }
        $p = Wait-Mission $s.mission_id @('READY_FOR_REVIEW', 'FAILED', 'CANCELLED') $MissionTimeoutSec
        if ($p.status -eq 'READY_FOR_REVIEW') { Add-Result 'V06' 'Local-model mission (Ollama -> edit engine)' 'PASS' "model=$($p.model)" }
        else { Add-Result 'V06' 'Local-model mission (Ollama -> edit engine)' 'FAIL' "status=$($p.status) error=$($p.last_error)" }
    } catch { Add-Result 'V06' 'Local-model mission (Ollama -> edit engine)' 'FAIL' $_.Exception.Message }
}

# V07 failover without Codex
if ($SkipModel -or $installed.Count -eq 0) { Add-Result 'V07' 'Failover without Codex (quota exhausted)' 'NOT_RUN' 'needs an installed local model' }
else {
    try {
        Push-Location -LiteralPath (Join-Path $Root 'app')
        $env:PMC_AI_CONFIG = Join-Path $Root 'config\pmc-ai.json'
        $py = Get-PmcPython -Root $Root
        & $py -m pmc_ai quota-mark --provider codex --hours 1 | Out-Null
        Pop-Location
        $s = Invoke-Tool 'submit_mission' @{ title = "failover probe $stamp"; goal = "Create docs/pmc-failover-probe-$stamp.md with one line: 'failover OK'."; repo = $Repo; qa_profile = $QaProfile; size = 'XL' }
        $p = Wait-Mission $s.mission_id @('READY_FOR_REVIEW', 'FAILED', 'CANCELLED') $MissionTimeoutSec
        if ($p.status -eq 'READY_FOR_REVIEW' -and $p.model -and $p.model -ne 'codex') { Add-Result 'V07' 'Failover without Codex (quota exhausted)' 'PASS' "served by local model $($p.model)" }
        else { Add-Result 'V07' 'Failover without Codex (quota exhausted)' 'FAIL' "status=$($p.status) model=$($p.model) error=$($p.last_error)" }
    } catch { Add-Result 'V07' 'Failover without Codex (quota exhausted)' 'FAIL' $_.Exception.Message }
    finally {
        try { Push-Location -LiteralPath (Join-Path $Root 'app'); & (Get-PmcPython -Root $Root) -m pmc_ai quota-mark --provider codex --clear | Out-Null; Pop-Location } catch { }
    }
}

# V08 recovery (opt-in because it kills Ollama)
if (-not $AllowDisruptive) { Add-Result 'V08' 'Watchdog restarts a killed Ollama' 'NOT_RUN' 'pass -AllowDisruptive to run' }
else {
    try {
        Get-Process -Name 'ollama*' -ErrorAction SilentlyContinue | Stop-Process -Force
        Start-Sleep -Seconds 3
        $was = Test-HttpOk -Url 'http://127.0.0.1:11434/api/tags'
        & (Join-Path $PSScriptRoot 'Invoke-PmcWatchdog.ps1') -Root $Root | Out-Null
        $end = (Get-Date).AddSeconds(90); $up = $false
        while ((Get-Date) -lt $end -and -not $up) { Start-Sleep -Seconds 3; $up = Test-HttpOk -Url 'http://127.0.0.1:11434/api/tags' }
        if (-not $was -and $up) { Add-Result 'V08' 'Watchdog restarts a killed Ollama' 'PASS' 'Ollama down after kill, back up after watchdog pass' }
        else { Add-Result 'V08' 'Watchdog restarts a killed Ollama' 'FAIL' "downAfterKill=$(-not $was) upAfterWatchdog=$up" }
    } catch { Add-Result 'V08' 'Watchdog restarts a killed Ollama' 'FAIL' $_.Exception.Message }
}

# V09 publish preview (never authorizes)
if ($mid) {
    try {
        $pv = Invoke-Tool 'github_publish_preview' @{ mission_id = $mid }
        if ($pv.publish_challenge -and $pv.branch) { Add-Result 'V09' 'GitHub publish preview (no push)' 'PASS' "branch $($pv.branch) compare $($pv.compare_url)" }
        else { Add-Result 'V09' 'GitHub publish preview (no push)' 'FAIL' 'no challenge returned' }
        if ($RealPublish) {
            $pin = Read-Host -AsSecureString -Prompt 'Owner PIN (hidden) to publish THE VALIDATION BRANCH ONLY'
            $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($pin)
            try { $plain = [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) } finally { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
            [void](Invoke-Tool 'authorize_publish' @{ mission_id = $mid; head_sha = $pv.head_sha; challenge = $pv.publish_challenge; owner_pin = $plain })
            $plain = $null
            $p = Wait-Mission $mid @('PUBLISHED', 'FAILED') $MissionTimeoutSec
            if ($p.status -eq 'PUBLISHED') { Add-Result 'V10' 'Real GitHub publish of validation branch (non-force)' 'PASS' "published $($pv.branch); open: $($pv.compare_url)" }
            else { Add-Result 'V10' 'Real GitHub publish of validation branch (non-force)' 'FAIL' "status=$($p.status) error=$($p.last_error)" }
        } else { Add-Result 'V10' 'Real GitHub publish of validation branch (non-force)' 'NOT_RUN' 'pass -RealPublish (needs owner PIN + git credentials already configured on this PC)' }
    } catch { Add-Result 'V09' 'GitHub publish preview (no push)' 'FAIL' $_.Exception.Message }
} else { Add-Result 'V09' 'GitHub publish preview (no push)' 'NOT_RUN' 'V05 produced no mission' }

# V11 sandbox deploy preview (read-only GET /health /ready)
if ($mid) {
    try {
        $dp = Invoke-Tool 'deploy_preview' @{ mission_id = $mid }
        if ($dp.sandbox_now.healthy) { Add-Result 'V11' 'Sandbox /health /ready reachable from this PC' 'PASS' "git_sha=$($dp.sandbox_now.backend.git_sha)" }
        else { Add-Result 'V11' 'Sandbox /health /ready reachable from this PC' 'FAIL' ($dp.sandbox_now | ConvertTo-Json -Depth 5 -Compress) }
    } catch { Add-Result 'V11' 'Sandbox /health /ready reachable from this PC' 'FAIL' $_.Exception.Message }
}

# V12 n8n intake
if (-not $N8nWebhook) { Add-Result 'V12' 'n8n webhook -> MCP intake' 'NOT_RUN' 'pass -N8nWebhook <url> after importing n8n\pmc-01-mission-intake.json' }
else { Add-Result 'V12' 'n8n webhook -> MCP intake' 'NOT_RUN' 'manual: POST a mission to the webhook with your secret header, then check list_missions (secret header must not be typed here)' }

# V13 crash resume: kill the MCP/worker python process mid-mission (like a crash or a reboot), restart it through the
# scheduled task and check that the SAME mission resumes from its persisted checkpoint (one commit, no duplicate, bounded attempts).
# Opt-in (-AllowDisruptive) because it kills the MCP process; needs an installed Ollama model so the mission runs long enough.
if (-not $AllowDisruptive) { Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'NOT_RUN' 'pass -AllowDisruptive to run (kills the MCP python process, the scheduled task restarts it)' }
elseif ($SkipModel -or $installed.Count -eq 0) { Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'NOT_RUN' 'needs an installed local model (see V04) so the mission is still running when it is killed' }
else {
    try {
        $lease = 900
        try { $cfgJson = Get-Content -LiteralPath (Join-Path $Root 'config\pmc-ai.json') -Raw | ConvertFrom-Json; if ($cfgJson.limits.lease_seconds) { $lease = [int]$cfgJson.limits.lease_seconds } } catch { }
        $port = ([Uri]$BaseUrl).Port
        $r13 = Invoke-Tool 'submit_mission' @{ title = "resume probe $stamp"; goal = "Create the new file docs/pmc-resume-probe-$stamp.md with exactly one line: 'PMC resume probe OK'."; repo = $Repo; qa_profile = $QaProfile; size = 'M'; files_hint = @('README.md') }
        $rid = $r13.mission_id
        $end = (Get-Date).AddSeconds(120); $p = $null
        while ((Get-Date) -lt $end) {
            try { [void](Invoke-Tool 'orchestrator_tick') } catch { }
            $p = Invoke-Tool 'mission_progress' @{ mission_id = $rid }
            if ($p.status -ne 'QUEUED') { break }
            Start-Sleep -Seconds 1
        }
        $owners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object { $_.OwningProcess } | Sort-Object -Unique)
        if ($p.status -ne 'RUNNING') { Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'NOT_RUN' "mission was $($p.status) when the kill window opened (nothing to interrupt)" }
        elseif ($owners.Count -eq 0) { Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'NOT_RUN' "no process is listening on port $port" }
        else {
            foreach ($procId in $owners) { Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue }
            Start-Sleep -Seconds 2
            $wasDown = -not (Test-TcpPort -Port $port)
            $taskName = (Get-PmcTaskPrefix -Root $Root) + '-MCP'
            try { Start-ScheduledTask -TaskName $taskName -ErrorAction Stop }
            catch { try { & (Join-Path $PSScriptRoot 'Invoke-PmcWatchdog.ps1') -Root $Root | Out-Null } catch { } }
            $end = (Get-Date).AddSeconds(120); $up = $false
            while ((Get-Date) -lt $end -and -not $up) { Start-Sleep -Seconds 3; $up = Test-HttpOk -Url "$BaseUrl/healthz" }
            if (-not $up) { Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'FAIL' "MCP did not come back after kill ($taskName); killed pids: $($owners -join ',')" }
            else {
                # the lease (default 900 s) must expire before the dead worker's mission is taken over, then the first backoff (30 s) applies
                $p = Wait-Mission $rid @('READY_FOR_REVIEW', 'FAILED', 'CANCELLED') ([Math]::Max($MissionTimeoutSec, $lease + 240))
                $commits = -1
                if ($p.status -eq 'READY_FOR_REVIEW') { $pv13 = Invoke-Tool 'github_publish_preview' @{ mission_id = $rid }; $commits = @($pv13.commits).Count }
                if ($p.status -eq 'READY_FOR_REVIEW' -and $wasDown -and $p.attempts -ge 1 -and $p.attempts -lt $p.max_attempts -and $commits -eq 1) {
                    Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'PASS' "killed pid(s) $($owners -join ',') mid-run; mission $rid resumed after restart: attempts=$($p.attempts)/$($p.max_attempts), commits=$commits"
                } elseif ($p.status -eq 'READY_FOR_REVIEW' -and $p.attempts -lt 1) {
                    Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'NOT_RUN' "mission finished before the kill took effect (attempts=0); run again"
                } else {
                    Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'FAIL' "status=$($p.status) attempts=$($p.attempts)/$($p.max_attempts) commits=$commits downAfterKill=$wasDown error=$($p.last_error)"
                }
            }
        }
    } catch { Add-Result 'V13' 'Mission resumes after MCP/worker crash (kill + restart)' 'FAIL' $_.Exception.Message }
}
Add-Result 'V14' 'ChatGPT connector -> MCP' 'NOT_RUN' 'manual: add the connector in ChatGPT (developer mode) and ask it to call health; cannot be tested from this script'

$outDir = Join-Path $Root 'data\validation'
$outFile = Join-Path $outDir ("validation-" + (Get-Date).ToString('yyyyMMdd-HHmmss') + '.json')
$summary = [pscustomobject]@{ generated_at = (Get-Date).ToString('o'); computer = $env:COMPUTERNAME
    passed = @($results | Where-Object { $_.status -eq 'PASS' }).Count; failed = @($results | Where-Object { $_.status -eq 'FAIL' }).Count
    not_run = @($results | Where-Object { $_.status -eq 'NOT_RUN' }).Count; results = $results }
Write-Utf8NoBom -Path $outFile -Text ($summary | ConvertTo-Json -Depth 6)
Write-Host ''
Write-Host ("Passed {0}, Failed {1}, Not run {2}. Report: {3}" -f $summary.passed, $summary.failed, $summary.not_run, $outFile)
if ($summary.failed -gt 0) { exit 1 } else { exit 0 }
