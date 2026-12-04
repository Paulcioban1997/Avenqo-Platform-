# AVENQO Global V2 — Sandbox progress

## Baseline preserved

PR #166 merged into `integration/avenqo-sandbox-latest-20261113` at
`a527feeadb58fcf78a167736a3f7c618f1fd8bfd`.
Historical/Live separation, per-mode preferences, accounting views, legal
profile fields and approved-document preservation are the starting point.

## Current checkpoint

PR #167 current repair HEAD: `433407cfc040dac0c050bf9a34dcca23d139a1e9`
(local `af0d18ea`). CI 47332623743; security 47332623760. The preceding ac752f6f
passed the complete PostgreSQL rehearsal but one legacy security HTTP test failed;
the targeted correction now passes all 10 tests. Full new-HEAD CI remains required.
PR #168 Documents HEAD: `e2ff6d7aa8cd306f890f12077a2b47e6b1939116`
(local `508ba4b7`), incorporating that repair and preserving PR #169/0096.
Both remain draft until their own required checks pass. Current continuation is
`feat/sandbox-official-tax-sources-20261204`, based on the Documents branch.

## Active batch: platform zero-access

Branch: `fix/sandbox-platform-zero-access-20261204`.
Published PR #167, HEAD `fc048950ff71925935df1c7658ebeabf25c74bf0`.
Local equivalent `af2cd9e2`, identical tree
`059edbdc52cb4bc6cf7c82d5801199b7b378d9a0`. Not merged/deployed or certified:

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

### Verified CI checkpoint - 2026-12-03, America/Toronto

- CI: https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/47249066006
- Security: https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/47249066061
- Secret Guard / Gitleaks / credential-transition job 144759904526: **71 passed,
  zero skipped**, including all seven formerly skipped PostgreSQL checks.
  The adversarial test creates a fresh guarded `rotation_test_*` database,
  migrates to head, uses synthetic tenants and proves forged bypass variables,
  cross-tenant updates, transaction restoration and pooled-context isolation.
- Next.js, Flutter, GitGuardian, CycloneDX, Python/Node audits, Bandit and
  Trivy IaC/container completed successfully on this same HEAD.
- Backend Core job 144759904167 still running at the last bounded check.
  Final backend/Pyright results and the separate migration 0094 rehearsal
  (platform SQL role, private columns, SECURITY DEFINER denial, pool cleanup)
  are **not yet confirmed**. Do not merge or send all-green notification yet.
- CrowdStrike actual licensed scan **SKIPPED/BLOCKED**: absent license credentials.
  Its successful gate job is not a successful Falcon scan. Vercel billing failure
  remains the explicitly authorized exception; no purchase or billing action.

Local PostgreSQL remains unavailable; real PostgreSQL evidence above comes from
isolated CI databases, not from Sandbox/customer data. Flutter's two published
corrections passed CI and must not be redone. Browser control is not exposed;
no actual screenshot, deployed PMC login, real Voice/NIP call or provider
acceptance test is claimed. Owner provisioning remains pending.

### Documents original preview batch

Branch: `fix/sandbox-document-original-preview-20261204`, built on the exact
PR #167 content above. Keep this separate so the existing privacy CI can finish.
Both PRs target Sandbox integration; do not merge this follow-up before #167.

- Original-file thumbnails, click-to-enlarge dialog, PDF page controls and zoom,
  native PDF open/print, original download and readable extracted fields beside
  the document. Imported files remain historical.
- PDF/image originals rendered from stored bytes; text rendered escaped.
  Word/Excel use a passive adapted preview from original file contents, with
  explicit layout limitations (pagination/fonts/objects/cell formatting).
  No macros/formulas/scripts or public preview services execute.
- Authenticated tenant-scoped original/preview routes, private/no-store headers,
  sandboxed Office iframe, escaped markup, bounded expanded archives and sparse
  worksheet grids. Platform administrators cannot fetch either endpoint.
- Company changes clear the viewer and remount the tenant workspace; original
  requests abort and blob URLs are revoked. Missing originals stay unavailable;
  extracted text is never substituted for an original document.
- Local validation: document + platform suites **32 passed** before the extra
  sparse-grid guard; follow-up Office/Word checks **3 passed** (overlap), web
  viewer **5 passed**, TypeScript passed. Targeted Pyright is recorded in the
  validation JSON. No browser visual acceptance or screenshot yet.

### Resume without repeating completed work

1. Read PR #167 HEAD and new reviews before mutations. Check the pending Backend
   job once; if unchanged, do other useful work or stop this verification.
2. Once every applicable check on the same HEAD is successful, send the separate
   all-green notification with SHA and individual results (do not count Vercel
   or the skipped Falcon scan as passed).
3. Merge only to `integration/avenqo-sandbox-latest-20261113`, using
   `expected_head_sha`; never force-push or auto-merge ahead of results.
4. Verify post-merge CI, Railway/Render exact deployed SHA, migrations and
   /api/v1/health + /api/v1/ready. Last known deployed SHA remains
   `a527feeadb58fcf78a167736a3f7c618f1fd8bfd`; do not call the new work live yet.
5. Finish the Documents follow-up checks/deployment and authenticated UI review.
6. Run audited Sandbox owner provisioning only for the already-verified account,
   then capture the real PMC console when browser control becomes available.
7. Continue Global V2 batches below. Preserve the existing changes and tests.

### Catalog inventory (code inspection, not international certification)

- Canonical locale JSON contains **44** entries; tax jurisdiction registry returns
  **49** countries. These counts remain preserved.
- Live intelligence currently defines **15** sector profiles; the universal
  business profile list defines **16**. Neither proves 150+ complete workflows.
- Voice/onboarding has a separate industry taxonomy. Reconcile canonical IDs
  before expanding it; do not conflate catalog entries with implemented features.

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

## Concurrent migration reconciliation - 2026-12-03 America/Toronto

PR #169 was merged into the Documents branch while this work was in progress,
moving PR #168 to e3ba37834bb26c46b869ba53cec806003ab1a45a. Its only added file,
0095_accounting_core_tables_fresh_db.py, is preserved. Both independent 0095
repairs descend from 0094; additive merge revision 0096_merge_accounting_repairs
joins them without data operations or rewriting published revision IDs.
Local regression runs both repair orders with an existing synthetic invoice:
**2 passed**, and `alembic heads` reports exactly **0096_merge_accounting_repairs**.
Full PostgreSQL validation of this combined branch remains a CI gate.

PR #167 repair ac752f6f95c23ad2603a175ab5d766b3120b4fa8 has CI 47262628843
and security 47262629019. Latest bounded check: Next.js, Flutter and Secret Guard
succeeded; Backend was still running. Do not infer its final result from these.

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

The last diagnostic-test correction was incorporated into the Documents branch;
its full exact-HEAD CI remains required. Privacy repair remote HEAD is
433407cfc040dac0c050bf9a34dcca23d139a1e9 (local af0d18ea).

## Official tax originals - 2026-12-04 America/Toronto

Added a server-side, exact country/form/year registry for five government blank
originals: T2 (2026-10), T4 (2026), T5018 (2026), CO-17 (2026-12), RL-1 (2026-10).
The authority pages and PDF URLs were opened and verified on 2026-12-04:
- https://www.canada.ca/en/revenue-agency/services/forms-publications/forms/t2.html
- https://www.canada.ca/en/revenue-agency/services/forms-publications/forms/t4.html
- https://www.canada.ca/en/revenue-agency/services/forms-publications/forms/t5018.html
- https://www.revenuquebec.ca/fr/services-en-ligne/formulaires-et-publications/details-courant/co-17/
- https://www.revenuquebec.ca/fr/services-en-ligne/formulaires-et-publications/details-courant/rl-1/

Accounting shows the original separately from the preparatory AVENQO export,
with edition, verification date, authority instructions and FR/EN explanations.
No external viewer receives company data: these are direct public links, with
no query payload, no referrer and no embedded remote content. Unknown countries,
forms or years do not fabricate an official edition. The catalog's 49 countries
and 44 locales remain unchanged. This first registry does NOT establish verified
international tax calculations, automatic PDF population, filing certification,
government submission or a screenshot/real browser acceptance test.

Follow-up required: versioned template storage/checksums, reviewed field mappings,
source-backed value lineage, per-field missing-information workflow, and official
form completion/printing validation before enabling automated PDF population.

Validation for this batch: 10 backend tests passed (registry + Accounting/tax
integration), 5 frontend tests passed (official links + existing tax panel),
TypeScript passed, targeted Pyright returned 0 errors/0 warnings. CI now includes
the registry regression. No browser or filing certification is implied.
