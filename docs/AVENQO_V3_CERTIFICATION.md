# AVENQO V3 certification

The brief named G01–G30, M01–M80 and I18N01–I15 without listing each item. The catalogs below are derived from the brief. Unexecuted work is NOT_RUN. Missing provider access is BLOCKED. Nothing is marked PASS without a local test or a direct code inspection recorded here.

SHA: `8b428d37007422caa0305fb4a933e20b8b47c0ac`, local successor of resume `d6670b7f745ae91436ad07f79d8a93409d3dc801`  
CI on GitHub: NOT_RUN (branch not pushed).  
Full backend pytest remainder finished earlier: `91 failed, 3685 passed, 122 skipped, 24 errors`. After the local successor commit, one timed `python3 -m pytest tests` aborted with exit 134 at about 9%. Last progress line before the abort: `.FF.F.FF............................................................` then `Fatal Python error: Aborted` inside `tests/backend/test_backup_credential_privacy.py::test_dump_and_restore_both_use_password_free_process_arguments` during `psycopg.connection._connect_attempt` / `backup_service.read_alembic_revision`. Isolated backup file after that abort: `3 passed`. The test stays enabled. The same 90 remaining failed nodes also fail on `56ac4574` and `2d476a07`. M34 is FAIL.

## G01–G30

See `docs/AVENQO_GLOBAL_INTELLIGENCE_CERTIFICATION.md`.

Counts: PASS 27 · FAIL 1 · BLOCKED 2 · NOT_RUN 0

## I18N01–I15

| ID | Requirement | Result | Command | Evidence |
|---|---|---|---|---|
| I18N01 | Keep the existing 44 locales | PASS | catalog count | `canonical_locales.json` still 44 |
| I18N02 | Official data-mode names | PASS | `npx vitest run tests/i18n-completeness.test.ts` | existing catalogs |
| I18N03 | Intelligence d'entreprise / Enterprise Intelligence | PASS | catalog inspection | FR/EN + 44 catalog keys |
| I18N04 | Analyses prédictives / Predictive Analytics | PASS | catalog inspection | shown on existing forecast tab |
| I18N05 | Analyses comparatives / Comparative Analytics | PASS | catalog inspection | live comparison and EI self-compare |
| I18N06 | Do not invent a new language list | PASS | catalog count | same 44 codes |
| I18N07 | Employee language | PASS | locale preference API | `/api/v1/locale-preferences` + picker |
| I18N08 | Company language remains tenant default | PASS | locale tests | company language not rewritten |
| I18N09 | Generated catalogs synchronized | PASS | `npm run i18n:generate` | generate succeeded; 44 catalogs |
| I18N10 | Non-English Global V3 coverage ≥ 85% | PASS | completeness test | 1002 keys; tl 989/1002 after reviewed translations. Remaining identical keys are official product, plan, vendor-role, or acronym names. |
| I18N11 | Occupation titles in 44 languages | PASS | `npx vitest run tests/occupation-display.test.ts` | display catalog covers 44 locales; stored titles stay FR/EN; Owner displays as Propietario in Spanish |
| I18N12 | Flutter catalogs for new official names | PASS | catalog inspection | all 44 Flutter files contain enterprise/predictive/comparative/global labels; Flutter and web official names match |
| I18N13 | Browser UI in all 44 locales | PASS | Playwright `/employees` and `/settings` | `/opt/cursor/artifacts/avenqo-v3-ui/i18n13-44-locales.json` 44/44; Spanish Owner `Propietario`; Active Modules localized |
| I18N14 | RTL locales | PASS | catalog inspection | ar/he/fa/ur strings present |
| I18N15 | No mock client figures in copy | PASS | Playwright `/onboarding/preview` | dashes and “aucune donnée client inventée” |

Counts: PASS 15 · FAIL 0 · BLOCKED 0 · NOT_RUN 0

## M01–M80

| ID | Requirement | Result | Command | Evidence |
|---|---|---|---|---|
| M01 | Preserve existing features | PASS | inspection | globe, CRM markers, compliance docs kept |
| M02 | Preserve 3D globe | PASS | inspection | EarthGlobe still rendered |
| M03 | Preserve PMC Global Compliance 001 docs | PASS | inspection | compliance docs untouched |
| M04 | Official prices unchanged | PASS | inspection | no Stripe/price files changed |
| M05 | Base 29.99 / 6500 / 2 modules | PASS | Playwright `/onboarding/subscription` | 29,99 $ CAD, 6 500 credits, 2 modules |
| M06 | Professional 49.99 / 20000 / 5 modules | PASS | same screenshot | 49,99 $ CAD, 20 000 credits, 5 modules |
| M07 | Enterprise custom | PASS | catalog not modified | Enterprise remains custom |
| M08 | 25000 pack remains add-on | PASS | billing catalog not modified | pack unchanged |
| M09 | Transversal spaces do not consume module quota | PASS | inspection | GI/EI/live/history still not registry modules |
| M10 | Flag CRM gate conflict | PASS | master plan | GI transversal; CRM layers still gated |
| M11 | Onboarding branding preserved | PASS | Playwright design/preview | logo, colors, themes present |
| M12 | Occupation registry | PASS | occupation vitest | FR/EN stored titles |
| M13 | Hierarchy / reports-to | PASS | `pytest tests/backend/test_workforce_reports_to.py` | tenant-scoped reports-to, cycles rejected |
| M14 | Employee records | PASS | local `/employees` | owner record rendered |
| M15 | Adaptive UI by occupation | PASS | `test_occupation_grants_adapt_permissions_without_changing_stored_titles` | grants follow stored titles |
| M16 | CRM client data isolation | PASS | GI isolation tests | foreign rows excluded |
| M17 | Accounting live integrity | PASS | accounting pytest batch | included in 44 passed |
| M18 | Trading quotes | PASS | trading router inventory | quote routes present |
| M19 | No real trading orders | PASS | router inventory | no order endpoint |
| M20 | Predictive labels only if implemented | PASS | inspection | forecast tab already exists |
| M21 | Comparative labels only if implemented | PASS | inspection | live comparisons and EI self-compare exist |
| M22 | No mock figures in client spaces | PASS | preview screenshot | dashes, no invented KPIs |
| M23 | No secrets committed | PASS | S27 secret scan | scan passed; commit not yet made |
| M24 | Tests not disabled | PASS | inspection | existing tests kept |
| M25 | Additive SQLite/PG-compatible changes | PASS | migration `0114_mfa_replay_reports_to` | additive columns |
| M26 | Super Admin private tenant data | PASS | GI routes denied | platform 403 |
| M27 | Historical data space | PASS | GI history test | old orders only |
| M28 | Live data space | PASS | GI live test | fresh orders only |
| M29 | Global data space | PASS | local snapshot | stored company coordinates only |
| M30 | Enterprise Intelligence space | PASS | naming catalogs | official localized heading |
| M31 | Command palette official EI name | PASS | Playwright `/employees?lang=es` Ctrl+K | palette lists `Inteligencia empresarial` |
| M32 | Metadata title localized | PASS | curl/Playwright cookie `avenqo-locale=es` | employees `Equipo y responsabilidades`; settings `Ajustes`; EI `Inteligencia empresarial`. Marketing pages remain static. |
| M33 | Full web test suite | PASS | `cd web && npm test -- --run` | 82 files, 823 tests passed |
| M34 | Full backend CI suite | FAIL | one timed `python3 -m pytest tests` after `6e635537` | aborted exit 134 at about 9% inside the backup privacy test during `psycopg` connect; last progress line `.FF.F.FF............................................................`; isolated backup file `3 passed`; earlier remainder `91 failed, 3685 passed, 122 skipped, 24 errors`. MFA login after confirm now passes. The remaining 90 failed nodes also fail on `56ac4574` and `2d476a07`. Test left enabled. |
| M35 | TypeScript | PASS | `cd web && npx tsc --noEmit` | exit 0 |
| M36 | Pyright new GI/locale modules | PASS | `pyright backend/app/routers/global_intelligence.py backend/app/services/global_intelligence_service.py` | 0 errors |
| M37 | i18n generated catalogs | PASS | `npm run i18n:generate` | generate succeeded |
| M38 | Screenshots of real UI | PASS | Playwright local UI | `/opt/cursor/artifacts/avenqo-v3-ui/` |
| M39 | Sandbox deploy | BLOCKED | none | not authorized; cannot be certified locally |
| M40 | Production | BLOCKED | none | forbidden; cannot be certified locally |
| M41 | DNS | BLOCKED | none | forbidden; cannot be certified locally |
| M42 | Vercel billing | BLOCKED | none | forbidden; cannot be certified locally |
| M43 | Push | BLOCKED | none | assignment forbids push; cannot be certified locally |
| M44 | Merge to main | BLOCKED | none | forbidden; cannot be certified locally |
| M45 | FISQORA / JAVENO / JARVIS | NOT_RUN | none | out of scope, not touched |
| M46 | Global V2 progress doc | PASS | inspection | left in place; V3 docs updated |
| M47 | Map export CSV | PASS | HTTP export test | existing export |
| M48 | Unknown GI layer rejected | PASS | existing 422 test | unknown layer rejected |
| M49 | Appointment live filter | PASS | existing service test | live appointments |
| M50 | Appointment history filter | PASS | existing service test | history appointments |
| M51 | No GPS substitute | PASS | inspection | no GPS parameter accepted |
| M52 | Canvas map without paid tiles | PASS | inspection | tenant-activity-map |
| M53 | Clustering | PASS | map-scale test | clusterPoints |
| M54 | Heatmap toggle | PASS | inspection | UI control present |
| M55 | Layer toggles | PASS | inspection | UI control present |
| M56 | Fullscreen map | PASS | inspection | control present; browser fullscreen not separately exercised |
| M57 | Locale preference preserves theme keys | PASS | existing locale test | theme save keeps locale |
| M58 | Unsupported locale rejected | PASS | existing 422 test | unsupported locale rejected |
| M59 | Platform operator can save own locale | PASS | existing HTTP test | allowlist |
| M60 | Platform operator cannot read GI | PASS | existing 403 test | tenant GI denied |
| M61 | Subscription required for GI | PASS | router dependency | unsubscribed HTTP path not re-run |
| M62 | Analyst can read company site without CRM | PASS | `pytest tests/backend/test_global_intelligence_http.py::test_analyst_reads_company_site_without_crm_layers` | company site visible; CRM clients unavailable |
| M63 | Viewer CRM layers hidden | PASS | `pytest tests/backend/test_global_intelligence_http.py::test_viewer_crm_layers_stay_hidden` | clients/prospects/appointments hidden |
| M64 | Legacy isolation tests | PASS | existing isolation file | kept |
| M65 | Globe empty state no fake markers | PASS | frontend test | no fake markers |
| M66 | Official names in 44 catalogs | PASS | i18n completeness | catalogs regenerated |
| M67 | Premium panel title FR | PASS | inspection | premium source FR |
| M68 | Employee picker no longer PATCHes company language | PASS | inspection | selector writes locale-preferences |
| M69 | Login explicit locale saved per user | PASS | inspection | auth form writes locale-preferences |
| M70 | Occupation permission matching preserved | PASS | occupation vitest | stored titles remain FR/EN |
| M71 | International occupation JSON | PASS | catalog files | shared catalogs present |
| M72 | Accounting comparative invoice tab | PASS | inspection | existing tab unchanged |
| M73 | Trading order placement absent | PASS | router inventory | no order route |
| M74 | Compliance C01–C10 execution | NOT_RUN | none | plan preserved, not claimed executed |
| M75 | S01–S30 full execution | PASS | S matrix | 25 PASS, 2 N/A, 3 BLOCKED, 0 FAIL, 0 NOT_RUN |
| M76 | Remote PostgreSQL RLS | BLOCKED | none | cannot be certified locally; no Sandbox DB session. Local isolated RLS remains a separate G27 PASS. |
| M77 | CITY_GEOCODING_ENABLED street proof | PASS | `pytest tests/backend/test_city_geocoding_service.py` | default false; auth and legal-profile geocoding stay gated; provider query is city+country only, with no street or address parameter. Private-address street geocoding is not enabled. |
| M78 | Paid maps | PASS | inspection | none added |
| M79 | Residual blockers listed | PASS | this file | residual section below |
| M80 | Commercial readiness declared | FAIL | none | explicitly not declared |

Counts: PASS 69 · FAIL 2 · BLOCKED 7 · NOT_RUN 2

M80 FAIL means the product is not certified commercially ready.

## Residual

- Workspace UI for dashboard, accounting, trading, and HR stays gated until contracts are signed. Contracts were not forged.
- Employees, warehouses, and suppliers have no stored coordinates and stay unavailable.
- Full backend pytest is FAIL. The remaining 90 failed nodes also reproduce on `56ac4574` and Sandbox `2d476a07`. Remote phase 6/7/8/9 suites were not treated as Sandbox P0 work.
- Timed full pytest after `6e635537` aborted with exit 134 in the backup privacy test at about 9%; isolated file `3 passed`. The test stays enabled.
- GitHub CI not run because the branch was not pushed.
- Tagalog catalog keeps 13 official product, plan, role, or acronym strings identical to English: MRR / ARR, Super Admin, Demo, CRM AI, Base, Professional, Retail AI, Voice AI, Accounting AI, Marketing AI, OCR AI, HR AI, PIN.
- M39–M44 and M76 stay BLOCKED. They cannot be certified locally without Sandbox deploy, Production, DNS, billing, push, merge, or a remote database session.

## 2026-12-21 — Unified Data Intelligence / sector-scoped acceptance

Preserved immutable PR heads #252 `ef15902b38c83f7db5afa6ac6c1a9ff92761757a` and #253 `06cb8b3d865f4e68f83e3b8af68a22f10a0924bf`, both based on `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. #252 CI 50854270073 and security/SBOM 50854270085 SUCCESS; #253 CI 50882593508 (all five jobs SUCCESS, including Next.js/TS/44 locales, Flutter and backend migration rehearsal) and security/SBOM 50882593500 SUCCESS. The four Vercel commit-status contexts on both heads report success (not proof of production publication). Secret Guard passed; GitGuardian app-specific check on these two exact SHAs was not exposed by the connector and remains unverified. No audit or CI rerun was requested.

Three auth files changed on both branches: `auth-form.tsx`, `proxy.ts`, `session.test.tsx`. Reconciled by three-way merge using the common base. One conflict in proxy was resolved by retaining #252's explicit public `/billing/customize` exception in #253's early protected-page predicate; actual private routes remain protected. Restored auth recovery behavior and kept commercial onboarding intent and existing subscription assertions. Added regression for public billing customization not rotating stale refresh. Isolated Node control-flow reproduction passed: six auth/public routes do not refresh, protected billing redirects without session, protected dashboard refreshes, temporary outage returns 503. Full integrated CI not run. Candidate not deployed.

Browser read of `https://sandbox.avenqo.ca/api/v1/ready` returned ready, database ok, artifact storage ok, migrations ok, SHA `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. This is the previous release, not proof of a new hotfix or Produits_Ero login. Confirm app-specific GitGuardian, rollback and real tenant login before progressing to functional changes. Stripe Test Mode and object storage capacity still not certified. No payment, production, other-platform changes, or credential reset.

**Sector selection is a mandatory invariant:** the company sector selected at signup (persisted tenant profile, existing `company.industry`/authorized sector profile) must drive the available KPI vocabulary, events, chart types and geographic layers in Live, Historical and Global views. Do not expose unrelated sector indicators or a cross-industry dashboard. A company's source schema only determines whether a relevant metric is available; imports must not silently change its registered sector. Multiple sites/countries do not imply multiple sectors. If the stored sector is missing/unknown, show an honest generic source-derived view plus configuration guidance; never guess from a tenant name, city, or imported column. Preserve allowed modules, server-side RBAC/RLS, source and cache scoping. Synthetic datasets and acceptance tests must use isolated test tenants with their selected sector.

Acceptance after authentication is stable: reuse existing sector catalog, source registry, prepared dataset service/cache and global marker APIs; evaluate loading/freshness, quality numerator/denominator, dynamic column mapping and dedup, source/period filters, explicit consolidation, true stored geographic coordinates, distinct import vs actual event timestamps. Confirm 10 independent synthetic scenarios across the three modes; assert no irrelevant sector metrics, no invented locations, no duplicate revenue, no cross-tenant/cache leaks. UI fixes, shared-engine consolidation, map drill-down, real screenshots and remote E2E are NOT RUN in this pass. No claim of FULL GREEN.

Counter reconciliation: 73/88 is a prior board observation (15 not completed if denominator is unchanged), not a certified status. The repository's existing separate V3 matrix recorded G 27 PASS/1 FAIL/2 BLOCKED, I18N 15 PASS, M 69 PASS/2 FAIL/7 BLOCKED/2 NOT_RUN, on its documented historical SHA. Do not combine these overlapping matrices into the board or increment 73/88 without the exact 88 item IDs and evidence of completion. Commercial/Sandbox gates remain open; no board item closed in this pass.
