# PMC Mission 018-G — Conditional V4.0.3 install + local n8n allowlist

**When:** 2026-12-16 America/Toronto  
**Agent:** bc-58526829-80a9-533b-91f2-a1711ac48a74  
**Status:** **READY_FOR_CHATGPT_VALIDATION**  
**Live active version:** **4.0.3** (`:8773` / `:8772`)  
**Not done:** ChatGPT phone / real AVENQO Sandbox prevalidation — await Paul’s personal command.  
**Not done:** Mission 018-E / AVENQO audit submit (explicitly forbidden this mission).

---

## Phase 1 — Zero error (PASS)

| Check | Result |
|---|---|
| Resume 018-F DEV + MSI modules | PASS |
| Fix 5 UTF-8 BOM PS1 (ASCII + LF, PS 5.1 safe replacements for `—`/`✓`) | PASS |
| Full non-E2E pytest | PASS (exit 0) |
| Isolated E2E (`PMC_E2E_SOURCE_REPO` clone → local bare only) | PASS |
| Fail-closed T01–T16 + write-tool code gate | PASS (17) |
| Linux Docker focused pytest | PASS |
| No tests disabled/skipped/weakened | PASS |

Evidence: `phase1-full-non-e2e.txt`, `phase1-e2e.txt`, `phase1-linux-docker.txt`

## Phase 2 — Backup + rollback (PASS)

| Item | Value |
|---|---|
| Backup | `C:\Users\paulm\PMC-backups\pre-v403-20261216-100548` |
| Contents | `app/`, `config/`, `data/` (+ sqlite WAL/SHM), scheduled-task XMLs, SHA-256, DPAPI **filenames only** |
| n8n | Full `home-node-n8n` volume copy + scrubbed `PMCAutonomous015` export |
| Restore drill | Isolated copy imports **4.0.2**, missions **11**, hash match |
| Joint rollback plan | `phase2-joint-rollback-plan.md` |

## Phase 3 — Controlled install (PASS)

- Stopped only V4 PIDs on 8772/8773; **legacy 8768–8771 preserved**
- Robocopy DEV → live `app/`; preserved `data/` + `config/` + DPAPI
- Hidden restart MCP + bridge
- Health: MCP **4.0.3** (33 tools), bridge **4.0.3**; missions **11**

## Phase 4 — Local n8n only (PASS)

- Added `validate` / `validate_mission` / `prevalidate` to PMCAutonomous015 Code-node allowlist
- Form description updated; workflow remains **active**
- Fixed post-`docker cp` SQLite ownership (`chown 1000:1000`) so n8n is writable again
- Authenticated bridge tests on **`pmc-validation-scratch` only**:
  - validate PASS, `mission_created=false`, missions stay 11
  - mode/no_modify passthrough
  - wrong token → 401
  - unknown repo → refused
- **No** GitHub publish / cloud deploy / AVENQO audit

Evidence: `phase4-validate-results.json`, `n8n-work/PMCAutonomous015-patched.json`

## Phase 5 — Confirmation (PASS)

| Control | Status |
|---|---|
| MCP/bridge 4.0.3 | PASS |
| validate_mission via bridge (n8n allowlist ready) | PASS |
| AUDIT fail-closed + CAP_EDIT denied | PASS |
| DEVELOP/MONITOR validate | PASS |
| Ollama models | PASS |
| Historical missions 11 | PASS |
| Watchdog + silent helpers | PASS |
| Legacy ports | PASS |
| No AVENQO/FISQORA mods | PASS |

Evidence: `phase5-confirm.json`

## Exact ChatGPT payloads (await Paul)

### Prevalidate (safe — no queue)

```json
{
  "op": "validate_mission",
  "args": {
    "title": "018G ChatGPT prevalidate AUDIT_READ_ONLY",
    "goal": "Read-only findings only. Do not modify files. Do not commit. Do not push.",
    "repo": "avenqo-sandbox",
    "mode": "AUDIT_READ_ONLY",
    "no_modify": true
  }
}
```

### Do NOT run until Paul authorizes AVENQO audit

`submit_mission` with the same args — **not executed** this mission.

## Rollback (if needed)

1. Stop V4 MCP+bridge only.  
2. Robocopy `pre-v403-20261216-100548\app` → live `app`.  
3. Restore n8n volume from backup `n8n\home-node-n8n` (or re-import export); `chown 1000:1000`.  
4. Hidden start MCP+bridge. Prove healthz **4.0.2**.

## Residual risks

1. ChatGPT phone / real AVENQO `validate_mission` **NOT_RUN** until Paul.  
2. n8n volume permission sensitivity after manual DB copy — ownership must stay `node` (1000).  
3. AUDIT hard-requires dual flags for ChatGPT callers.

## Forbidden observed

No push/merge/cloud; no AVENQO audit/018-E submit; no FISQORA/Production; no payments; no secret plaintext.

## STOP

**READY_FOR_CHATGPT_VALIDATION** — waiting for Paul’s personal ChatGPT command for real AVENQO Sandbox prevalidation.
