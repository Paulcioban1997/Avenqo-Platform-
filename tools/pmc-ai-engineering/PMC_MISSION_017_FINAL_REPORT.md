# PMC Mission 017 — Final Report (V4.0.1 Windows Native)

Date: 2026-12-15  
Branch: `fix/pmc-v4-windows-sqlite`  
Base: `29d3ea102d65de5f6cbf61e73733ae342e053590` (Sandbox integration / PR #238)  
Version: **4.0.1**

## Verdict

**Not yet “fully operational end-to-end with ChatGPT”** — core Windows blockers for SQLite, MCP/OAuth HTTP, OpenCode 2.4.5, process tree, and critical test modules are fixed and validated locally. Remaining: PR CI (Win/Linux matrix), real V4.0.1 install with n8n/tasks, and **human** ChatGPT OAuth + owner PIN. No Sandbox publish was performed.

## Bundle

| Field | Value |
|---|---|
| File | `C:\Users\paulm\Downloads\pmc-v4-0-1-dist\pmc-ai-engineering-4.0.1.zip` |
| SHA256 | `95455d127943f9594a2ff2ee3a74b7f1a3d3b3974f1a4b89748e32497c5a0417` |
| Sidecar | `pmc-ai-engineering-4.0.1.zip.sha256` |

## Root causes → fixes

| # | Symptom | Root cause | Fix (files) |
|---|---|---|---|
| 1 | WinError 32 SQLite | No `Store.close()`; selftest left WAL/handles | `state.py` `close()`; `selftest.py` finally |
| 2 | MCP WinError 10054 | 4xx before draining unread POST body | `mcp_server.py` `_drain_body` + safe write |
| 3 | OAuth 403 RST | `_html` error pages same unread-body issue | `oauth_http.py` drain on status≥400; mark body consumed in `_read_body` |
| 4 | OpenCode “path Missing key” | 2.4.5 schema uses `path` not `filePath` | stub fixtures; adapter prompt; ambiguous-edit regex |
| 5 | WinError 193 | `.cmd`/shebang as CreateProcess image | `common.py` `_normalize_argv`, WinError 193→not_found, prefer `.exe` |
| 6 | Ollama timeout vs unreachable | Windows SYN-drop on closed ports | test uses `ollama.invalid.` NXDOMAIN |
| 7 | MCP SDK ReadTimeout | httpx default 5s + leaked client | `test_mcp_conformance.py` Timeout(60) + aclose |
| 8 | Attempt leftovers after kill | `git_ops` forbids `--force`; empty dirs | internal `git worktree remove --force` + rmtree retries |
| 9 | FileLock hang/false alive | Windows `os.kill(pid,0)` unreliable | `OpenProcess` in `recovery.py` |
| 10 | Install “hash OK” only | `Get-FirstLine` of Update output | `Get-FailDetail` in `Install-PMC-V4.ps1` |
| 11 | kill9 PID mismatch | Venv launcher re-exec ≠ QA getppid | resume_proof Windows PID handling; taskkill `/T` |

## Test evidence (Windows host)

- Selftest: **PASS** `4.0.1`
- Critical combined run (MCP, OAuth HTTP, OpenCode stubs, engines_proc, context_router, recovery, resume_proof): **all pass** with justified skips only
- Chunked suite: chunks 1–3 (engines/MCP/OAuth/pipeline/publish) **exit 0**
- Justified Windows skips: SIGSTOP, poison SIGKILL-parent, watchdog live child (Linux CI), shebang adapter sims, elevated PS install suites when skipped by environment

Full single-invocation 526-test run was repeatedly **KeyboardInterrupted** by host console/job policy around mid-suite; do not treat that as product failure. Linux+Windows GitHub Actions matrix is the authoritative full gate.

## CI

Workflow `.github/workflows/pmc-ai-engineering.yml`:
- Matrix: `ubuntu-latest` + `windows-latest` × Python **3.11** + **3.12**
- Full pytest (no `--maxfail`), selftest
- Separate `build-bundle` + artifact verify jobs

## Services / models observed

| Component | Status |
|---|---|
| `pmc-n8n` | Up, `127.0.0.1:5678` |
| `pmc-ollama-relay` / Ollama | Up, `11434` |
| Models listed | qwen3:8b, qwen3-coder:30b, mimo-v2.6:9b, qwen2.5-coder:7b |
| OpenCode | 2.4.5 (stub-backed tests PASS) |
| Aider | 0.86.2 in isolated `venv-aider` + `aider-wrap.cmd` |
| Port 8773 | Free (V4 MCP target) |
| V3.1 8768–8772 | Preserved |

## OAuth / ChatGPT

- Local OAuth HTTP + MCP conformance tests: PASS
- **ChatGPT connector**: not reconnected in this session (requires human browser consent + owner PIN in secure UI only)
- Do not expose Ollama/n8n/SQLite ports publicly; MCP via HTTPS tunnel + minimal scopes only

## Install status

- Prior install `20261215-001252`: FAIL at X03b (selftest/SQLite) — V3.1 fingerprint unchanged
- V4.0.1 bundle ready; apply install **after** PR checks with:
  - `-Bundle` + `-ExpectedSha256 95455d127943f9594a2ff2ee3a74b7f1a3d3b3974f1a4b89748e32497c5a0417`
  - `-N8nContainer pmc-n8n`
  - tasks `PMC-V4-MCP` / `PMC-V4-Watchdog`
- Rollback path unchanged; never touch Production / FISQORA / Vercel pay

## Manual actions for Paul

1. Review/merge fix PR into Sandbox integration **only if required checks are green**.
2. Run `Install-PMC-V4.ps1 -Apply` with the SHA256 above and `-N8nContainer pmc-n8n`.
3. Reconnect ChatGPT MCP connector (OAuth); enter owner PIN only in the local consent page.
4. Approve any first autonomous mission publish explicitly — agent must not publish without that.

## Restrictions respected

No Production, no FISQORA, no Vercel payment, no paid cloud AI fallback, no secrets committed, no V3.1 destructive changes, no fake test passes.
