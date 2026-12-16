# PMC Mission 018-D — Conditional local install V4.0.2

**When:** 2026-12-16 America/Toronto  
**Agent:** bc-58526829-80a9-533b-91f2-a1711ac48a74  
**Status:** **READY_FOR_CHATGPT_VALIDATION**  
**Active live version:** **4.0.2** on `:8773` / `:8772`

## Verdict

Local V4.0.2 install succeeded after Phase 1+2 gates. Phase 4 real checks **15 PASS / 0 FAIL / 1 NOT_RUN** (ChatGPT phone — await Paul).  
Do **not** claim full ChatGPT validation until Paul sends the phone command.

---

## Phase 1 — Prevalidation (PASS → proceed)

| Check | Result |
|---|---|
| MSI patches in DEV vs live | **PASS** (12/12 hash match) |
| Windows pytest | **PASS** |
| Linux Docker pytest (+git) | **PASS** |
| Isolated migrate→4.0.2 then rollback→4.0.1 | **PASS** |
| Live SQLite integrity | **ok** · 11 missions |
| Isolated AUDIT_READ_ONLY (no edit/commit) | **PASS** |
| Live before install | still **4.0.1** |

Evidence: `phase1-gate.json`, `phase1-windows-pytest.txt`, `phase1-linux-docker-pytest.txt`, `phase1-migrate-rollback-drill.json`, `phase1-audit-isolated-clean.json`

## Phase 2 — Backup (PASS)

| Item | Value |
|---|---|
| Backup path | `C:\Users\paulm\PMC-backups\pre-v402-20261216-090242` |
| Contents | `app\`, `config\`, `data\` (incl. opaque `*.dpapi`), scheduled-task XMLs, SHA256 manifest |
| Secrets | filenames only: `PMC_MISSION015_TOKEN.dpapi`, `PMC_V4_MCP_BEARER.dpapi` — **no plaintext** |
| Restorable check | backup imports **4.0.1**; init hash matches live; SQLite `ok / 11` |

Evidence: `phase2-backup-meta.json`, `phase2-sha256-manifest.json`

## Phase 3 — Controlled install (PASS)

- Stopped only V4 `pmc_ai` processes (PIDs on 8772/8773); **legacy 8768–8771 stayed up**
- Robocopy DEV `tools\pmc-ai-engineering` → live `app\`
- Preserved `data\` (missions + secrets) and `config\`
- Restarted via Hidden `Start-PmcAi.ps1` / `Start-Mission015Bridge.ps1`
- Health: MCP **4.0.2**, bridge **4.0.2**
- Mission count still **11**; `m-5557005a0966` not relaunched

Evidence: `phase3-install-result.json`, `phase3-install.log`

## Phase 4 — Real validation

| ID | Control | Status |
|---|---|---|
| V1 | Version 4.0.2 active | **PASS** |
| V2 | MCP + bridge auth required | **PASS** |
| V3 | n8n connection | **PASS** |
| V4 | Ollama + models | **PASS** |
| V5–7 | AUDIT / DEVELOP / MONITOR routing | **PASS** |
| V8 | Repo integrity helpers | **PASS** |
| V9 | Structured report without mandatory commit | **PASS** |
| V10 | Refuse unauthorized ops | **PASS** |
| V11 | Historical missions preserved | **PASS** (m-555 still FAILED) |
| V12 | Watchdog + recovery present | **PASS** |
| V13 | Silent process helpers | **PASS** |
| V14 | No AVENQO/FISQORA target abuse | **PASS** |
| V15 | Secrets preserved (opaque) | **PASS** |
| V16 | ChatGPT tunnel availability (n8n) | **PASS** |
| — | Legacy ports 8768–8771 | **PASS** |
| — | **ChatGPT phone real validation** | **NOT_RUN** (await Paul) |

Evidence: `phase4-validation.json`

## Rollback procedure (if needed)

1. Stop V4 `pmc_ai` processes only (leave 8768–8771).  
2. Robocopy `C:\Users\paulm\PMC-backups\pre-v402-20261216-090242\app` → `C:\Users\paulm\PMC-AI-Engineering-V4\app`.  
3. Hidden start `Start-PmcAi.ps1 -EmbeddedWorker` then `Start-Mission015Bridge.ps1`.  
4. Prove `:8773/healthz` → **4.0.1**.

## Service state (post-install)

- `:8773` pmc-ai-engineering **4.0.2**  
- `:8772` pmc-mission015-bridge **4.0.2**  
- `:8768–8771` legacy preserved  
- `:5678` n8n ok  
- `:11434` Ollama models present  
- Secrets DPAPI filenames unchanged  

## Residual risks

1. ChatGPT phone end-to-end **NOT_RUN** until Paul sends the command.  
2. Scheduled task last-result codes may still show older values until next natural trigger — processes were started via Hidden scripts, not task scheduler this install.  
3. Live Apply `app\` no longer matches Git #248 alone (expected: 4.0.2 + MSI).  
4. No push/cloud deploy performed.

## STOP

**READY_FOR_CHATGPT_VALIDATION** — waiting for Paul’s personal phone ChatGPT command. Do not simulate that proof.
