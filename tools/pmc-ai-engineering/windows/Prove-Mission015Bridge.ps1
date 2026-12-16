<#
.SYNOPSIS
  Post-sync validation (no secrets printed): 401 unauth, authorized health -> 4.0.1, tunnel readyz.
#>
[CmdletBinding()]
param([string]$Root = 'C:\Users\paulm\PMC-AI-Engineering-V4')
$ErrorActionPreference = 'Stop'
. (Join-Path $Root 'app\windows\Common.ps1')
Initialize-PmcEncoding
$fail = 0
function Ok([string]$n, [string]$d) { Write-Host "[PASS] $n - $d" }
function Bad([string]$n, [string]$d) { Write-Host "[FAIL] $n - $d"; $script:fail++ }

# Tunnel
try {
  $t = Invoke-WebRequest 'http://127.0.0.1:8080/readyz' -UseBasicParsing -TimeoutSec 5
  if ($t.StatusCode -eq 200 -and $t.Content -match 'ready') { Ok 'tunnel_readyz' '200 ready' } else { Bad 'tunnel_readyz' $t.Content }
} catch { Bad 'tunnel_readyz' $_.Exception.Message }

# Bridge identity
try {
  $h = Invoke-RestMethod 'http://127.0.0.1:8772/healthz' -TimeoutSec 5
  if ($h.service -eq 'pmc-mission015-bridge' -and $h.version -eq '4.0.1') { Ok 'bridge_healthz' "$($h.service) $($h.version)" }
  else { Bad 'bridge_healthz' ($h | ConvertTo-Json -Compress) }
} catch { Bad 'bridge_healthz' $_.Exception.Message }

# 401 unauth
try {
  Invoke-RestMethod -Method POST -Uri 'http://127.0.0.1:8772/mission015' -ContentType 'application/json' -Body '{"op":"health"}' -TimeoutSec 10 | Out-Null
  Bad 'auth_required' 'unexpected 2xx without bearer'
} catch {
  $code = 0
  if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
  if ($code -eq 401) { Ok 'auth_required' '401 without bearer' } else { Bad 'auth_required' "code=$code" }
}

# Authorized health (trim + strip accidental "Bearer " prefix — same as Start-Mission015Bridge)
$token = (Unprotect-PmcSecret -Path (Join-Path $Root 'data\secrets\PMC_MISSION015_TOKEN.dpapi')).Trim()
if ($token.ToLowerInvariant().StartsWith('bearer ')) { $token = $token.Substring(7).Trim() }
try {
  $r = Invoke-RestMethod -Method POST -Uri 'http://127.0.0.1:8772/mission015' `
    -Headers @{ Authorization = "Bearer $token"; 'Content-Type' = 'application/json' } `
    -Body '{"op":"health"}' -TimeoutSec 30
  if ($r.ok -and $r.tool -eq 'system_health' -and $r.data.version -eq '4.0.1' -and $r.bridge.service -eq 'pmc-mission015-bridge') {
    Ok 'system_health' "tool=$($r.tool) version=$($r.data.version) bridge=$($r.bridge.service)"
  } else { Bad 'system_health' (($r | ConvertTo-Json -Depth 4 -Compress).Substring(0, [Math]::Min(240, 999))) }
} catch {
  $code = 0
  if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
  Bad 'system_health' "HTTP $code — if 401 after Option A: trim/restart bridge; check orphans on :8772; V4 bearer distinct"
} finally { $token = $null; Remove-Item Env:PMC_MISSION015_TOKEN -ErrorAction SilentlyContinue }

# Distinct digests (after trim)
$a = (Unprotect-PmcSecret -Path (Join-Path $Root 'data\secrets\PMC_MISSION015_TOKEN.dpapi')).Trim()
$b = (Unprotect-PmcSecret -Path (Join-Path $Root 'data\secrets\PMC_V4_MCP_BEARER.dpapi')).Trim()
if ($a.ToLowerInvariant().StartsWith('bearer ')) { $a = $a.Substring(7).Trim() }
$sha = [Security.Cryptography.SHA256]::Create()
$da = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($a))).Replace('-','')
$db = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($b))).Replace('-','')
if ($da -ne $db) { Ok 'tokens_distinct' 'MISSION015 edge != V4 upstream bearer' }
else { Bad 'tokens_distinct' 'both DPAPI secrets still identical — run Option A for PMC_MISSION015_TOKEN only' }
$a = $null; $b = $null; [GC]::Collect()

# Single listener sanity
$bridges = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'bridge-mission015' })
$legacy = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'pmc_mission_015\.py' })
if ($legacy.Count -eq 0 -and $bridges.Count -ge 1) { Ok 'no_orphan_8772' "bridges=$($bridges.Count) legacy=0" }
else { Bad 'no_orphan_8772' "bridges=$($bridges.Count) legacy=$($legacy.Count)" }

if ($fail -eq 0) { Write-Host 'OVERALL PASS — READY FOR CHATGPT V4 TEST'; exit 0 }
Write-Host "OVERALL FAIL ($fail)"; exit 1
