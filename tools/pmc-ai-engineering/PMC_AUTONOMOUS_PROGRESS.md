# PMC Autonomous Progress — Mission 017 (V4.0.1 Windows native)

## Mission 017 checkpoint — 2026-12-16T00:15Z

- Local MCP `http://127.0.0.1:8773/healthz` → ok, version **4.0.1**
- Branch `fix/pmc-v4-windows-sqlite` @ `c4cf6b11` pushed
- Fixes for remaining Windows CI failures:
  - minimal discovery PATH prepends real Git/Python dirs (no orphaned git.exe / WinError PE)
  - Installer stops SkipTasks-owned MCP before Update (PE file lock)
  - Idempotent re-Apply test no longer passes `-Bundle` (avoids Update abort before X07)
- Awaiting PMC AI Engineering matrix (Win+Ubuntu 3.11/3.12) on PR #243
- ChatGPT OAuth / publish still blocked on human steps (PIN, tunnel, Paul approval)
- Vercel unpaid/external — ignored for merge gate


Updated: 2026-12-15. Perimeter: AVENQO Sandbox only.

## Verified this session
- Fix worktree: `C:\Users\paulm\PMC-V4-Windows-Fix` on `fix/pmc-v4-windows-sqlite` (base `29d3ea10` / PR #238).
- Version **4.0.1**. Selftest OK with `Store.close()` (WinError 32).
- Apply install to `C:\Users\paulm\PMC-AI-Engineering-V4`: **PASS 51 / FAIL 0** (report `install-20261215-121428`).
  - MCP healthz `127.0.0.1:8773` → `pmc-ai-engineering` **4.0.1**
  - Tasks `PMC-V4-MCP` + `PMC-V4-Watchdog` registered (distinct from legacy)
  - n8n: 3 PMC workflows imported inactive into `pmc-n8n`; 17 pre-existing untouched
  - Validation: 9 passed / 0 failed / 5 not_run (mission e2e + local model mimo-v2.6:9b)
  - V3.1 fingerprint unchanged (Z01–Z04 PASS)
- Aider: isolated `venv-aider` + `aider-wrap.cmd` wired in local `adapters.json`
- OpenCode 2.4.5 path schema + WinError 193 argv normalization
- Bundle (docs included rebuild): SHA256 `33b9b5a91635f83ae3293e8728ac52a62d46353ddbbf173453cab39a8c80b720`
  - Prior applied install used `95455d127943…` (pre-docs); re-apply optional after CI green
- PR #243: https://github.com/Paulcioban1997/Avenqo-Platform-/pull/243

## Root causes fixed
1. SQLite WinError 32 — `Store.close()` / selftest finally
2. MCP WinError 10054 — drain unread POST bodies
3. OAuth HTML 403 — same drain
4. OpenCode 2.4.5 — `filePath` → `path`
5. WinError 193 — normalize `.cmd`/`.bat`/`.py`; installer `Invoke-Native` routes `.cmd` via `cmd.exe`
6. Ollama unreachable vs timeout — `.invalid` NXDOMAIN in tests
7. MCP SDK ReadTimeout — httpx 60s + aclose
8. Worktree leftovers — internal `git worktree remove --force`
9. FileLock Windows `_alive` — `OpenProcess`
10. Installer X03b detail — `Get-FailDetail`
11. CI Windows matrix — PATH assumed `/usr/bin`; shims extensionless; bootstrap zip still `4.0.0` while docs say `4.0.1`
12. Bundle omitted `docs/` — `make_bundle.py` now includes `docs`

## CI status (must be green before merge)
- First push (`8ce940b1`): all 4 matrix jobs **failed** (bootstrap 4.0.1 zip mismatch + Windows PATH/shim).
- Follow-up commit: cross-platform install fixtures + Invoke-Native `.cmd` + docs in bundle.
- Vercel checks: **external unpaid / account blocked** — document only; do not pay or disable.
- Merge into Sandbox **only** when PMC Win/Linux matrix + other required non-Vercel checks pass.

## ChatGPT / OAuth (human)
- OAuth **not** enabled in installed `pmc-ai.json` yet (needs public HTTPS issuer + owner PIN).
- `cloudflared` / `tailscale` not installed on this host.
- Docs at `PMC-AI-Engineering-V4\app\docs\CHATGPT_CONNECTION.md` (and in new bundle).
- Stop for Paul: set owner PIN, HTTPS tunnel to 8773 only, enable `mcp.oauth`, ChatGPT connector DCR.

## Next
1. Push CI fixture fixes; wait for matrix green.
2. Merge PR #243 only if required checks pass (ignore Vercel unpaid).
3. Optional re-apply with new SHA `33b9b5a9…` (docs in bundle).
4. Human: ChatGPT OAuth + PIN; no autonomous publish without explicit approval.
