# Public ingress: n8n MCP only (:5678)

**Sandbox.** ChatGPT Plus keeps the **existing** connector. Primary path (MSI restore PASS): OpenAI **Secure MCP Tunnel** — not a new Cloudflare hostname.

## Primary — OpenAI Secure MCP Tunnel (Dec 6–9 / restored)

| Field | Value |
|---|---|
| Type | OpenAI Secure MCP Tunnel |
| tunnel_id | `tunnel_6b1481f6b1ec8191b163347033fc4fd7` |
| Name | **PMC-AI-Engineering** |
| Local target | `http://localhost:5678/mcp-server/http` only |
| Restore | readyz was **503** → restart `tunnel-client` → readyz **200** |
| New public hostname | **None** — reuse same tunnel id |

Do **not** retarget the tunnel to `:8773`. V4 stays behind n8n via `bridge-mission015`.

## Architecture

```text
ChatGPT Plus
    │  OpenAI Secure MCP Tunnel (PMC-AI-Engineering)
    ▼
localhost:5678/mcp-server/http   (+ OAuth /.well-known /mcp-oauth as needed by n8n)
    NEVER publish: n8n editor (/), :8772, :8773, :11434
    │
    ▼
n8n MCP  →  PMCAutonomous015
    │  POST host.docker.internal:8772/mission015  (PRIVATE)
    ▼
bridge-mission015  →  127.0.0.1:8773/mcp  (PRIVATE V4 Command Center)
```

| Port | Role | Public? |
|---|---|---|
| **5678** MCP path | n8n via Secure MCP Tunnel | Via OpenAI tunnel only |
| **8772** | `bridge-mission015` | **No** |
| **8773** | V4 MCP | **No** |
| **11434** | Ollama | **No** |

## Fallback only (unused while Secure MCP Tunnel is green)

`config/cloudflared.n8n-mcp-only.example.yml` — MCP path allowlist if OpenAI tunnel is abandoned. **Do not** create a new CF hostname while `tunnel_6b1481f6…` is readyz 200.

## Auth

- ChatGPT talks OAuth to **n8n** (existing client). No `pmc_…` bearers in ChatGPT.
- Bridge and V4 use **local** bearers on the PC only.

## Doctor + Reconnecter

```powershell
python -m pmc_ai doctor-chatgpt-gateway
# Then ChatGPT → PMC AI Engineering → Reconnecter (keep existing plugin)
```

## Pastebacks — not plan-limit

- Tool: `get_workflow_details` → `Script error: The tool failed internally.`
- Plugin: `Nous n'avons pas pu confirmer la connexion…` + **Reconnecter** (Primary, 5 déc. 2026) — matched readyz 503; tunnel now restored.

## Status

| Item | Status |
|---|---|
| Secure MCP Tunnel restore | **PASS** (readyz 200) |
| Live ChatGPT after Reconnecter | NOT_RUN |
| Phone | NOT_RUN |
| cloudflared new hostname | **Not used** |
