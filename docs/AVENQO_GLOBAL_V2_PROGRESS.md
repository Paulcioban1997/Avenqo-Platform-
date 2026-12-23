# AVENQO Global V2 — Sandbox progress

## Baseline preserved

PR #166 merged into `integration/avenqo-sandbox-latest-20261113` at
`a527feeadb58fcf78a167736a3f7c618f1fd8bfd`.
Historical/Live separation, per-mode preferences, accounting views, legal
profile fields and approved-document preservation are the starting point.

## Global V3 subscriber globe checkpoint - 2026-12-05

The local V3 work remains uncommitted and undeployed. Railway CLI is linked only
to project `alert-tenderness`, environment `sandbox`; no Production or FISQORA
operation was performed.

- The Super Admin globe now uses a persistent `platform_globe_visible` company
  attribute instead of an environment UUID allowlist. Existing companies default
  to hidden.
- Migration 0099 enables only the verified Sandbox companies Produits Ero
  (`9c97cb94-e9f9-46fb-afd4-8a1d21019cff`) and Arcocim
  (`c25f1f6d-16ad-4aa2-91cd-101b42c8addc`). All other existing companies remain
  hidden.
- Their public city-center markers use OpenStreetMap Nominatim results:
  Montréal `45.5031824, -73.5698065` and Brossard
  `45.4554579, -73.4678695`. No street address or precise GPS data is stored.
- New Sandbox registrations can geocode the required official city and country
  when `CITY_GEOCODING_ENABLED=true`. Successful city-center resolution records
  the provider and precision and enables the company marker. Provider failure is
  explicit and does not create fictitious coordinates.
- The registration UI now requires the official city.
- Sandbox database remains on migration `0096_merge_accounting_repairs`.
  Migrations 0097-0099 must not be applied until PR review and required CI pass.
- Local validation for this batch: 31 targeted backend/security tests, the
  preserved billing/security selection now at 95 tests, 4 targeted Super Admin
  Web tests, all 297 Web tests, TypeScript, targeted ESLint,
  `alembic heads`, IDE diagnostics and `git diff --check` passed.
- The full backend directory was sampled through 9% and showed the same five
  early failures already recorded for the pre-existing global matrix; it was
  stopped before the known slow auto-retraining section. This batch is not
  claimed as a full-backend green result.

### PR #172 visual correction follow-up

- The Three.js camera now derives its distance from the limiting horizontal or
  vertical field of view on every `ResizeObserver` update. The globe remains
  centered and fully framed at 1920x1080, 1440x900, 1280x800 and 390x844 while
  preserving user zoom, Natural Earth textures and astronomical day/night lighting.
- Verified markers have keyboard-accessible selector chips. Selecting Produits_Ero
  or Arcocim opens the corresponding public/administrative company card.
- The legal-profile editor is now the tenant self-service path for a missing
  official city. A verified city-center result updates the company marker; a
  changed unresolved city clears stale coordinates and hides the marker.
- Gitleaks failure on PR #172 was an exact false positive caused by a fake
  Live-style Stripe key literal. The test now constructs the fake value at
  runtime; a clean committed-tree Gitleaks scan reports no leaks. No rule or
  required check was weakened.
- Follow-up validation: 47 targeted backend tests and all 297 Web tests passed;
  TypeScript, targeted ESLint, IDE diagnostics and `git diff --check` passed.
  Playwright rendered both authenticated shells at all four required viewport
  sizes using contract fixtures. These previews are not evidence of a real
  Sandbox login; authenticated Produits_Ero and Arcocim captures remain pending
  user-entered credentials after Sandbox deployment.

## Current checkpoint

### Post-merge review hardening - 2026-12-06

Branch `fix/sandbox-v2-postmerge-review-hardening-20261206` starts from the
current Sandbox integration SHA `6d8d4477b426fcb9edebdaf23dfd2e54ae180779`.
It does not rewrite the published 0095/0096 migration graph and does not touch
Production, main or FISQORA.

- Preserve authenticated page/dialog/filter state during ordinary session
  reloads while retaining the platform/business boundary.
- Abort original downloads when the tenant workspace unmounts; Legal no longer
  offers a download route that does not exist.
- Retain one parsed PDF document across page/zoom rendering and destroy it when
  the original changes.
- Bound DOCX drawings, decoded pixels and generated inline-image output, while
  caching sanitized image conversions.
- Label `monthly_used` honestly as included-allocation usage in both clients;
  purchased-pack consumption is not presented as part of that value.
- Targeted validation: Backend document scope 8 passed; Web platform/document
  suites 8 passed; TypeScript passed; `git diff --check` passed. Local Pyright
  and Flutter executables were unavailable, so CI remains required.
- PR #178 CI on `ef46f04225912a25551a03bc2847e8fd9129fb59` passed
  Pyright, fast/backend/security regressions, PostgreSQL migration rehearsal,
  Next.js, Flutter, Secret Guard, GitGuardian, CycloneDX and native security.
  Voice Master exposed one real test synchronization race: the E2E test consumed
  one outbound `clear`/`media` event without proving the input turn had reached
  Central AI. The follow-up now waits, with the existing bounded `eventually`
  helper, for each observed transcript before sending the next frame. No Voice
  runtime path, permission, assertion or protection is weakened.

The restricted-migrator preparation for revision 0094 and a PostgreSQL-safe
platform self-MFA path remain unresolved and must not be represented as fixed.
No owner provisioning or deployed acceptance test was performed.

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

## V3 billing lifecycle and test interpreter checkpoint - 2026-12-04

Branch `feat/sandbox-pmc-admin-premium-20261204`, based on Sandbox integration
`07a88c4546f037d3ee75b908ebf786025e18e621`. Changes remain local and uncommitted.

- Sandbox Stripe Checkout now offers exactly seven trial days without requiring
  a payment method. At trial end Stripe cancels a trial without a payment method;
  starting a paid Checkout afterward collects payment normally. Live Stripe
  configuration does not receive this Sandbox trial.
- The PMC finance/companies views retain the zero-business-data boundary:
  companies are unclassified until explicitly reviewed, subscription revenue is
  separated from credit-pack sales/refunds, and collections require confirmed
  Stripe Live provenance. Unconnected MRR/ARR, costs and margin remain marked
  unavailable instead of being estimated.
- `billing_accounts.trial_started_at` records the first Stripe-confirmed trial
  per company. Later Checkout sessions do not grant another trial. Revision
  `0098_company_trial_eligibility` follows `0097_platform_financial_provenance`.
- The tenant billing page displays a second-by-second countdown from the end date
  of a linked Stripe subscription, using the existing localized trial-status
  catalog for the platform's 44 canonical locales. A redirect alone still does
  not activate an entitlement.
- `audioop` was removed from Python 3.13+. The backend requirements now include
  conditional `audioop-lts` for Python >=3.13; the configured Python 3.14 venv
  passes `pip check`.
- Backend targeted validation: **94 passed** across platform zero-access,
  billing admin, billing, Sandbox Stripe repair and trial Checkout tests.
  Web validation: **14 passed** across countdown, platform console and locale
  coverage tests; TypeScript passed. Targeted ESLint had zero errors and four
  warnings in `billing-view.tsx`.
- Environment limitation: the backend manifest pins `tensorflow==2.21.0`, but
  the package index available to this Python 3.14 interpreter has no matching
  distribution (it offered 2.22.0). TensorFlow was not silently upgraded or
  removed from the manifest. The test venv installed the other declared
  requirements and the new `audioop-lts` compatibility package. Full backend
  suite/TensorFlow-dependent tests remain unverified.
- `alembic heads` confirms one head at `0098_company_trial_eligibility`.
  PostgreSQL execution/RLS validation for revisions 0097-0098 remains pending.
  No Sandbox deployment, PR, merge, CI run or deployed SHA verification occurred.

This checkpoint is one billing/security slice, not completion of Global V3.
Still outstanding: the 3 complete product interfaces and all their functional
routes, real-time source ingestion/reconciliation and notifications, persistent
dashboard preferences, configurable trial quotas, full subscription metrics
and costs, CRM/retail Business Global Intelligence, the separate administrative
company globe, a licensed no-cost Earth texture/source decision, geographic
metadata collection, event history, broader multi-tenant/cache/export/AI
isolation evidence, translation of new surfaces across all 44 locales, Flutter
and Playwright acceptance, full CI, Sandbox deployment checks and real interface
captures. No data, payment, paid service or production/FISQORA environment was
used or changed.

## V3 Python 3.11 and geographic intelligence checkpoint - 2026-12-04

The local branch and Sandbox base are unchanged. The tracked diff and untracked
files were backed up outside the worktree before this batch. GitHub Sandbox still
points to `07a88c4546f037d3ee75b908ebf786025e18e621`.

- Railway's backend image and GitHub Actions both use Python 3.11. A project
  `.venv311` was created with Python 3.11.9 and the complete backend manifest.
  `tensorflow==2.21.0` imports successfully and `pip check` reports no broken
  dependencies. No TensorFlow version was changed or removed.
- PR #170 remains open and was not merged. It targets an older intermediate
  branch, has only Copilot/GitGuardian checks, lacks the required backend and
  Next.js CI, and widens platform identities into tenant security routes in
  conflict with the current zero-business-access boundary.
- Revision `0099_global_intelligence_geography` adds explicit optional
  latitude/longitude fields to tenant CRM addresses and public company
  coordinates/description metadata. PostgreSQL check constraints enforce valid
  coordinate ranges. Platform grants cover only the public/administrative
  company fields; they do not grant platform access to CRM addresses.
- `/api/v1/crm/global-intelligence/markers` returns only non-deleted,
  non-synthetic clients belonging to the authenticated tenant and only when an
  address has explicit coordinates. It does not expose email or phone data and
  never substitutes geocoded or fictional locations.
- A shared Three.js Earth renderer now uses local public-domain Natural Earth
  day and generated night-light textures (see `docs/globe-earth-textures.md`), astronomical day/night blending, atmosphere, rotation,
  drag, zoom, full screen and interactive markers. It has a clear no-WebGL
  fallback. The obsolete low-resolution texture was removed.
- Business Global Intelligence opens by default outside Accounting and consumes
  only the tenant CRM marker endpoint. Global Mission Control uses only AVENQO
  company public/administrative metadata, subscription status and timezone; it
  does not expose client business content.
- Validation completed for this geographic slice: TypeScript passed; targeted
  ESLint passed; all **296 Web tests** passed; the new tenant isolation test and
  platform security tests passed (**29 tests**); and `alembic heads` reports the
  single expected head `0099_global_intelligence_geography`. The previously
  established billing/security selection was recollected exactly and all
  **94 tests passed** under Python 3.11 without changing its scope.

This is not a Global V3 completion claim. PostgreSQL execution of revision 0099,
44-locale catalog integration for the new copy, browser screenshots against the
official mockups, full backend matrices (including the slow auto-retraining
case), real-time notifications/reconciliation, configurable trial AI quotas,
Flutter CI, Sandbox deployment and deployed SHA verification remain outstanding.

## Authenticated-space architecture correction - 2026-12-04

AVENQO Global V3 has exactly two authenticated application spaces:

1. **Business Workspace**, isolated per subscribed company. Business Global
   Intelligence and its customer globe are part of this existing tenant shell.
2. **Super Admin — PMC Solutions AI Inc.**, one private platform shell and one
   platform identity boundary. **Global Mission Control** and **Platform
   Management** are two views in its shared sidebar, header, authentication and
   design system.

No third portal, shell, identity type or authentication flow was introduced.
The platform boundary continues to prevent Super Admin identities from mounting
tenant business pages, and the public landing page remains unchanged.

The shared Super Admin sidebar now exposes exactly the two administrative views
named by the official architecture: `Global Mission Control` and `Platform
Management`. The client shell is explicitly identified as `Business Workspace`.
Targeted architecture tests pass (**9 tests**) and the complete Web suite passes
with **297 tests** after this correction. Browser captures were produced for the
Business Workspace and Super Admin Global Mission Control using honest empty
states: no subscriber or CRM marker was invented for visual demonstration.

## Persistent subscription notifications and trial AI quotas - 2026-12-05

- Revision `0100_platform_notifications` adds a platform-only notification
  history for verified Stripe subscription creation events. Event keys are
  unique per Stripe subscription, so delayed Checkout and subscription
  webhooks cannot create duplicate history entries.
- Stored and returned notification data is deliberately limited to subscription
  status, plan and allowlisted public company metadata. The platform route is
  explicitly admitted by the zero-business-access allowlist and never reads
  tenant CRM or operational content.
- Super Admin polls the persistent history every 15 seconds, displays a popup
  only for a notification arriving after the initial load, and exposes the 50
  most recent entries from the shared administrative header. This is a
  near-real-time polling mechanism, not a WebSocket claim.
- `AI_QUOTA_LIMITS` now accepts a configurable `trial` policy. A Stripe account
  in `trialing` state uses that policy when present and otherwise retains its
  normal plan policy. Existing explicit Enterprise tenant overrides keep their
  established priority.
- Business Global Intelligence now receives the authenticated company's real
  industry as tenant-scoped workspace context and applies a sector palette to
  its CRM markers. Missing or unknown industries use a neutral visual palette;
  no sector, marker or coordinate is inferred or fabricated.
- The additive migration chain was rebased onto successor `570a0453`; Alembic
  reports the single head `0100_platform_notifications`, and all 9 migration
  compatibility tests pass for both a fresh migration and a schema created from
  the SQLAlchemy models.
- Validation for this slice: **60 backend quota/billing/platform tests**, **9
  migration tests**, **298 Web tests**, TypeScript and targeted ESLint all pass.

This is not a Global V3 completion claim. The new migrations have not yet been
executed on Sandbox PostgreSQL, the hourly server reconciliation and complete
44-locale coverage still require proof, authenticated screenshots still require
the user's interactive login, and merge/deployment SHA verification remains
blocked until the updated PR checks finish successfully.

## Official Sandbox infrastructure and hourly reconciliation - 2026-12-05

- The official Sandbox deployment path is Render for the Next.js frontend,
  Railway for FastAPI/PostgreSQL, and `https://sandbox.avenqo.ca` as the public
  domain. Vercel is not a Sandbox deployment dependency.
- GitHub inspection confirmed that
  `integration/avenqo-sandbox-latest-20261113` has no branch protection or
  repository ruleset requiring a Vercel status, and the repository has no
  deployment webhook. The obsolete Vercel project configuration now ignores
  `promotion/sandbox`, `integration/avenqo-sandbox-*`, `feat/sandbox-*` and
  `fix/sandbox-*` branches. Production branches and Vercel projects are not
  deleted or modified.
- A Sandbox-only FastAPI worker now reconciles Stripe subscription state every
  3,600 seconds when `PLATFORM_RECONCILIATION_ENABLED=true`. It is fail-closed
  outside Sandbox, records each run in the immutable audit log, updates stale
  subscription state and creates a deduplicated subscription notification when
  a webhook was missed.
- Global Mission Control displays the timestamp of the last persisted server
  reconciliation rather than presenting the page-fetch time as synchronization
  proof.
- The Global V3 surfaces now use a dedicated canonical catalog containing 151
  phrases in each of the 44 supported locales. The completeness test rejects
  non-English/non-French catalogs when more than 15 percent of the V3 values
  remain identical to English, so an English fallback cannot be reported as
  translated coverage. Placeholder integrity and generated Web catalog
  synchronization remain mandatory.
- Render now exposes `/api/health` with the runtime `RENDER_GIT_COMMIT` value and
  `Cache-Control: no-store`, providing a direct SHA proof for the deployed
  frontend without exposing configuration secrets.
- Migration `0101_platform_reconciliation_proof` adds a singleton status table
  containing only the last hourly reconciliation timestamp and aggregate
  counts. `avenqo_platform` receives column-limited read access; the Super Admin
  does not receive row access to tenant audit records or their metadata, and no
  new `SECURITY DEFINER` function is introduced.

## Restricted migrator and platform self-MFA hardening - 2026-12-10

PR #178 remains a Sandbox-only draft. Remote head
`c323743d04846db69266925aaa3189f8729bd80b` passed every CI job except the
newly enabled restricted PostgreSQL ownership rehearsal. No merge, deployment
or platform-user provisioning is implied.

- Revision `0094_platform_zero_access` no longer attempts privileged
  `CREATE ROLE`, `ALTER ROLE` or role-membership `GRANT` statements while
  Alembic runs as the restricted `avenqo_migrate` role. The administrator-only
  role preparation creates and constrains `avenqo_platform`, then grants it to
  the application and migration login roles. Revision 0094 fails closed if
  those prerequisites are absent.
- The PostgreSQL CI rehearsal now executes both the full migration test and the
  restricted production-ownership rehearsal, so a successful job must prove
  that the migration chain runs without cluster-role privileges.
- That rehearsal exposed a second pre-existing cluster-role mutation in
  revision `0077_voice_resolver_bypass_rls`: the restricted migrator cannot
  create or alter the BYPASSRLS resolver role. The administrator-only role
  preparation now creates and constrains that role and grants only the migrator
  membership needed to transfer the two SECURITY DEFINER functions. Revision
  0077 validates those prerequisites and contains no `CREATE ROLE` or
  `ALTER ROLE`. `avenqo_app` receives no resolver-role membership.
- Additive revision `0102_platform_self_mfa` grants the platform role only the
  user columns required for its own MFA material and only the allowlisted MFA
  audit columns. RLS binds both reads and writes to the authenticated platform
  user ID. Only the exact enroll, confirm and disable routes are admitted; the
  broader tenant security overview and all tenant business routes remain
  denied. Enrollment/confirmation use the already authenticated identity and
  do not widen platform visibility to other users.
- Local validation currently reports **51 passed and 4 skipped** across the
  platform boundary, MFA, RLS context/pool restoration, role preparation and
  migration tests. The four skipped tests require a live local PostgreSQL
  service; their real execution, including the restricted ownership rehearsal,
  remains unconfirmed until the new exact-HEAD CI completes. Alembic reports
  the single head `0102_platform_self_mfa`; Python compilation, workflow YAML
  parsing and `git diff --check` are also required before publication.
- On exact head `c323743d04846db69266925aaa3189f8729bd80b`, Pyright, all
  non-migration backend suites, Next.js, Flutter, Secret Guard, GitGuardian,
  CycloneDX, Python/Node CVE audits, Bandit, Trivy IaC and container scanning
  passed. The proprietary CrowdStrike steps 5-10 were **skipped**, not passed;
  the native fallback jobs passed. The sole failure was the restricted
  migration at revision 0077, now corrected locally and awaiting a new exact
  head. Vercel billing failures remain an authorized non-blocking exception and
  no payment was made.
- Exact head `58054c2778bde612c64045638d1b076f90debb9a` proved that the
  resolver role itself also needs `CREATE` on `public` before PostgreSQL permits
  function ownership transfer. The same administrator preparation now grants
  that no-login role schema `USAGE`/`CREATE` and `SELECT` on only
  `voice_phone_numbers` and `voice_calls`; the restricted migration validates
  those prerequisites and performs no privilege grants. This does not expand
  `avenqo_app`: only the already schema-creating migrator is a member. All
  non-migration jobs remained green; the corrected exact head is pending CI.

This closes two review findings only. It does not claim a PMC account was
provisioned, MFA was exercised in a browser, PostgreSQL Sandbox was migrated,
or AVENQO Global V2/V3 was completed.

## État publié vérifié — 2026-12-10, America/Toronto

Revue en lecture seule du dépôt GitHub `Paulcioban1997/Avenqo-Platform-` et
de la Sandbox déjà publiée. Aucun prix, secret, DNS, abonnement Stripe,
Production, `main` ou FISQORA n’a été modifié. `docs/AVENQO_COSMIC_PREMIUM_FINAL.md`
n’existe sur aucune branche distante récupérée.

### Branche Sandbox active

`integration/avenqo-sandbox-latest-20261113` reste la branche Sandbox active.
Son sommet `c7b7ee13922c235d8b8287895e21d94b77819006` (2026-12-10 12:19:48
-0500, « Merge PR #178 ») est le commit le plus récent de toutes les branches
distantes. Deux PR encore ouvertes ont un commit absent de ce sommet :
#177 et #174, détaillées plus bas.
`main` s’arrête au merge #114 du 2026-11-13 et ne contient pas cette ligne
Sandbox (357 commits présents sur Sandbox et absents de `main`).

### Correctif du point de contrôle précédent

La section du 2026-12-10 ci-dessus décrivait la PR #178 comme brouillon, tête
`c323743d`. Cela était vrai au moment de cette note. GitHub indique ensuite :

- PR #178 « fix(sandbox): harden post-merge V2 review findings » est
  **fusionnée** le 2026-12-10T17:19:49Z dans cette branche Sandbox.
  Commit de fusion : `c7b7ee13922c235d8b8287895e21d94b77819006`.
  Tête fusionnée : `b46d61d9ae2d913dfbd3af353746122a07c7d00b`
  (5 commits, 24 fichiers, +546/−72).
- CI poussée sur ce SHA :
  https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/48602773670
  conclusion `success`. Jobs réussis : Frontend Web (Next.js), Secret guard,
  Backend Core (Pyright, suites backend, Accounting, Voice Master, répétition
  de migration PostgreSQL isolée), Frontend Flutter.
- Sécurité :
  https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/48602773841
  conclusion `success` pour les scans natifs (CVE, Bandit, Trivy, image) et
  le SBOM CycloneDX. Les étapes CrowdStrike Falcon 5 à 10 sont `skipped`.
  Cette conclusion n’est pas un scan Falcon exécuté.

### PR #167, #168, #171, #176 et successeurs

Toutes ces PR ont pour base
`integration/avenqo-sandbox-latest-20261113` et sont **fusionnées** :

| PR | Fusion | Commit de fusion | Sujet |
|---|---|---|---|
| #167 | 2026-12-04T12:52:44Z | `5edf15bbd70d9e211f50648ef0f782cefc63e17b` | administration plateforme séparée, refus d’accès métier |
| #168 | 2026-12-04T12:53:20Z | `d065e69555ce7554880f038a3393aba668ca4d2b` | aperçu des documents originaux |
| #171 | 2026-12-04T12:53:49Z | `07a88c4546f037d3ee75b908ebf786025e18e621` | originaux gouvernementaux distincts des préparations fiscales |
| #176 | 2026-12-05T17:05:16Z | `6d8d4477b426fcb9edebdaf23dfd2e54ae180779` | barre de navigation Super Admin mobile |

Successeurs de #176 :

- #177 « Restore dashboard and unify solar Live geography » est **ouverte**,
  non fusionnée. Tête `21a9c3c3a3e7482ea837ca93a8a7ce2bdc56125e`
  (2026-12-05, 14 fichiers, +808/−104). Sa base enregistrée est encore
  `6d8d4477`. Le sommet Sandbox contient 6 commits absents de #177 ; #177
  contient 1 commit absent du sommet. `web/src/components/global-intelligence/solar-context.ts`
  n’est pas sur le sommet Sandbox.
- #178 est fusionnée, voir ci-dessus.
- La PR #179 n’existe pas. Aucune PR plus récente n’est ouverte.

### Travail du 8 décembre 2026

Aucun commit, sur aucune référence distante récupérée, n’a de date entre
2026-12-07T00:00:00Z et 2026-12-10T00:00:00Z. Les auteurs de l’historique sont
Mircea Paul Cioban, `Paulcioban1997`, `copilot-swe-agent[bot]`, Railway Agent
et `railway-app[bot]`. Aucun message de commit ne contient « Antigravity » ni
« Cursor ». Le diff annoncé (18 fichiers, +1979/−82) n’est pas sur GitHub.
Il ne correspond ni à #177 ni à #178.

### Catalogue commercial lu dans le code (non modifié)

Source canonique : `payments/plans.py` et
`backend/app/services/commercial_reconciler.py`.

- Base : 29,99 CAD / mois, `monthly_ai_credits` = 6 500, au plus 2 modules,
  3 utilisateurs, 1 site, 1 agent vocal, 1 appel simultané.
- Professional : 49,99 CAD / mois, `monthly_ai_credits` = 20 000, au plus
  5 modules, 10 utilisateurs, 3 sites, 3 agents vocaux, 2 appels simultanés.
- Enterprise : `monthly_price_cad` est `None`, `requires_sales_contact=True`.
  Pas de crédits inclus codés.
- 25 000 est un pack additionnel (`credits_25000` et `professional_25000`
  dans `AI_CREDIT_PACKS`), pas l’allocation mensuelle Professional.
- `exact_modules_count` vaut aussi 2 et 5, mais
  `SubscriptionPlan.allows_selection` ne teste que `max_selectable_modules`.
- Le registre `modules/registry.py` contient 13 modules. `appointments` est
  `coming_soon`. Les 12 autres sont `available`.

### Nomenclature visible, identifiants techniques inchangés

Dans `web/src/components/dashboard/intelligence-workspace.tsx`, les libellés
visibles restent « Business Global Intelligence », « Intelligence historique »
/ « Historical intelligence » et « Live Intelligence ». Les modes techniques
restent `global`, `history` et `live`. Le renommage vers Données globales /
Global Data, Données en temps réel / Real-Time Data et Données historiques /
Historical Data n’est pas fait.

### Déploiement Sandbox constaté

Lectures HTTP GET uniquement, le 2026-12-10 vers 23:31 UTC :

- `https://sandbox.avenqo.ca/api/health` → 200,
  `environment=sandbox`, `git_sha=c7b7ee13922c235d8b8287895e21d94b77819006`,
  en-tête `x-render-origin-server: Render`.
- `https://sandbox.avenqo.ca/api/v1/health` → 200, même SHA, application
  `Avenqo`, `environment=sandbox`.
- `https://sandbox.avenqo.ca/api/v1/ready` → 200, `database=ok`,
  `artifact_storage=ok`, `migrations=ok`, même SHA.
  Le handler `backend/app/routers/health.py` ne renvoie `migrations=ok` que si
  la révision Alembic de la base égale la tête du code déployé. La seule tête
  de ce SHA est `0102_platform_self_mfa`. La colonne `alembic_version` n’a pas
  été lue directement.
- `https://avenqo.ca` et `https://api.avenqo.ca` n’ont pas été interrogés.

### Inventaire par surface

Les cinq mots ci-dessous sont des statuts distincts. « Testé » signifie qu’un
test du dépôt ou un job CI du SHA `c7b7ee13` couvre le sujet. Ce n’est pas
une acceptation navigateur ni un appel vocal réel.

**Owner Console**

- PLANIFIÉ : le script `scripts/provision_sandbox_platform_owner.py` existe,
  reste inactif sans `--apply`, et refuse tout environnement Railway autre
  que la Sandbox identifiée dans le script. La PR #178 fusionnée dit
  explicitement qu’aucun provisionnement de compte PMC n’a été exécuté.
  Aucun commit postérieur ne lance ce script.
- IMPLÉMENTÉ : il n’y a pas d’écran nommé « Owner Console ». L’espace
  plateforme publié s’appelle « AVENQO · Super Admin » et contient deux vues,
  « Global Mission Control » et « Platform Management »
  (`web/src/components/admin/platform-console.tsx`).
- TESTÉ : `web/tests/platform-console.test.tsx` vérifie que ces deux vues
  partagent le même espace. Le CI Next.js du SHA a réussi. Aucune session
  propriétaire réelle n’a été ouverte pour cette note.
- FUSIONNÉ : la coquille Super Admin est sur le sommet Sandbox via #172 et
  les correctifs #173, #175, #176 et #178.
- DÉPLOYÉ : le frontend et l’API Sandbox servent ce SHA. Cela ne prouve pas
  qu’un compte propriétaire a été assigné.

**Platform Admin**

- PLANIFIÉ : la section « Remaining Global V2 batches » demande encore
  d’étendre la gestion SaaS (plans, modules, crédits) avec des privilèges
  étroits. Cette extension n’est pas le contenu de #178.
- IMPLÉMENTÉ : Global Mission Control affiche le globe des entreprises dont
  `globe_visible` et les coordonnées sont présents, des métriques SaaS et
  l’horodatage de réconciliation. Platform Management liste les métadonnées
  d’entreprise et permet de changer la classification. Les actions
  destructives sont absentes de l’interface. Les routes MFA plateforme
  enroll/confirm/disable existent avec la révision `0102_platform_self_mfa`.
  Il n’y a pas, dans cette vue, de changement de prix, de modules ou de
  crédits.
- TESTÉ : suites plateforme et CI Backend/Next.js du SHA `c7b7ee13` réussis.
  Le MFA n’a pas été exercé dans un navigateur pour cette note.
- FUSIONNÉ : #167, #172, #173, #175, #176, #178.
- DÉPLOYÉ : même SHA Sandbox. L’usage réel par un opérateur PMC n’est pas
  attesté ici.

**Isolement des locataires**

- IMPLÉMENTÉ et FUSIONNÉ : #167 ajoute le refus d’accès métier aux identités
  plateforme, y compris aux frontières HTTP, outils IA et voix. Les révisions
  0094 et 0102 limitent les colonnes et lient le MFA plateforme à
  l’identifiant authentifié.
- TESTÉ : la répétition PostgreSQL du job Backend Core a réussi sur
  `c7b7ee13`.
- DÉPLOYÉ : `/api/v1/ready` indique une base joignable et des migrations
  alignées sur la tête du code déployé. Aucun test croisé de données clientes
  n’a été lancé contre la Sandbox vivante.

**Tableau de bord entreprise**

- IMPLÉMENTÉ et FUSIONNÉ : `intelligence-workspace.tsx` ouvre par défaut le
  mode `global` (ou le sélecteur vide en comptabilité), pas un tableau KPI.
  `DashboardView` est rendu pour le mode historique.
- PLANIFIÉ / non fusionné : la PR #177, encore ouverte, décrit le retour du
  tableau KPI/graphiques/IA comme vue par défaut. Ce commit n’est pas sur le
  sommet.
- TESTÉ : `web/tests/intelligence-workspace.test.tsx` est sur le sommet ; le
  CI Next.js a réussi. Les tests ajoutés seulement par #177 ne font pas
  partie du SHA déployé.
- DÉPLOYÉ : le comportement du sommet, donc le défaut « global », est celui
  servi par `sandbox.avenqo.ca`.

**Globe**

- IMPLÉMENTÉ et FUSIONNÉ : globe Super Admin et globe CRM entreprise
  (`earth-globe.tsx`, géographie `0099_global_intelligence_geography`).
  Les marqueurs exigent des coordonnées déjà fournies.
- PLANIFIÉ / non fusionné : le contexte solaire de #177.
- TESTÉ : tests globe et CI du sommet. Cette note n’ajoute pas de capture
  navigateur.
- DÉPLOYÉ : le code du sommet, sans `solar-context.ts`.

**Trois modes de données**

- IMPLÉMENTÉ, TESTÉ, FUSIONNÉ et DÉPLOYÉ : `global`, `history` et `live`
  dans l’espace entreprise, avec sources historiques séparées de l’activité
  live. Les libellés visibles n’ont pas encore les noms « Données … ».
- PLANIFIÉ : le renommage visible cité plus haut, sans changer les
  identifiants techniques.

**Comptabilité**

- IMPLÉMENTÉ et FUSIONNÉ : grand livre, exports, aperçu d’originaux (#168)
  et liens vers cinq formulaires gouvernementaux canadiens vérifiés le
  2026-12-04 (T2, T4, T5018, CO-17, RL-1) via #171.
- TESTÉ : la suite Accounting du job Backend Core a réussi sur `c7b7ee13`.
- DÉPLOYÉ : le code de ce SHA est servi. Aucune déclaration fiscale n’a été
  produite ni soumise pour cette note.
- Limite de code : l’en-tête de `tax_jurisdiction_catalog.py` réserve
  `full_rules_validated` au Canada, mais
  `list_validated_pack_countries()` renvoie `CA` plus toutes les clés de
  `INTERNATIONAL_TAX_PACKS`, et `_build_registry` pose alors ce statut.
  La PR #171 fusionnée dit que ce registre ne certifie pas les calculs
  internationaux, le remplissage PDF ni la transmission. Cette revue n’a pas
  recompté les packs ni revu les taux.

**Modules**

- IMPLÉMENTÉ : registre de 13 modules, plafonds 2 et 5 dans le catalogue.
  `appointments` reste `coming_soon`.
- TESTÉ : `tests/backend/test_universal_sectors_and_plans.py` et
  `tests/payments/test_plans.py` figent les prix et `exact_modules_count`.
- FUSIONNÉ et DÉPLOYÉ : avec le sommet Sandbox. L’activation réelle des
  modules de chaque entreprise cliente n’a pas été inventoriée.

**Voix**

- IMPLÉMENTÉ et FUSIONNÉ : routeurs `voice.py`, `ai_voice.py` et
  `voice_provisioning.py`, plus le durcissement de rôle résolveur de #178.
- TESTÉ : le job « Voice Master contract suite » a réussi sur `c7b7ee13`.
- DÉPLOYÉ : le code est sur le SHA servi. Aucun appel téléphonique réel ni
  vérification de NIP n’a été fait pour cette note.
- Ouvert et non fusionné : la PR #174 reste ouverte sur une ancienne base.
  Son correctif de course de test n’est pas le sommet ; #178 contient son
  propre correctif de synchronisation des tours.

**Pays, langues, thèmes**

- IMPLÉMENTÉ : 49 appels `_spec(...)` dans
  `tax_jurisdiction_catalog.py` ; 44 codes dans
  `web/src/lib/i18n/canonical-locales.generated.ts` ; le catalogue
  `ALL_30_THEMES` de `web/src/lib/themes/theme-catalog.ts`.
  `web/public/app/assets/assets/i18n/_locales.json` est une liste de 46
  entrées. L’écart 44 / 46 n’a pas été réconcilié ici.
- TESTÉ : l’étape CI « Run web and 44-locale tests » a réussi.
- FUSIONNÉ et DÉPLOYÉ : avec le sommet. Cela ne certifie pas les règles
  fiscales hors du périmètre déjà écrit dans #171.

**Connecteurs**

- IMPLÉMENTÉ et FUSIONNÉ : des routeurs et services existent pour les
  jeux de données, le commerce, les annonces et le calendrier CRM.
- TESTÉ : le job CI inclut « Calendar OAuth and cancellation regression
  suite » et la porte rapide connecteurs, tous deux réussis sur ce SHA.
- DÉPLOYÉ : le code est servi. Aucune connexion OAuth cliente n’a été
  ouverte pour cette note. L’audit des stockages externes, index vectoriels
  et workers privilégiés reste dans les lots encore listés plus haut.

**Facturation**

- IMPLÉMENTÉ et FUSIONNÉ : catalogue CAD ci-dessus, réconciliation
  commerciale, notifications d’abonnement `0100` et réconciliation horaire
  `0101`. `/api/v1/ready` rapporte `stripe_configured=true` sur la Sandbox.
  Aucune valeur de clé n’a été lue.
- TESTÉ : les tests de plans cités plus haut et le CI Backend.
- DÉPLOYÉ : le code du SHA. Aucun abonnement Stripe vivant n’a été modifié
  ni inspecté au-delà de ce booléen de disponibilité.

### Prochaine tranche recommandée, non commencée

Une seule PR Sandbox, sans changer les prix : afficher dans Platform
Management, en lecture seule, le catalogue canonique de `payments/plans.py`
(Base 29,99 CAD et 6 500 crédits inclus, Professional 49,99 CAD et 20 000
crédits inclus, Enterprise sur devis) et distinguer le pack additionnel de
25 000 crédits de l’allocation mensuelle. Verrouiller ces chiffres par test
et conserver le refus d’accès métier des identités plateforme. Ne pas
provisionner de compte, ne pas fusionner #177 dans cette tranche, et ne pas
déployer.
