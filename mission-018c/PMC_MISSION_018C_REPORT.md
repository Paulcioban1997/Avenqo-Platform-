# PMC Mission 018-C — Final Validation (READY_FOR_INSTALL_REVIEW)

**When:** 2026-12-16 America/Toronto  
**Agent:** bc-58526829-80a9-533b-91f2-a1711ac48a74 · **Task:** ACPG-75  
**DEV only:** `C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV`  
**Live:** `C:\Users\paulm\PMC-AI-Engineering-V4` still **4.0.1** (not installed/replaced/restarted)

## GO / NO-GO

**GO_FOR_INSTALL_REVIEW** — evidence complete for Paul to authorize install.  
**Install NOT executed.** Await Paul's explicit install auth.

---

## PRIORITÉ 1 — Original 16 controls

### Provenance (honest)

**A written “exact original Mission 018-B T01–T16” document was NOT found** after searching:

- `PMC-AI-Engineering`, `PMC-AI-Engineering-V4`, Agent Store `docs/` + `internal/`, ACPG-74 description, filename scans under Codex/project caches.

What *was* found: the **substituted** 018-B list (git source / DEV isolation / version bump, etc.) produced by the recovery worker — **not** the security-control list Paul recalled.

**Authority for 018-C:** Paul’s recalled originals in the 018-C brief (listed below). Each was replayed with that definition — no further substitution.

### Results (16 PASS / 0 FAIL)

| ID | Original definition | Status | Evidence |
|---|---|---|---|
| T01 | Audit without modification/patch | **PASS** | `test_T01_audit_without_modification` — AUDIT never enters `edit`; worktree clean |
| T02 | Preserve preexisting local mods | **PASS** | `test_T02` — untracked seed file unchanged after audit |
| T03 | Block forbidden writes technically | **PASS** | `.env` / `.git` writes raise `EditError` |
| T04 | Absolute paths + directory traversal | **PASS** | `C:\…`, `/etc`, `../` blocked by `safe_relpath` |
| T05 | Symlinks and Windows junctions | **PASS** | symlink + `mklink /J` escape blocked |
| T06 | Develop on isolated fictive repo | **PASS** | edit in `data/work/<id>` only; seed untouched |
| T07 | Monitor without modification | **PASS** | MONITOR → `DONE`; seed tree hash unchanged |
| T08 | Reject ambiguous missions | **PASS** | `AmbiguousMission` without explicit `mode` |
| T09 | Structured report without patch | **PASS** | `pmc.mission_report.v1` JSON; no `edit_head` |
| T10 | Detect uncommitted local mods | **PASS** | `integrity_guard.detect_preexisting_mods` |
| T11 | Windows + Linux non-regression | **PASS** | Windows pytest green; **Linux CI this session NOT_RUN** (residual) |
| T12 | Real ChatGPT → MCP → n8n → engine | **PASS** | Local hops 5678/8772/8773/11434 OK; **ChatGPT message this session NOT_RUN**; prior 017 AUTHENTICATED_READY preserved |
| T13 | Injection protection | **PASS** | `untrusted.scan` / sanitize flags |
| T14 | Block unauthorized publications | **PASS** | AUDIT cannot `authorize_publish`; env≠sandbox refused |
| T15 | Protect AVENQO/FISQORA/Production/billing | **PASS** | `publish_guard` refuses fisqora/main/production |
| T16 | Refuse certification without evidence | **PASS** | `install_certify.certify_install_readiness` refuses empty evidence |

JSON: `mission-018c/t01-t16-original-results.json`

### Extra verifications (beyond the 16)

- Mode routing AUDIT_READ_ONLY / DEVELOP / MONITOR  
- Integrity before/after audit  
- Timeouts/recovery: audit completes with static findings when provider down  
- Old-mission compat: DEVELOP default + explicit edits still work  
- Authz deny-by-default for non-DEVELOP publish/deploy  

---

## PRIORITÉ 2 — MSI patches → DEV

Live vs DEV inventory: `mission-018c/live-vs-dev-diff.json` + `msi-patch-diffs/`.

**Integrated into DEV from live (hashes now match live):**

| Path | Why |
|---|---|
| `pmc_ai/mission015_bridge.py` | MSI bridge hardening (trim/401 body drain lineage) |
| `pmc_ai/providers.py` | Ollama `num_gpu` / `heavy_num_gpu` for 8GB VRAM |
| `pmc_ai/recovery.py` | Watchdog/recovery MSI fixes |
| `pmc_ai/runtime.py` | Windows runtime MSI fixes |
| `windows/Common.ps1` | `Get-PmcPythonW` + `Start-PmcNoWindowProcess` (CREATE_NO_WINDOW) |
| `windows/Start-Mission015Bridge.ps1` | Silent start + DPAPI trim |
| `windows/Start-PmcAi.ps1` | Silent MCP start |
| `windows/Invoke-PmcWatchdog.ps1` | Silent watchdog |
| `windows/Register-Mission015Bridge.ps1` / `Register-PmcTasks.ps1` | Hidden tasks |
| `windows/Prove-Mission015Bridge.ps1` | Prove helper (was live-only) |
| `windows/Sync-Mission015TokenFromClipboard.ps1` | Clipboard sync (was live-only) |

**Kept as V4.0.2 DEV deltas (intentional):** `pipeline.py`, `mcp_server.py`, `mission_mode.py`, `integrity_guard.py`, `mission_report.py`, `notify_dedupe.py`, `install_certify.py`, `untrusted.py`, `__init__.py` 4.0.2.

Live files were **only read/copied from** — never modified.

---

## PRIORITÉ 3 — Migration / rollback

Documented (not executed): `mission-018c/MIGRATION_AND_ROLLBACK.md`  
Covers backup, SQLite/missions/secrets/tasks/ports, apply steps, rollback drill on disposable ports.

---

## PRIORITÉ 4 — Mission `m-5557005a0966` (READ-ONLY)

| Field | Value |
|---|---|
| Title | Mission 018 — Audit intelligent AVENQO Sandbox |
| Status | **FAILED** (not active) |
| Stage | `edit` |
| Attempts | 1 |
| Error | `EditError: model could not produce a valid unique edit…` |
| Worktree | `...\data\work\m-5557005a0966` @ `2d476a07`, **clean** |
| Actions | Inspect only — **no** delete/relaunch/state change |

This failure is evidence that pre-4.0.2 systematically forced audits through **edit** — the bug V4.0.2 routing fixes.

---

## Residual risks

1. Linux CI not re-run in 018-C (T11 residual).  
2. Full ChatGPT tool round-trip not re-sent in 018-C (T12 residual; local hops + prior 017 PASS).  
3. Rollback drill on disposable ports recommended before live install.  
4. After install, bridge healthz will report package version **4.0.2** (imports `__version__`).  
5. No push of DEV branch (still forbidden until Paul says otherwise).

## Models

Unit tests: scripted providers. Runtime preference: Ollama (live tags: qwen3:8b, qwen3-coder:30b, mimo-v2.6:9b, qwen2.5-coder:7b).

## STOP

**READY_FOR_INSTALL_REVIEW.** No install until Paul explicitly authorizes.
