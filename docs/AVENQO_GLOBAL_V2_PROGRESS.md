# AVENQO Global V2 — Sandbox progress

## Baseline preserved

PR #166 merged into `integration/avenqo-sandbox-latest-20261113` at
`a527feeadb58fcf78a167736a3f7c618f1fd8bfd`.
Historical/Live separation, per-mode preferences, accounting views, legal
profile fields and approved-document preservation are the starting point.

## Active batch: platform zero-access

Branch: `fix/sandbox-platform-zero-access-20261204`.
Implementation in progress, not deployed or certified:

- Explicit HTTP route allowlist for platform identities; deny tenant switching,
  business APIs, exports and former support routes.
- Independent SaaS metadata console; no customer business dashboard or AI chat.
- PostgreSQL role with column-only grants and restrictive RLS policies.
- Recheck platform status at AI-tool and authenticated Voice execution boundaries.
- Regression tests for forbidden routes, privileges, redaction and tenant isolation.

Owner account requested: `paulmircea15@gmail.com`. No role is inferred from an
email address. Live account assignment is pending verified Sandbox provisioning.
`scripts/provision_sandbox_platform_owner.py` is dry-run by default and refuses
any Railway project/environment other than the authorized Sandbox. Applying it
requires an already verified account, revokes that user's sessions, preserves
the password and business data, and records an audit event.

## Validation gates

Local checks: security + Live suite 125 passed, 7 PostgreSQL checks skipped;
Web suite 43 files / 286 tests passed; TypeScript and Pyright passed. Additional
regressions cover direct downloads and Voice WebSocket refusal. Targeted follow-up
checks after support/provisioning changes: 25 security-center / AI / Voice PIN
tests passed, 23 platform privacy tests passed, 1 owner-provisioning test passed,
and 3 security-center Web tests passed. Suites overlap; counts are not additive.

PostgreSQL proof must use an isolated database. Docker Desktop is unavailable;
the installed PostgreSQL command-line package lacks `share/postgres.bki`.
The CI PostgreSQL rehearsal now checks SQL role grants, private-column refusal,
SECURITY DEFINER access, transaction restoration and pooled-connection cleanup.
Flutter local execution is blocked by the SDK's non-writable cache lockfile;
Flutter CI is required. No live customer data is used. Browser control is not
available in this session; no real browser screenshot has been captured.

## Remaining Global V2 batches

- Audit canonical catalogs (49 countries, 44 locales), sector taxonomy and legal
  forms against official sources; do not claim 150+ verified sectors prematurely.
- Complete international onboarding and module configuration from real catalogs.
- Official tax form registry, versioned templates, field mappings, missing-field
  workflows and CPA review; Canada/Quebec first, other jurisdictions in stages.
- Expand safe SaaS management operations (plans, modules, credits) with narrow
  privileges and redacted audit events. Current console is read-only.
- Audit external storage, vector index, cache, connectors and privileged workers
  beyond the authenticated request boundary; prove each independently.
- Real UI/Voice/provider acceptance tests, exact-SHA CI, Sandbox deployment and
  health/readiness evidence. No assertion of complete Global V2 readiness.

Production, main and FISQORA are outside scope. No purchases, DNS, secret changes
or deletion of existing business data are authorized by this batch.

## CI failure repair checkpoint - 2026-12-03 America/Toronto

PR #167 HEAD fc048950 failed Backend run 47249066006. Seven legacy billing/admin
HTTP tests expected now-forbidden platform access (including customer revenue).
They now verify 403, no business service execution, no mutation, and the safe SaaS
overview. Pricing immutability and activation cost review remain independently
covered. Targeted billing/admin suite: **14 passed**.

The separate PostgreSQL rehearsal caught a real fresh-install schema gap:
`accounting_invoices` did not exist because 0089 only extended pre-existing tables.
Revision **0095_accounting_base_tables** creates missing invoice/transaction
tables with frozen schema, indexes and constraints, leaves existing rows intact,
and applies FORCE RLS, tenant policies, platform restrictive denial and narrow
app DML grants. It grants no platform data access. The PostgreSQL test retains
its table-existence and permission-error assertions and adds two-tenant invoice/
ledger checks, foreign-update refusal, unbound refusal and platform-GUC refusal.
A new local migration regression proves schema/index parity, reapplication and
financial-row preservation; it is also included in CI's fast regression gate.

Do not merge until the new HEAD's complete CI and PostgreSQL rehearsal succeed.
Documents original-preview work is separately published in **PR #168**, initial
HEAD 167531149561d2752f894fde157e4fe8c831cee1 (local bba47e13); preserve it and
incorporate this repair without rewriting either branch. Previous failed results
must not be presented as all-green. No new deployment or PMC account assignment
has happened. Railway SUCCESS / Render live still serve a527feeadb58fcf78a167736a3f7c618f1fd8bfd.

## Remaining CI regression - 2026-12-04 America/Toronto

HEAD ac752f6f95c23ad2603a175ab5d766b3120b4fa8, CI 47262628843:
- Secret Guard job 144805552109: **71 passed, 0 skipped**, including all seven
  PostgreSQL transition/transaction/app-role/Voice-resolver/adversarial checks.
- Backend job 144805552093: Pyright, fast gate, core suites and complete isolated
  PostgreSQL migration rehearsal **passed**. Fresh accounting tables, tenant
  isolation, denied platform SQL access and preservation assertions executed.
- One legacy Enterprise-suite test still expected security-auditor HTTP access
  to `/admin/security/*`; 148 other tests passed in that step. It now verifies
  denial for both security and finance operators and the safe `/platform/overview`
  projection. Technical posture, honest unlicensed status and normalized alert
  checks remain exercised directly through the service. No runtime permission,
  CI protection or scanner was changed.
  Targeted local suite after correction: **10 passed** (one audioop deprecation).
- Next.js, Flutter, GitGuardian, CycloneDX, pip/npm audits, Bandit, Trivy IaC and
  Container succeeded. CrowdStrike proprietary scan steps were SKIPPED because
  credentials/license were absent; the successful gate is not a successful scan.

PR #168 original-document previews and concurrent PR #169 migration are preserved
at 289796e09f5d0ea68d058e06edc08e2323f67ac7, local a8a69e96, tree
2775cb550840982471f7400405054210e9c048b5. Its 0096 merge revision retains both
additive accounting fixes; two migration-order regressions passed locally.
Carry this last test correction into #168 before its own merge gate.
No PR merged or new deployment claimed at this checkpoint.
