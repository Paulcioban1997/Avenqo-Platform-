# AVQ-CERT-001 — Evidence register (incremental)

Date 2026-12-21, America/Toronto. Scope: Sandbox only. These are intermediate observations attached to specific SHAs, NOT the final 340-control certification. The supplied 20 domain counts sum to 335, an unresolved 5-control specification difference. Do not inflate PASS counts. No benchmark or test run not actually performed is claimed.

## AUTH / INFRA — PR #253

Paul independently reported GitGuardian Security Checks SUCCESS, 1 commit, no secrets detected on exact `06cb8b3d865f4e68f83e3b8af68a22f10a0924bf`. GitHub recheck confirmed unchanged HEAD, CI 50882593508 SUCCESS, security/SBOM 50882593500 SUCCESS and four Vercel statuses SUCCESS. PR #253 merged ONLY into `integration/avenqo-sandbox-latest-20261113` at `890f4a80c7a1fcd3b7545c63271581e1653d5127`; GitHub compare reports zero file differences from certified hotfix SHA. Railway API deployment 215bdda7-f8fb-471b-b81d-9b87246e3811 SUCCESS; Render dep-dckoluq9lscs73f69nmg live on same SHA. Existing prior DB backups were read, and an automatic Sandbox DB/artifacts backup succeeded at 20:27:06 UTC with s3_uploaded=True according to API logs. Restoration not tested here. Actual Produits_Ero login not yet verified. No Production, pricing, payment, or tenant data changes authorized.

## INFRA / CONN — Connector AI Cron incident

Railway project 062bbe91-68e7-4e79-8de7-cffeb8a5f5cd, environment sandbox e5adc24d-23b9-4275-84de-91a7801649b8, service avenqo-connector-ai-cron 00d0f7c9-fb7e-4de1-a5e9-515bc1bb60f8.

**FAIL (original):** deployment `2684734f-8ec6-445b-a0ef-feaffc3315d6`, SHA `890f4a80c7a1fcd3b7545c63271581e1653d5127`, CRASHED. Runtime logs 20:25:58–20:26:21 UTC: four HTTP 502, 22,274 ms; Railway edge HTTP logs confirmed each 502 with Retried single replica. API shutdown at 20:26:03, startup completed at 20:26:12; the failing final request started during this transition. Correlated infrastructure startup race, not demonstrated Python dependency, bad token, migration, or PostgreSQL failure. Railway build_logs query for deployment and service returned zero rows, while runtime showed Starting Container, so build reached execution (detailed build-log evidence unavailable). Dockerfile uses Python 3.11 slim, stdlib-only HTTP trigger, nonroot, no DB client or volume. Start command python -m backend.app.services.connector_ai_cron_trigger, cron */5 * * * *, restart NEVER. No secrets read out, no configuration changes.

**PASS (operational recovery only):** an independently initiated redeploy `62323e66-4a84-4f74-9098-607a7f3e642c` of the exact same SHA entered SUCCESS at 20:30:32 UTC. Preflight detected it already in progress; no second deployment was triggered. Actual runtime evidence at 20:32:25.479 UTC (15:32:25 Montréal):

```
AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T20:32:24Z build=890f4a80 claimed=0 http_status=200 attempts=1 duration_ms=1820 target_path=/internal/connector-ai/evaluate api_status=ok
```

API Railway edge HTTP 200 at 20:32:24.433 UTC, 1770 ms; API app log "Connector AI scheduler trigger completed claimed=0" at 20:32:29.941 UTC. Error-level query scoped to recovery deployment returned zero rows. The exact source `run_trigger` returns 0 on this success path, and cli_entry raises SystemExit(main(...)); exit 0 inferred from source plus successful runtime/deployment, not separately exposed numeric Railway container exit telemetry. No jobs claimed; no synthetic business writes, manual external connector calls or provider charges initiated. This proves the internal scheduler endpoint accepted the existing authenticated trigger and completed with no due jobs, not that Shopify, WooCommerce, AI training or all tenant evaluations have been certified.

RailQL procedure (explicit Sandbox environment):
- `logs{deployment=2684734f-8ec6-445b-a0ef-feaffc3315d6}`
- `build_logs{deployment=2684734f-8ec6-445b-a0ef-feaffc3315d6}`
- `http{service=24a2afc3-36f8-46d0-b79d-b323755a83f3 path:/internal/connector-ai/evaluate}`
- `logs{deployment=62323e66-4a84-4f74-9098-607a7f3e642c}`
- `logs{deployment=62323e66-4a84-4f74-9098-607a7f3e642c level=error}`

**Prevention candidate, NOT DEPLOYED:** draft [PR #254](https://github.com/Paulcioban1997/Avenqo-Platform-/pull/254) HEAD `57bab03647b1f86a7ca6ec4a81c0bee4b1c21813`, separate from the deployed and commercial branches, changes only Connector AI trigger, its regression tests and P0 evidence doc. GET-only health and database/storage readiness gate up to 90 seconds, rejects mismatched environment/invalid target, preserves kill switch, strict credentials, authenticated POST and 5-min schedule. Nine new unittest cases PASS (0.012s), three existing scheduler HTTP test functions PASS via unittest.mock adapter (pytest absent in local VM). No real network used in tests. GitHub Actions CI 50892992581 and security/SBOM 50892992588 in progress; GitGuardian exact new HEAD not yet verified. Do not merge merely to deploy (would auto-deploy unrelated services); once mandatory checks and GitGuardian pass, Railway supports ONE-OFF commitSha redeploy of only this service, then require actual status=ok/api_status=ok/HTTP 200 and error absence again. Keep prior build available. No claim of durable resolution until this validation. Full INFRA and CONN domains remain NOT CERTIFIED.


## 2026-12-21 — Stripe Test and Cron CI follow-up (newer evidence)

See [AVQ-CERT-001 BILLING / LOYALTY evidence](AVQ_CERT_001_BILLING_LOYALTY_20261221.md). Stripe Test provider catalogue now has all four exclusive CAD Base/Professional recurring prices, real Québec tax calculation (39.99 + 5.99 = 45.98 CAD), and a provider-only unpaid trial Checkout session. No real payment or activation. Railway Sandbox annual/legacy map configured without deploy; monthly mappings and automatic-tax activation still gated. Latest unified candidate code SHA `4c594e6fe9d1470616e38e581fb43eda39750d00` adds the landing and pricing monthly/annual CAD toggle, comparison and theme-scoped styling plus pure loyalty proposal policy. Not deployed; no real browser screenshots or complete 44-language translation. BILLING 3 provider PASS / 2 FAIL / 9 BLOCKED / 6 NOT_RUN. Professional module and paid-extra limits need reconciliation without changing existing contracts. LOYALTY not fully implemented; no reward financial grants. PR #254 readiness-fixture fix `f545ac1834488d571ddc272b41eb75f1e4aa0bdf` fast Backend gate PASS; GitGuardian PASS (2 commits, no secrets); native security/SBOM PASS; paid CrowdStrike scan BLOCKED; final backend CI pending at evidence capture. No merge, no redeploy, no Production, no change to counter 73/88.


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
