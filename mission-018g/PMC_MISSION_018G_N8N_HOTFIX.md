# PMC Mission 018-G — n8n LIVE allowlist HOTFIX

**When:** 2026-12-16 America/Toronto  
**Agent:** bc-58526829-80a9-533b-91f2-a1711ac48a74  
**Status:** **READY_FOR_CHATGPT_REVALIDATION**  
**Scope:** Local n8n PMCAutonomous015 only — V4.0.3 MCP/bridge not reinstalled/restarted.

## Root cause

ChatGPT exec **#192** failed with `Operation interdite [line 1]` because the **effective published** Code-node allowlist lacked `validate` / `validate_mission` / `prevalidate`.

Earlier 018-G patch did not stick on the published active version (entity/history for `activeVersionId` still old after n8n recovery). Live check before hotfix:

| Pointer | Value (before) | Had `validate_mission`? |
|---|---|---|
| `versionId` | `dd024eb3-b413-405f-ae8d-0863791fa1df` | **No** |
| `activeVersionId` | same | **No** |
| `workflow_published_version.publishedVersionId` | same | **No** |
| Code node « Valider enveloppe JSON » | old `allowed=[...]` after `submit_mission` | **No** |

Draft vs published: only one history version existed; entity and published pointers were aligned — all old.

## Fix applied (local n8n only)

1. Stopped `pmc-n8n` (no MCP/Ollama restart).  
2. Created **new** history version `ab01ec98-eba0-4a84-8c1c-f68a81451346` with patched allowlist.  
3. Set `workflow_entity.versionId` = `activeVersionId` = new id; `versionCounter` 3→4.  
4. Updated `workflow_published_version.publishedVersionId` + `workflow_publish_history` (`activated`).  
5. Installed DB into volume as uid **1000** (prevents SQLITE_READONLY).  
6. Started n8n; verified **active** published snapshot contains all three ops.

### Allowlist fragment (active)

`... "submit_mission", "validate", "validate_mission", "prevalidate", "status", ...`

## Verification

| Check | Result |
|---|---|
| ACTIVE `versionId`/`activeVersionId`/`publishedVersionId` aligned | PASS (`ab01ec98-...`) |
| Active history Code allowlist has 3 ops | PASS |
| Code-node gate: `validate_mission` allowed | PASS |
| Code-node gate: bogus op still `Operation interdite` | PASS |
| Bridge validate on `pmc-validation-scratch` | PASS / verdict PASS |
| `mission_created=false` | PASS |
| Missions before/after | **11 / 11** |
| MCP/bridge still 4.0.3 (no reinstall) | PASS |
| Other protections preserved (auth form 401 without creds; bogus ops refused) | PASS |
| AVENQO mission | **NOT run** |

Evidence dir: `mission-018g/n8n-hotfix/` (`publish-result.json`, `verify-active-result.json`, `e2e-published-result.json`).

## ChatGPT revalidation payload

```json
{
  "op": "validate_mission",
  "args": {
    "title": "018G hotfix ChatGPT revalidate",
    "goal": "Read-only findings only. Do not modify files. Do not commit. Do not push.",
    "repo": "avenqo-sandbox",
    "mode": "AUDIT_READ_ONLY",
    "no_modify": true
  }
}
```

## Forbidden observed

No V4 reinstall; no unnecessary MCP/Ollama restart; no AVENQO mission; no push/merge/cloud/pay; no FISQORA/Production.

## STOP

**READY_FOR_CHATGPT_REVALIDATION** — Paul can retry `validate_mission` from ChatGPT; #192-class `Operation interdite` should be gone on the active published workflow.
