# Retarget an existing ChatGPT MCP connector to PMC V4.0.1

**Sandbox only.** Goal: keep ChatGPT Plus; reuse the **existing** PMC AI Engineering connector; make it talk to local V4.0.1. Cursor/MSI are for proof — ChatGPT remains the pilot UI.

Honest: real ChatGPT session = **NOT_RUN** until the owner pastes proof. Do not treat Help Center plan text alone as FAIL for an already-created connector.

## Existing connector vs new custom MCP server

| | Existing connector (preferred) | New “Add custom MCP server” |
|---|---|---|
| Action | Keep ChatGPT entry; retarget tunnel/backend; **Refresh** tools | Plugins → + → Add custom MCP server |
| Docs | [Connect and test](https://developers.openai.com/plugins/deploy/connect-chatgpt) Refresh | [Add custom MCP server](https://developers.openai.com/api/docs/guides/custom-mcp-server); create path emphasized for Business/Ent/Edu in [Help Center](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) |
| URL / origin | Prefer **same hostname / same `tunnel_id`**; move private target to `127.0.0.1:<ports.mcp>` | New URL or Tunnel |
| Origin change | OpenAI Support: new plugin for hostname/scheme/port change ([thread](https://community.openai.com/t/migrating-mcp-servers-for-an-existing-app/1390167)) | Creates a new connection |

## Same-origin retarget procedure

1. ChatGPT **web**: open existing connector → note URL host or Tunnel id + auth mode (redact secrets).
2. PC: `GET http://127.0.0.1:<ports.mcp>/healthz` → `service=pmc-ai-engineering`, `version=4.0.1` (often port **8773** after Windows Apply).
3. Point Cloudflare / Tailscale / Secure MCP Tunnel client ([docs](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)) at `http://127.0.0.1:<ports.mcp>` only — never Ollama/n8n.
4. Match auth the connector already uses. For OAuth, merge `config/pmc-ai.chatgpt-oauth.example.json` keys into `pmc-ai.json`, set `issuer` to the **exact** public origin, `set-owner-pin`, restart `--oauth-only`.
5. Optional harden for first scan: `mcp.chatgpt_tool_profile` = `plus_readonly` or `command_center`.
6. ChatGPT → Refresh tools → `@` plugin → `system_health`.
7. Phone: use the **installed** plugin only. Help Center: cannot **connect** custom MCP on mobile (web only). Phone success = NOT_RUN until proven.

## n8n (local) — separate from the ChatGPT connector

Bundled workflows call `http://host.docker.internal:8772/mcp`. If V4 listens on **8773**, update the n8n HTTP Request node URL (and bearer) to match. n8n is not ChatGPT unless diagnostics show ChatGPT hit n8n webhooks.

## Custom GPT Published (PMCAutonomous015)

Different product surface from Plugins connectors. Diagnose Published “internal error” with ChatGPT timestamps + MCP audit correlation — do not assume plan limit without that proof. See `CHATGPT_CONNECTION.md` §0b.

## Status keywords

Use only **PASS / FAIL / NOT_RUN**. Store owner-facing matrix: project `docs/pmc-chatgpt-mcp-gateway.md`.
