# Public ingress: n8n MCP only (:5678)

**Sandbox.** ChatGPT Plus keeps the **existing** connector. MSI recovers the Dec 6–9 tunnel hostname first; this file is the allowlist for what may be public.

## Architecture

```text
Internet (ChatGPT Plus)
    │  HTTPS + OAuth (existing client « ChatGPT »)
    ▼
Public hostname ──only──► 127.0.0.1:5678
    paths: /mcp-server/* , /.well-known/* , /mcp-oauth/*
    NEVER: n8n editor (/), random webhooks UI, Docker ports
    │
    ▼
n8n MCP  →  workflow PMCAutonomous015
    │  POST host.docker.internal:8772/mission015  (PRIVATE)
    ▼
bridge-mission015  →  127.0.0.1:8773/mcp  (PRIVATE V4 Command Center)
```

| Port | Role | Public? |
|---|---|---|
| **5678** | n8n (MCP + OAuth paths only) | **Yes**, via tunnel path filter + auth |
| **8772** | `bridge-mission015` | **No** |
| **8773** | V4 MCP | **No** |
| **11434** | Ollama | **No** |

Example config: `config/cloudflared.n8n-mcp-only.example.yml`.

## Auth

- ChatGPT talks OAuth to **n8n** (already registered client). Do not put `pmc_…` bearers in ChatGPT.
- Bridge and V4 use **local** bearers (`PMC_MISSION015_TOKEN`, `PMC_V4_MCP_BEARER`) on the PC only.

## Doctor

```powershell
python -m pmc_ai doctor-chatgpt-gateway
# Expect PASS on n8n_healthz, n8n_mcp_challenge (401), bridge_*, v4_* when the local chain is up.
```

## Paul pastebacks (2026-12-16) — not plan-limit

1. Tool: `get_workflow_details` → `Script error: The tool failed internally.` (Published + MCP on).
2. Plugin settings: `Nous n'avons pas pu confirmer la connexion. Vérifiez l'appli dans les paramètres avant de réessayer.`  
   App **PMC AI Engineering** · Primary **Reconnecter** · connected **5 déc. 2026**.

Both = reachability / OAuth confirmation failure while the public MCP hop is down — **not** Plus entitlement.

### Restore then Reconnecter

```text
MSI hostname (Dec 6–9) → MCP-only tunnel :5678 → local bridge+V4 green
→ ChatGPT Reconnecter (keep existing plugin) → execute_workflow / health
```

Do **not** add a new custom MCP or subscription.

## Status

| Item | Status |
|---|---|
| Local chain code (bridge + doctor) | PASS in CI when tests green |
| Public tunnel restored | NOT_RUN — MSI recovers hostname |
| ChatGPT Reconnecter after restore | NOT_RUN |
| Live ChatGPT / phone | NOT_RUN |
