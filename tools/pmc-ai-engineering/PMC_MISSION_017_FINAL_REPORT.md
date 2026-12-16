# PMC Mission 017 — Final Report (V4.0.1 Windows Native)

Date: 2026-12-15  
Branch: `fix/pmc-v4-windows-sqlite`  
PR: https://github.com/Paulcioban1997/Avenqo-Platform-/pull/243  
Base: `29d3ea102d65de5f6cbf61e73733ae342e053590` (Sandbox integration / PR #238)  
Version: **4.0.1**

## Verdict

**Partially operational — not fully ChatGPT E2E.** Local V4.0.1 Apply install + MCP + n8n + Ollama validation succeeded. First PR CI matrix failed; CI fixture/installer fixes prepared for re-push. ChatGPT OAuth not connected (needs human HTTPS tunnel + owner PIN). **No merge** until PMC Win/Linux checks pass. **No Sandbox publish** without Paul’s explicit approval. Do **not** treat as fully operational.

## Bundle

| Field | Value |
|---|---|
| Applied install SHA | `95455d127943f9594a2ff2ee3a74b7f1a3d3b3974f1a4b89748e32497c5a0417` (pre-docs) |
| Rebuild with docs | `C:\Users\paulm\Downloads\pmc-v4-0-1-dist-ci\pmc-ai-engineering-4.0.1.zip` |
| Rebuild SHA256 | `33b9b5a91635f83ae3293e8728ac52a62d46353ddbbf173453cab39a8c80b720` |
| Install root | `C:\Users\paulm\PMC-AI-Engineering-V4` |

## Root causes → fixes

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 1 | WinError 32 SQLite | No `Store.close()` | `state.py` + `selftest.py` finally |
| 2 | MCP WinError 10054 | Unread POST body before 4xx | `mcp_server.py` `_drain_body` |
| 3 | OAuth 403 RST | Same unread-body | `oauth_http.py` |
| 4 | OpenCode path Missing | 2.4.5 uses `path` | adapters + stubs |
| 5 | WinError 193 | `.cmd` as CreateProcess image | engines `common.py` + installer `Invoke-Native` → `cmd.exe /c` |
| 6 | Ollama timeout vs unreachable | SYN-drop on closed ports | `.invalid` NXDOMAIN tests |
| 7 | MCP SDK ReadTimeout | httpx 5s default | Timeout(60) + aclose |
| 8 | Worktree leftovers | `git_ops` bans `--force` | internal force remove |
| 9 | FileLock false alive | `os.kill(pid,0)` on Windows | `OpenProcess` |
| 10 | Install “hash OK” only | First-line Update output | `Get-FailDetail` |
| 11 | CI bootstrap zip missing | Docs `4.0.1.zip`, fixture `4.0.0.zip` | version-dynamic `ZIP_NAME` |
| 12 | CI Windows install FAIL | PATH `/usr/bin` only; extensionless shims | cross-platform PATH + `.cmd` shims |
| 13 | Bundle missing docs | `make_bundle` omitted `docs/` | INCLUDE_DIRS += docs |

## Local install / services (Apply 20261215-121428)

| Check | Result |
|---|---|
| Overall | NOT_RUN label with **PASS 51 / FAIL 0** (7 intentional NOT_RUN) |
| MCP | `http://127.0.0.1:8773/healthz` → version 4.0.1 |
| Tasks | `PMC-V4-MCP`, `PMC-V4-Watchdog` (legacy tasks untouched) |
| n8n | `pmc-n8n` Up; 3 PMC workflows imported inactive; 17 existing preserved |
| Models | qwen3:8b, qwen3-coder:30b, mimo-v2.6:9b, qwen2.5-coder:7b |
| Validation | 9 pass / 0 fail / 5 not_run (e2e mission + local model mimo-v2.6:9b) |
| V3.1 | Fingerprint identical (Z01–Z04) |
| Aider | Isolated venv + wrapper in `adapters.json` |
| OpenCode | 2.4.5 detected |
| Codex | Detected but not used as paid auto-fallback (failover validation used local model) |

## Test evidence

- Selftest 4.0.1 PASS
- Critical Windows modules PASS (justified skips: SIGSTOP, poison parent-kill, live watchdog child, shebang sims)
- Full single-process 526-test run: host KeyboardInterrupt — not product failure; CI matrix is authoritative gate
- First CI run (#243 @ `8ce940b1`): ubuntu/windows × 3.11/3.12 **all failed** (bootstrap version + Windows PATH) — fix in follow-up commit
- Vercel: account blocked / unpaid — **external**; do not pay

## OAuth / ChatGPT

| Item | Status |
|---|---|
| Local OAuth/MCP unit+HTTP tests | PASS (prior) |
| OAuth enabled on install | **No** — `mcp` block absent until Paul configures issuer |
| Owner PIN | **Not set** |
| HTTPS tunnel (cloudflared/tailscale) | **Not installed** |
| ChatGPT connector | **Not connected** |
| First autonomous publish | **Not performed** (forbidden without explicit Paul approval) |

### Manual steps for Paul (exact)

1. Install a stable HTTPS tunnel to **only** `http://127.0.0.1:8773` (never expose 11434 / 5678 / SQLite).
2. Add to `config\pmc-ai.json`:
   ```json
   "mcp": {
     "auth_mode": "oauth_only",
     "allowed_hosts": ["<your-public-host>"],
     "require_forwarded_https": true,
     "oauth": {
       "enabled": true,
       "issuer": "https://<your-public-host>",
       "allowed_scopes": ["read", "write"],
       "default_scopes": ["read"]
     }
   }
   ```
3. `python -m pmc_ai set-owner-pin` (PIN only in secure UI / terminal — never chat/logs).
4. Restart via task `PMC-V4-MCP` with oauth-only posture.
5. ChatGPT → Add custom MCP → URL `https://<host>/mcp` → OAuth / DCR → authorize on local consent page with PIN.
6. Ask ChatGPT to call `health`. Do **not** authorize publish without a separate explicit approval.

Full procedure: `docs/CHATGPT_CONNECTION.md`.

## CI / merge gate

- **Do not merge** while PMC `test (windows|ubuntu, 3.11|3.12)` fail.
- After follow-up push is green: merge PR #243 into `integration/avenqo-sandbox-latest-20261113`.
- Ignore Vercel unpaid failures as external; do not pay or bypass security.

## Remaining blockers

1. CI matrix green after fixture/installer push (in progress).
2. Human HTTPS tunnel + OAuth + ChatGPT connect.
3. Explicit Paul approval before any mission publish/PR merge from autonomy.
4. Optional: re-Apply with docs-inclusive SHA `33b9b5a9…`.

## Restrictions respected

No Production, no FISQORA, no Vercel payment, no paid cloud AI auto-fallback, no secrets committed, no V3.1 destructive changes, no fake test passes, no merge with failing required PMC checks.

### CI follow-up (2026-12-16T00:15Z)
- Pushed `c4cf6b11` — skip Bundle on idempotent re-Apply + sys.executable on minimal PATH
- Prior: `ea67c174` stop MCP before re-apply Update; `3bb18c47` early X07 + keep exec Path
- PR #243 — waiting full Win/Linux pytest (no merge until required PMC checks green)
- Local install remains operational; ChatGPT MCP connect not completed

## CI gate (P0 follow-up)

- Date (UTC): 2026-12-16 00:46
- Branch tip: `02d0a322` on `fix/pmc-v4-windows-sqlite`
- PR: https://github.com/Paulcioban1997/Avenqo-Platform-/pull/243
- PMC AI Engineering run `49681785334`: **SUCCESS**
  - test (ubuntu-latest, 3.11/3.12): PASS
  - test (windows-latest, 3.11/3.12): PASS
  - e2e-real-sandbox-repo / build-bundle / verify-bundle-artifact: PASS
- Other required non-Vercel checks: PASS
- Vercel: FAIL (account blocked) — ignored per mission
- Rebase conflict: resolved; conflict markers never shipped; mkdir already on remote ancestors; Windows PATH + MCP-stop + soft X07 pushed as `ea67c174` (+ follow-ups `c4cf6b11`, docs `02d0a322`)
- **Fully operational:** NOT declared — ChatGPT OAuth / public HTTPS issuer / owner PIN still human-gated; no publish without Paul.

