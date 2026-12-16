# Keep existing ChatGPT→n8n connector; bridge to PMC V4.0.1

**Sandbox only.** Goal: pilot V4 from **ChatGPT Plus** (phone later) with **no new subscription**.  
Cursor/MSI = proof + local bridge. ChatGPT remains the pilot UI.

**MSI proof (2026-12-15):** `pmc-n8n` + V4 MCP healthy on **127.0.0.1 only**; **no tunnel**. Existing path:

`ChatGPT (OAuth client ChatGPT) → n8n /mcp-server/http → workflow PMCAutonomous015 → host.docker.internal:8772/mission015`

V4: `127.0.0.1:8773` (`4.0.1`, `POST /mcp` → 401 Bearer). V4 OAuth well-known → **404**.  
Historical `openai-mcp` **259/259 success** Dec 6–9 → **not** a proven Plus entitlement failure.

## Existing connector vs new custom MCP

| | Existing (this PC) | New “Add custom MCP server” |
|---|---|---|
| ChatGPT entry | Connector OAuth against **n8n** (`/mcp-server/http`) | Point ChatGPT at V4 HTTPS `/mcp` |
| Backend | `PMCAutonomous015` → `:8772/mission015` | V4 `:8773/mcp` (+ OAuth when enabled) |
| Proven on Plus (local logs) | Yes historically (`openai-mcp`) | NOT_RUN; V4 OAuth metadata absent |
| Preferred | **Keep** + local bridge | Only if n8n path abandoned |

Do **not** “edit connector URL to V4” today: that is the **new custom MCP** surface, needs public HTTPS + V4 OAuth.

## Preferred engineering — mission015 bridge

```text
n8n  --POST /mission015-->  127.0.0.1:8772  (bridge-mission015)
                              |
                              +-- tools/call --> 127.0.0.1:8773/mcp  (V4, local bearer)
```

```powershell
# Terminal A — V4 MCP already running on 8773 (Apply / scheduled task)
# Terminal B — bridge (loopback only). Tokens stay on the PC; never paste into ChatGPT.
$env:PMC_MISSION015_TOKEN = "<local shared bearer matching n8n HTTP auth to :8772>"
$env:PMC_V4_MCP_BEARER    = "<local pmc_… token with needed scopes>"   # or same as above if one token
$env:PMC_V4_MCP_URL       = "http://127.0.0.1:8773"
python -m pmc_ai bridge-mission015 --port 8772
# GET http://127.0.0.1:8772/healthz  → service=pmc-mission015-bridge
# POST /mission015 {"op":"health"} with Bearer → system_health via V4
```

Envelope (Sandbox): `{"op":"health"}` or `{"op":"submit_mission","args":{…}}` or flat submit fields. Ops map to Command Center tools (`system_health`, `submit_mission`, …). If the live `PMCAutonomous015` body differs, adjust the workflow JSON **or** extend `parse_mission015` — do not invent ChatGPT-side secrets.

## Reachability (phone / cloud)

| Hop | MSI status |
|---|---|
| localhost / docker→host | PASS |
| OpenAI Secure MCP Tunnel → n8n MCP | **PASS** restored (`readyz` 200); live ChatGPT after Reconnecter **NOT_RUN** |
| Phone tool call | **NOT_RUN** until web Reconnecter + tool proof |

### Public ingress — OpenAI Secure MCP Tunnel (not cloudflared)

Dec 6–9 / restored path (MSI):

| Field | Value |
|---|---|
| Type | OpenAI **Secure MCP Tunnel** |
| tunnel_id | `tunnel_6b1481f6b1ec8191b163347033fc4fd7` |
| Name | **PMC-AI-Engineering** |
| Local | `http://localhost:5678/mcp-server/http` |
| Was → Now | readyz **503** → tunnel-client restart → **200** |
| New hostname | **None** |

- **Never public:** n8n editor, `:8772`, `:8773` (V4), `:11434`.
- V4 only via local `bridge-mission015` behind n8n.
- cloudflared example = unused fallback (`config/cloudflared.n8n-mcp-only.example.yml`).
- Doctor: `python -m pmc_ai doctor-chatgpt-gateway`. Detail: `docs/N8N_MCP_PUBLIC_INGRESS.md`.

**Pastebacks (not plan-limit signals):**
- Tool: `get_workflow_details` → `Script error: The tool failed internally.` (Published + MCP on).
- Plugin: `Nous n'avons pas pu confirmer la connexion…` — **Reconnecter** on Primary (5 déc. 2026); matched readyz 503.

### After tunnel restore — Reconnecter

1. Keep existing ChatGPT connector (no new subscription / custom MCP / public hostname).
2. Local: V4 `:8773` + `bridge-mission015` + doctor PASS.
3. ChatGPT → PMC AI Engineering → **Reconnecter**.
4. Prefer `execute_workflow` / health — live E2E **NOT_RUN** until proven.

## Status keywords

PASS / FAIL / NOT_RUN only. Owner guide: project store `docs/pmc-chatgpt-mcp-gateway.md`. Free mobile Command Center remains **GATED**. Cursor Local is **not** the mandatory engine.
