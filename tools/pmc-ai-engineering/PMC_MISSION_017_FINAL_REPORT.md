# PMC Mission 017 — Final Report (V4.0.1 Windows Native)

Date: 2026-12-16 00:48 UTC  
Worktree: `C:\\Users\\paulm\\PMC-V4-Windows-Fix`  
PR #243: https://github.com/Paulcioban1997/Avenqo-Platform-/pull/243 — **MERGED** (`f6da43b7`) into `integration/avenqo-sandbox-latest-20261113`  
Version: **4.0.1**

## Verdict

**Partially / locally operational — NOT fully operational for ChatGPT→MCP.**

| Gate | Status |
|---|---|
| Local Apply install | PASS 51 / FAIL 0 |
| MCP 8773 | UP 4.0.1 |
| Aider wrapper | OK (0.86.2) |
| PMC Win/Linux CI | GREEN (run 49681785334) |
| PR merge Sandbox | DONE |
| ChatGPT OAuth E2E | **NOT DONE** (human PIN + HTTPS tunnel) |
| Autonomous publish | **NOT DONE** (forbidden without Paul) |

Do **not** announce the ChatGPT connector as available.

## Bundle correspondence (validated 2026-12-16 00:48 UTC)

| Artifact | SHA256 | Docs in zip? |
|---|---|---|
| Local applied install | `95455d127943f9594a2ff2ee3a74b7f1a3d3b3974f1a4b89748e32497c5a0417` | Tree has `app/docs/` today; zip was pre-docs era |
| Local rebuild Downloads | `33b9b5a91635f83ae3293e8728ac52a62d46353ddbbf173453cab39a8c80b720` | Yes |
| **Official CI** run 49681785334 | `d5d0513c05af055a9166008f829335b1bef31b06227188e24ba83e61723d4a3e` | Yes (ADAPTERS, CHATGPT_CONNECTION, QA_EVIDENCE, ROLLBACK, WINDOWS_INSTALL) |

**Mismatch:** install SHA ≠ CI official SHA. Functionally MCP 4.0.1 is running; bit-identical Apply is optional via CI zip.

## Root causes shipped (in #243)

Windows SQLite close, MCP body drain, OpenCode `path`, WinError 193 `.cmd`, Ollama NXDOMAIN tests, CI PATH/hermetic docker, boot-shims mkdir, stop MCP before re-Apply Update, early X07, skip Bundle on idempotent re-Apply, docs in `make_bundle`.

## Paul — ChatGPT connection (exact, STOP agent here)

**Local install path:** `C:\\Users\\paulm\\PMC-AI-Engineering-V4`  
**Official bundle path:** use CI zip SHA `d5d0513c…` if re-Apply desired first.

1. Install `cloudflared` or Tailscale Funnel (not present on this host today).
2. Tunnel **only** `http://127.0.0.1:8773` → stable HTTPS hostname.
3. Edit `config\\pmc-ai.json` — add `mcp.oauth` with `issuer=https://<host>` (see `docs/CHATGPT_CONNECTION.md` §0 + §3.4 + §5). File is `pmc-ai.json`, not generic `config.json`.
4. From app venv: `python -m pmc_ai set-owner-pin` (Paul types PIN; never paste into chat).
5. Restart `PMC-V4-MCP` in oauth-only posture.
6. ChatGPT → Add custom MCP → `https://<host>/mcp` → OAuth/DCR → authorize on local consent page with PIN.
7. Call `health` only. Do **not** `authorize_publish` without a separate written approval.

## Restrictions respected

No Production, no FISQORA, no Vercel payment, no secrets, no force-push, no fake greens, no merge with failing PMC checks (merge waited for green). Vercel unpaid ignored.

## Post-merge docs

Commit `ea8bb0f6` (matrix-green note) landed on `fix/pmc-v4-windows-sqlite` **after** merge tip `02d0a322`; this follow-up PR folds the honest final status + port `8773` corrections into Sandbox.
