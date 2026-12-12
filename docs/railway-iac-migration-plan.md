# Railway Config-as-Code to Infrastructure-as-Code (Sandbox crons)

Scope: Railway **Sandbox** environment (project `062bbe91-68e7-4e79-8de7-cffeb8a5f5cd`, environment
`e5adc24d-23b9-4275-84de-91a7801649b8`), services `avenqo-connector-ai-cron` and
`avenqo-commerce-reconciliation-cron`. Never apply to Production. No new service, volume, domain,
replica, paid plan, variable or secret change.

## Why and when

Railway documents Config as Code (`railway.json` / `railway.toml`) as deprecated: existing files keep
working until **2027-01-01**, then stop being read (hard cutoff; new services cannot use it).
Replacement: Infrastructure as Code (`.railway/railway.ts`, CLI `railway config ...`).
Sources: <https://docs.railway.com/infrastructure-as-code>, <https://docs.railway.com/cli/config>.

What the crons lose on 2027-01-01 if nothing is done, because `backend/railway.*-cron.json` is the only
place these values are guaranteed to exist:

| Setting | In the JSON today | If only the dashboard value remains |
|---|---|---|
| Cron schedule `*/5` / `*/15` | yes | possibly empty: the service becomes an always-on container that exits and restarts |
| Restart policy `NEVER` | yes | Railway default (retries on failure) |
| Dockerfile path | yes | auto-detect: no root `Dockerfile` for these services unless `RAILWAY_DOCKERFILE_PATH` is set |
| Watch paths | yes | every commit rebuilds the crons |
| Start command | yes | the Dockerfile `CMD` is identical, so no behaviour change |

## What this repository contains (additive, nothing deleted)

- `backend/railway.connector-ai-cron.json`, `backend/railway.commerce-cron.json`: **unchanged**, still authoritative until cutover.
- `.railway/sandbox-crons.railway.ts`: the same settings in IaC form. Properties:
  - named partial `avenqo-sandbox-crons`: it can only ever own these two services, so it never deletes the API, PostgreSQL or any other resource;
  - `variables: { managed: false }`: IaC never reads or writes variables (secrets and URLs stay in Railway);
  - throws unless linked to the Sandbox project **and** environment ids above;
  - not named `railway.ts` on purpose: it is only used with `--file`, so it cannot be picked up by accident.
  - a test (`tests/backend/test_cron_triggers.py::test_railway_iac_file_matches_the_config_as_code_files`) fails if it drifts from the JSON files; evaluated successfully with `railway` SDK 3.12.0 (the version pinned in `.railway/package.json`) and 3.22.0.
- `scripts/verify_sandbox_crons.py`: read-only audit (repository + public Sandbox API), run before and after every step.

### Do not touch `.railway/railway.ts` (existing)

The pre-existing `.railway/railway.ts` is a **whole-project** snapshot (project `alert-tenderness`, imported on 2026-11) that
declares the API (with `api.avenqo.ca`), PostgreSQL, volumes, a bucket and `avenqo-daily-backup`, and **no cron service**.
`railway config apply` deletes resources a whole-project file omits. Never run `railway config apply` with that file against
the Sandbox environment: it would plan to destroy the two crons. Once `avenqo-sandbox-crons` owns them, Railway refuses a
whole-project file in that environment (named partials exist); this is a useful guard, not a goal. Its disposition is an owner
decision outside this PR.

## Reversible procedure

Every step is reversible; only the dashboard / CLI changes in the Sandbox environment. Do one service at a time,
the connector cron first. Never push a deletion of the JSON files before step 7.

0. **Snapshot (read-only).** For each service write down: Source branch, Root Directory, **Config File path**
   (expected `/backend/railway.<name>.json`), Cron Schedule, Restart Policy, Dockerfile path, variable **names**,
   last deployment id. Run `python scripts/verify_sandbox_crons.py --expect-sha <tip>` (all PASS).
   Optional: import the live state into a scratch directory outside the repo (`mkdir /tmp/rw && cd /tmp/rw && railway link && railway config pull --variables=unmanaged`); never `pull` inside this repository (it overwrites `.railway/railway.ts`).
1. **Land the runbook changes.** Merge the PR (JSON files unchanged, so no deploy behaviour change; the crons rebuild only
   because `scheduler_http.py` and the triggers changed, which is wanted). Follow `docs/railway-sandbox-crons.md` to put the
   crons on the integration branch if not already done. Wait for two `AVENQO_CRON_RESULT ... status=ok` runs per cron.
2. **Pre-populate the dashboard (no effect while the file still overrides it).** In each service's Settings enter exactly the
   JSON values: Dockerfile path, Cron Schedule, Restart Policy `Never`, watch paths, custom start command, no healthcheck.
   This removes the window in which cutover would expose an empty dashboard value.
3. **Cutover, one service.** Dashboard: Settings, Config-as-code, clear the "Railway Config File" path (the old value is the
   rollback value). CLI equivalent: `railway config migrate cutover --service <name>` (saves `.railway/.cac-migration.json`;
   do not commit it). This does not deploy and does not change variables, volumes or settings.
4. **Plan.** `railway config plan --file .railway/sandbox-crons.railway.ts --environment <Sandbox> --detailed-exit-code`.
   Expected: no change (exit 0) for the service just cut over (and a refusal naming the service not yet cut over, which is fine).
   **Stop** if the plan shows any `destroy`, any resource other than the two crons, a variable change, or a volume.
5. **Apply** only if step 4 is empty or lists only the settings in the table above:
   `railway config apply --file .railway/sandbox-crons.railway.ts` (interactive confirmation; never `--yes --confirm-destructive`).
   The first apply claims ownership of the two services for the partial; check with `railway config partials list`.
6. **Redeploy and prove.** Deploy the service once. Build log: `Using Dockerfile backend/Dockerfile.<name>-cron`.
   Then two consecutive scheduled runs with `AVENQO_CRON_RESULT job=... status=ok` (see `docs/railway-sandbox-crons.md`).
   Repeat steps 3 to 6 for the second cron.
7. **Retire the JSON files** in a later PR, only after step 6 passed for both crons and the check above still passes.
   Before 2027-01-01 nothing breaks either way; keep the files until at least 2027-01-15 for easy rollback, then delete both
   (the repository test and the verification script must be updated in the same PR).

## Rollback (any step)

- Before step 3: nothing to undo.
- After step 3: dashboard, set the "Railway Config File" path back to the recorded value, or `railway config migrate undo`.
  No deployment is started by either; redeploy the service once. The JSON files are still in the repository, so the previous
  behaviour returns exactly.
- After step 5: the IaC apply only wrote the same values the JSON had. Restoring the path (above) makes the file override them again;
  `railway config partials release avenqo-sandbox-crons` releases ownership without touching the services.
- Services keep running throughout; a failed cron run is only retried by the next schedule.

## Out of scope but required before 2027-01-01 (owner decision)

- The root `railway.json` (API start command and `/api/v1/health` healthcheck, 600 s) is also Config as Code. After the cutoff the
  API keeps the Dockerfile `ENTRYPOINT`/`CMD` (same uvicorn command) but loses the healthcheck gate: set Healthcheck Path
  `/api/v1/health`, timeout 600, in the dashboard (or in IaC) for every environment that uses it **before** the cutoff.
- Production services were not inspected and are not modified by this PR.
