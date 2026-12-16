# n8n allowlist note — `validate_mission` (DO NOT apply live without Paul)

**Mission 018-F / V4.0.3**  
**Status:** documentation only. **Do not** publish or modify the live `PMCAutonomous015` / OpenAI Secure MCP Tunnel workflow until Paul authorizes.

## What changed in DEV (not live)

Bridge (`:8772`) accepts these ops and forwards to MCP `validate_mission`:

| Bridge `op` | MCP tool |
|---|---|
| `validate_mission` | `validate_mission` |
| `validate` | `validate_mission` |
| `prevalidate` | `validate_mission` |

MCP tool is **read** scope: same arguments as `submit_mission`, returns structured `PASS`/`REFUSED`, never queues.

## Suggested n8n allowlist addition (when authorized)

If the live workflow filters allowed `op` values, add:

- `validate_mission`
- (optional aliases) `validate`, `prevalidate`

Keep existing: `submit_mission`, `mission_status`, `health` / `system_health`, etc.

## ChatGPT payload (prevalidation — safe)

```json
{
  "op": "validate_mission",
  "args": {
    "title": "018F prevalidate AUDIT_READ_ONLY",
    "goal": "Read-only findings only. Do not modify files. Do not commit. Do not push.",
    "repo": "avenqo-sandbox",
    "mode": "AUDIT_READ_ONLY",
    "no_modify": true
  }
}
```

Expect `data.verdict` = `PASS` or `REFUSED` with `mission_created=false`.

## Explicit non-actions

- Do **not** edit live n8n in this mission.
- Do **not** restart bridge/MCP for this note.
- Live remains V4.0.2 until a separate install authorization.
