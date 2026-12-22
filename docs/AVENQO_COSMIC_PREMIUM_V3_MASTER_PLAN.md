# AVENQO Cosmic Premium V3 — master plan

Date: 2026-12-20  
Environment: Sandbox only. No Production, no push, no merge, no deploy.  
Working branch: `cursor/avenqo-cosmic-premium-v3-9d53`  
Base: `feat/pmc-global-compliance-001-avenqo` at `e5fdb2095f82f9962d862d9ed4787d2908474c36`  
Sandbox tip preserved: `integration/avenqo-sandbox-latest-20261113` at `2d476a07e62c9054d1b0e6e83a4b5bc5db94e2f7`  
Default `main` (`50f74479`) is not the Sandbox base and is not used.

This plan is written after the mandatory audit and before product changes.

## Hard stops

- No Production, FISQORA, JAVENO, PMC AI Engineering / JARVIS work.
- No Vercel billing, DNS, Stripe price/plan changes, secrets, or mock client figures.
- No push, merge, or deploy.
- Preserve the existing 3D globe, Cosmic Premium surfaces, Global V2 data modes, 44 languages, and PMC Global Compliance 001 (`docs/compliance/PMC_GLOBAL_COMPLIANCE_001_AVENQO_MISSION.md`, draft PR #250).
- Do not disable tests or security controls.
- Official catalog stays Base 29.99 CAD / 6,500 credits / 2 modules; Professional 49.99 CAD / 20,000 / 5 modules; Enterprise custom; 25,000 pack is an add-on.

## Audit snapshot (HEAD e5fdb209)

| Surface | Status | Evidence |
|---|---|---|
| 3D Earth globe | WORKING | `web/src/components/global-intelligence/earth-globe.tsx` |
| Tenant Global Data | PARTIAL | `/dashboard?mode=global`; one stored company city-center marker; API gated by CRM module + `crm:clients:read` |
| Super Admin Global Atlas | WORKING | Public/admin company metadata; no CRM addresses |
| Interactive street/world map | MISSING | No Leaflet/Mapbox/Google Maps; Nominatim city geocoding optional |
| World→address, clustering, heatmaps, auto-zoom, layers, map export | MISSING | |
| Official data-mode names FR/EN + 44 locales | WORKING | Données globales / temps réel / historiques |
| Intelligence d'entreprise | PARTIAL | FR catalog key exists; sidebar and EI heading stay English |
| Analyses prédictives / comparatives | PARTIAL capability, MISSING official space | Forecasts and period comparisons exist; official labels unused |
| 44 languages | WORKING | `shared/locales/canonical_locales.json` |
| Individual employee language | MISSING | Company `preferred_language` + browser only; language picker currently PATCHes company language |
| Occupation registry / org chart | PARTIAL | Invitation titles FR/EN; HR levels inferred |
| Onboarding and branding | WORKING | |
| Accounting live vs GL | PARTIAL | Live banner + ledger `is_balanced` |
| Trading | WORKING quotes, no real orders | By design |
| Tenant isolation / RLS / Super Admin zero private access | EXISTING in code and tests | Not re-certified on this SHA until tests run |
| Transversal spaces vs module quota | WORKING | Live/history/global/EI are not registry modules |
| Conflict | FLAGGED | Global Data UI is transversal, but marker API requires the CRM module |

Open PRs inspected: 65 open, including draft #250 (Compliance 001 plan only). Globe work is already merged into the Sandbox tip.

## Conflict decision

Global Data is a transversal data space. Requiring the CRM module to read the company site marker is inconsistent with that classification. This plan:

- Adds `/api/v1/global-intelligence` as a transversal tenant API (`data:read` or `live:read`).
- Keeps `/api/v1/crm/global-intelligence/markers` as the existing company-site contract so current isolation tests remain valid.
- Loads CRM client/prospect/appointment layers only when the CRM module is active and the caller has `crm:clients:read`.
- Does not change module-quota counters.

## Implementation order

1. Security and isolation for new Global Intelligence routes (tenant context, Super Admin deny, no GPS, no invented coordinates, export of authorized rows only).
2. Official naming in FR/EN and the 44 existing locales. Show predictive/comparative labels only on the existing forecast and comparison capabilities inside Enterprise Intelligence.
3. Preserve the 3D globe; add an interactive map with auto-fit, clustering, heatmap, layer filters, fullscreen, and authorized export. Plot only stored coordinates.
4. Individual employee language stored in existing `users.ui_preferences` (no destructive migration). Company language remains a company setting.
5. International occupation catalog (FR/EN plus locale fallback) used by invitations; honest hierarchy remains role-based until a reports-to model exists.
6. Document accounting live integrity and trading (no orders).
7. Certification G01–G30, M01–M80, I18N01–I15 with PASS/FAIL/BLOCKED/NOT_RUN only.
8. AVENQO S01–S30 matrix: inventory + local tests where the environment allows; infrastructure controls stay BLOCKED without provider access.

## Out of scope / residual

- Paid map tiles or subscriptions.
- Street geocoding of private addresses while `CITY_GEOCODING_ENABLED` is false.
- Real brokerage orders.
- Production certification, Sandbox deploy, PostgreSQL RLS re-proof on a remote Sandbox DB.
- PMC Global Compliance 001 C01–C10 implementation (preserve the plan; do not claim it executed).
- Declaring commercial readiness.
