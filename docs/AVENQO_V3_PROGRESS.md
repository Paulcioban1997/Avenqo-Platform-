# AVENQO Cosmic Premium V3 — progress

Date: 2026-12-20  
Branch: `cursor/avenqo-cosmic-premium-v3-9d53`  
HEAD: `8b428d37007422caa0305fb4a933e20b8b47c0ac`, local successor of `d6670b7f745ae91436ad07f79d8a93409d3dc801`  
Base: `feat/pmc-global-compliance-001-avenqo` (`e5fdb209`)  
Push / merge / deploy: not performed.

## Phases

| Phase | Status |
|---|---|
| Audit + master plan | Done |
| Security S01–S30 local evidence | Done locally; S01/S27/S30 BLOCKED; S03/S05 N/A |
| Onboarding identity + branding | Real local pages; preview has no invented figures |
| Workforce registry, hierarchy, employee center | Reports-to stored and shown |
| Adaptive UI/CRM | Grants still follow stored FR/EN titles |
| Global Data stored-coordinate layers | Orders/deliveries/branches plot stored coordinates only |
| Historical/Live source selection and stale/disconnected | Service + UI states present |
| Accounting Live audit | Targeted pytest passed; UI gated |
| Trading audit | Quotes/ask/backtest only; no real orders |
| Official naming FR/EN + 44 locales | Done for official spaces; command palette now lists Enterprise Intelligence |
| Employee language in `ui_preferences` | Done |
| Globe preserved + canvas map | Done |
| Occupation display catalog 44 locales | Done; stored titles remain FR/EN |
| i18n remaining hardcoded strings | V3 employees/settings Owner and Active Modules localized; catalog 1002 keys × 44 locales; tl 989/1002 with semantic review; I18N13 44/44 |
| Certification matrices | Rewritten with honest counts |
| Full backend pytest | FAIL: timed full run after `6e635537` aborted exit 134 at about 9% in the backup privacy test; isolated backup `3 passed`; earlier remainder `91 failed, 3685 passed, 122 skipped, 24 errors`; remaining 90 failed nodes also fail on `56ac4574` and `2d476a07` |
| Production / Sandbox deploy | Not authorized |

Official prices unchanged: Base 29.99 CAD / 6,500 / 2 modules; Professional 49.99 CAD / 20,000 / 5; Enterprise custom; 25,000 pack add-on.

Product is not commercially ready.

## 2026-12-21 — Unified Data Intelligence / sector-scoped acceptance

Preserved immutable PR heads #252 `ef15902b38c83f7db5afa6ac6c1a9ff92761757a` and #253 `06cb8b3d865f4e68f83e3b8af68a22f10a0924bf`, both based on `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. #252 CI 50854270073 and security/SBOM 50854270085 SUCCESS; #253 CI 50882593508 (all five jobs SUCCESS, including Next.js/TS/44 locales, Flutter and backend migration rehearsal) and security/SBOM 50882593500 SUCCESS. The four Vercel commit-status contexts on both heads report success (not proof of production publication). Secret Guard passed; GitGuardian app-specific check on these two exact SHAs was not exposed by the connector and remains unverified. No audit or CI rerun was requested.

Three auth files changed on both branches: `auth-form.tsx`, `proxy.ts`, `session.test.tsx`. Reconciled by three-way merge using the common base. One conflict in proxy was resolved by retaining #252's explicit public `/billing/customize` exception in #253's early protected-page predicate; actual private routes remain protected. Restored auth recovery behavior and kept commercial onboarding intent and existing subscription assertions. Added regression for public billing customization not rotating stale refresh. Isolated Node control-flow reproduction passed: six auth/public routes do not refresh, protected billing redirects without session, protected dashboard refreshes, temporary outage returns 503. Full integrated CI not run. Candidate not deployed.

Browser read of `https://sandbox.avenqo.ca/api/v1/ready` returned ready, database ok, artifact storage ok, migrations ok, SHA `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. This is the previous release, not proof of a new hotfix or Produits_Ero login. Confirm app-specific GitGuardian, rollback and real tenant login before progressing to functional changes. Stripe Test Mode and object storage capacity still not certified. No payment, production, other-platform changes, or credential reset.

**Sector selection is a mandatory invariant:** the company sector selected at signup (persisted tenant profile, existing `company.industry`/authorized sector profile) must drive the available KPI vocabulary, events, chart types and geographic layers in Live, Historical and Global views. Do not expose unrelated sector indicators or a cross-industry dashboard. A company's source schema only determines whether a relevant metric is available; imports must not silently change its registered sector. Multiple sites/countries do not imply multiple sectors. If the stored sector is missing/unknown, show an honest generic source-derived view plus configuration guidance; never guess from a tenant name, city, or imported column. Preserve allowed modules, server-side RBAC/RLS, source and cache scoping. Synthetic datasets and acceptance tests must use isolated test tenants with their selected sector.

Acceptance after authentication is stable: reuse existing sector catalog, source registry, prepared dataset service/cache and global marker APIs; evaluate loading/freshness, quality numerator/denominator, dynamic column mapping and dedup, source/period filters, explicit consolidation, true stored geographic coordinates, distinct import vs actual event timestamps. Confirm 10 independent synthetic scenarios across the three modes; assert no irrelevant sector metrics, no invented locations, no duplicate revenue, no cross-tenant/cache leaks. UI fixes, shared-engine consolidation, map drill-down, real screenshots and remote E2E are NOT RUN in this pass. No claim of FULL GREEN.

Counter reconciliation: 73/88 is a prior board observation (15 not completed if denominator is unchanged), not a certified status. The repository's existing separate V3 matrix recorded G 27 PASS/1 FAIL/2 BLOCKED, I18N 15 PASS, M 69 PASS/2 FAIL/7 BLOCKED/2 NOT_RUN, on its documented historical SHA. Do not combine these overlapping matrices into the board or increment 73/88 without the exact 88 item IDs and evidence of completion. Commercial/Sandbox gates remain open; no board item closed in this pass.
