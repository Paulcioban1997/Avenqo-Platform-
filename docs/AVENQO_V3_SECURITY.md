# AVENQO V3 security

P0 items from the brief, local evidence only.

| Control | Result | Notes |
|---|---|---|
| Tenant isolation on new GI routes | PASS | HTTP test with two companies |
| RLS PostgreSQL | BLOCKED | SQLite tests only in this environment |
| RBAC snapshot | PASS | requires `data:read` or `live:read` |
| CRM layer RBAC | PASS | CRM module + `crm:clients:read` |
| IDOR snapshot/export | PASS | tenant B name absent from tenant A export |
| SSE/WS | NOT_RUN | GI uses HTTP; live dashboard SSE unchanged |
| Export protection | PASS | same authz as snapshot |
| Map key protection | PASS | no map key introduced |
| Geocoding privacy | PASS | no new private-address geocoding |
| Super Admin aggregated stats only | PASS | tenant GI denied; atlas unchanged |
| Employee locale isolation | PASS | stored on the authenticated user |

See `docs/SECURITY_HARDENING_REPORT.md` and `docs/SECURITY_CONTROL_MATRIX.json` for S01–S30.
