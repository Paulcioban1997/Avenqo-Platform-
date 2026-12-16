# V4.0.1 → V4.0.2 safe migration & rollback (docs only — NOT executed)

**Status:** documentation for READY_FOR_INSTALL_REVIEW.  
**Do not execute** until Paul explicitly authorizes install.

## Preconditions

- Live Apply root: `C:\Users\paulm\PMC-AI-Engineering-V4` still healthy (`:8773` / `:8772` = 4.0.1).
- DEV source of truth: `C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\tools\pmc-ai-engineering` (includes MSI patches + V4.0.2 features).
- Secrets remain DPAPI under `...\data\secrets\*.dpapi` — never display, copy into chat, or rotate during migrate.
- Scheduled tasks `PMC-V4-MCP`, `PMC-V4-Mission015-Bridge`, `PMC-V4-Watchdog` stay registered; only their code tree under `app\` changes.

## Backup (before any swap)

1. Stop **only after Paul auth**: note PIDs on 8772/8773; do not kill until backup done if running read-only backup is preferred.
2. Copy entire Apply root to a timestamped backup, e.g.  
   `C:\Users\paulm\PMC-backups\pre-v402-<yyyyMMdd-HHmmss>\`  
   Include at minimum: `app\`, `config\`, `data\` (missions SQLite + worktrees + logs + secrets), `venv\` metadata note (venv can be reused).
3. Record: `queue.sqlite3` size + mission count; task `LastRunTime`; `GET :8773/healthz` JSON; file hashes of `app\pmc_ai\__init__.py` and `MANIFEST.json`.
4. Confirm secrets dir exists and stays ACL'd to user `paulm` only (do not list secret values).

## Preserve missions + SQLite

- Keep `data\queue.sqlite3` (or renamed path) in place — **do not** wipe missions.
- Keep `data\work\m-*` worktrees; Mission `m-5557005a0966` is FAILED historical evidence — leave as-is.
- Schema is additive-compatible (V4.0.2 uses same Store schema; checkpoint gains optional keys).

## Preserve scheduled tasks & ports

- Do **not** re-register tasks unless Start scripts paths still point at the same Root.
- Expected private binds: `127.0.0.1:8772`, `127.0.0.1:8773`, Ollama `11434`, n8n `5678`.
- After swap: prove healthz versions move to **4.0.2** on both MCP and bridge (bridge imports package `__version__`).

## Apply steps (authorized install only)

1. Backup complete.
2. Stop V4 tasks/processes cleanly (Hidden PowerShell; no console flash).
3. Replace `ApplyRoot\app\` contents from DEV `tools\pmc-ai-engineering\` (or Apply a built 4.0.2 zip).  
   Preserve `config\pmc-ai.json` and `data\` — merge config only if new keys required (`monitor.probes` optional).
4. Ensure MSI silent helpers present: `Common.ps1` `Start-PmcNoWindowProcess` / `Get-PmcPythonW`, Start/Watchdog scripts.
5. Start `PMC-V4-MCP` then `PMC-V4-Mission015-Bridge` then Watchdog.
6. Isolated proofs:  
   - `GET :8773/healthz` → version `4.0.2`  
   - `GET :8772/healthz` → `pmc-mission015-bridge` `4.0.2`  
   - `doctor-chatgpt-gateway` FAIL count 0  
   - Submit a **AUDIT_READ_ONLY** mission in Sandbox alias — must **not** enter `edit`  
   - Confirm n8n MCP tunnel still authenticated (no publish).

## Rollback (verified procedure — execute in test env first)

1. Stop V4 tasks.
2. Restore `app\` (and if needed `config\`) from the pre-v402 backup directory.
3. Leave `data\` as-is unless backup restore of SQLite is required (prefer keeping post-migrate mission rows if app is forward-compatible).
4. Start tasks; prove `:8773/healthz` → **4.0.1** and bridge **4.0.1**.
5. Confirm Mission015 n8n path still works.

### Test-env rollback drill (recommended before live install)

- Copy Apply tree to a disposable folder (e.g. `PMC-AI-Engineering-V4-ROLLBACK-DRILL`).
- Point temporary ports (8774/8775) via config — **never** collide with live 8772/8773.
- Apply DEV app → prove 4.0.2 on temp ports → restore backup app → prove 4.0.1.
- Document timestamps in `mission-018c/rollback-drill-evidence.json` when run.

## Data compatibility notes

- V4.0.2 checkpoint fields (`mission_mode`, `integrity`, `findings`, `report_path`) are optional; old missions remain readable.
- `authorize_publish` / `authorize_deploy` remain PIN + challenge bound; AUDIT/MONITOR deny publish capabilities.
- Ollama `heavy_num_gpu=0` MSI behavior preserved via patched `providers.py`.

## Explicit non-goals

- No Production / FISQORA / billing changes.
- No secret rotation.
- No n8n workflow publish.
- No force-push / merge to main.
