# AVENQO V3 certification

The brief named G01–G30, M01–M80 and I18N01–I15 without listing each item. The catalogs below are derived from the brief. Unexecuted work is NOT_RUN. Missing provider access is BLOCKED. Nothing is marked PASS without a local test or a direct code inspection recorded here.

CI on GitHub: NOT_RUN (branch not pushed).

## G01–G30

See `docs/AVENQO_GLOBAL_INTELLIGENCE_CERTIFICATION.md`.

## I18N01–I15

| ID | Requirement | Result | Evidence |
|---|---|---|---|
| I18N01 | Keep the existing 44 locales | PASS | `canonical_locales.json` unchanged count |
| I18N02 | Official data-mode names | PASS | existing catalogs + i18n completeness test |
| I18N03 | Intelligence d'entreprise / Enterprise Intelligence | PASS | FR/EN + 44 catalog keys |
| I18N04 | Analyses prédictives / Predictive Analytics | PASS | shown on existing forecast tab |
| I18N05 | Analyses comparatives / Comparative Analytics | PASS | shown on existing live comparison and EI self-compare |
| I18N06 | Do not invent a new language list | PASS | same 44 codes |
| I18N07 | Employee language | PASS | `/api/v1/locale-preferences` + picker |
| I18N08 | Company language remains tenant default | PASS | locale test does not rewrite company language |
| I18N09 | Generated catalogs synchronized | PASS | `i18n:generate` output matches source JSON |
| I18N10 | Non-English Global V3 coverage ≥ 85% | PASS | completeness test after adding translated keys |
| I18N11 | Occupation titles in 44 languages | FAIL | FR/EN stored titles; English fallback |
| I18N12 | Flutter catalogs for new official names | NOT_RUN | web catalogs updated; Flutter files not rewritten |
| I18N13 | Browser UI in all 44 locales | NOT_RUN | unit tests only |
| I18N14 | RTL locales | PASS | catalogs include ar/he/fa/ur strings |
| I18N15 | No mock client figures in copy | PASS | no demo numbers added to product data |

## M01–M80

| ID | Requirement | Result | Evidence |
|---|---|---|---|
| M01 | Preserve existing features | PASS | globe, CRM markers, compliance docs kept |
| M02 | Preserve 3D globe | PASS | EarthGlobe still rendered |
| M03 | Preserve PMC Global Compliance 001 docs | PASS | `docs/compliance/PMC_GLOBAL_COMPLIANCE_001_AVENQO_MISSION.md` untouched |
| M04 | Official prices unchanged | PASS | no Stripe/price files changed |
| M05 | Base 29.99 / 6500 / 2 modules | PASS | catalog not modified |
| M06 | Professional 49.99 / 20000 / 5 modules | PASS | catalog not modified |
| M07 | Enterprise custom | PASS | catalog not modified |
| M08 | 25000 pack remains add-on | PASS | billing catalog not modified |
| M09 | Transversal spaces do not consume module quota | PASS | GI/EI/live/history still not registry modules |
| M10 | Flag CRM gate conflict | PASS | master plan + permission matrix |
| M11 | Onboarding branding preserved | PASS | no branding rewrite |
| M12 | Occupation registry | PASS | FR/EN catalog documented |
| M13 | Hierarchy / reports-to | NOT_RUN | role-based only |
| M14 | Employee records | PASS | existing HR/employees surfaces unchanged |
| M15 | Adaptive UI by occupation | NOT_RUN | permission grants unchanged |
| M16 | CRM client data isolation | PASS | synthetic/foreign rows excluded |
| M17 | Accounting live integrity | NOT_RUN | existing `is_balanced` documented only |
| M18 | Trading quotes | PASS | existing quote routes; no order route added |
| M19 | No real trading orders | PASS | no order endpoint added |
| M20 | Predictive labels only if implemented | PASS | forecast tab already exists |
| M21 | Comparative labels only if implemented | PASS | live comparisons and EI self-compare exist |
| M22 | No mock figures in client spaces | PASS | GI empty state shows zero, not demo markers |
| M23 | No secrets committed | PASS | no secret files added |
| M24 | Tests not disabled | PASS | existing tests kept; new tests added |
| M25 | Additive SQLite/PG-compatible changes | PASS | no new migration |
| M26 | Super Admin private tenant data | PASS | GI routes denied |
| M27 | Historical data space | PASS | existing mode preserved |
| M28 | Live data space | PASS | existing mode preserved |
| M29 | Global data space | PASS | renamed UI already official; map added |
| M30 | Enterprise Intelligence space | PASS | official localized heading |
| M31 | Command palette official EI name | NOT_RUN | palette does not hardcode the English EI label |
| M32 | Metadata title localized | NOT_RUN | Next metadata remains English |
| M33 | Full web test suite | PASS | `npm test -- --run`: 81 files, 822 tests |
| M34 | Full backend CI suite | NOT_RUN | targeted pytest only |
| M35 | TypeScript | PASS | `npx tsc --noEmit` |
| M36 | Pyright new GI/locale modules | PASS | 0 errors on touched backend modules |
| M37 | i18n generated catalogs | PASS | generate succeeded |
| M38 | Screenshots of real UI | NOT_RUN | browser capture not run |
| M39 | Sandbox deploy | BLOCKED | not authorized |
| M40 | Production | BLOCKED | forbidden |
| M41 | DNS | BLOCKED | forbidden |
| M42 | Vercel billing | BLOCKED | forbidden |
| M43 | Push | BLOCKED | assignment forbids push |
| M44 | Merge to main | BLOCKED | forbidden |
| M45 | FISQORA / JAVENO / JARVIS | NOT_RUN | out of scope, not touched |
| M46 | Global V2 progress doc | PASS | left in place; V3 docs added |
| M47 | Map export CSV | PASS | HTTP export test |
| M48 | Unknown GI layer rejected | PASS | 422 test |
| M49 | Appointment live filter | PASS | service test |
| M50 | Appointment history filter | PASS | service test |
| M51 | No GPS substitute | PASS | no GPS parameter accepted |
| M52 | Canvas map without paid tiles | PASS | tenant-activity-map |
| M53 | Clustering | PASS | map-scale test |
| M54 | Heatmap toggle | PASS | UI control present |
| M55 | Layer toggles | PASS | UI control present |
| M56 | Fullscreen map | PASS | control present; browser fullscreen NOT_RUN |
| M57 | Locale preference preserves theme keys | PASS | theme save keeps locale |
| M58 | Unsupported locale rejected | PASS | 422 |
| M59 | Platform operator can save own locale | PASS | allowlist + HTTP test |
| M60 | Platform operator cannot read GI | PASS | 403 |
| M61 | Subscription required for GI | PASS | router dependency; unsubscribed path NOT_RUN |
| M62 | Analyst can read company site without CRM | NOT_RUN | permission coded; role HTTP test not added |
| M63 | Viewer CRM layers hidden | NOT_RUN | service flag covered; viewer login not added |
| M64 | Legacy isolation tests | PASS |  existing file still green |
| M65 | Globe empty state no fake markers | PASS | frontend test |
| M66 | Official names in 44 catalogs | PASS | i18n completeness |
| M67 | Premium panel title FR | PASS | premium source FR updated |
| M68 | Employee picker no longer PATCHes company language | PASS | selector writes locale-preferences |
| M69 | Login explicit locale saved per user | PASS | auth form writes locale-preferences |
| M70 | Occupation permission matching preserved | PASS | stored titles remain FR/EN |
| M71 | International occupation JSON | PASS | shared catalog added |
| M72 | Accounting comparative invoice tab | PASS | existing tab unchanged |
| M73 | Trading order placement absent | PASS | router inventory |
| M74 | Compliance C01–C10 execution | NOT_RUN | plan preserved, not claimed executed |
| M75 | S01–S30 full execution | NOT_RUN | matrix written; most controls not re-run |
| M76 | Remote PostgreSQL RLS | BLOCKED | no Sandbox DB session |
| M77 | CITY_GEOCODING_ENABLED street proof | BLOCKED | default false |
| M78 | Paid maps | PASS | none added |
| M79 | Residual blockers listed | PASS | this file and progress docs |
| M80 | Commercial readiness declared | FAIL | explicitly not declared |

M80 FAIL means the product is not certified commercially ready.
