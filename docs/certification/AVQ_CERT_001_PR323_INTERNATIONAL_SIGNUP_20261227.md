# AVQ-CERT-001 — PR #323 international signup corrective candidate

Date: 2026-12-27. Sandbox candidate only. No merge/deploy, Stripe LIVE, payment, or security bypass.

Baseline: PR #323 head 0ee131395d0c20c76f2701600bd4fbd2cb58a7db. Baseline run 52170995783: 4 jobs passed, backend cancelled; not certified. New commits are in the same isolated branch.

## Evidence and scope

| ID | Status | Evidence |
| --- | --- | --- |
| SIGN-01 | PASS (local static catalog only) | Generator --check passed; 54 stable AVENQO sector IDs, 155 subsectors, 44 locale keys; all unique, old ecommerce mapping preserved; shared, Web and Dart copies generated together. |
| SIGN-02 | PASS (local pure validation only) | Unicode custom activity names accepted, placeholders rejected, incompatible subsector rejected. |
| SIGN-03 | NOT_RUN (E2E) | Web signup, Web company page and Flutter allow empty subsector; explicit clearing and reload regression tests added. |
| SIGN-04 | NOT_RUN (E2E) | Custom sector name and private business description persisted via existing company record; no new competing engine introduced. |
| SIGN-05 | NOT_RUN (integration) | Existing sector-engine recommendation endpoint, owner approval, tenant-scoped fingerprint reuse, PostgreSQL company row lock, regression for reuse and cross-tenant separation. No paid model call performed. |
| SIGN-06 | NOT_RUN | Post-registration progress displays 2/9 to 9/9, account as completed step; the original signup still gathers account and company together and Flutter still has its legacy registration wizard. True nine-screen parity and authenticated video are outstanding. |
| SIGN-07 | BLOCKED | Existing card-first feature flag stays off. Prior Stripe Test candidate creates a trial subscription; positive continuation confirmation before renewal, no-renewal default, payment method removal, and full tax/price/reminder verification are still required. No commercial promotion. |
| SIGN-08 | BLOCKED | Remove blanket 18+ copy only after applicable jurisdiction/capacity and provider-policy review. No legal determination made. |
| SIGN-09 | NOT_RUN | New labels FR/EN with explicit English fallback elsewhere; 44 real translations, RTL, responsive, authenticated browser captures and video are outstanding. |
| SIGN-10 | NOT_RUN | Sector-level adaptation across all modules, live provider proof, role-based access E2E, and complete Sandbox acceptance. |
| SIGN-11 | NOT_RUN | CI on current candidate, not on older superseded SHA. |
| SIGN-12 | BLOCKED | CrowdStrike actual scanner requires configured license; native security and SBOM are separate controls. |

Local Python compileall and generator --check succeeded; SQLAlchemy, Flutter and TypeScript toolchain not available locally, integration tests only staged for GitHub CI. Candidate code SHA before CI wiring: 7c7c77f02df31de44e443f1f08d610d0113c553a. CI wiring: a6480b4fb0cbafe6d3f042a0ef971f3e58a5b09d.

Sources for coverage inspiration (not an official one-to-one concordance):
- Statistics Canada NAICS 2022: https://www23.statcan.gc.ca/imdb/p3VD.pl?Function=getVD&TVD=1369825
- UN ISIC: https://unstats.un.org/unsd/econstats/classifications/classifications
- Eurostat NACE: https://ec.europa.eu/eurostat/web/nace/guidance

The existing worldwide catalog and AI workspace recommendation services remain authoritative for official activity codes. The additional AVENQO codes are product categories, not official classification identifiers. No change to existing subscription prices, tenant records or remote infrastructure.

Verdict: Sandbox candidate remains draft/NO-GO for promotion. Production NO-GO.
