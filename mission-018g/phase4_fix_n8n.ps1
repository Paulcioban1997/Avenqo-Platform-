$ErrorActionPreference = 'Stop'
$work = 'C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\n8n-work'
$py = 'C:\Users\paulm\PMC-AI-Engineering-V4\venv\Scripts\python.exe'

docker stop pmc-n8n | Out-Null

& $py -c @'
import sqlite3
c=sqlite3.connect(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\n8n-work\database.sqlite")
n=c.execute("select nodes from workflow_entity where id='PMCAutonomous015'").fetchone()[0]
print("patch_ok", "validate_mission" in n)
print("active", c.execute("select active from workflow_entity where id='PMCAutonomous015'").fetchone()[0])
'@

docker run --rm -v pmc_n8n_data:/data -v "${work}:/patch" alpine sh -c "cp /patch/database.sqlite /data/database.sqlite && chown 1000:1000 /data/database.sqlite && chmod 664 /data/database.sqlite && ls -la /data/database.sqlite"

docker start pmc-n8n | Out-Null
$ok = $false
for ($i=0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 2
  $st = docker inspect pmc-n8n --format '{{.State.Status}} {{.State.Running}}'
  try {
    $h = Invoke-RestMethod 'http://127.0.0.1:5678/healthz' -TimeoutSec 3
    if ($h.status -eq 'ok') { $ok = $true; Write-Output "N8N_HEALTH_OK i=$i status=$st"; break }
  } catch {}
  Write-Output "wait $i status=$st"
}
if (-not $ok) {
  Write-Output 'N8N_STILL_DOWN'
  docker logs pmc-n8n --tail 20
  exit 1
}

docker run --rm -v pmc_n8n_data:/data -v "${work}:/patch" alpine cp /data/database.sqlite /patch/database-after-fix.sqlite
& $py -c @'
import sqlite3
c=sqlite3.connect(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\n8n-work\database-after-fix.sqlite")
print("validate", "validate_mission" in c.execute("select nodes from workflow_entity where id='PMCAutonomous015'").fetchone()[0])
print("active", c.execute("select active from workflow_entity where id='PMCAutonomous015'").fetchone()[0])
'@
exit 0
