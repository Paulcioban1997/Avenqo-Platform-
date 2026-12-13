---
cursor:
  subagentId: "bc-815c63a1-f493-513b-b2a6-f58e3f00c1de"
---

# Crons Sandbox (Connector AI + Commerce Reconciliation) — audit, correctif RLS et réactivation sûre

Périmètre : **Sandbox uniquement**. Rien n'a été exécuté contre `api.avenqo.ca`, FISQORA, Railway ou une base distante. Toutes les preuves viennent d'un PostgreSQL 16 local avec les migrations jusqu'à `0113` et les vrais rôles `avenqo_app` / `avenqo_owner` / `avenqo_platform` (NOLOGIN, NOBYPASSRLS). Aucun contournement RLS n'a été utilisé ou ajouté.

Branche : `cursor/crons-rls-claim-fix-c1de` (base `origin/integration/avenqo-sandbox-latest-20261113`, tip `9871d9cf`, aucun force-push, PR non fusionnée).

Les références `fichier:ligne` ci-dessous visent le code **de l'état corrigé** sauf mention « (avant) » = `HEAD` de l'intégration avant correctif (`git show 9871d9cf:<fichier>`).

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
