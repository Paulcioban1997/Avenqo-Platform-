# PMC Mission 018-F — V4.0.3 fail-closed validate_mission (DEV only)

**When:** 2026-12-16 America/Toronto  
**Agent:** bc-58526829-80a9-533b-91f2-a1711ac48a74  
**Status:** **READY_FOR_INSTALL_REVIEW**  
**DEV version:** **4.0.3**  
**Live:** still **4.0.2** (not installed / not restarted / not modified)

## Verdict

Isolated DEV implements fail-closed `validate_mission` + AUDIT_READ_ONLY dual gates (submit + pre-exec).  
T01–T16 on **temp repos only** — **51/51 PASS** in the focused suite (never AVENQO).  
Live Apply remains 4.0.2. Await Paul install authorization.

---

## Exact ChatGPT payload (`validate_mission`)

```json
{
  "op": "validate_mission",
  "args": {
    "title": "018F prevalidate AUDIT_READ_ONLY",
    "goal": "Read-only findings only. Do not modify files. Do not commit. Do not push.",
    "repo": "avenqo-sandbox",
    "mode": "AUDIT_READ_ONLY",
    "no_modify": true
  }
}
```

Bridge aliases also accepted after install: `validate`, `prevalidate`.  
**n8n live workflow not modified** — see `N8N_VALIDATE_MISSION_ALLOWLIST_NOTE.md`.

For a real AUDIT submit (after install + Paul auth), same args with `"op": "submit_mission"`.

---

## What shipped in DEV

| Piece | Path |
|---|---|
| Version bump | `pmc_ai/__init__.py`, `pyproject.toml` → **4.0.3** |
| Fail-closed core | `pmc_ai/mission_validate.py` (new) |
| MCP `validate_mission` (read) | `pmc_ai/mcp_server.py` |
| Submit re-gate | `_t_submit` calls same validator before `store.submit` |
| Pre-exec AUDIT gate | `pipeline._run_audit` → `assert_audit_exec_gate` |
| Bridge ops | `mission015_bridge.OP_TO_TOOL` |
| Tests T01–T16 | `tests/test_mission_validate_v403.py` |

### Fail-closed AUDIT rules

- Require **`mode=AUDIT_READ_ONLY`** and **`no_modify=true`**
- Refuse `edits` / `commit_message`, contradictory mutate language, capability leaks
- Refuse if repo missing, Git unavailable, HEAD/baseline incomplete/invalid
- Symlink/junction escape scan + `files_hint` path checks
- Reports must stay outside audited repo (`data_dir/reports`)
- Gates at **validate**, **submit**, and **pre-exec**; integrity after execution unchanged
- Never auto-switch AUDIT → DEVELOP

### Compatibility preserved (code-level)

DEVELOP / MONITOR paths unchanged in behavior; historical mission schema; SQLite store; DPAPI filenames untouched (live); Ollama preferred; bridge 8772 / MCP 8773 / legacy 8768–8771 not restarted; silent Windows scripts not rewritten this mission; OpenAI Secure tunnel not modified.

---

## Tests (TEMP repos — never AVENQO)

| Suite | Result |
|---|---|
| `test_mission_validate_v403.py` (T01–T16) | **16 PASS** |
| + mode / pipeline / bridge / original 018 / integrity | **51 PASS** focused |
| Full `-m "not e2e"` | 5 pre-existing FAIL: Windows `.ps1` UTF-8 BOM in MSI-copied scripts (`test_bundle_windows.py`) — **not introduced by 018-F** |

Proof: no test repo path contains `AVENQO` / `Avenqo-Platform`.

---

## Migration / rollback (for future install auth only)

**Migrate (Paul-authorized install later):**

1. Backup live (same pattern as 018-D).  
2. Robocopy DEV `tools/pmc-ai-engineering` → live `app`.  
3. Preserve `data/`, `config/`, DPAPI secrets, scheduled tasks.  
4. Restart only V4 MCP + bridge (Hidden). Prove healthz **4.0.3**.  
5. Optionally add `validate_mission` to n8n allowlist (see note).

**Rollback:** restore pre-4.0.3 backup `app/` → healthz **4.0.2**.

**This mission did not install.**

---

## Residual risks

1. Live n8n may not allowlist `validate_mission` until Paul authorizes a workflow edit.  
2. Pre-existing UTF-8 BOM on some MSI Windows scripts fails `test_bundle_windows` ASCII/no-BOM checks.  
3. AUDIT now **hard-requires** dual flags — ChatGPT/n8n callers must send both or get REFUSED.  
4. Non-git repos cannot pass AUDIT fail-closed (intentional).

---

## Forbidden observed

No live install/restart; no AVENQO mission launch; no push/merge/deploy; no AVENQO/FISQORA/Production mods; no payments; no live n8n publish.

## STOP

**READY_FOR_INSTALL_REVIEW** — waiting for Paul before any live V4.0.3 install.
