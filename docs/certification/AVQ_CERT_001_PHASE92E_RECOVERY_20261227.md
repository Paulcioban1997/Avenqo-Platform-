# AVENQO — reprise 9.2E → 9.3 → 9.3C — 2026-12-27

## Recovery and separation
- Founder confirmed Windows worktree `C:\Python-Projects\avenqo-phase92c`, branch `feat/phase93-scalability-xai-governance`, clean with local HEAD/origin `bd5142fe`. GitHub PR #322 head verified `bd5142fe6018a17efe396fa9a7884af70b5c7cb6`; squash merge `8f681216378cbd4caa4ed68bded3ee8f9f49fc0e` into `integration/avenqo-sandbox-latest-20261113` at 19:43:01Z.
- Other Windows worktree, PMC_Solutions_AI_Platform, reportedly has 19 local changes. Not accessed or modified. No reset, force push, promotion, or LIVE transaction.
- Isolated branch `codex/phase92e-93c-certification-20261227` starts from the squash merge. No Production promotion.

## Evidence for deployed 9.2E baseline
| Control | Result | Tested/deployed SHA | Evidence |
|---|---|---|---|
| 92E-GIT-01 recovery | PASS | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | PR #322, exact source head above; founder confirmed clean worktree |
| 92E-CI-01 backend, web, Flutter, secret guard, cron images | PASS | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | GitHub Actions run 52161545919, all five jobs success |
| 92E-SEC-01 native scans and SBOM | PASS | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | run 52161545902, native scan and CycloneDX jobs success |
| 92E-SEC-02 CrowdStrike actual scanner | BLOCKED | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | scanner, container scan and enforcement steps skipped without license; workflow job success does not certify Falcon |
| 92E-INFRA-01 Railway Sandbox API | PASS (deployment) | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | 09375d6b-d850-4edc-ad1a-b4c7ea490ebc SUCCESS |
| 92E-INFRA-02 Render Sandbox frontend | PASS (deployment) | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | dep-dcomkhrbc2fs738kfong live |
| 92E-INFRA-03 Railway Production read-only | PASS (deployment) | a3c9326702fd13ab9d19de93a2ef1f835c112ce3 | 99938486-8299-4ef0-8629-7f5177eeaaf7 SUCCESS; intentionally different revision |
| 92E-INFRA-04 Vercel apex production SHA | BLOCKED | unknown | accessible historical project avenqo_platform serves app.avenqo.ca, not verified apex |
| 92E-DB-01 migration 0133 | PASS (observed upgrade log) | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | upgrade 0132 → 0133 at 19:44:29Z; full backup/restore and live RLS are separate |
| 92E-CONN-01 Connector AI Cron scheduled triggers | PASS (idle run only) | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | 87d48ecd-87ea-462e-916b-8983919a3262; 20:25–20:50Z six recent logs status ok HTTP 200, attempts=1, claimed=0 |
| 92E-PERF-01 passive HTTP observation | PASS (observed only) | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | RailQL API deployment, 19:43–20:54Z, 42 2xx observed, p95 169.63 ms; NOT controlled load |
| 92E-PERF-02 controlled 1–100 simultaneous users | NOT_RUN | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | no isolated authenticated test session/load execution |
| 92E-AI-01 cache isolation/single-flight and failover mocks | PASS (PR CI) | bd5142fe6018a17efe396fa9a7884af70b5c7cb6 | run 52157789037, job 161283467354, 18 phase92e tests including 50-thread cache and failover |
| 92E-AI-02 actual xAI inference | BLOCKED | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | PR #322 reports live probes returned HTTP 402 spending limit; no charge authorized, not independently re-probed |
| 92E-AI-03 real four-provider benchmark, streaming, tools, costs | NOT_RUN | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | live provider responses and actual billing evidence not acquired in recovery |
| 92E-AUTH-01 authenticated Produits_Ero browser | NOT_RUN | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | founder previously reported access works, independent authenticated browser evidence still needed |
| 92E-COMM-01 complete Stripe Test journey | NOT_RUN | 8f681216378cbd4caa4ed68bded3ee8f9f49fc0e | no real Test Checkout or payment initiated during recovery |

No commercial FULL GREEN or Production GO.

## Candidate billing/onboarding
- Annual service checkout forwards interval to gateway; fake signatures updated, stale repair settings now accept interval.
- Zero-due Checkout no longer invents active subscriptions when Stripe has no matching subscription. Regression tests added.
- Card-first signup pilot, disabled by default (`SANDBOX_CARD_FIRST_SIGNUP_ENABLED=false`). Startup refuses enablement outside Sandbox, without a Stripe Test key, webhook secret or exact seven-day duration. No deployed variables edited.
- New eligible signup with explicit terms creates pending_card and no active modules or trial dates; Enterprise/existing accounts unchanged. Existing SaaS contractual gate preserved.
- Starts candidate trial only from matching Stripe Test subscription in trialing state, saved payment method, matching tenant customer, exact selected price and seven-day term. No PAN stored. Stored interval locked; stable checkout idempotency key for pending pilot. Actual state derives from Stripe; no fake paid status on redirect. The seven-day deadline uses Stripe timestamps.
- Signup and checkout wording removes false activation promises and estimated first charge date. Checkout gets prices from current catalog response and does not invent non-CAD/USD prices.
- Local limited checks: Python syntax compile, five extracted-method regression scenarios (zero-due/annual), eight extracted-method scenarios (card missing, LIVE, wrong state/customer/price/duration, non-Sandbox, valid/replay). These checks are not a full backend test run and do not prove external integration.
- CI adds all three billing repair, Stripe sandbox trial and phase 4 signup quota suites, retaining existing controls.
- Remaining before activation: CI, real Stripe Test end-to-end (including consent, cancellations, card removal, trial-clock exactness, duplicate Checkout attempts across time, webhook replay, tax and annual billing), verify protected API routes across pending tenants, explicit acceptance and legal review (including any age-policy change), verify 44 locales. Feature remains OFF until separately approved. No actual LIVE charge. No bypass to existing contracts or age policy.

## 9.3 / 9.3C remaining
- Verified repository contains 30 sectors, 107 subsectors, 48 occupations in the international occupation catalog, 44 locales; these are catalog counts, not 25-role/30-sector E2E certification.
- Remaining NOT_RUN: exhaustive module and role-specific E2E, custom professions/sectors, invitations, temporary codes, workflow contracts, 3D geography live/history consistency, Super Admin KPI reconciliation, responsive and locale checks, progressive load, production release prerequisites. No claim these are complete.
- Preserve separate source/caches and tenant isolation, prior prices/quotas/rights. Obtain independent proof before PASS. CrowdStrike remains BLOCKED with missing license; do not circumvent.

## Continuation after CI #1452 (27 December 2026, Montreal)
- PR #323 is still draft/open, HEAD `7163ae337d8819b43b5113dc56b434ab434271ea`, base `8f681216378cbd4caa4ed68bded3ee8f9f49fc0e`. CI run [52182069849](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/52182069849) passed all five jobs for the HEAD. Native security and SBOM passed in run 52182069881; CrowdStrike actual scan remains BLOCKED. The old deployed baseline is not proof of the new candidate.
- Found an unfulfilled commercial invariant: subscription-mode Checkout with a saved card could auto-charge at trial end without a subsequent affirmative continuation. Missing-payment-method cancellation does not protect a saved-card trial.
- Candidate changes: Test-mode Setup Checkout without a payment or subscription intent, verified setup completion bound to tenant/customer/price, then a seven-day Stripe trial created with `cancel_at_period_end=True` in the initial API write (not a later webhook patch). The existing explicit billing reactivation action is the opt-in; UI now states default non-renewal and requests confirmation. Legacy and paid subscription paths are unchanged. Stale setup events, mismatched customer/price and LIVE events are rejected. The existing row lock and Stripe idempotency key protect repeated setup webhooks. No payment method number or CVC stored.
- Tests: 69 targeted Python tests and 5 subtests passed locally (billing repair, Stripe price shape, onboarding quotas, account mismatch, tax policy, SDK webhook); reactivation opt-in test rerun after stronger assertion, 1 passed. An older concurrency test was independently reproduced failing on the untouched HEAD; repaired its mock to supply the actual expected CAD catalog price, retaining all assertions. Targeted Pyright 0 errors; TypeScript 0 errors.
- Local environment limitation: the repository's security-pinned Pillow source cannot compile here because JPEG headers are absent. Targeted local test environment used the resolver's Pillow wheel, not the repository's patched source. No requirements file or security check was changed. These results are partial local evidence, not a full pinned-dependency CI or release certification.
- No branch ref advanced, no Sandbox redeploy, no real Stripe Test Checkout, no live operations. The card-first pilot must remain off until the entire setup/trial/confirmation/cancellation flow is proven against actual Stripe TEST, signed events, taxes and webhook replay.

| Control | Result | Evidence / remaining |
|---|---|---|
| 92E-CI-1452 | PASS | Prior HEAD; five GitHub CI jobs |
| 92E-INFRA-SBX | PARTIAL | API and both crons SUCCESS and Render live on old base 8f681216; two PostgreSQL services online; candidate not deployed |
| 92E-BILL-CONSENT | PARTIAL | Candidate offline tests positive/negative; Stripe Test end-to-end and time clock still NOT_RUN |
| 92E-BILL-CARD-REMOVAL | NOT_RUN | Test card removal in authenticated portal, without payment |
| 92E-BILL-TAX | PARTIAL | Existing tax-policy unit tests; exercise actual setup address, tax ID, totals and subscription tax before activation |
| 92E-REG-9 | NOT_RUN | Nine screenshots and video require deployed, enabled candidate and isolated test tenant |
| 92E-I18N | PARTIAL | 54×44 catalog verification previous HEAD; new consent UI copy currently FR/EN, not fully localized |
| 92E-AI-4 / LOAD | NOT_RUN | Live provider tests, measured costs, 1–100 concurrency and RLS on deployed candidate |
| 92E-SEC-CROWDSTRIKE | BLOCKED | Licence not proven |
| 92E-SEC-REQUIRED | BLOCKED | Required branch rules / GitGuardian exact candidate not independently proven |
| 92E-RELEASE | NO-GO | No merge or deployment; no phase 9.3/9.3C or Production action |

## Continuation — pinned local environment and CI 10129c1b
- PR #323 official HEAD advanced without force to `10129c1bf0112ee0db1300a0b6d71a9b5ddf407b`. One automatic CI run [52195782598](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/52195782598), one [security/SBOM run 52195782585](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/52195782585). Web 95 files / 929 tests, Next.js production build, Flutter, secret guard, cron images PASS. Global backend Pyright PASS (local 0 errors/0 warnings and GitHub step success); remaining backend suite/migration steps not yet terminal at recording.
- Native security scans and CycloneDX SBOM PASS. Falcon scanner, container scan and enforcement skipped; the actual CrowdStrike control remains BLOCKED, never inferred from fallback success. GitGuardian and required branch rules not independently proven via available connector.
- Repaired local test resources without weakening dependencies: moved the isolated Python environment off RAM-backed /tmp; compiled libjpeg-turbo 3.1.4.1 in a dedicated validation directory; installed exact repository Pillow source f1d7ae17507a9131ee5f7599dd045a6ef4d40e08, version 13.1.0.dev0. JPEG and PNG roundtrip PASS, then 69 targeted backend tests and five subtests PASS. No change to backend requirements.
- Stripe TEST account read-only catalog: Base 3999/39999 CAD monthly/annual and Professional 8999/89999 CAD monthly/annual, tax exclusive, preserved legacy 2999/4999 CAD rates. Stripe Tax active, two active Canadian test registrations. A single synthetic Quebec TEST Tax calculation `taxcalc_1UrRyYK4vojCzpX2dRHWlZF0`: 3999 cents + TPS 200 + TVQ 399 = 4598 cents CAD; standard_rated, livemode=false. No invoice or charge. This is independent fiscal evidence, not hosted Checkout E2E.
- Found an explicit test coverage hole: all five new trial consent messages in 10129c1b fell back to English in 40 of the 44 canonical locales. This isolated follow-up supplies manually drafted translations for all five messages in all 44 canonical locales (including equivalent regional variants), wires them into onboarding checkout and account settings, and adds static and rendered tests. 44 rendered card-first checkout cases passed against mocked isolated API responses; no external operations. The five-message no-fallback and alias tests passed as part of the 7 targeted tests. Linguistic/legal expert review and real Sandbox browser/Stripe flows remain necessary; do not treat mocked rendering as hosted certification.
- No further branch update while exact 10129c1b CI is running. No merge, Sandbox deployment, paid infrastructure, Production action, or Stripe LIVE. No claim of final Phase 9.2E certification.

## Sector and registration continuation (27 December 2026, Montreal)
- The exact consent follow-up 8d5e63ac has a full local Vitest result: 96 files, 931 tests PASS; 44 rendered locale cases; TypeScript PASS. This does not certify hosted Stripe.
- Public signup previously sent the translated placeholder “Autre” rather than a custom activity name, and omitted the top-level business description required by the API. The candidate now validates and sends the actual name, preserves an optional empty subsector and sends the business description. The age gate remains pending jurisdiction-specific legal authorization; no new contractual authority is granted.
- Nine added sector blueprints now have distinct operational suggestions, role suggestions and KPIs with planned maturity, explicit human validation and only the verified API connector. They do not assert implemented sector-specific computations or external integrations.
- First isolated sector suite: 126 PASS, 3 FAIL (two stale 30-sector assertions; one actual sector-template identity defect). After correcting all three and adding regression coverage: 134 PASS, 5 warnings. CI now includes four existing sector regression suites. Targeted Web 5 files, 51 tests PASS; TypeScript PASS. The public signup interaction test covers nine screens and validates the payload against a mocked registration endpoint, not Stripe or email verification.
- Two custom-sector messages have explicit copy for all 44 locale variants. The signup now uses the existing global translation resolver, but it still lacks many signup strings: a static comparison found 108/125 string pairs absent from representative non-FR/EN maps. Full linguistic and RTL certification remains PARTIAL. Full sector/module adaptation remains PARTIAL; hosted registration, Stripe Test trial/clock and charge/cancellation, actual four-provider testing, hosted 1–100 load and end-to-end commercial certification remain NOT_RUN/BLOCKED pending approved candidate deployment and proof.
- Full Web on the sector/signup candidate: 98 files / 977 tests PASS. Targeted Pyright found eleven older single-string `human_validations` where a tuple was declared; repaired all singleton tuples to preserve full rules instead of individual characters. Targeted Pyright now reports 0 errors, 0 warnings. Added a regression for every canonical sector. No Web changes in this follow-up.
- Local synthetic cache benchmark with 1/5/10/25/50/75/100 threads: zero erroneous cross-tenant responses, exactly one computation per tenant, p95 20.194/21.639/24.502/23.423/25.135/37.582/30.566 ms. No hosted capacity or AI performance claim. Local real-browser attempt blocked by missing Chromium executable; no fabricated screenshots or video.
- GitHub CI for 10129c1b now completed 5/5 PASS, including migrated PostgreSQL rehearsal. Native security and SBOM successful; CrowdStrike actual scan skipped (BLOCKED).
