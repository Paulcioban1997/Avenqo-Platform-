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
