# Railway Sandbox crons — move to the integration branch

Scope: Railway **Sandbox** environment only (`e5adc24d-23b9-4275-84de-91a7801649b8`,
project `062bbe91-68e7-4e79-8de7-cffeb8a5f5cd`). Never apply these steps to Production.
No new service, volume, domain, replica or paid plan is created. No secret value changes.

## The two services

| Railway service | Service ID | Schedule | Calls (Sandbox API) |
|---|---|---|---|
| `avenqo-connector-ai-cron` | `00d0f7c9-fb7e-4de1-a5e9-515bc1bb60f8` | `*/5 * * * *` | `POST /internal/connector-ai/evaluate` |
| `avenqo-commerce-reconciliation-cron` | `94d672b3-84c4-48b5-8622-6cc23153417a` | `*/15 * * * *` | `POST /internal/commerce/reconcile` |

Both are thin HTTP triggers. The real work runs in the Sandbox API, which checks the
shared scheduler token and the Sandbox commerce guard itself.

## Which old branch they are on (verify in Railway)

The repository history points to these branches as the last ones prepared for each cron
(Railway itself was not read; confirm the current value in each service's **Source** tab
and write it down for rollback):

- Connector AI cron: `codex/avenqo-sandbox-connector-cron-retry-20261013` (Oct 13, 1175 commits
  behind the integration branch; its own minimal `backend/Dockerfile.connector-ai-cron`).
- Commerce cron: `codex/sandbox-commerce-cron-20261021` (Oct 21, 635 behind) or
  `promotion/sandbox` (Oct 27, 583 behind; `docs/voice/phase85-company-intelligence.md` says
  "Railway's separate commerce reconciliation cron follows this branch").

## Why only switching the branch is not enough

1. Railway applies the repository's root `railway.json` to every service that has no
   config file of its own. On the integration branch that file sets the API start command
   (`/usr/local/bin/docker-entrypoint.sh uvicorn backend.main:app …`) and an HTTP
   healthcheck, which override a cron image's `CMD`: the cron would try to start the API.
2. Before this change, the integration branch's cron Dockerfiles install the full
   API requirements (TensorFlow, Prophet, XGBoost…) and the triggers load the full API
   settings, which refuse to start in Sandbox without `AUTH_JWT_SECRET`.

This change fixes both: stdlib-only cron images and one Railway config file per cron.

## Order of operations

1. Merge this change into `integration/avenqo-sandbox-latest-20261113` (owner decision).
2. Then apply the settings below to each cron service, one service at a time.

## Settings for `avenqo-connector-ai-cron` (Sandbox)

Settings tab, in this order:

1. **Source → Source Repo**: keep `Paulcioban1997/Avenqo-Platform-`.
2. **Source → Branch connected to Sandbox**: `integration/avenqo-sandbox-latest-20261113`.
3. **Source → Root Directory**: empty (repository root). The Dockerfile copies
   `backend/app/services/...` paths relative to the root.
4. **Config-as-code → Railway Config File**: `/backend/railway.connector-ai-cron.json`.
   This file sets, and therefore overrides the dashboard for:
   - Builder: `Dockerfile`, Dockerfile path `backend/Dockerfile.connector-ai-cron`
   - Watch paths: the cron files plus `backend/app/services/**` and `scripts/**` (docs/tests-only commits don't rebuild the cron; a commit with no changed file, such as an empty commit, never does)
   - Custom start command: `python -m backend.app.services.connector_ai_cron_trigger`
   - Cron schedule: `*/5 * * * *`
   - Restart policy: `Never`
5. **Deploy → Healthcheck Path**: empty. **Volumes**: none. **Networking**: no public
   domain. **Replicas**: 1. Leave "Wait for CI" as it is today.
6. **Variables** (check that they exist; do not display or change the values):
   - `ENVIRONMENT` = `sandbox`
   - `CONNECTOR_AI_SCHEDULER_URL` = `https://avenqo-platform-sandbox.up.railway.app/internal/connector-ai/evaluate`
     (or the private `http://avenqo-platform.railway.internal:8000/internal/connector-ai/evaluate`
     if that is what is set today and works)
   - `CONNECTOR_AI_SCHEDULER_TOKEN` = unchanged, same value as the Sandbox API
   - `RAILWAY_DOCKERFILE_PATH`: if it exists, set it to `backend/Dockerfile.connector-ai-cron`
     (or delete it) so it cannot point at an old Dockerfile.
   - `AUTH_JWT_SECRET`, `DATABASE_URL` and other API variables are no longer read by this
     cron. Leaving them is harmless; removing them is optional and can wait.
7. Click **Deploy** (one build of the small image, no manual "Run now" needed).

## Settings for `avenqo-commerce-reconciliation-cron` (Sandbox)

1. **Source → Source Repo**: keep `Paulcioban1997/Avenqo-Platform-`.
2. **Source → Branch connected to Sandbox**: `integration/avenqo-sandbox-latest-20261113`.
3. **Source → Root Directory**: empty.
4. **Config-as-code → Railway Config File**: `/backend/railway.commerce-cron.json`, which sets:
   - Builder: `Dockerfile`, Dockerfile path `backend/Dockerfile.commerce-cron`
   - Watch paths: the cron files plus `backend/app/services/**` and `scripts/**`
   - Custom start command: `python -m backend.app.services.commerce_reconciliation_cron_trigger`
   - Cron schedule: `*/15 * * * *`
   - Restart policy: `Never`
5. **Healthcheck Path** empty, no volume, no public domain, 1 replica.
6. **Variables** (check, values not shown):
   - `ENVIRONMENT` = `sandbox`
   - `COMMERCE_RECONCILIATION_SCHEDULER_URL` = `https://avenqo-platform-sandbox.up.railway.app/internal/commerce/reconcile`
     (or the private `.railway.internal:8000` equivalent if already used)
   - `CONNECTOR_AI_SCHEDULER_TOKEN` = unchanged, same value as the Sandbox API
   - `SANDBOX_COMMERCE_SYNC_ENABLED`: keep today's value. While it is absent or `false`, the
     cron exits 0 without calling the API ("disabled in Sandbox"), and the API refuses
     reconciliation on its side too. To let Sandbox WooCommerce/Shopify connections refresh
     on their own (24h freshness), set it to `true` on **both** the Sandbox API and this cron.
     That is a separate owner decision: it makes real outbound calls to the connected shops.
   - `RAILWAY_DOCKERFILE_PATH`: if present, `backend/Dockerfile.commerce-cron` (or delete).
7. Click **Deploy**.

## Kill switches, dry run and per-company opt-in

Added with migration `0113_scheduler_opt_in_retry` (see `crons-sandbox-reactivation.md` for the full procedure):

- `CONNECTOR_AI_SCHEDULER_ENABLED=false` (cron **and** API): the cron prints `status=disabled reason=kill_switch` and the API answers `{"claimed":0,"status":"disabled"}`.
- `COMMERCE_RECONCILIATION_ENABLED=false` (cron **and** API): same for the commerce cron/route.
- A token variable equal to a sentinel (`DISABLED_BY_AUDIT`, `disabled`) is never a valid token: the cron prints `status=disabled reason=audit_disabled`, the API refuses it with 503.
- Commerce in Sandbox/Staging only touches companies that have a row in `company_scheduler_opt_ins` (job `commerce_reconciliation`). `COMMERCE_RECONCILIATION_COMPANY_OPT_IN=true|false` overrides the default.
- Dry run: append `?dry_run=true` to `COMMERCE_RECONCILIATION_SCHEDULER_URL`; the result line shows `dry_run=true candidates=N claimed=0` and nothing is reserved or synchronized.

## How to verify (no manual runs needed)

A Railway deployment `SUCCESS` only proves the image built. A cron is proven by its **run logs**.
Every run prints one machine-readable line (never the URL host, token or response body):

```
AVENQO_CRON_RESULT job=<connector_ai|commerce_reconciliation> status=<ok|disabled|not_configured|failed> environment=sandbox ts=<UTC> ...
```

| status | Meaning | Exit | Counts as proof? |
|---|---|---|---|
| `ok` (`claimed=N http_status=200 attempts=1 duration_ms=...`) | The Sandbox API accepted the scheduler token and ran the job. `claimed=0` is normal when nothing is due. | 0 | Yes |
| `disabled` (`reason=sandbox_flag_off` / `no_http_target` / `audit_disabled`) | Clean skip. Expected for the commerce cron while `SANDBOX_COMMERCE_SYNC_ENABLED` is not `true`. | 0 | No: nothing reached the API |
| `not_configured` (`missing=url,token`) | URL and/or token variable absent. Exit 1 when `CRON_STRICT_CONFIG=true`. | 0 (1 strict) | No |
| `failed` (`http_status=401` `hint=token_mismatch_with_api`, `404 wrong_url_path`, `503 api_scheduler_not_configured_or_restarting`, or `error_class=...`) | The run did not reach a healthy API. | 1 | No |

Retries: transient 502/503/504 and connection errors are retried up to 4 times (1 s, 2 s, 4 s backoff),
each logged as `scheduler transient failure reason=... attempt=n/4`, bounded by a deadline
(connector 240 s, commerce 780 s) so a run never overlaps the next schedule. 401/403/404 are never retried.
Railway restart policy is `NEVER`: the next schedule is the retry.

Checks, in order:

1. Build log: `Using Dockerfile backend/Dockerfile.<name>-cron`, commit = integration tip, small `python:3.11-slim` image (no `pip install`).
2. Two consecutive scheduled runs per cron whose logs contain `AVENQO_CRON_RESULT ... status=ok` (or, for commerce with the flag off, `status=disabled reason=sandbox_flag_off`, which must then be reported as "skipped", not "working").
3. API side, same minute: `Connector AI scheduler trigger completed claimed=N` / `Commerce reconciliation scheduler trigger completed claimed=N` in the Sandbox API log.
4. Optional preflight from a Railway shell of the cron service (read-only, never POSTs):
   `python -m backend.app.services.connector_ai_cron_trigger --check` (or `commerce_reconciliation_cron_trigger --check`)
   prints `AVENQO_CRON_CHECK ... api_environment=sandbox api_git_sha=<sha> status=ok`; `status=environment_mismatch`
   means the cron points at an API of another environment and must be fixed before anything else.
5. From anywhere (no secret): `python scripts/verify_sandbox_crons.py --expect-sha <tip>` audits the repository files,
   checks the public Sandbox API health/ready, and checks that both `/internal/*` routes refuse an invalid token with 401.

Idempotency: both crons are stateless HTTP triggers. The work is leased on the API side
(connector evaluations use claim leases with `skip_locked`; commerce uses a per-connection reservation), so a
duplicate or overlapping run cannot process the same item twice. Re-running or redeploying is always safe.

## Rollback

In each service: set **Branch** back to the value written down earlier and clear
**Railway Config File**, then Deploy. No database, variable or secret change is involved.

## Config-as-code retirement

Railway stops reading `railway.json` / `railway.toml` on **2027-01-01**. See
`docs/railway-iac-migration-plan.md` for the reversible migration of these two services.
