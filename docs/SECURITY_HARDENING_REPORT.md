# AVENQO SECURITY_HARDENING_REPORT

Mission: PMC GLOBAL SECURITY 001, AVENQO section only.  
Environment: local branch `cursor/avenqo-cosmic-premium-v3-9d53`.  
HEAD: `56ac45742a7988d93cd12771d7807c453c75b9b2` plus uncommitted local changes.  
No Production, no push, no secrets in this report.

## Execution

Command:

```
ENVIRONMENT=test AUTH_JWT_SECRET=ci-secret-test-key-32-chars-long-minimum DATABASE_URL=sqlite:///:memory: PYTHONPATH=. python3 -m pytest tests/security/test_avenqo_s_controls_local.py -q --tb=short
```

Result: `28 passed in 35.93s`. Log: `/tmp/avenqo-s-controls.log`.

Local PostgreSQL RLS command exported isolated test URLs and ran the existing postgres RLS/migration files. Result: `91 passed in 52.75s`. Log: `/tmp/avenqo-rls-suite.log`. Remote Sandbox database was not used.

## Counts

| Result | Count | IDs |
|---|---|---|
| PASS | 25 | S02, S04, S06–S26, S28, S29 |
| NOT_APPLICABLE | 2 | S03, S05 |
| BLOCKED | 3 | S01, S27, S30 |
| FAIL | 0 | — |
| NOT_RUN | 0 | — |

S03 and S05 are NOT_APPLICABLE because the SAML and inbound GraphQL surfaces are absent; local probes confirm 404/405.

S27 is BLOCKED for the full control: the tracked-file secret scan passed, and SAST/SCA/SBOM tools are not installed.

S01 and S30 remain BLOCKED because HTTP/2 edge configuration and TLS/ACL/provider admin access are outside this environment.

This report is not a commercial security attestation.
