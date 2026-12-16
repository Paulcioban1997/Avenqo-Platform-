# PMC Autonomous Progress — Mission 017 (V4.0.1 Windows native)

Updated: 2026-12-16 00:48 UTC. Perimeter: AVENQO Sandbox only.

## Verdict (honest)
**Operational locally for install/MCP/n8n/Ollama/adapters — NOT fully ChatGPT-connected.**  
Do **not** declare fully operational: OAuth disabled, owner PIN unset, no HTTPS tunnel (`cloudflared`/`tailscale` absent), ChatGPT connector never exercised. No autonomous publish.

## Verified
- Install: `C:\Users\paulm\PMC-AI-Engineering-V4` Apply `install-20261215-121428` — **PASS 51 / FAIL 0**
- MCP: `http://127.0.0.1:8773/healthz` → `pmc-ai-engineering` **4.0.1** (tasks `PMC-V4-MCP` + `PMC-V4-Watchdog`)
- Aider: `venv-aider\aider-wrap.cmd` → aider 0.86.2 ; wired in `config\adapters.json`
- OpenCode 2.4.5 + Codex detected; failover uses local Ollama models
- n8n `pmc-n8n` + 3 PMC workflows (inactive); V3.1 fingerprint preserved
- PR **#243 MERGED** → `integration/avenqo-sandbox-latest-20261113` (`f6da43b7`)
- PMC CI run [49681785334](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/49681785334): Ubuntu+Windows 3.11/3.12 **GREEN**
- Vercel unpaid/account blocked: **ignored**

## Bundle correspondence
| Source | SHA256 | Notes |
|---|---|---|
| Applied local install | `95455d127943f9594a2ff2ee3a74b7f1a3d3b3974f1a4b89748e32497c5a0417` | Pre-docs zip; install still has `app/docs/` from later tree / copy |
| Local rebuild (Downloads) | `33b9b5a91635f83ae3293e8728ac52a62d46353ddbbf173453cab39a8c80b720` | Docs included; **not** identical to CI artifact |
| Official CI artifact (#243 / run 49681785334) | `d5d0513c05af055a9166008f829335b1bef31b06227188e24ba83e61723d4a3e` | `pmc-ai-engineering-4.0.1.zip` ; **docs/** present (5 files) |

Optional: re-Apply with CI SHA `d5d0513c…` to bit-match official Sandbox bundle. Not blocking local MCP.

## ChatGPT → PMC (STOP for Paul)
1. Install stable HTTPS tunnel to **only** `127.0.0.1:8773` (never 11434/5678/data).
2. Edit `config\pmc-ai.json` OAuth block (`issuer` = public HTTPS origin). See `docs/CHATGPT_CONNECTION.md` §0–§5.
3. `python -m pmc_ai set-owner-pin` — **Paul only**.
4. Restart MCP oauth-only; ChatGPT Add custom MCP → `https://<host>/mcp` → DCR → consent page + PIN.
5. Test `health` only. **No publish** without separate explicit Paul approval.

## Next
1. Land this docs finalization PR into Sandbox (port 8773 + SHA table + merge status).
2. Paul: tunnel + PIN + ChatGPT connect.
3. Optional re-Apply CI zip `d5d0513c…`.
