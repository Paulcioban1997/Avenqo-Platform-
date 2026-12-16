$ErrorActionPreference = 'Stop'
$work = 'C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\n8n-hotfix'
$py = 'C:\Users\paulm\PMC-AI-Engineering-V4\venv\Scripts\python.exe'

Write-Output 'STOP n8n'
docker stop pmc-n8n | Out-Null
Start-Sleep -Seconds 2

# Fresh copy from volume (authoritative)
docker run --rm -v pmc_n8n_data:/data -v "${work}:/patch" alpine cp /data/database.sqlite /patch/database.sqlite

Write-Output 'PUBLISH allowlist fix'
& $py "$work\publish_allowlist_fix.py"
if ($LASTEXITCODE -ne 0) { throw 'publish_allowlist_fix failed' }

Write-Output 'INSTALL patched DB into volume as uid 1000'
docker run --rm -v pmc_n8n_data:/data -v "${work}:/patch" alpine sh -c "cp /patch/database.sqlite /data/database.sqlite && chown 1000:1000 /data/database.sqlite && chmod 664 /data/database.sqlite && ls -la /data/database.sqlite"

Write-Output 'START n8n'
docker start pmc-n8n | Out-Null
$ok = $false
for ($i = 0; $i -lt 40; $i++) {
  Start-Sleep -Seconds 2
  try {
    $h = Invoke-RestMethod 'http://127.0.0.1:5678/healthz' -TimeoutSec 3
    if ($h.status -eq 'ok') { $ok = $true; Write-Output "N8N_OK i=$i"; break }
  } catch {}
  $st = docker inspect pmc-n8n --format '{{.State.Status}} restarting={{.State.Restarting}}'
  Write-Output "wait $i $st"
}
if (-not $ok) {
  docker logs pmc-n8n --tail 30
  throw 'n8n failed to become healthy'
}

# Re-copy live DB and verify ACTIVE published version
docker run --rm -v pmc_n8n_data:/data -v "${work}:/patch" alpine cp /data/database.sqlite /patch/database-live-after.sqlite
& $py "$work\verify_active_allowlist.py"
if ($LASTEXITCODE -ne 0) { throw 'verify_active_allowlist failed' }
Write-Output 'HOTFIX_APPLY_OK'
