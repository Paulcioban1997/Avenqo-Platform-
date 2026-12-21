# AVQ-CERT-001 — BILLING / LOYALTY incremental evidence (2026-12-21)

Scope AVENQO Sandbox / Stripe Test Mode only. NOT FULL GREEN. No LIVE, payment, merge or deployment authorized in this increment. No real customer data, no new actual loyalty award, no infrastructure payment.

## Version boundaries

- Commercial PR #252 inspected HEAD `ef15902b38c83f7db5afa6ac6c1a9ff92761757a`; conflicting, not merged. Preserve work.
- Unified candidate parent `0c4f270f7e66f0328a3f144ab5c1afc22136528f`; incremental UI and pure loyalty code `4c594e6fe9d1470616e38e581fb43eda39750d00` on `fix/sandbox-cosmic-v3-unified-20261221`. Not deployed. Local isolated Node/unittest evidence is for identical changed source bytes committed in that SHA; full test suite not run on it.
- #253 auth remains in Sandbox `890f4a80c7a1fcd3b7545c63271581e1653d5127`; verified prior deploy, real Produits_Ero login not yet proven.
- #254 Cron is separately `f545ac1834488d571ddc272b41eb75f1e4aa0bdf`, [PR](https://github.com/Paulcioban1997/Avenqo-Platform-/pull/254), [CI](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/50897710426), [Security/SBOM](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/50897710290). No merge. Real GitHub check-runs endpoint: GitGuardian SUCCESS, 2 commits scanned without secrets, check 157109934421. Native security and SBOM passed. Falcon check is green only as a report; actual paid scan BLOCKED, FALCON_CLIENT_ID, FALCON_CLIENT_SECRET, FALCON_CID absent; no payment and no bypass. Cron images, Flutter, web, secret guard and fast Backend gate passed; Backend overall IN_PROGRESS when recorded. All other checks must be evaluated on exact HEAD before any separate merge permission. Prior recovered deployment Railway 62323e66-4a84-4f74-9098-607a7f3e642c on 890f4a80 was HTTP 200 status=ok claimed=0. Current readiness/retry validation: the actual local Python -S process crossed test HTTP502 then DB-not-ready then ready, 1 authenticated POST, exit code 0. Full PostgreSQL flows and real deployed new SHA remain required. See PR #254 `docs/certification/AVQ_CERT_001_CONNECTOR_AI_CRON.md`.

## Real provider evidence (no app SHA)

Stripe connected account `acct_1Tg86nK4vojCzpX2` (Bac à sable de PMC Solutions AI, livemode=false). Read back through Stripe API, no real payment. External provider objects are not Git commits; the code SHA reviewed against them is `4c594e6fe9d1470616e38e581fb43eda39750d00`, not a claim of deployed integration.

| Plan | Interval | CAD cents | Price ID | tax_behavior |
|---|---|---:|---|---|
| Base | month | 3999 | price_1UpDc8K4vojCzpX2HbK9WdSl | exclusive |
| Base | year | 39999 | price_1UpDc9K4vojCzpX2eJgrRPAl | exclusive |
| Professional | month | 8999 | price_1UpA5KK4vojCzpX2vgf2AkuI | exclusive |
| Professional | year | 89999 | price_1UpA5PK4vojCzpX2wLemqAXA | exclusive |
| Enterprise | contract | from 24999/mo; 249999/yr | no automatic charge | contract |

Base product prod_VqvSVMGRD7oUeF and Professional product prod_VBg0K5VB6iKSeG are test products with approved web B2B SaaS tax code txcd_10103001. Reused both Pro prices; created only missing Base product and prices. Old recurring CAD and USD prices retained active: price_1UP2tLK4vojCzpX2AgWJZuLs (2999 CAD), price_1UP7KuK4vojCzpX2O5BiSPw0 (4999 CAD), price_1UBIdwK4vojCzpX2Rmt1o8Tk (2800 USD), price_1UBIeTK4vojCzpX2hr7TBD2e (4900 USD). No subscription was updated.

Real Stripe Tax TEST calculation `taxcalc_1UpDchK4vojCzpX282a94uSP`: 3999 cents subtotal + 200 GST + 399 QST = 4598 CAD cents. Canada and Québec test registrations present. Other countries/registrations, B2B tax ID validation and exemptions not certified; Stripe Tax only collects where appropriately registered/configured. LIVE tax obligations must be confirmed by PMC and its tax advisers before real billing. Provider-only session (ID suffix 5H7nRe), test, opened/unpaid, mode subscription, trial 7 days, automatic_tax and tax ID collection enabled, no customer or subscription, correct line-item price. No charge, no tenant activation. Not an integrated checkout test.

Webhook test endpoint `we_1UY7jrK4vojCzpX24iXONLsw`, enabled, AVENQO Railway Sandbox API. Events verified: checkout.session.completed, customer.subscription.created/updated/deleted, invoice.payment_succeeded/failed, charge.refunded. Candidate additional async/expired event support needs coordinated endpoint event validation; do not generate production events or deliver synthetic events to real tenant.

## Railway Sandbox configuration (no deploy)

Project 062bbe91-68e7-4e79-8de7-cffeb8a5f5cd / environment e5adc24d-23b9-4275-84de-91a7801649b8 / backend 24a2afc3-36f8-46d0-b79d-b323755a83f3. Set and read back STRIPE_PRICE_BASE_ANNUAL, STRIPE_PRICE_PROFESSIONAL_ANNUAL, STRIPE_LEGACY_PLAN_PRICES (four old price IDs mapped to base/pro). skipDeploys=true; deployment remained 215bdda7-f8fb-471b-b81d-9b87246e3811. STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET names already present, actual values masked; ownership/validity unproved. Obtain/rotate **only if required** on Stripe Sandbox dashboard's API keys page and webhook endpoint Signing Secret; place into Railway Sandbox backend secret manager, never chat/logs/repository. No Stripe private keys belong in Render/Vercel frontend. Pending coordinated release STRIPE_PRICES_BY_CURRENCY CAD monthly mappings (above) and STRIPE_AUTOMATIC_TAX_ENABLED=true; do not set/activate against old deployed pricing code. Recheck all mappings and legacy subscription routing before deploy; no price ID guessed.

## BILL matrix

PASS rows 01–03 refer strictly to the real provider-catalog controls; integrated application certification remains blocked. 3/20 provider controls passed, 2 fail, 9 blocked, 6 not run as recorded below (derive counts from rows rather than inflate global counter). All rows refer to reviewed code SHA `4c594e6fe9d1470616e38e581fb43eda39750d00` unless external provider evidence only (provider has no SHA). No claim of complete 20/20.

| ID | Result | SHA reviewed / tested | Evidence and remaining gate |
|---|---|---|---|
| BILL-01 | PASS | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Provider Stripe Test only: four active CAD Price objects; both products SaaS tax code txcd_10103001; no second Enterprise fixed price. App binding not certified. |
| BILL-02 | PASS | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Provider read-back exact 3999/8999 cents CAD month, Enterprise display contract from 24999 only. |
| BILL-03 | PASS | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Provider read-back exact 39999/89999 cents CAD year, Enterprise display contract starting 249999; annual env IDs configured without deploy. |
| BILL-04 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Provider session accepted subscription trial_period_days=7. No subscription or app trial/expiration tested. |
| BILL-05 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | A hosted TEST Checkout session with Base monthly and automatic_tax/tax IDs was created and line items retrieved. It is open/unpaid with no customer/subscription. No AVENQO onboarding Checkout or payment completed. |
| BILL-06 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Existing test webhook enabled and billing webhook/signing-secret variable name present. No signed delivery, replay, validation of current key ownership, or endpoint matrix test on candidate. |
| BILL-07 | FAIL | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Reviewed candidate payments/plans.py sets Professional exact_modules_count=5; module_entitlement_service.py adds paid/additional module slots to max. User requires Base 2 and Professional <=5. Resolve for new subscriptions without revoking acquired rights; no new entitlements activated. |
| BILL-08 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Approved candidate 6500/20000 per month; no verified trial→active grant, renewal, or duplicate prevention E2E. |
| BILL-09 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | No actual test subscription change exercised. |
| BILL-10 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | No actual test subscription cancellation exercised. |
| BILL-11 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | No simulated AVENQO failed-payment event exercised. |
| BILL-12 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | No billing-specific actual tenant isolation E2E on candidate; prior RLS evidence preserved. |
| BILL-13 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Four old CAD/USD Price objects still unchanged and active; no existing subscription mutated. Legacy ID map set on Sandbox backend without redeploy. Actual subscription renewal preservation not tested. |
| BILL-14 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Super Admin revenue and entitlement reconciliation not exercised. |
| BILL-15 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Reviewed approved monthly/yearly PNG mockups; candidate landing monthly/yearly CAD selector, price cards, comparator, quote route, theme-scoped CSS. No actual browser screenshot/render/build at new candidate. |
| BILL-16 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | CSS responsive implementation only; no real viewport/Playwright certification. |
| BILL-17 | FAIL | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Node 24 isolated test formatted all 6 CAD amounts across 44 canonical locales (264 checks); pricing-page copy still French/English with fallback, translated landing texts need consistency review. Full 44 language UI not certified. |
| BILL-18 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Existing approved packs untouched; additional module option conflicts with latest hard limits; no purchase/entitlement certification. Do not enable further options. |
| BILL-19 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Integrated candidate not deployed; onboarding/verification/contract/activation not exercised. |
| BILL-20 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | New cron CI and security evidence is separate from commercial candidate. No full commercial candidate build/tests/SBOM/GitGuardian; no new merge/deploy. |

## LOYALTY matrix

No reward grants, no credits, no direct notification, no discount. Separate program scope by design. Candidate policy is pure and NOT a security boundary or transactional ledger: future server context must be verified, RLS and granular RBAC enforced, uniqueness transactional, regulatory restrictions tested, approval evidence persisted. No grant or subscription billing mutation accessible through this code.

| ID | Result | SHA reviewed / tested | Evidence and remaining gate |
|---|---|---|---|
| LOY-01 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Pure customer proposal with explicit rule/source/sector review; no DB or tenant module activation. |
| LOY-02 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Subscriber review-only proposal, zero points and no grant; Platform Admin UI/RBAC not connected. |
| LOY-03 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Pure cross-domain/cross-company negative tests passed; actual RLS, API RBAC and multi-tenant persistence untested. |
| LOY-04 | BLOCKED | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Stable idempotency proposal key across updates tested; durable UNIQUE transaction, refund/reconciliation and concurrency not implemented. |
| LOY-05 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Coupon/VIP/tier, expiration, referral, reward history and analytics not integrated. |
| LOY-06 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | CRM/Retail/Shopify/WooCommerce/appointments and three Intelligence spaces not wired. |
| LOY-07 | NOT_RUN | 4c594e6fe9d1470616e38e581fb43eda39750d00 | 44 locales, regulatory/sector restrictions and data privacy certification pending. |
| LOY-08 | PASS | 4c594e6fe9d1470616e38e581fb43eda39750d00 | Pure-policy scope ONLY: reviewed and tested no-grant/no financial benefit, no Stripe/credit service or writes. 8 focused unittest cases. No financial advantage activated. |

Local actual tests: `python -m unittest discover -s tests/backend -p test_loyalty_policy.py -v` (8 PASS), Node 24 strip-types tested exact `commercial-preview.ts` and generated canonical locales (9 arithmetic assertions plus 264 nonempty formatting checks). Candidate Vitest assertions added but full Vitest/Next.js/TypeScript/Flutter/browser not run in this VM. Existing CI #254 is not evidence for these new code files.

## Next gates

1. Wait for #254 Backend; verify exact HEAD and all statuses, confirm owner-approved merge only into Sandbox. Verify controlled Cron execution with zero unauthorized operations, actual Railway logs, no duplicates, real exit code when exposed. Do not make a cron service persistent.
2. Reconcile #252 and unified candidate with #253/#254; no changes lost. Resolve paid-module conflict without altering existing contracts; confirm selection limits server-side. Candidate global/sector/role integration and Produits_Ero login separately.
3. Run CI on reconciled commercial candidate and Sandbox E2E onboarding (isolated synthetic tenants), signed webhook replay, test card and test-clock renewal/failed payments/cancellation, module and credit grants, tax ID/exemptions, Super Admin; compare actual browser images and all locale/theme/viewport states.
4. Keep 250 MiB maximum file size. Do not activate 10/50 GiB targets until object store validation. Complete separate loyalty tables/migrations RLS, events, approval, ledger, API/UI and regression before exposing any new module. No financial privileges without Paul's explicit approval.
5. Preserve existing counts and statuses until evidence; no production. No Vercel payment.


## Subsequent real Railway observation — INFRA / CONN

Explicit Sandbox read: deployment `62323e66-4a84-4f74-9098-607a7f3e642c` on `890f4a80c7a1fcd3b7545c63271581e1653d5127` remained SUCCESS at 21:10:54 UTC. Query `logs{deployment=62323e66-4a84-4f74-9098-607a7f3e642c}` over 2026-12-21T20:30:00.000Z–2026-12-21T21:13:38.705Z returned 27 log rows, including 9 distinct successful cron results. Scoped `level=error` returned 0 rows through 2026-12-21T21:13:41.895Z. No new redeploy or manually triggered external action.
```
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T20:32:24Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=1820 target_path=/internal/connector-ai/evaluate api_status=ok
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T20:35:23Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=859 target_path=/internal/connector-ai/evaluate api_status=ok
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T20:40:51Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=973 target_path=/internal/connector-ai/evaluate api_status=ok
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T20:45:47Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=638 target_path=/internal/connector-ai/evaluate api_status=ok
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T20:50:02Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=954 target_path=/internal/connector-ai/evaluate api_status=ok
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T20:55:28Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=900 target_path=/internal/connector-ai/evaluate api_status=ok
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T21:00:21Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=873 target_path=/internal/connector-ai/evaluate api_status=ok
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T21:05:59Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=942 target_path=/internal/connector-ai/evaluate api_status=ok
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T21:10:52Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=789 target_path=/internal/connector-ai/evaluate api_status=ok
```
Each observed event: HTTP 200, one attempt, claimed=0. This is strong evidence of normal operational recovery on **old deployed SHA**, no duplicate observed timestamps in these rows. It is not a concurrency stress test, actual external sync certification, numerical exit-code telemetry, or a deploy of #254. INFRA/CONN prior recovery PASS scope updated; candidate live proof still BLOCKED pending merge authorization and mandatory CI.


## Subsequent fix — per-product Stripe Tax classification

Candidate commit `6f53fc9750a19cec0b7925b35aee3b429b013f23` fixes a blocking guard discovered while comparing actual Stripe Test setup to `backend/app/services/stripe_gateway.py`. The Stripe account default tax_code is unset, but both AVENQO subscription products have the founder-approved SaaS code txcd_10103001. Do not change the default of the shared PMC account and affect other platforms. Subscription Checkout now verifies the actual Stripe Price product, requires exactly the approved SaaS classification, explicitly exclusive price behavior, active Stripe Tax configuration and registration, exclusive account default behavior, required billing address, automatic tax, tax ID collection. The existing fail-closed default guard for non-subscription credit packs remains unchanged; those need separate tax/Checkout proof. No provider mutations, payments or deploy in this commit. Tested seven positive/negative unittest cases with the StripeClient boundary mocked (Stripe SDK absent in local VM; lightweight import stub only); actual SDK and integration CI still required. BILL-05 and BILL-06 stay BLOCKED; no false upgrade. This commit descends from reviewed UI and loyalty SHA so those previous test files remain unchanged.

## 2026-12-21 — authorized Sandbox convergence and provider test

- PR #254 exact tested HEAD `f545ac1834488d571ddc272b41eb75f1e4aa0bdf`, CI run 50897710426 (backend job 157109946655), security/SBOM run 50897710290, all ten GitHub checks SUCCESS. GitGuardian no secret detected. Falcon actual scan BLOCKED, missing license/credentials; no purchase or bypass.
- Following Paul's explicit conditional authorization, #254 merged only into `integration/avenqo-sandbox-latest-20261113`, merge `fcf547c15ab6cbf7ab4c6bf6748233cf4cd5eb41`, tree `0013fac3acf19190cf2490b4e2b1bb66700e52ec` identical to CI-tested tree. Railway autonomous deploy (no manual duplicate): connector Cron `759da08d-61b6-4c80-9508-d52cabfa0a47`, commerce reconciliation `616e8fce-5bb7-4ba1-b0e3-306ffb3ad361`, backend `f46338e1-7f01-47d8-ae0c-d8088f7439d2` all SUCCESS, all exact merge SHA. Render web remains live on #253 merge `890f4a80c7a1fcd3b7545c63271581e1653d5127` deployment `dep-dckoluq9lscs73f69nmg`; no frontend changes in #254.
- Real scheduled execution, Railway Sandbox 21:30:07 UTC:
  `AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T21:30:07Z build=fcf547c1 claimed=0 http_status=200 attempts=1 duration_ms=2324 target_path=/internal/connector-ai/evaluate api_status=ok`.
  Scoped Railway error query returned zero rows. INFRA/CONN runtime readiness PASS for this actual scheduled execution; numerical process exit telemetry not available (local exit tests distinct), external connector work and runtime simultaneous runs not certified. No forced external calls.
- Stripe Test only, synthetic customer `cus_VqvyoZw3KR7hiD` not assigned to any Avenqo company, subscription `sub_1UpE6HK4vojCzpX2aryC4pCJ`: Base CAD 39.99 monthly trialing, automatic tax true, trial start 1797888393/end 1798493193 (exactly 7 days). Same item `si_VqvyPJVAx09ILi` upgraded to Professional monthly CAD 89.99, then Professional yearly CAD 899.99, no proration, trial end preserved. Explicit cancellation of this test subscription only, provider returned canceled at 1797888424. No real charge. BILL-04/09/10 provider subchecks evidenced, app end-to-end status not promoted; no customer or tenant business data mutated.
- Commercial candidate: disallow newly purchased/increased extra_module, retain paid extras and legacy prices; enforce 2/5 caps on new onboarding and checkout, allow fewer, prompt upgrades, do not apply unverified Stripe updates. Existing-only add-on reduction and validated subscription core-item changes; preserve billing interval unless explicitly changed. Four actual standalone module policy tests PASS (no mocks for plans/addons); Python compileall PASS, full app integration and new candidate CI pending. Enterprise contract-specific module ceiling still requires a persistent signed contract entitlement model; not certified. 44-language business copy, full browser E2E, renewal/failure webhooks, LOYALTY ledger and all permissions still not certified.
- GO for tested #254 Sandbox recovery scope only. NO-GO for complete commercial activation and Production until all mandatory checks, LIVE configuration, rollback and backup are verified. No LIVE changes or infrastructure payment.

## Subsequent live browser, security and invoice evidence

- `2026-12-21 21:36:14 UTC`: public `sandbox.avenqo.ca` landing and login loaded, browser submitted securely provided credentials; frontend `POST /api/auth/login` HTTP 401 and matching Railway backend `POST /api/v1/auth/login` 401. User-facing “Adresse e-mail ou mot de passe incorrect.” Auth service intentionally returns the same response for unknown/inactive account or failed password verification; no evidence identifying which condition. No credentials printed, account reset, or security bypass. AUTH successful Produits_Ero sign-in remains FAIL for the observed attempt / BLOCKED for further authenticated checks until valid credentials are confirmed. Current public pricing remains historical 29.99/49.99; new candidate not deployed.
- Real Stripe Test invoices limited to synthetic test subscription: `in_1UpE6HK4vojCzpX2k2MB9Z8e`, `in_1UpE6VK4vojCzpX2NDEssbm4`, `in_1UpE6bK4vojCzpX2yctnYU9B`: all CAD, livemode=false, amount_paid=0, amount_due=0. No real payment.
- Candidate `df9d13c910e0c73896e8fee944186c421351d788` PR #255 draft, mergeable, CI 50904567838 running (Flutter, frontend Next, cron images, secret guard SUCCESS at observed time; backend still running). Security run 50904567593 SBOM SUCCESS but Node high CVE audit FAIL, job 157133348232. Real npm registry fix with `npm audit fix --package-lock-only --ignore-scripts`, then `npm ci --ignore-scripts` and `npm audit --audit-level=high` exited 0, 0 vulnerabilities on adjusted lockfile. Exactly five lock entries changed: parse5 8.0.1→8.1.1, entities 8.1.0→9.0.0, semver 6.3.1→6.3.2 and two nested 7.8.5→7.8.6. No manifest dependency changes, no audit suppression. New full CI must validate updated SHA. CrowdStrike license still BLOCKED.
- Railway Sandbox API service Avenqo-Platform- variable names inspected via OAuth with values redacted, no secrets read. `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_BASE`, `STRIPE_PRICE_DEMO`, `STRIPE_PRICE_PROFESSIONAL`, `STRIPE_PRICE_BASE_ANNUAL`, `STRIPE_PRICE_PROFESSIONAL_ANNUAL`, `STRIPE_LEGACY_PLAN_PRICES`, `STRIPE_PRICE_CREDIT_DEMO`, `STRIPE_PRICE_CREDIT_PROFESSIONAL` present (presence is not proof value is correct). Absent: `STRIPE_AUTOMATIC_TAX_ENABLED`, `STRIPE_PRICES_BY_CURRENCY`, `STRIPE_PRICE_CREDIT_6500`, `STRIPE_PRICE_CREDIT_25000`, `STRIPE_PRICE_CREDIT_65000`, `STRIPE_PRICE_CREDIT_PROFESSIONAL_6500`, `STRIPE_PRICE_CREDIT_PROFESSIONAL_25000`, `STRIPE_PRICE_ENTERPRISE`, `STRIPE_ADDON_PRICES`. Required new base/pro CAD mappings and automatic Tax enablement must be coordinated with validated candidate; legacy aliases and contractual Enterprise optional, credit/add-on mappings require actual approved enabled offers. Do not put secret/webhook key on Render web or Vercel frontend. No LIVE keys requested or copied.
