# Mission 021 — Aider recovery & engine hardening (ACPG-85)

**Status:** `STOPPED_FOR_PAUL` — Aider repaired and proven; do **not** activate V4.0.4 or resume `m-3fa585abd249` without explicit founder GO.  
**Date:** 2026-12-16 (America/Toronto)

## RO inspect — `m-3fa585abd249`

| Field | Value |
|---|---|
| Status | `FAILED` (safe — not RUNNING) |
| Stage | `edit` |
| Attempts | 1 / 3 |
| Lease | none |
| Locks | none |
| Workdir | `C:\Users\paulm\PMC-AI-Engineering-V4\data\work\m-3fa585abd249` (2917 tracked files; `ls-files --others` rc=0 now) |
| last_error | structured:`engine_error` (GitError ls-files --others, empty stderr); opencode:`no_change` (invented `frontend/web/enterprise-intelligence-dashboard.tsx`); aider:`binary_not_found` |

Evidence: `mission-021/ro-inspect-m-3fa585abd249.json`

## Root causes fixed

1. **Aider** — installed under dedicated `PMC-AI-Engineering\aider-env` and existing `venv-aider`; runtime discovery only used `shutil.which("aider")` while config `bin` was empty → `binary_not_found`. Some `aider.exe` paths are AppLocker-blocked; `python -m aider` works. Added `resolve_aider_argv` + known-path + module fallback; configured live `engines.aider`.
2. **Structured** — `strip_artifacts` → `git ls-files --others` raised `GitError` with empty stderr and aborted a successful edit as `engine_error`. Now best-effort (non-fatal) + richer git error detail.
3. **OpenCode / context** — path walk + content scoring let a huge Dart dashboard monopolize the token budget; inventing `frontend/web/...`. Path-first scoring, `web` keyword, per-file token cap, and prompt rules: never invent paths; Next.js is under `web/src/`.
4. **Heartbeat** — lease beat interval capped at 60s so long Aider/OpenCode runs stay leased.

## Aider ↔ Ollama proofs (temp repos)

Both proofs: edit applied, **no auto-commit**, Ollama `qwen2.5-coder:7b` only.

| Proof | Result |
|---|---|
| Adapter `AiderEngine.run` | PASS — `Hello {name}!`, dirty WT, HEAD unchanged |
| CLI `python -m aider` | PASS — same |

Evidence: `mission-021/aider-ollama-proofs.json`

## STOP gates (await Paul)

- Do **not** activate V4.0.4
- Do **not** resume / kill / cancel `m-3fa585abd249`
- Do **not** declare JARVIS READY until Aider remains available after any service recycle (live code patched; services may need process recycle to pick up imports — founder decision)

## Controls (≥30)

See companion JSON `docs/PMC_MISSION_021_AIDER_ENGINES.json` → `controls` (32 items).
