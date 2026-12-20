# AVENQO V3 security

P0 items from the brief, local evidence only. SHA `56ac4574` plus uncommitted local changes.

| Control | Result | Notes |
|---|---|---|
| Tenant isolation on new GI routes | PASS | HTTP test with two companies |
| RLS PostgreSQL | PASS | local isolated suite `91 passed`; remote Sandbox DB not used |
| RBAC snapshot | PASS | requires `data:read` or `live:read` |
| CRM layer RBAC | PASS | CRM module + `crm:clients:read` |
| IDOR snapshot/export | PASS | tenant B name absent from tenant A export |
| SSE/WS | NOT_RUN | GI uses HTTP; live dashboard SSE unchanged |
| Export protection | PASS | same authz as snapshot |
| Map key protection | PASS | no map key introduced |
| Geocoding privacy | PASS | no new private-address geocoding |
| Super Admin aggregated stats only | PASS | tenant GI denied; atlas unchanged |
| Employee locale isolation | PASS | stored on the authenticated user |
| Trusted proxy client IP | PASS | spoofed forwarded IP ignored without BFF secret |
| TOTP replay | PASS | last accepted counter stored; login after MFA confirm uses the next TOTP step |
| Reports-to tenant scope | PASS | `tests/backend/test_workforce_reports_to.py` |

See `docs/SECURITY_HARDENING_REPORT.md` and `docs/SECURITY_CONTROL_MATRIX.json` for S01–S30.
