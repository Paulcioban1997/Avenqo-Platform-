# AVENQO — matrice de certification

## 2026-12-21 — Stripe Test and Cron CI follow-up (newer evidence)

See [AVQ-CERT-001 BILLING / LOYALTY evidence](certification/AVQ_CERT_001_BILLING_LOYALTY_20261221.md). Stripe Test provider catalogue now has all four exclusive CAD Base/Professional recurring prices, real Québec tax calculation (39.99 + 5.99 = 45.98 CAD), and a provider-only unpaid trial Checkout session. No real payment or activation. Railway Sandbox annual/legacy map configured without deploy; monthly mappings and automatic-tax activation still gated. Latest unified candidate code SHA `4c594e6fe9d1470616e38e581fb43eda39750d00` adds the landing and pricing monthly/annual CAD toggle, comparison and theme-scoped styling plus pure loyalty proposal policy. Not deployed; no real browser screenshots or complete 44-language translation. BILLING 3 provider PASS / 2 FAIL / 9 BLOCKED / 6 NOT_RUN. Professional module and paid-extra limits need reconciliation without changing existing contracts. LOYALTY not fully implemented; no reward financial grants. PR #254 readiness-fixture fix `f545ac1834488d571ddc272b41eb75f1e4aa0bdf` fast Backend gate PASS; GitGuardian PASS (2 commits, no secrets); native security/SBOM PASS; paid CrowdStrike scan BLOCKED; final backend CI pending at evidence capture. No merge, no redeploy, no Production, no change to counter 73/88.

Date: 2026-12-21 America/Toronto  
FULL GREEN: non déclaré.

| Contrôle | Résultat | Preuve |
|---|---|---|
| Catalogue CAD approuvé 39,99 / 89,99 / 249,99 | PASS local | `payments/plans.py`, tests plans et billing |
| Annuels 399,99 / 899,99 / 2 499,99 | PASS local | catalogue et page Pricing locale |
| Abonnements Stripe déjà liés | PASS local | `price_schedule=legacy_2026`, affichage 29,99 / 49,99 |
| Packs 19,99 / 69,99 / 129,99 | PASS local | Scale 109,99 refusé par le stress +20 % |
| Add-ons rentables utilisateur / site / module | PASS local code | droits seulement si `status=active` |
| Voix 29,99, stockage, connexion, Support Premium | BLOCKED volontaire | marge ou capacité non prouvée |
| Fichier 250 Mio, distinct du cumul | PASS local | `COMMERCIAL_MAX_FILE_MIB`, tests quota |
| Cibles cumulées 10 / 50 Gio et Enterprise contrat | NOT ACTIVATED | `storage_commercially_approved=False` |
| 500 Go / 2 To / 100 To comme offres | RETIRÉ | catalogue et tests refusent ces plafonds |
| Checkout refuse un intervalle Stripe divergent | PASS local après correctif de test | `test_stripe_sdk_price_shape.py` |
| Stripe Test Mode réel | BLOCKED | `STRIPE_SECRET_KEY`, webhook et Price IDs absents de cette VM |
| Essai, annulation, renouvellement, échec de paiement live test | NOT RUN | clés test absentes |
| Page Pricing interactive locale | PASS local | Playwright: annuel 399,99 / 899,99 / 2 499,99, FAQ 250 Mio et 10 / 50 Gio |
| Pyright local | PASS | `npx pyright@1.1.414 backend/app` : 0 erreur |
| CI GitHub sur `25483fa7` | FAIL | Backend Core, Voice Master: 3 tests. Pyright de ce SHA: succès |
| Vercel `web` sur `25483fa7` | FAIL | `dpl_AJcey7C8rSPL2jzMA8VdAoZR9xpy`. Journaux inaccessibles sans jeton |
| Autres projets Vercel | PASS | `avenqo_platform`, `avenqo-platform-ohw6`, `avenqo-release-sandbox` |
| GitGuardian | PASS sur `25483fa7` | « No secrets detected », 27 commits |
| sandbox.avenqo.ca | NOT UPDATED | SHA `e853dbde09aa9c3be5c3816d1e3a690e20b89721` |
| avenqo.ca | NOT DEPLOYED | ancienne grille encore servie |
| Production GO | NO-GO | autorisation finale Paul requise après Sandbox |

## 2026-12-21 — Unified Data Intelligence / sector-scoped acceptance

Preserved immutable PR heads #252 `ef15902b38c83f7db5afa6ac6c1a9ff92761757a` and #253 `06cb8b3d865f4e68f83e3b8af68a22f10a0924bf`, both based on `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. #252 CI 50854270073 and security/SBOM 50854270085 SUCCESS; #253 CI 50882593508 (all five jobs SUCCESS, including Next.js/TS/44 locales, Flutter and backend migration rehearsal) and security/SBOM 50882593500 SUCCESS. The four Vercel commit-status contexts on both heads report success (not proof of production publication). Secret Guard passed; GitGuardian app-specific check on these two exact SHAs was not exposed by the connector and remains unverified. No audit or CI rerun was requested.

Three auth files changed on both branches: `auth-form.tsx`, `proxy.ts`, `session.test.tsx`. Reconciled by three-way merge using the common base. One conflict in proxy was resolved by retaining #252's explicit public `/billing/customize` exception in #253's early protected-page predicate; actual private routes remain protected. Restored auth recovery behavior and kept commercial onboarding intent and existing subscription assertions. Added regression for public billing customization not rotating stale refresh. Isolated Node control-flow reproduction passed: six auth/public routes do not refresh, protected billing redirects without session, protected dashboard refreshes, temporary outage returns 503. Full integrated CI not run. Candidate not deployed.

Browser read of `https://sandbox.avenqo.ca/api/v1/ready` returned ready, database ok, artifact storage ok, migrations ok, SHA `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. This is the previous release, not proof of a new hotfix or Produits_Ero login. Confirm app-specific GitGuardian, rollback and real tenant login before progressing to functional changes. Stripe Test Mode and object storage capacity still not certified. No payment, production, other-platform changes, or credential reset.

**Sector selection is a mandatory invariant:** the company sector selected at signup (persisted tenant profile, existing `company.industry`/authorized sector profile) must drive the available KPI vocabulary, events, chart types and geographic layers in Live, Historical and Global views. Do not expose unrelated sector indicators or a cross-industry dashboard. A company's source schema only determines whether a relevant metric is available; imports must not silently change its registered sector. Multiple sites/countries do not imply multiple sectors. If the stored sector is missing/unknown, show an honest generic source-derived view plus configuration guidance; never guess from a tenant name, city, or imported column. Preserve allowed modules, server-side RBAC/RLS, source and cache scoping. Synthetic datasets and acceptance tests must use isolated test tenants with their selected sector.

Acceptance after authentication is stable: reuse existing sector catalog, source registry, prepared dataset service/cache and global marker APIs; evaluate loading/freshness, quality numerator/denominator, dynamic column mapping and dedup, source/period filters, explicit consolidation, true stored geographic coordinates, distinct import vs actual event timestamps. Confirm 10 independent synthetic scenarios across the three modes; assert no irrelevant sector metrics, no invented locations, no duplicate revenue, no cross-tenant/cache leaks. UI fixes, shared-engine consolidation, map drill-down, real screenshots and remote E2E are NOT RUN in this pass. No claim of FULL GREEN.

Counter reconciliation: 73/88 is a prior board observation (15 not completed if denominator is unchanged), not a certified status. The repository's existing separate V3 matrix recorded G 27 PASS/1 FAIL/2 BLOCKED, I18N 15 PASS, M 69 PASS/2 FAIL/7 BLOCKED/2 NOT_RUN, on its documented historical SHA. Do not combine these overlapping matrices into the board or increment 73/88 without the exact 88 item IDs and evidence of completion. Commercial/Sandbox gates remain open; no board item closed in this pass.
