# Super Admin statistics — Sandbox handoff (for the operator with Railway/Render access)

Scope: AVENQO **Sandbox only**. Nothing here touches Production, Stripe subscriptions or prices.
Everything below is read-only except the two explicit, audited actions in step 5 and step 7.

## What the PR changes

- `GET /api/v1/platform/overview` now returns a `statistics` section (`platform_statistics_v2`) with three
  explicitly labelled views: `commercial`, `test`, `consolidated`.
- Revenue rule (unchanged, now documented in the payload): `classification = commercial AND stripe_livemode = true`.
  Stripe test-mode money, unknown-mode money, and Live money of test/demo/to_verify companies are always
  reported **outside** revenue (`stripe_test_mode`, `unknown_mode`, `cashed_live_non_commercial`).
- MRR/ARR come from the latest real Live paid invoice (net of tax) of active commercial companies. Never from the catalog.
- Each company carries `diagnostics` codes that explain every zero / unavailable value
  (e.g. `unclassified_excluded_from_commercial`, `active_without_live_cash`, `ai_balance_stale_period`).
- `GET /api/v1/platform/reports/export?view=<commercial|test|consolidated>&kind=<summary|monthly|companies>` (CSV).
- `POST /api/v1/platform/infrastructure-costs` (role `PLATFORM_FINANCE` or `PLATFORM_SUPER_ADMIN`; append-only).
- Migration `0106_platform_statistics_provenance` (additive): new table `platform_infrastructure_costs`
  and a `GRANT SELECT (period_start, period_end, tax_total, plan_code) ON billing_invoices TO avenqo_platform`.
  Until it is applied the API still answers; `infrastructure_costs.status` is `not_granted` and MRR falls back to the
  documented monthly assumption or is excluded as `billing_interval_unresolved`.

## Steps

1. **Deploy/migrate the Sandbox** with this branch (Alembic head must be `0106_platform_statistics_provenance`).
   Verify: `SELECT version_num FROM alembic_version;`
2. **Verify the grants** (read-only), connected as an admin role:
   ```sql
   SELECT has_column_privilege('avenqo_platform','billing_invoices','tax_total','SELECT');
   SELECT has_table_privilege('avenqo_platform','platform_infrastructure_costs','SELECT');
   ```
   Both must be `t`.
3. **Run the read-only audit** against the Sandbox DB only (no secret is printed):
   ```bash
   AVENQO_AUDIT_TARGET=sandbox AVENQO_AUDIT_DATABASE_URL="$SANDBOX_DATABASE_URL" \
     python scripts/sandbox_platform_stats_audit.py --name Ero --name Arcocim
   ```
   For each company read `classification`, `payment_profile` (`live` / `test_mode` / `unknown` paid-document counts),
   `ai_credits_current_period` vs `ai_credits_last_recorded_earlier_period`, and `diagnostics`.
4. **Interpret Produits Ero and Arcocim** (do not infer from names):
   - `unclassified_excluded_from_commercial` → classification is `to_verify`; its money is not counted as revenue.
   - `stripe_test_mode_payments` / `no_live_cashed_payment` → payments were Stripe test mode; not revenue.
   - `active_without_live_cash` → subscription active in the DB but no Live payment was cashed (free/trial/test plan).
   - `ai_balance_stale_period` → the balance row belongs to an earlier month; the old counter is shown separately,
     never as this month's usage.
   - `ai_balance_missing` → no balance row at all (unknown, not zero).
5. **Classify explicitly** (the only write; audited; owner decision): `PATCH /api/v1/platform/companies/{id}/classification`
   with `{"classification": "commercial" | "test" | "demo" | "to_verify"}` as a platform super admin.
   Only the owner decides whether Produits Ero / Arcocim are commercial or test.
6. **Check the API** as the Sandbox super admin:
   - `GET /api/v1/platform/overview` → `statistics.views.*.money`, `statistics.recurring`, `statistics.historical_revenue`.
   - `GET /api/v1/platform/reports/export?view=consolidated&kind=companies` → CSV; confirm no customer, document or
     transaction identifier appears.
7. **Optional, Finance role**: record real hosting invoices through `POST /api/v1/platform/infrastructure-costs`
   `{"period":"2026-12","provider":"Railway","category":"API","currency":"CAD","amount_minor":1234,"note":null}`.
   A correction is a new entry for the same period/provider/category; the latest entry wins. Until entries exist the
   UI says "unavailable" — it never estimates a cost.

## Acceptance checks

- Commercial view revenue equals the sum of Live paid invoices + Live credit packs (net of refunds) of
  `commercial` companies only.
- Test view shows `Aucun montant de cette vue n’est un revenu commercial` and an empty revenue KPI.
- `statistics.recurring.mrr` is empty (not zero from the catalog) when no active commercial company has a Live invoice.
- No response contains `company_id`-scoped private data: only SaaS metadata is exposed (enforced by
  `tests/security/test_platform_statistics.py` and the PostgreSQL role tests).
