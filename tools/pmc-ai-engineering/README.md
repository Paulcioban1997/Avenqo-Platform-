# PMC AI Engineering V4

Control plane that lets the owner develop, fix, test and publish **AVENQO Sandbox** from ChatGPT (via an MCP
connector) without depending on Cursor, VS Code or a single model vendor. Stdlib-only Python 3.10+, no third-party runtime deps.

Scope: AVENQO Sandbox only. It structurally refuses production hosts, `main`/`master`, force pushes and arbitrary command execution.

## Layout

| Path | What |
|---|---|
| `pmc_ai/state.py` | persistent mission queue + state machine (SQLite WAL): leases, checkpoints, backoff, locks, quota |
| `pmc_ai/edit_engine.py` | structured edits with unique-match enforcement, atomic, BOM/CRLF safe, secret-path blocked |
| `pmc_ai/context_engine.py` | bounded, scrubbed, time-budgeted repo context |
| `pmc_ai/router.py`, `providers.py` | size-based model routing, one heavy model at a time, Ollama + external CLI, quota failover |
| `pmc_ai/pipeline.py` | workspace -> edit -> QA -> review -> preview -> (owner approval) publish -> deploy |
| `pmc_ai/review.py`, `qa.py`, `git_ops.py` | review gate, config-only QA profiles, non-force git |
| `pmc_ai/mcp_server.py` | MCP JSON-RPC server, strict allowlist, scopes, audit, owner PIN + challenge approvals |
| `pmc_ai/engines/` | interchangeable editing engines (OpenCode, Aider, Codex CLI, V4 structured) with supervisor, failover, validation, isolated worktrees; opt-in, see `docs/ADAPTERS.md` |
| `pmc_ai/memory.py`, `scrub.py`, `audit.py` | secret/tenant-free memory, scrubbing, hash-chained audit |
| `pmc_ai/recovery.py` | watchdog with backoff, attempt limits, circuit breaker, single-instance lock |
| `n8n/` | 3 importable workflows (intake, tick, health watch) |
| `windows/` | PowerShell: `Install-PMC-V4.ps1` (non-destructive, preview by default; see `docs/WINDOWS_INSTALL.md`, `docs/ROLLBACK.md`), update (hash-verified, human-approved), tasks, watchdog, DPAPI secrets, `Run-Validation.ps1` |
| `scripts/make_bundle.py` | deterministic release zip + MANIFEST |
| `tests/` | pytest suite (see CI `PMC AI Engineering`); results and simulated-vs-real split in `docs/QA_EVIDENCE.md` |

## Run the tests

```bash
cd tools/pmc-ai-engineering
python -m pytest            # needs git; MCP SDK conformance tests need `pip install mcp` (skipped otherwise); PowerShell tests are skipped without pwsh
PMC_E2E_SOURCE_REPO=/path/to/Avenqo-Platform- python -m pytest -m e2e
```

## MCP tools (allowlist)

read: `health agents models mission_status mission_report list_missions mission_logs diff_preview qa_results mission_errors publication_preview deployment_preview memory_search`
write: `submit_mission retry suspend_mission resume_mission cancel_mission memory_add`
approve: `authorize_publish authorize_deploy` (token scope + owner PIN + per-commit, per-mission, Sandbox-only challenge)
orchestrate: `orchestrator_tick` (n8n)

Legacy aliases still work: `list_agents list_models mission_progress mission_diff retry_mission github_publish_preview deploy_preview`.
Publication opens one PR per mission from `pmc-ai/<mission_id>` and deploys by merging that PR; see `docs/CHATGPT_CONNECTION.md` (French).

Documentation: `docs/ADAPTERS.md` (engines), `docs/WINDOWS_INSTALL.md` and `docs/ROLLBACK.md` (Windows, French), `docs/CHATGPT_CONNECTION.md` (connector, publication, French), `docs/QA_EVIDENCE.md` (test evidence and what is still NOT VALIDATED).

ChatGPT cannot send custom headers, so the MCP server also ships an OAuth 2.1 authorization layer (off by default; DCR + authorization code + PKCE S256,
short-lived audience-bound tokens, rotating refresh tokens, owner-PIN consent page, revocation CLI `oauth-grants` / `oauth-revoke`, `serve --oauth-only`).
A secret URL is never sufficient protection. Setup, tunnel hardening and the NOT VALIDATED list are in `docs/CHATGPT_CONNECTION.md` (French).

There is no tool that runs a command, reads a path, or fetches a URL. Missions choose only a configured repo alias and QA profile name.

## Honesty note

Everything here was unit/integration-tested in a Linux cloud sandbox. Nothing was run on the owner's Windows PC, with his Ollama,
Docker, n8n, scheduled tasks or ChatGPT. `windows/Run-Validation.ps1` is the procedure that proves each of those; until it reports PASS
for a step, treat that step as NOT VALIDATED.
