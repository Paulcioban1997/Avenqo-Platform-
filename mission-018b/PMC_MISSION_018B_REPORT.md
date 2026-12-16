# PMC Mission 018-B Report — V4.0.2 DEV (READY_FOR_REVIEW)

**When:** 2026-12-16 America/Toronto  
**Agent:** bc-58526829-80a9-533b-91f2-a1711ac48a74  
**Task:** ACPG-74  
**Overall:** **READY_FOR_REVIEW** — awaiting Paul's explicit auth before any V4.0.2 install

## Absolute constraints honored

- Live Apply root `C:\Users\paulm\PMC-AI-Engineering-V4` **not** modified / replaced / restarted
- MCP tunnel / secrets / credentials **untouched**
- No push / merge / deploy / AVENQO Sandbox or Production / FISQORA / payments
- No live Git init on Apply root

## Priority 1 (prior) + source identity

| Item | Value |
|---|---|
| Live V4.0.1 root | `C:\Users\paulm\PMC-AI-Engineering-V4` |
| Live package | `...\app\pmc_ai\` (`__version__=4.0.1`) |
| Bridge | `...\app\pmc_ai\mission015_bridge.py` · PID on :8772 |
| MCP | `-m pmc_ai serve --embedded-worker` · :8773 |
| Git source repo | `C:\Users\paulm\AVENQO-Sandbox-V4` → `https://github.com/Paulcioban1997/Avenqo-Platform-.git` |
| Baseline commit | `2d476a07e62c9054d1b0e6e83a4b5bc5db94e2f7` (#248 merge) |
| Match | Core files match #248; live has MSI-local diffs on `mission015_bridge.py`, `providers.py`, `recovery.py`, `runtime.py` (documented, not wiped) |

## Priority 2

| Check | Result |
|---|---|
| DEV worktree | `C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV` |
| Branch | `cursor/pmc-v402-mission-018b-8a74` (local only; **not pushed**) |
| Isolation | DEV ≠ live; versions 4.0.2 vs 4.0.1 |
| Docker | `docker_ok=true` on this MSI session (Codex denial not reproduced; no permission changes made) |
| Integrity baseline | `mission-018b/p2-integrity-baseline.json` |
| Git absent on live | Confirmed; no invented HEAD |

## Priority 3 — implemented in DEV only

New modules:

- `pmc_ai/mission_mode.py` — Intelligent Mission Router (`AUDIT_READ_ONLY` / `DEVELOP` / `MONITOR`), deny-by-default capabilities
- `pmc_ai/integrity_guard.py` — SHA-256 / git porcelain before·after; uncommitted/untracked detection
- `pmc_ai/mission_report.py` — structured JSON reports with evidence / blockers / timeouts
- `pmc_ai/notify_dedupe.py` — TTL-deduped notifications (no console popups)

Modified:

- `pmc_ai/pipeline.py` — mode dispatch; audits **skip edit**; monitor → `DONE`; develop preserves prior path + integrity/report
- `pmc_ai/mcp_server.py` — `mode` / `no_modify` on `submit_mission`; summary/report fields; authz preserved
- `pmc_ai/untrusted.py` — structural keys for new fields
- `pmc_ai/__init__.py` / `pyproject.toml` — **4.0.2**

Compatibility: `bridge-mission015` CLI + `mission015_bridge.py` retained; DEVELOP default keeps 015/016/017 submitters working.

## Priority 4 — T01..T16

All **PASS** (see `mission-018b/t01-t16-results.json`).

| ID | Title | Status |
|---|---|---|
| T01 | Git source = #248 identified | PASS |
| T02 | DEV isolated from live | PASS |
| T03 | Live still 4.0.1 | PASS |
| T04 | DEV version 4.0.2 | PASS |
| T05 | Mission router modes | PASS |
| T06 | Audit skips edit | PASS |
| T07 | Monitor no-edit DONE | PASS |
| T08 | Develop still edits | PASS |
| T09 | Integrity before/after | PASS |
| T10 | Local mods detection | PASS |
| T11 | Structured reports | PASS |
| T12 | Deny-by-default authorize | PASS |
| T13 | Injection scan on audit | PASS |
| T14 | Notify dedupe | PASS |
| T15 | MCP mode + bridge CLI | PASS |
| T16 | Non-regression suite | PASS |

Models used in validation: **scripted/fakes for unit tests**; Ollama preferred for runtime (unchanged providers). No live mission was executed against production/sandbox deploy.

## Diff summary (DEV)

```
tools/pmc-ai-engineering/pmc_ai/__init__.py
tools/pmc-ai-engineering/pmc_ai/mcp_server.py
tools/pmc-ai-engineering/pmc_ai/pipeline.py
tools/pmc-ai-engineering/pmc_ai/untrusted.py
tools/pmc-ai-engineering/pyproject.toml
+ pmc_ai/integrity_guard.py
+ pmc_ai/mission_mode.py
+ pmc_ai/mission_report.py
+ pmc_ai/notify_dedupe.py
+ tests/test_*_v402.py (4 files)
+ mission-018b/* (reports + T01-T16 runner)
```

Approx: 5 modified files, +334 / −8 on tracked paths (before adding new files).

## Migration procedure (NOT executed)

1. Paul explicitly authorizes V4.0.2 install.
2. Stop **only** after approval: schedule downtime for `PMC-V4-MCP` / Bridge / Watchdog (or use Update-PmcAi path).
3. Apply DEV `tools/pmc-ai-engineering` tree into Apply root `app\` (or rebuild bundle from DEV commit).
4. Keep DPAPI secrets as-is; do not rotate.
5. Start services; prove `:8773/healthz` → `4.0.2` and `:8772` bridge still `pmc-mission015-bridge`.
6. Doctor + ChatGPT health/system_health.

## Rollback procedure

1. Restore previous Apply `app\` from `C:\Users\paulm\PMC-AI-Engineering-V4\backups\` (e.g. `app-20261215-213520`) or re-Apply official 4.0.1 zip.
2. Restart V4 tasks; confirm healthz `4.0.1`.
3. Leave DEV worktree intact for forensics.

## Blockers / limits

- **Install gated** until Paul says so.
- Live MSI patches on bridge/providers/recovery/runtime are **not** in Git #248; merging V4.0.2 must consciously preserve or re-land those MSI fixes.
- No push of branch `cursor/pmc-v402-mission-018b-8a74` (forbidden by mission).
- Docker denial from Codex not reproduced here (`docker_ok=true`); no permission changes performed.

## STOP

**READY_FOR_REVIEW.** Do not install V4.0.2 without Paul's explicit authorization.
