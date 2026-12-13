---
cursor:
  subagentId: "bc-815c63a1-f493-513b-b2a6-f58e3f00c1de"
---

# Crons Sandbox (Connector AI + Commerce Reconciliation) — audit, correctif RLS et réactivation sûre

Périmètre : **Sandbox uniquement**. Rien n'a été exécuté contre `api.avenqo.ca`, FISQORA, Railway ou une base distante. Toutes les preuves viennent d'un PostgreSQL 16 local avec les migrations jusqu'à `0113` et les vrais rôles `avenqo_app` / `avenqo_owner` / `avenqo_platform` (NOLOGIN, NOBYPASSRLS). Aucun contournement RLS n'a été utilisé ou ajouté.

Branche : `cursor/crons-rls-claim-fix-c1de` (base `origin/integration/avenqo-sandbox-latest-20261113`, tip `9871d9cf`, aucun force-push ; PR #227 depuis fusionnée, tip Sandbox `4790c70f`).

Les références `fichier:ligne` ci-dessous visent le code **de l'état corrigé** sauf mention « (avant) » = `HEAD` de l'intégration avant correctif (`git show 9871d9cf:<fichier>`).

---

## Pas à pas final (état : #227 fusionnée, tip Sandbox `4790c70f`)

Copier-coller, dans cet ordre, **par le propriétaire**. Rien de ceci n'a été exécuté à distance. Sandbox uniquement ; jamais Production, jamais FISQORA. Ne jamais afficher une valeur secrète : pas de `printenv`, pas de `railway variables` sans filtre, pas de `railway run env` (voir `docs/security/incident-20261111-postgres-printenv-exposure.md`). Les secrets ne sont désignés que par leur **nom**.

**Garde-fou de cible** (avant toute commande) : projet Railway `062bbe91-…`, environnement Sandbox `e5adc24d-…`, service API Sandbox `24a2afc3-…` (`docs/sandbox-migrations-0103-0107-handoff.md:26`), `ENVIRONMENT=sandbox`. Si l'un diffère : **arrêter**.

| # | Étape | Où | Effet |
|---|---|---|---|
| 1 | Redéployer les deux crons sur le tip | Railway (cron) | code seul ; la réconciliation reste parquée |
| 2 | Remplacer token et URL du cron commerce | Railway (cron commerce) | fait disparaître `audit_disabled` ; flag encore `false` |
| 3 | Confirmer / appliquer la migration 0113 | Postgres Sandbox | additif |
| 4 | Variables : kill switch et flag Sandbox (API + cron) | Railway (API + cron) | `status=ok … claimed=0`, rien à traiter (0 opt-in) |
| 5 | Opt-in d'**une** entreprise de test | Postgres Sandbox (rôle propriétaire) | 1 entreprise éligible |
| 6 | Dry-run | API (`?dry_run=true`) | `candidates=N`, `claimed=0` |
| 7 | Run réel | Railway (cron) | `claimed=N` |

### P1. Redéployer les deux crons avec le code #227

| | Connector AI | Commerce Reconciliation |
|---|---|---|
| Service Railway | `avenqo-connector-ai-cron` (`00d0f7c9-fb7e-4de1-a5e9-515bc1bb60f8`) | `avenqo-commerce-reconciliation-cron` (`94d672b3-84c4-48b5-8622-6cc23153417a`) |
| Config-as-code (Railway Config File) | `/backend/railway.connector-ai-cron.json` | `/backend/railway.commerce-cron.json` |
| Dockerfile (builder `DOCKERFILE`) | `backend/Dockerfile.connector-ai-cron` | `backend/Dockerfile.commerce-cron` |
| Start command (fichier JSON, écrase le dashboard) | `python -m backend.app.services.connector_ai_cron_trigger` | `python -m backend.app.services.commerce_reconciliation_cron_trigger` |
| Planification / politique | `*/5 * * * *`, `restartPolicyType NEVER` | `*/15 * * * *`, `restartPolicyType NEVER` |
| Branche à connecter | `integration/avenqo-sandbox-latest-20261113` | idem |
| Root Directory | vide (racine du dépôt) | idem |

Références : `backend/railway.connector-ai-cron.json`, `backend/railway.commerce-cron.json`, `docs/railway-sandbox-crons.md` (réglages Railway détaillés, rollback de branche). Les images sont stdlib seulement : elles ne copient que `scheduler_http.py` et le module du trigger, elles ne lisent ni base ni `AUTH_JWT_SECRET`.

Procédure (pour **chaque** service cron) :

1. Service → **Settings → Source** : noter la branche actuelle (rollback), puis la mettre sur `integration/avenqo-sandbox-latest-20261113` ; **Root Directory** vide.
2. **Settings → Config-as-code** : *Railway Config File* = chemin du tableau. Si la variable `RAILWAY_DOCKERFILE_PATH` existe, la supprimer ou la fixer au Dockerfile du tableau.
3. Valider les changements en attente (**Deploy**). **N'utilisez pas « Redeploy » sur un ancien déploiement** : cela rejoue l'ancien commit (#226). Il faut un **nouveau** déploiement depuis le tip. (Un push sur l'intégration ne reconstruit un cron que si un fichier modifié correspond à ses `watchPatterns` **et** qu'il suit cette branche.)

   **Pourquoi « Auto Deploy » activé n'a rien changé (diagnostic du code, à confirmer dans Railway).** Activer Auto Deploy ne reconstruit pas à lui seul : seul le **prochain** push compte. Le dernier commit de l'intégration (`4fa0c8e7`, merge de #229) ne modifie que `docs/`, `scripts/sandbox_db_verify.py` et `tests/` : aucun fichier n'est dans les anciens `watchPatterns` (quatre fichiers seulement), Railway ignore donc ce commit pour les crons. Le dernier commit qui touchait ces fichiers est `4790c70f` (#227) ; si le service ne suivait pas l'intégration (ou si Auto Deploy était coupé) à ce moment, rien n'a été construit. Corrigé côté dépôt (PR « watch patterns + build= ») : les `watchPatterns` des deux crons contiennent désormais aussi `backend/app/services/**` et `scripts/**`. Le merge de cette PR modifie en plus `scheduler_http.py` et les deux `backend/railway.*-cron.json`, qui correspondent aux **anciens et aux nouveaux** patterns : il déclenche donc lui-même le déploiement frais, **sans commit vide** (un commit vide ne modifie aucun fichier et serait ignoré par les watch patterns).

   **Réglages réservés au propriétaire (Railway, par service cron)** : *Settings → Source → Branch connected* = `integration/avenqo-sandbox-latest-20261113` ; *Root Directory* vide ; *Settings → Config-as-code → Railway Config File* = `/backend/railway.commerce-cron.json` (resp. `/backend/railway.connector-ai-cron.json`) — sans ce chemin, les `watchPatterns` et la commande de démarrage du dépôt ne s'appliquent pas ; *Auto Deploy* activé ; si *Wait for CI* est actif, le déploiement attend la CI GitHub du commit (les 4 checks Vercel externes ne sont pas des workflows). Dans **Deployments**, un déploiement « skipped / no changes to watched paths » confirme le diagnostic ci-dessus. Ne pas utiliser « Redeploy » d'un déploiement #226.
4. **Deployments** : la ligne la plus récente indique le commit `4790c70f` (ou plus récent) ; le build log contient `backend/Dockerfile.commerce-cron` (resp. `…connector-ai-cron`). Un cron Railway ne tourne pas en continu : la nouvelle image est utilisée au **prochain** déclenchement planifié (≤ 5 min / ≤ 15 min).
5. Preuve en lecture seule, depuis un clone local au tip, `railway link` sur le projet/l'environnement Sandbox, puis (aucun POST, aucune valeur affichée) :

```bash
railway run --service avenqo-commerce-reconciliation-cron \
  python -m backend.app.services.commerce_reconciliation_cron_trigger --check
```

   Sortie attendue (`scheduler_http.py:run_check`) : `AVENQO_CRON_CHECK job=commerce_reconciliation environment=sandbox url_set=True token_set=True target_path=/internal/commerce/reconcile sandbox_flag_enabled=… kill_switch_off=… api_health_http=200 api_environment=sandbox api_git_sha=… status=ok`. `target_path` révèle une URL contenant « disabled » ; `api_git_sha` doit commencer par `4790c70f`/le tip déployé de l'API.

   Test sans afficher de secret (token sentinelle ? URL « disabled » ?) :

```bash
railway run --service avenqo-commerce-reconciliation-cron python - <<'PY'
import os
tok = os.environ.get("CONNECTOR_AI_SCHEDULER_TOKEN", "").strip().lower()
url = os.environ.get("COMMERCE_RECONCILIATION_SCHEDULER_URL", "").lower()
print("token_is_sentinel", tok in {"disabled_by_audit", "disabled"}, "| url_contains_disabled", "disabled" in url)
PY
```

**Lignes `AVENQO_CRON_RESULT` pour reconnaître le code** (`scheduler_http.py:106-110` `emit_result`, `:264-276` ligne `ok`) :

| Ligne | Ce qu'elle prouve |
|---|---|
| `… ts=… build=<8 premiers caractères du commit>` | Champ `build` = `RAILWAY_GIT_COMMIT_SHA` (non secret ; `unknown` si absent). **Présent seulement avec le code de la PR watch patterns/`build=` ou plus récent** : c'est la preuve directe du commit déployé, indépendante des variables (même avec `audit_disabled` ou `sandbox_flag_off`). Absent = ancien code. |
| `status=disabled reason=audit_disabled` | Variables parquées (token = `DISABLED_BY_AUDIT`/`disabled` ou URL contenant « disabled »). **Identique avec l'ancien et le nouveau code** : un redéploiement seul ne la fait pas disparaître, voir P2. |
| `status=disabled reason=sandbox_flag_off` | Nouveau (ou ancien) code, variables saines, `SANDBOX_COMMERCE_SYNC_ENABLED` ≠ `true` côté cron. Plus de `audit_disabled`. |
| `status=disabled reason=kill_switch` | **Nouveau code uniquement** (`COMMERCE_RECONCILIATION_ENABLED=false`). |
| `status=ok … http_status=200 … api_status=…` | `api_status`, `candidates`, `companies`, `dry_run` n'existent **que** dans le nouveau cron (`_SAFE_EXTRA_FIELDS`, `scheduler_http.py:36`). La présence de `api_status` prouve le code #227 du cron ; sa valeur prouve l'état de l'API. |
| `… api_status=migration_pending` | Cron et API sur le code #227, **0113 non appliquée** (c'est un `status=ok` côté cron, HTTP 200, `claimed=0` ; le mot `migration_pending` est dans `api_status`). Visible seulement si `SANDBOX_COMMERCE_SYNC_ENABLED=true` côté API **et** cron : sans ce flag, `sandbox_guard`/`sandbox_flag_off` répondent avant. |
| `… api_status=ok claimed=0 candidates=0 companies=0` | 0113 appliquée, aucune entreprise opt-in. |

**Connector AI** : cause de `claimed=0` (courte). L'ancienne requête de réservation (`connector_dataset_evaluations`) s'exécutait **sans contexte de tenant** ; sous FORCE RLS (`company_id = avenqo_tenant_id()`, lu depuis `app.current_company_id`) le rôle `avenqo_app` (NOBYPASSRLS) voyait 0 ligne : HTTP 200, `claimed=0`, travail dû jamais traité. Le correctif est **côté API** (énumère `companies`, `apply_tenant_rls`, puis réserve/traite/clôture par entreprise) : le cron Connector AI n'est qu'un déclencheur HTTP. Dès que l'API Sandbox tourne sur `4790c70f` (`GET <URL API>/api/v1/health` → `git_sha`), les runs suivants affichent `claimed=N` si des évaluations sont dues. Redéployer ce cron n'est **pas** nécessaire pour traiter le travail ; c'est utile pour le kill switch et les champs de log. Après redéploiement : `AVENQO_CRON_RESULT job=connector_ai status=ok … claimed=N http_status=200 … api_status=ok` (`api_status` absent = ancien cron). `claimed=0 api_status=ok` reste correct s'il n'y a rien de dû. Le premier run peut avoir un backlog : `CONNECTOR_AI_EVALUATION_BATCH_SIZE` (API, défaut 20, borné 1–200) limite chaque run.

### P2. Remplacer proprement token et URL du cron commerce (sans toucher à la garde)

Cause de `audit_disabled` : `scheduler_http.py:34` (`DISABLED_TOKENS = {"disabled_by_audit", "disabled"}`), `:72-75` (`is_disabled_marker`) et `SchedulerTarget.is_disabled` (`:52`) (= marqueur dans le token **ou** « disabled » dans l'URL), testé en premier dans `run_cron_job`. **La logique sentinelle ne doit pas être modifiée** : c'est elle qui permet de reparquer. On la désarme uniquement en remplaçant les **valeurs** des variables du service cron commerce :

1. `CONNECTOR_AI_SCHEDULER_TOKEN` (cron commerce) : la **même valeur que celle de l'API Sandbox**. Dans Railway, éditer la variable du cron et saisir la référence `${{<nom du service API>.CONNECTOR_AI_SCHEDULER_TOKEN}}` (référence de variable inter-services : la valeur n'est jamais affichée ni copiée). À défaut, copier-coller dans l'UI Railway (reveal local) sans passer par un chat ou un terminal.
2. `COMMERCE_RECONCILIATION_SCHEDULER_URL` : `https://avenqo-platform-sandbox.up.railway.app/internal/commerce/reconcile` (ou l'URL privée `http://<service>.railway.internal:8000/internal/commerce/reconcile` si c'est celle utilisée aujourd'hui). Elle ne doit **pas** contenir « disabled ».
3. Ne **jamais** mettre la sentinelle sur l'API : `require_internal_service_token` (`backend/app/dependencies/internal.py`) répond 503 si le token configuré est vide ou sentinelle, 401 si différent.
4. Redéployer le cron (variables → **Deploy**). Vérifier la ligne : **plus de `audit_disabled`** ; avec `SANDBOX_COMMERCE_SYNC_ENABLED` encore ≠ `true` côté cron : `status=disabled reason=sandbox_flag_off`. C'est l'état de repos sûr (aucun appel API).

### P3. Migration 0113 : confirmation directe, application, contrôle

**Confirmation en lecture seule** (rôle administrateur ou migrateur, `psql "$ALEMBIC_DATABASE_URL"` depuis un shell Railway — l'URL n'est jamais affichée). Chaque requête est protégée : sur une base à `0112`, `table_exists` vaut `false` et les droits valent `NULL` (pas d'erreur).

```sql
SELECT version_num FROM alembic_version;   -- attendu : 0113_scheduler_opt_in_retry (ou un successeur)

SELECT to_regclass('public.company_scheduler_opt_ins') IS NOT NULL AS table_exists;   -- t

SELECT relrowsecurity AS rls, relforcerowsecurity AS forced, pg_get_userbyid(relowner) AS table_owner
FROM pg_class WHERE oid = to_regclass('public.company_scheduler_opt_ins');             -- t | t | <rôle propriétaire>

SELECT policyname, permissive FROM pg_policies
WHERE schemaname = 'public' AND tablename = 'company_scheduler_opt_ins' ORDER BY 1;
-- company_scheduler_opt_ins_tenant_isolation | PERMISSIVE
-- platform_business_deny                     | RESTRICTIVE

SELECT has_table_privilege('avenqo_app', to_regclass('public.company_scheduler_opt_ins'), 'SELECT') AS app_select,   -- t
       has_table_privilege('avenqo_app', to_regclass('public.company_scheduler_opt_ins'), 'INSERT') AS app_insert,   -- f
       has_table_privilege('avenqo_app', to_regclass('public.company_scheduler_opt_ins'), 'UPDATE') AS app_update,   -- f
       has_table_privilege('avenqo_app', to_regclass('public.company_scheduler_opt_ins'), 'DELETE') AS app_delete,   -- f
       has_table_privilege('avenqo_platform', to_regclass('public.company_scheduler_opt_ins'), 'SELECT') AS platform_select;  -- f

SELECT data_type, column_default, is_nullable FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'commerce_connections' AND column_name = 'reconcile_failure_count';
-- integer | 0 | NO     (0 ligne = 0113 non appliquée)
```

Résultats mesurés sur PostgreSQL 16 local à la tête `0113` : identiques aux commentaires ci-dessus.

**Équivalent par script** (lecture seule ; s'appuie sur la même vérification que 0103-0107) :

```bash
ENVIRONMENT=sandbox python scripts/sandbox_db_verify.py check
```

Attendu : code de sortie 0, `summary.fail = 0`, lignes `alembic.applied.0113_scheduler_opt_in_retry … pass`, `schema.commerce_connections.reconcile_failure_count … pass`, `schema.company_scheduler_opt_ins … pass`, `rls.company_scheduler_opt_ins … pass`, `grants.avenqo_app.select.company_scheduler_opt_ins … pass` (+ `insert/update/delete` et `avenqo_platform` : `has=False expected=False`). Avant 0113 : `alembic.applied.0113… warn` (« pending: run `apply` ») et aucun `fail`. Le script prend l'URL dans l'ordre `ALEMBIC_DATABASE_URL`, `DATABASE_URL`, `DATABASE_PUBLIC_URL`. Un éventuel échec `data.*` (par exemple `sector_code`) relève de 0103-0107, pas de 0113.

**Application** (non destructive, additive ; le `downgrade` de 0113 est volontairement un no-op) :

```bash
ENVIRONMENT=sandbox python scripts/sandbox_db_verify.py apply --confirm-sandbox
```

Rôle/URL : **`ALEMBIC_DATABASE_URL` = l'URL du migrateur** (`avenqo_migrate`, qui passe en `SET ROLE` propriétaire via `options=-c role=…`, voir `alembic/env.py` et `docs/incident-38085288-rotation.md:87`). Jamais l'URL de l'API (`avenqo_app`, SELECT seulement : elle ne peut pas créer de table). Exécuter depuis un shell du service API Sandbox (`24a2afc3-…`) ou un poste ayant cette variable. Le `startCommand` de l'API **n'exécute pas Alembic** (`backend/docker-entrypoint.sh`) ; la migration est toujours manuelle.

**Confirmation par l'API** : `GET <URL API>/api/v1/ready` → `migrations: "ok"` (avant : `"pending"`, `status` dégradé ; le healthcheck Railway est `/api/v1/health`, donc aucun déploiement n'est bloqué). Côté cron : `api_status=migration_pending` disparaît au run suivant, **sans redéploiement** (la présence du schéma est revérifiée à chaque run, pas mise en cache).

### P4. Variables Railway, dans l'ordre

Valeurs non secrètes uniquement ; `CONNECTOR_AI_SCHEDULER_TOKEN` n'est désigné que par son nom. Une variable à la fois, redéploiement du service concerné après chaque changement. Les lignes 1-3 sont déjà faites en P2. Les noms et défauts viennent de `backend/app/config/settings.py` et de `scheduler_http.py`.

| Ordre | Service | Variable | Valeur | Remarque |
|---|---|---|---|---|
| 1 | cron commerce | `CONNECTOR_AI_SCHEDULER_TOKEN` | **secret, valeur identique à l'API** (référence `${{…}}`) | jamais `DISABLED_BY_AUDIT` / `disabled` (P2) |
| 2 | cron commerce | `COMMERCE_RECONCILIATION_SCHEDULER_URL` | `https://avenqo-platform-sandbox.up.railway.app/internal/commerce/reconcile?dry_run=true` | le `?dry_run=true` reste jusqu'à P6/P7 ; pas de « disabled » dans l'URL |
| 3 | cron commerce | `ENVIRONMENT` | `sandbox` | |
| 4 | API | `ENVIRONMENT` | `sandbox` | déjà le cas |
| 5 | API | `COMMERCE_RECONCILIATION_ENABLED` | `true` (ou non défini) | kill switch ; seules des valeurs explicites « false » le coupent |
| 6 | API | `COMMERCE_RECONCILIATION_COMPANY_OPT_IN` | **non défini** | en sandbox l'opt-in est requis |
| 7 | API | `SANDBOX_COMMERCE_SYNC_ENABLED` | `true` | **décision propriétaire** : appels sortants réels vers les boutiques **opt-in** ; active aussi les autres chemins de sync commerce de la Sandbox |
| 8 | cron commerce | `COMMERCE_RECONCILIATION_ENABLED` | `true` (ou non défini) | |
| 9 | cron commerce | `SANDBOX_COMMERCE_SYNC_ENABLED` | `true` | à placer **après** P3/P5 si on veut rester muet jusque-là |
| 10 | API | `CONNECTOR_AI_SCHEDULER_TOKEN` | **inchangé** | doit rester la valeur réelle ; jamais la sentinelle |
| 11 | API | `CONNECTOR_AI_EVALUATION_BATCH_SIZE` | non défini (20) ; `5` pour un démarrage doux | borné 1–200 |
| 12 | cron Connector AI | `CONNECTOR_AI_SCHEDULER_ENABLED` | `true` (ou non défini) | kill switch du cron ; HTTP 200 déjà observé |
| 13 | cron Connector AI | `CONNECTOR_AI_SCHEDULER_URL` | **inchangé** (`…/internal/connector-ai/evaluate`, `http(s)` obligatoire) | ne pas y mettre « disabled » |
| 14 | cron Connector AI | `CONNECTOR_AI_SCHEDULER_TOKEN` | **inchangé** | |
| 15 | cron commerce (P7) | `COMMERCE_RECONCILIATION_SCHEDULER_URL` | même URL **sans** `?dry_run=true` | uniquement après un dry-run conforme (P6) |

Autres variables (`COMMERCE_RECONCILIATION_BATCH_SIZE`, `_MAX_ATTEMPTS`, `_BACKOFF_SECONDS`) : ne rien définir (25 / 5 / 900).

**À ne pas changer** : la logique sentinelle (`scheduler_http.py`) ; ne pas désactiver la RLS ni utiliser un rôle superuser/BYPASSRLS ; ne pas définir `COMMERCE_RECONCILIATION_COMPANY_OPT_IN=false` (supprime l'exigence d'opt-in en Sandbox : `settings.py:796-799`) ; ne rien changer en Production.

### P5. Opt-in d'**une** entreprise de test (idempotent, avec retrait)

`avenqo_app` est SELECT seulement et la table est en FORCE RLS : un tenant ne peut pas s'auto-activer. L'écriture se fait avec **un rôle membre du propriétaire de la table** (`table_owner` de P3), jamais avec un superuser ni un rôle BYPASSRLS.

1. **Choisir** l'entreprise (lecture seule ; `companies` n'a pas de RLS ; ne sélectionne aucun secret) :

```sql
SELECT id, name, slug, status, subscription_plan, created_at
FROM companies
WHERE status = 'ACTIVE' AND (name ILIKE '%test%' OR slug ILIKE '%test%')
ORDER BY created_at DESC LIMIT 20;
```

   Vérifier visuellement que c'est **votre** entreprise de test (boutique Shopify/WooCommerce de test) et noter son `id` : `<COMPANY_UUID>`.

2. **Contrôler le rôle** (doit répondre `rolsuper = f` et `rolbypassrls = f` ; sinon **arrêter**) :

```sql
SELECT current_user, r.rolsuper, r.rolbypassrls FROM pg_roles r WHERE r.rolname = current_user;
SELECT pg_has_role(current_user, pg_get_userbyid(relowner), 'MEMBER') AS can_become_owner
FROM pg_class WHERE oid = to_regclass('public.company_scheduler_opt_ins');   -- t
```

3. **Insérer** (rejouable) — remplacer `<TABLE_OWNER>` par la valeur de P3 et `<COMPANY_UUID>` (deux fois) :

```sql
BEGIN;
SET LOCAL ROLE <TABLE_OWNER>;
SELECT set_config('app.current_company_id', '<COMPANY_UUID>', true);   -- obligatoire : FORCE RLS s'applique aussi au propriétaire
INSERT INTO company_scheduler_opt_ins (company_id, job)
VALUES ('<COMPANY_UUID>', 'commerce_reconciliation')
ON CONFLICT DO NOTHING;
SELECT company_id, job, enabled_at FROM company_scheduler_opt_ins;     -- exactement 1 ligne
COMMIT;
```

4. **Retirer** (rollback) :

```sql
BEGIN;
SET LOCAL ROLE <TABLE_OWNER>;
SELECT set_config('app.current_company_id', '<COMPANY_UUID>', true);
DELETE FROM company_scheduler_opt_ins
WHERE company_id = '<COMPANY_UUID>' AND job = 'commerce_reconciliation';
COMMIT;
```

Vérifié localement sur PostgreSQL 16 avec `SET ROLE avenqo_owner` (NOLOGIN, NOBYPASSRLS) : le double `INSERT … ON CONFLICT DO NOTHING` laisse 1 ligne, le `DELETE` ramène à 0 ; sans `set_config`, l'insertion échoue (`new row violates row-level security policy`). Remarque : sans `set_config`, un `SELECT` sur la table renvoie aussi 0 ligne (FORCE RLS) : pour savoir quelles entreprises sont activées, utiliser `companies=` de la réponse de dry-run (P6).

### P6. Dry-run avant activation

Depuis un shell du **service API Sandbox** (`railway ssh --service <service API>` ; l'image contient `curl`, `backend/Dockerfile:23-28`). Le token est lu depuis l'environnement du conteneur et n'apparaît jamais (ne pas activer `set -x`) :

```bash
curl -sS -X POST "http://127.0.0.1:8000/internal/commerce/reconcile?dry_run=true" \
  -H "X-Avenqo-Scheduler-Token: ${CONNECTOR_AI_SCHEDULER_TOKEN}" \
  -w '\nhttp_status=%{http_code}\n'
```

Méthode `POST`, chemin `/internal/commerce/reconcile`, en-tête `X-Avenqo-Scheduler-Token` (nom en dur dans `scheduler_http.py`), variable `CONNECTOR_AI_SCHEDULER_TOKEN`. Prérequis : `SANDBOX_COMMERCE_SYNC_ENABLED=true` sur l'API (sinon `status=sandbox_guard`) et 0113 appliquée (sinon `status=migration_pending`).

Réponse attendue (1 entreprise opt-in, N connexions éligibles) :

```json
{"status":"ok","dry_run":true,"companies":1,"candidates":N,"claimed":0,"skipped":0,"failed":0,"dead_lettered":0}
```
`http_status=200`. Via le cron (même chose, ≤ 15 min) : `AVENQO_CRON_RESULT job=commerce_reconciliation status=ok … claimed=0 http_status=200 … api_status=ok candidates=N companies=1 dry_run=true`, et côté API le log `Commerce reconciliation scheduler trigger completed status=ok dry_run=True companies=1 candidates=N claimed=0 …`.

**Ce qui prouve que rien n'a été réservé ni synchronisé** : `claimed=0` et `dry_run=true` dans la réponse et dans le log ; le code du dry-run (`CommerceSyncRunner.reconcile_report`) ne réserve (pas de bail, pas de `SYNCING`), ne synchronise et n'écrit aucun compteur (testé : `_ReserveOnlyService.synchronized == []`). Contrôle SQL avant/après (rôle propriétaire, même `set_config` que P5) : le nombre de lignes `SYNCING` et `max(sync_started_at)` ne bougent pas.

```sql
SELECT count(*) FILTER (WHERE status = 'SYNCING') AS syncing, max(sync_started_at) AS last_started
FROM commerce_connections WHERE company_id = '<COMPANY_UUID>';   -- après `SET LOCAL ROLE` + `set_config` comme en P5
```

Si `candidates` est celui attendu **et** `companies=1` (uniquement l'entreprise de test) : P7. Sinon : P5 retrait.

### P7. Run réel (1 entreprise), puis surveillance

Retirer `?dry_run=true` de `COMMERCE_RECONCILIATION_SCHEDULER_URL` (cron commerce) et redéployer. Premier run attendu : `status=ok … claimed=N http_status=200 … api_status=ok candidates=N companies=1 dry_run=false`. Second run : `claimed` ne doit pas exploser ; `skipped>0` = syncs en cours (normal) ; `failed>0` doit rester rare ; `dead_lettered>0` = connexions parquées après `MAX_ATTEMPTS` (voir C6).

### P8. Vérification après chaque étape et rollback

| Après | Doit être vrai | Sinon / rollback |
|---|---|---|
| P1 | Deployments : commit `4790c70f` ; `--check` → `status=ok` ; prochain run : plus de ligne sans `api_status`/`candidates` pour un `status=ok` | rebrancher l'ancienne branche notée ; ou conserver les variables parquées (P2 rollback) |
| P2 | plus de `audit_disabled` ; `reason=sandbox_flag_off` | remettre `CONNECTOR_AI_SCHEDULER_TOKEN=DISABLED_BY_AUDIT` **sur le cron commerce seulement** → `audit_disabled`, exit 0, aucun appel |
| P3 | `sandbox_db_verify.py check` : `fail=0` ; SQL P3 comme attendu ; `/ready` → `ok` | ne pas défaire la migration (downgrade no-op, le code reste compatible) |
| P4 | kill switch `COMMERCE_RECONCILIATION_ENABLED=true` ; avant opt-in : `api_status=ok candidates=0 companies=0` (ou `migration_pending` si P3 manque) | `COMMERCE_RECONCILIATION_ENABLED=false` sur API **et** cron → `reason=kill_switch` (secondes) |
| P5 | 1 seule ligne (SQL P5) | `DELETE` P5 : 0 entreprise = 0 appel en Sandbox |
| P6 | `claimed=0 dry_run=true`, `candidates` attendu, `SYNCING` inchangé | remettre/laisser `?dry_run=true` |
| P7 | `status=ok claimed=N`, pas de `failed` répété | repasser `?dry_run=true`, `DELETE` P5, puis `SANDBOX_COMMERCE_SYNC_ENABLED=false` (cron **et** API) |

Rollback global : (1) `COMMERCE_RECONCILIATION_ENABLED=false` (cron + API) ; (2) `?dry_run=true` ; (3) `DELETE` de l'opt-in ; (4) `SANDBOX_COMMERCE_SYNC_ENABLED=false` ou token cron = `DISABLED_BY_AUDIT` ; (5) branche d'origine du service cron (Settings → Source) ; la migration 0113 reste en place (additive).

---

## A. Réponses d'audit

### A1. Pourquoi Commerce Reconciliation était `DISABLED_BY_AUDIT`

| | Constat |
|---|---|
| **Certain** | `DISABLED_BY_AUDIT` n'est ni un flag ni une variable : c'est une **valeur sentinelle** que le cron reconnaît dans `CONNECTOR_AI_SCHEDULER_TOKEN` (ou la valeur `disabled`, ou une URL contenant « disabled »). `scheduler_http.py:67-76` (`is_disabled_marker`), appliquée à `scheduler_http.py:355-363` : log `reason=audit_disabled`, exit 0, **aucun appel API**. C'est exactement ce que le propriétaire observe (`status=disabled reason=audit_disabled`). |
| **Certain** | Le marqueur est posé dans les variables Railway du service cron, pas dans le dépôt (aucun fichier du dépôt ne le définit comme valeur de déploiement). |
| **Certain (technique)** | Même sans le marqueur, la réconciliation ne pouvait **rien faire de correct** : `reconcile_active` (avant) ouvrait la session avec `apply_tenant_rls(session, UUID(int=0), bypass=True)` (`commerce_sync_runner.py:162` avant). Or la politique durcie n'a **plus de porte `app.bypass_rls`** (`tenant_rls.py:283-287` : `USING (company_id = avenqo_tenant_id())`). `bypass=True` ne fait donc rien : sous `avenqo_app` (NOBYPASSRLS, `postgres_app_role.py:22-24`) la requête candidates voit 0 ligne. Reproduit : `assert 0 == 2` (voir A6). |
| **Inféré (non documenté)** | Le cron a été neutralisé pendant l'audit d'isolation Sandbox du 2026-11-05 (commits `19f8105c`, `f5d97310`, `07994cc7`, `89564776` : garde « pas d'appels réels vers des boutiques en non-production ») et `3d638443` a rendu cette neutralisation propre (exit 0). Le texte exact du constat d'audit n'est dans aucun fichier du dépôt ; à confirmer par la personne qui a posé la valeur. |
| **Conclusion** | `DISABLED_BY_AUDIT` était une **mise en sommeil volontaire** ; derrière, le code était **de toute façon inopérant** (RLS-aveugle) et, une fois réactivé, aurait parcouru **toutes** les boutiques de **toutes** les entreprises sans consentement par entreprise. Les deux points sont corrigés (B). |

### A2. Flags de sync commerce

| Variable | Défaut | Lue où | Ce qu'elle bloque |
|---|---|---|---|
| `SANDBOX_COMMERCE_SYNC_ENABLED` | `false` | `settings.py:261` ; propriété `is_commerce_sync_allowed` `settings.py:802-808` (production/prod → toujours `True` ; sandbox/staging → la variable ; autres → `True`) ; côté cron `commerce_reconciliation_cron_trigger.py:24` (`sandbox_flag`) | **Toute** synchronisation commerce en Sandbox/Staging : cron (`status=disabled reason=sandbox_flag_off`, exit 0) **et** API (`run_reserved` + `reconcile_report` refusent). Doit être `true` **des deux côtés**. |
| **Nouveau** `COMMERCE_RECONCILIATION_ENABLED` | `true` | `settings.py:122` ; cron `commerce_reconciliation_cron_trigger.py:25` (`kill_switch`) | Kill switch dédié du cron commerce : `false` → cron `status=disabled reason=kill_switch`, route `status=disabled` (rien n'est réservé). |
| **Nouveau** `COMMERCE_RECONCILIATION_COMPANY_OPT_IN` | non défini | `settings.py:127`, `commerce_reconciliation_requires_company_opt_in` `settings.py:796-800` | `true` / non défini en sandbox-staging : seules les entreprises présentes dans `company_scheduler_opt_ins` (job `commerce_reconciliation`) sont traitées. Hors sandbox/staging : non requis par défaut (production inchangée). |
| **Nouveau** `COMMERCE_RECONCILIATION_{BATCH_SIZE,MAX_ATTEMPTS,BACKOFF_SECONDS}` | 25 / 5 / 900 | `settings.py:135-153` | Borne par run, essais consécutifs avant dead-letter, backoff exponentiel (plafond 6 h). |
| `CONNECTOR_AI_SCHEDULER_TOKEN` | vide | `dependencies/internal.py` | Partagé par les deux crons et toutes les routes `/internal/*`. Vide ou sentinelle → 503. |

**Flag par entreprise** : n'existait **pas**. Il existe maintenant sous forme de table `company_scheduler_opt_ins` (migration 0113), pas de colonne sur `companies` (pas de nouvelle écriture tenant, FORCE RLS conservé).

### A3. Rôles, grants et RLS (mesurés sur PG local, tête `0113`)

| Table | RLS / FORCE | `avenqo_app` | `avenqo_platform` | Politiques |
|---|---|---|---|---|
| `connector_dataset_evaluations` | oui / oui | S I U D | aucun | `*_tenant_isolation` (PERMISSIVE) + `platform_business_deny` (RESTRICTIVE) |
| `commerce_connections` | oui / oui | S I U D | aucun | idem |
| `normalized_commerce_records` | oui / oui | S I U D | aucun | idem |
| `commerce_raw_snapshots` | oui / oui | S I U D | aucun | idem |
| `commerce_webhook_receipts` | oui / oui | S I U D | aucun | idem |
| `commerce_oauth_states` | oui / oui | S I U D | aucun | idem |
| `datasets` (lu par l'évaluation) | oui / oui | S I U D | aucun | idem |
| `companies` | **non** | S I U D | colonnes ciblées | aucune |
| `company_scheduler_opt_ins` (0113) | oui / oui | **S seulement** | aucun | `*_tenant_isolation` + `platform_business_deny` |

- Politique tenant : `company_id = avenqo_tenant_id()` (`tenant_rls.py:283-287`), la fonction lit le GUC transactionnel `app.current_company_id` posé par `apply_tenant_rls` (`tenant_rls.py:45-50`, `:99-101`, `:122`). **Pas de backdoor** : `app.bypass_rls` n'est lu par aucune politique durcie.
- Rôles (`postgres_app_role.py:18-34`) : `avenqo_owner`, `avenqo_app`, `avenqo_migrate`, `avenqo_platform` = NOLOGIN NOSUPERUSER NOBYPASSRLS. Seul `avenqo_voice_resolver` a BYPASSRLS (résolution de numéros vocaux, hors périmètre). FORCE RLS s'applique aussi au propriétaire.
- `platform_business_deny` : politique RESTRICTIVE qui refuse tout opérateur plateforme sur les tables métier ; `avenqo_platform` n'a de toute façon aucun privilège de table.
- Conséquence structurante : la seule table lisible **sans** contexte tenant par `avenqo_app` est `companies` (ids). C'est la source d'énumération retenue (A4/B). Aucun rôle ni politique nouveaux : un migrateur restreint ne peut pas créer de rôle sur Sandbox, et on ne veut aucun BYPASSRLS.

### A4. Isolation multi-tenant

- Avant : aucune des deux boucles n'avait de contexte tenant ; l'isolation tenait « par accident » (zéro ligne visible).
- Après : une boucle **par entreprise** — énumération des ids `ACTIVE` dans `companies`, puis, par entreprise, `apply_tenant_rls(session, company_id)` **et** filtre explicite `company_id ==` (défense en profondeur) pour la claim, le traitement et la clôture. `connector_ai_evaluation_service.py:70-93` (`_company_ids`, `_claim_company`), `:164` (`_process`), `:233` (`_finish`) ; `commerce_sync_runner.py:190-255` (`reconcile_report`), `:257` (`_active_company_ids`), `:265` (`_company_candidates`), `:333` (`_record_outcome`).
- Le `company_id` vient uniquement de la table `companies` côté serveur ; jamais du payload HTTP. Les ids sont mélangés (`random.shuffle`) : partage équitable entre entreprises quand le lot est borné.
- Prouvé (PG, rôle `avenqo_app`) : chaque appel du dispatcher voit **uniquement** les évaluations de son entreprise ; l'échec de A n'altère pas B (`test_tenant_a_failure_never_touches_tenant_b`) ; une session sans contexte voit 0 ligne (`test_repro_without_tenant_context_avenqo_app_sees_no_due_work`) ; un tenant ne voit que sa ligne d'opt-in et ne peut pas écrire (`test_0113_tenant_sees_only_its_own_opt_in_and_cannot_write`).

### A5. Risques de doublons

| Mécanisme | Où | Verdict |
|---|---|---|
| Clé unique d'évaluation `(company_id, connection_id, dataset_id, dataset_generation)` | `connector_dataset_evaluation.py:29-34` | Une seule évaluation par génération ; insertion idempotente |
| Claim `SELECT … FOR UPDATE SKIP LOCKED` + `lease_token` + `lease_expires_at` | `connector_ai_evaluation_service.py` `_claim_company` | Deux crons simultanés ne prennent pas la même ligne ; bail expiré = reprise |
| Coalescence par `(connection, dataset)` | idem | Les anciennes générations deviennent `COALESCED` |
| `CommerceSyncService.reserve` : `FOR UPDATE` + statut `SYNCING` + heartbeat, timeout 3 min | `commerce_sync_service.py:154`, `:419-460` (`with_for_update` `:430`, `:455`, `CommerceSyncAlreadyRunning` `:439`) | Deux runs sur la même connexion : le 2ᵉ lève `AlreadyRunning`, compté `skipped` |
| Contraintes uniques sur enregistrements normalisés / snapshots / reçus webhook | `commerce_connection.py:34`, `:116`, `:157`, `:195` | Les ré-exécutions sont des upserts, pas des doublons de lignes |
| Chevauchement de crons | `deadline` bornée (connector 240 s, commerce 780 s) + `restartPolicy NEVER` | Un run ne déborde pas sur le suivant |
| Retries HTTP du cron | `scheduler_http.py` : 4 essais sur 502/503/504 seulement, jamais 401/403/404 | Peut rejouer un POST ; sans danger car la claim/reserve est idempotente |
| API externes (Shopify/Woo) | `CommerceSyncService.synchronize` lit des pages via les connecteurs du registre (`commerce_sync_service.py:280-330`). Je n'ai pas audité chaque connecteur pour exclure toute écriture sortante | Un run répété = lectures répétées ; coût borné par `BATCH_SIZE` et backoff. À confirmer par un run observé (voir D) |

Risque **résiduel** honnête : la réconciliation relit des boutiques réelles (quota/rate-limit fournisseurs). D'où l'opt-in par entreprise et le dry-run.

Nouveautés anti-doublon / anti-tempête : retry borné avec backoff exponentiel (`retry_delay_seconds`), dead-letter après `max_attempts` (`status=FAILED`, `decision='dead_letter'`, exclu des claims suivantes — l'enum PG natif n'a pas de valeur `DEAD_LETTER`, on évite donc d'altérer le type), compteur `commerce_connections.reconcile_failure_count` pour la réconciliation.

### A6. Pourquoi Connector AI renvoie `claimed=0` (cause exacte)

1. La route (avant) construisait le service avec la factory de sessions **sans** contexte tenant, et `_claim_due` faisait `session.scalars(select(ConnectorDatasetEvaluation).where(due_at <= now …).with_for_update(skip_locked=True))` (`connector_ai_evaluation_service.py:39-70` avant).
2. `connector_dataset_evaluations` est FORCE RLS `company_id = avenqo_tenant_id()` ; `avenqo_tenant_id()` renvoie NULL sans GUC → **le prédicat est faux pour toute ligne** ; `avenqo_app` ne peut pas contourner (NOBYPASSRLS, pas propriétaire, aucune porte `bypass_rls`).
3. La requête retourne 0 ligne, **sans erreur** : HTTP 200, `claimed=0`, `status=ok` côté cron. C'est un faux « tout va bien » : du travail dû existe bien, il est invisible.
4. `_process` et `_finish` (avant) étaient aveugles de la même façon, et `reconcile_active` aussi (A1). Hypothèses écartées par mesure : token faux (401 sinon), URL fausse (404 sinon), rien de dû (le test crée des lignes dues et un superuser les voit).

**Preuve échec → succès (même test, PG local, rôle `avenqo_app`, 3 entreprises avec du travail dû) :**

- Avant correctif, `tests/security/test_cron_schedulers_rls_postgres.py::test_repro_cron_flow_claims_due_work_of_every_company` :
  `AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox … claimed=0 http_status=200 …` alors que 3 lignes sont dues (assertion `claimed=3` en échec).
- Avant correctif, `test_repro_commerce_reconcile_is_rls_blind_without_tenant_context` : `assert 0 == 2` (2 connexions READY de 2 entreprises, 0 réservée).
- Après correctif : les deux passent ; la sortie du cron est `status=ok … claimed=3 http_status=200`, et les 3 évaluations passent `COMPLETED`, chacune traitée sous le contexte de sa propre entreprise.

---

## B. Ce qui a été changé

| Sujet | Implémentation |
|---|---|
| Énumération étroite + contexte par entreprise | `companies` (ids `ACTIVE`, seule table sans RLS) puis `apply_tenant_rls` par entreprise ; aucun nouveau rôle, aucune nouvelle politique permissive |
| Bail SKIP LOCKED | `FOR UPDATE SKIP LOCKED` par entreprise, `lease_token`, expiration |
| Retry / backoff / dead-letter | Connector AI : `CONNECTOR_AI_EVALUATION_MAX_ATTEMPTS` (5), `…_BACKOFF_SECONDS` (300) ; Commerce : voir A2 |
| Kill switch dédié par cron | `CONNECTOR_AI_SCHEDULER_ENABLED`, `COMMERCE_RECONCILIATION_ENABLED` (cron **et** API) |
| Comparaison de token | `dependencies/internal.py:21-45` : octets UTF-8 des deux côtés + `secrets.compare_digest` → 401 (jamais 500) sur non-ASCII ; la route Connector AI utilise désormais la même dépendance (avant : `compare_digest(str, str)` → `TypeError` → 500 sur non-ASCII) |
| Sentinelle refusée par l'API | token configuré vide **ou** sentinelle (`DISABLED_BY_AUDIT`, `disabled`, insensible à la casse/espaces) → 503 ; présentée par un client → 503 aussi |
| Commerce : seules les entreprises activées, idempotent | opt-in par entreprise (Sandbox/Staging), `reserve` (bail), `BATCH_SIZE`, backoff + dead-letter, `?dry_run=true` |
| Migration `0113_scheduler_opt_in_retry` | additive, idempotente, SQLite/PG ; table `company_scheduler_opt_ins` (FORCE RLS + `platform_business_deny`, `avenqo_app` en SELECT seul) ; colonne `commerce_connections.reconcile_failure_count` (défaut 0) ; **downgrade = no-op** (ne supprime rien, n'affaiblit ni RLS ni grants) |
| Sortie cron enrichie | `AVENQO_CRON_RESULT` ajoute (liste blanche, jamais de corps ni d'URL) `api_status`, `candidates`, `companies`, `skipped`, `failed`, `dead_lettered`, `dry_run` |

Tests (voir fin de document pour les résultats) : `tests/security/test_cron_schedulers_rls_postgres.py` (PG, rôles réels, 33 tests dont 8 avec la base à `0112` et le code au dernier commit : lectures/écritures ORM commerce, service commerce, `migration_pending` (runner, route HTTP, dry-run), Connector AI sans 0113, passage à 0113 sans redéploiement), `tests/backend/test_migration_0113_sqlite.py`, `test_internal_connector_ai.py`, `test_internal_commerce.py`, mises à jour des tests de tête de migration.

---

## C. Conditions ordonnées pour réactiver Commerce Reconciliation en Sandbox

Cette section C reste la référence détaillée ; la procédure à suivre, ordonnée et copiable, est « Pas à pas final » ci-dessus (en cas d'écart, c'est « Pas à pas final » qui prévaut).

Toutes les étapes ci-dessous sont **à exécuter par le propriétaire** (aucune n'a été faite : pas d'autorisation pour des écritures distantes ni des variables Railway). Ne jamais coller une valeur de secret dans un chat ni un ticket.

### C0. Prérequis de code

1. La PR est **fusionnée par le propriétaire** dans `integration/avenqo-sandbox-latest-20261113` (non fusionnée par l'agent) et la CI est verte.
2. Le service API Sandbox est redéployé sur ce commit. Les deux services cron (Dockerfile stdlib-only) sont redéployés sur ce commit aussi (nouveau `scheduler_http.py` : kill switch, extras).
3. **L'ordre de déploiement est libre** : ce code tourne correctement sur une base restée à `0112` (0113 non appliquée). La colonne `reconcile_failure_count` n'est volontairement **pas** un attribut mappé de `CommerceConnection` : aucun `select/insert/update` ORDINAIRE (routes commerce, services, outils Central AI commerce/plateforme/voix, ceo_command_center) ne la mentionne, y compris dans les `RETURNING`. Seul le runner de réconciliation la lit/écrit (instructions Core), après avoir vérifié sa présence. Tant que 0113 manque, la réconciliation répond **HTTP 200 `status=migration_pending`** (tous les compteurs à 0, rien n'est traité, y compris en dry-run) au lieu d'un 500, et les lectures de `company_scheduler_opt_ins` ne sont jamais tentées (table absente = aucune entreprise traitée). Connector AI ne dépend pas de 0113. La vérification est refaite à chaque run : dès que le propriétaire applique 0113, la réconciliation fonctionne **sans redéploiement**.

### C1. Migration 0113 sur Sandbox (avant toute variable)

Le `startCommand` Railway n'exécute **pas** Alembic : la migration est manuelle (comme pour 0103-0107).

1. Contrôle lecture seule, depuis un shell one-off du service API Sandbox (`ENVIRONMENT=sandbox`) :
   `python scripts/sandbox_db_verify.py check` → code 0, `summary.fail = 0`, avertissement attendu « 0113 pending ».
2. (Recommandé) snapshot/sauvegarde Railway du Postgres Sandbox. 0113 est additive ; la sauvegarde sert à la traçabilité.
3. Application : `ENVIRONMENT=sandbox python scripts/sandbox_db_verify.py apply --confirm-sandbox` (= `alembic upgrade head` sous verrou consultatif, avec contrôle avant/après « aucune ligne perdue »). L'URL d'Alembic doit être celle du migrateur (membre du rôle propriétaire), pas celle de l'API.
4. Re-contrôle : `python scripts/sandbox_db_verify.py check` → `fail = 0`, `alembic_current = ["0113_scheduler_opt_in_retry"]` ; `GET /api/v1/ready` → `migrations: "ok"`.
5. Vérification lecture seule des droits (rôle admin) :

```sql
SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'company_scheduler_opt_ins';   -- attendu : t | t
SELECT has_table_privilege('avenqo_app','company_scheduler_opt_ins','SELECT') AS app_select,
       has_table_privilege('avenqo_app','company_scheduler_opt_ins','INSERT') AS app_insert;           -- attendu : t | f
```

**Ordre** : libre pour le déploiement (voir C0.3). La migration 0113 reste **obligatoire avant d'activer** la réconciliation (opt-in, variables C2, runs réels) : sans elle, la route répond `migration_pending` et ne traite rien. Si l'API est déployée avant 0113, la ligne du cron affichera `api_status=migration_pending` : c'est le signal « appliquer 0113 », pas une panne. Connector AI n'est pas concerné par 0113.

### C2. Variables (valeurs non secrètes ; ne jamais afficher le token)

**API Sandbox** (service `avenqo-platform-sandbox`) :

| Variable | Valeur |
|---|---|
| `ENVIRONMENT` | `sandbox` |
| `SANDBOX_COMMERCE_SYNC_ENABLED` | `true` (décision propriétaire : appels sortants réels vers les boutiques **opt-in**) |
| `COMMERCE_RECONCILIATION_ENABLED` | `true` (ou non défini) |
| `COMMERCE_RECONCILIATION_COMPANY_OPT_IN` | non défini (= requis en sandbox) |
| `COMMERCE_RECONCILIATION_BATCH_SIZE` / `…_MAX_ATTEMPTS` / `…_BACKOFF_SECONDS` | `25` / `5` / `900` (valeurs par défaut, ne rien définir) |
| `CONNECTOR_AI_SCHEDULER_TOKEN` | **valeur réelle inchangée** (jamais `DISABLED_BY_AUDIT` / `disabled`) |

**Cron `avenqo-commerce-reconciliation-cron`** :

| Variable | Valeur |
|---|---|
| `ENVIRONMENT` | `sandbox` |
| `SANDBOX_COMMERCE_SYNC_ENABLED` | `true` |
| `COMMERCE_RECONCILIATION_ENABLED` | `true` (ou non défini) |
| `CONNECTOR_AI_SCHEDULER_TOKEN` | **la même valeur réelle que l'API** (c'est probablement ici que figure aujourd'hui la sentinelle `DISABLED_BY_AUDIT`) — la restaurer par référence de variable/copie interne Railway, sans l'afficher |
| `COMMERCE_RECONCILIATION_SCHEDULER_URL` | **d'abord** `<URL actuelle>/internal/commerce/reconcile?dry_run=true`, puis (C5) sans `?dry_run=true`. L'URL actuelle ne doit pas contenir « disabled » |

Une seule variable à la fois ; un redéploiement du cron est nécessaire pour qu'elle soit prise en compte.

### C3. Activer une première entreprise (opt-in)

Choisir **une** entreprise de test (la sienne, boutique de test Shopify/Woo). Avec un rôle administrateur/propriétaire (jamais `avenqo_app`, qui n'a pas le droit d'écrire) :

```sql
BEGIN;
SELECT set_config('app.current_company_id', '<COMPANY_UUID>', true);   -- requis : FORCE RLS s'applique au propriétaire
INSERT INTO company_scheduler_opt_ins (company_id, job)
VALUES ('<COMPANY_UUID>', 'commerce_reconciliation')
ON CONFLICT DO NOTHING;
COMMIT;
```

Vérifié localement avec `SET ROLE avenqo_owner` (NOBYPASSRLS) : réussit avec `set_config`, **échoue** sans (`new row violates row-level security policy`). Retrait : même schéma avec `DELETE … WHERE company_id = '<COMPANY_UUID>' AND job = 'commerce_reconciliation'`.

### C4. Pré-contrôle lecture seule (SQL)

Exécuter avant le premier run (rôle administrateur) :

```sql
-- 1) Entreprises activées (doit être exactement l'entreprise de test)
SELECT company_id, job, enabled_at FROM company_scheduler_opt_ins ORDER BY enabled_at;

-- 2) Connexions éligibles et leur état (aucun secret n'est sélectionné)
SELECT company_id, provider, status, error_category, reconcile_failure_count, sync_failed_at
FROM commerce_connections
WHERE provider IN ('shopify','woocommerce') AND encrypted_credentials IS NOT NULL
ORDER BY company_id, provider;

-- 3) Rien ne doit être en cours
SELECT count(*) AS syncing FROM commerce_connections WHERE status = 'SYNCING';
```

(Selon la session, FORCE RLS peut masquer les lignes métier au rôle administrateur : poser `set_config('app.current_company_id', '<UUID>', true)` pour l'entreprise inspectée, ou utiliser le rôle propriétaire de la migration, comme en C3.)

### C5. Dry-run d'abord, puis réel

1. Déployer le cron avec l'URL `…/internal/commerce/reconcile?dry_run=true`.
2. Attendre un run planifié (`*/15 * * * *`). Attendu, une seule ligne :
   `AVENQO_CRON_RESULT job=commerce_reconciliation status=ok environment=sandbox … claimed=0 http_status=200 … api_status=ok candidates=<N> companies=<1> dry_run=true`
   - `claimed=0` + `dry_run=true` : rien n'a été réservé ni synchronisé (prouvé en test).
   - `companies` = nombre d'entreprises opt-in ; `candidates` = connexions qui seraient traitées.
3. Si `candidates` correspond à l'attendu (et uniquement l'entreprise de test) : retirer `?dry_run=true` de l'URL, redéployer.
4. Premier run réel attendu : `status=ok … claimed=<N> … dry_run=false` (`dry_run=false` après retrait du paramètre). Côté API, le log `Commerce reconciliation scheduler trigger completed status=ok dry_run=False companies=1 candidates=… claimed=… skipped=… failed=… dead_lettered=…` doit coïncider dans la même minute.
5. Second run : `claimed` ne doit pas exploser ; `skipped>0` indique des syncs encore en cours (normal), `failed>0` doit rester rare.

### C6. Lecture de `AVENQO_CRON_RESULT`

| Ligne | Sens |
|---|---|
| `status=ok … claimed=N` | L'API a répondu 200 ; `N` = connexions réservées. Preuve réelle seulement avec `http_status=200` |
| `status=ok … api_status=disabled` | Kill switch API actif : rien traité (`claimed=0`) |
| `api_status=migration_pending` | Migration 0113 pas encore appliquée à la base : rien n'est traité (HTTP 200). Appliquer C1 ; aucun redéploiement nécessaire |
| `api_status=sandbox_guard` | `SANDBOX_COMMERCE_SYNC_ENABLED` pas à `true` **côté API** |
| `status=disabled reason=kill_switch` | Kill switch côté cron |
| `status=disabled reason=audit_disabled` | Sentinelle dans le token ou l'URL du cron (encore parqué) |
| `status=disabled reason=sandbox_flag_off` | `SANDBOX_COMMERCE_SYNC_ENABLED` absent/false côté cron |
| `status=failed http_status=401 hint=token_mismatch_with_api` | Tokens différents entre cron et API (ou non ASCII) |
| `status=failed http_status=503` | Token API vide ou sentinelle |
| `dead_lettered>0` | Connexions parquées après `MAX_ATTEMPTS` échecs consécutifs ; remise à zéro volontaire : `UPDATE commerce_connections SET reconcile_failure_count = 0 WHERE id = '<UUID>'` (rôle propriétaire + `set_config` du tenant) |

### C7. Rollback (du plus rapide au plus complet)

1. **Kill switch** (secondes, sans toucher au code) : `COMMERCE_RECONCILIATION_ENABLED=false` sur le cron **et** l'API → `status=disabled reason=kill_switch`.
2. **Dry-run permanent** : remettre `?dry_run=true` dans l'URL du cron.
3. **Retirer l'entreprise** : `DELETE FROM company_scheduler_opt_ins …` (C3) ; en Sandbox, 0 entreprise = 0 appel.
4. **Reparquer** : `SANDBOX_COMMERCE_SYNC_ENABLED=false` (cron et API) ou token cron = `DISABLED_BY_AUDIT` (le cron sort 0 sans appel ; l'API refuse la sentinelle en 503).
5. **Migration** : ne pas défaire. Le `downgrade` de 0113 est volontairement un no-op (la table, la colonne, FORCE RLS et les grants restent), un retour en arrière du code reste compatible.

---

## D. Verdict honnête

- **Connector AI** : la cause de `claimed=0` est **certaine et corrigée** (claim aveugle à la RLS). Une fois le code déployé, le cron existant (token réel, `status=ok`) commencera à traiter le travail dû : le **premier run peut afficher `claimed=N` élevé** (backlog accumulé depuis le début). Chaque évaluation passe par `TrainingDispatcher.evaluate_connector_dataset` (qui peut lancer des jobs IA internes) : le backlog peut donc consommer du calcul Sandbox ; `CONNECTOR_AI_EVALUATION_BATCH_SIZE` borne chaque run. Je n'ai pas mesuré ce coût sur des données Sandbox réelles. Si on veut un démarrage doux, mettre temporairement `CONNECTOR_AI_EVALUATION_BATCH_SIZE=5` sur l'API.
- **Commerce Reconciliation** : **prête à être réactivée de façon contrôlée, pas à être activée largement**. Ce qui est démontré : bail sans doublon (runs chevauchants), isolation tenant sous `avenqo_app`, opt-in par entreprise, dry-run sans effet, kill switch, backoff + dead-letter, migration non affaiblissante. Ce qui **n'est pas** démontré : le comportement face à de **vraies** API Shopify/WooCommerce (quotas, latence, cas d'erreur réels) — les tests PG remplacent l'appel fournisseur par un service qui prend le vrai bail mais ne contacte personne. La première activation doit donc rester : 1 entreprise de test, dry-run, puis un run réel observé.
- **Limites connues** : (1) `companies` est la seule source d'énumération non-RLS : le coût croît linéairement avec le nombre d'entreprises `ACTIVE` (négligeable en Sandbox ; à reconsidérer à grande échelle avec une table d'index de travail dédiée) ; (2) le dead-letter d'évaluation est un état (`FAILED` + `decision='dead_letter'`), pas une valeur d'enum, pour ne pas modifier un type PG natif ; (3) un opérateur doit écrire l'opt-in avec le rôle propriétaire — c'est voulu, un tenant ne peut pas s'auto-activer ; (4) aucun effet sur la **production** : l'opt-in n'est requis qu'en sandbox/staging par défaut, et `is_commerce_sync_allowed` reste inchangé.

## E. Résultats de validation locale

Voir la section « Résultats » ajoutée en fin de PR (commandes exactes, compte de tests, secret guard / gitleaks / `check_secrets`).
