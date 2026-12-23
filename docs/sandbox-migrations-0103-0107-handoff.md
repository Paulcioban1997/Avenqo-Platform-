# Sandbox — migrations 0103 à 0107 : vérification et application (transmission ChatGPT / Railway)

Périmètre : **AVENQO Sandbox uniquement** (jamais Production, jamais FISQORA).
Aucune donnée n'est supprimée, aucun RLS n'est contourné, aucun secret n'est écrit ici.

## 1. Ce qui est déjà prouvé (sans accès Railway)

- `GET https://avenqo-platform-sandbox.up.railway.app/api/v1/ready` renvoyait `migrations: "ok"` avec `git_sha=ba188fc1…`.
  `/ready` compare `alembic_version` au head du code déployé : la base Sandbox était donc à **0105** (head de `ba188fc1`), donc 0103, 0104 et 0105 sont appliquées.
- La PR de ce chantier ajoute **0106** et **0107** (voir §2) ; elles sont **à appliquer** après déploiement.
- Preuves CI/local (PostgreSQL 16, bases jetables) : base vierge → head, head ×2 (idempotent), 0102 → head par étapes avec données conservées, downgrade sans perte de données puis ré-upgrade, grants de colonnes exacts du rôle `avenqo_platform`, FORCE RLS sur toutes les tables tenant, détection de régression par le script, SQLite compatible.

## 2. Ce que changent 0106 et 0107 (additif, réversible)

| Révision | Effet | Pourquoi |
|---|---|---|
| `0106_platform_self_ui_preferences` | `GRANT UPDATE (ui_preferences, updated_at) ON users TO avenqo_platform` (aucun SELECT) | Sans cela, la sauvegarde du thème d'un Super Admin échouait en `42501` sur PostgreSQL (prouvé par test). |
| `0107_users_platform_self_row_rls` | `ENABLE ROW LEVEL SECURITY` sur `users` + une policy permissive `users_non_platform_access` (comportement inchangé hors contexte plateforme) | Constat : depuis 0102, les policies « ligne propre » de `users` étaient **inertes** (RLS jamais activé sur `users`), donc `avenqo_platform` pouvait lire `email` et les colonnes MFA chiffrées de tous les utilisateurs. Après 0107 : une seule ligne visible (la sienne). Pas de FORCE : le propriétaire de la table garde son accès. |

Retour arrière sans perte : `alembic downgrade 0106_platform_self_ui_preferences` (0107 seul) ou `0105_user_ui_preferences`. Aucune colonne ni ligne n'est jamais supprimée (0105 ne supprime plus `users.ui_preferences` au downgrade).

## 3. Opérations restantes (dans cet ordre)

Prérequis : la PR est fusionnée et l'API Sandbox est redéployée sur ce commit (l'image contient `alembic/` et `scripts/`). Le `startCommand` Railway **n'exécute pas Alembic** : les migrations sont manuelles. Entre le déploiement et l'étape 3, `/ready` répond `migrations: "pending"` (état `degraded`) ; le healthcheck Railway utilise `/api/v1/health`, le déploiement n'est donc pas bloqué.

Cible attendue (vérifier avant toute commande) : projet Railway `062bbe91-…`, environnement Sandbox `e5adc24d-…`, service API Sandbox `24a2afc3-…`, variable `ENVIRONMENT=sandbox`. **Si l'un d'eux diffère : arrêter.**

1. **Contrôle lecture seule** (shell/one-off sur le service API Sandbox ; l'URL de base vient de l'environnement du service, ne jamais l'afficher) :
   `python scripts/sandbox_db_verify.py check`
   Attendu : code de sortie 0 ; `summary.fail = 0` ; warnings attendus : `alembic.applied.0106…`, `alembic.applied.0107…`, `alembic.at_head`, `rls.users.self_row_policies_effective` (« 0107 pending »), et éventuellement `rls.tables_absent` (voir §5). `alembic_current` = `["0105_user_ui_preferences"]`.
2. **Sauvegarde** (recommandée, non bloquante) : sauvegarde/snapshot Railway du Postgres Sandbox avant l'étape 3. Les migrations sont additives, la sauvegarde ne sert qu'à la traçabilité.
3. **Application** :
   `ENVIRONMENT=sandbox python scripts/sandbox_db_verify.py apply --confirm-sandbox`
   (équivaut à `alembic upgrade head` sous verrou consultatif, avec contrôle avant/après et vérification qu'aucun compteur de lignes ne baisse). Le script refuse `production`/`prod`/`live`, un `ENVIRONMENT` vide et l'absence de `--confirm-sandbox` (code 2). Rejouable sans risque.
   Attendu : code 0 ; `apply.alembic_upgrade_head=pass`, `apply.no_row_loss=pass`, `apply.post_verification=pass` ; `facts.after.facts.alembic_current = ["0107_users_platform_self_row_rls"]`.
4. **Re-contrôle** : `python scripts/sandbox_db_verify.py check` → `fail = 0`, aucun warning `pending`, `rls.users.self_row_policies_effective = pass`.
5. **Runtime** : `GET /api/v1/ready` → `migrations: "ok"`, `database: "ok"`.
6. **Smoke fonctionnel** (si une session de test existe) :
   - connexion d'un utilisateur entreprise (login + `/auth/me`) : inchangé ;
   - Super Admin : `/platform/overview` charge ; `PUT /api/v1/theme-preferences` renvoie 200 (avant : 500) ;
   - aucune erreur `42501` ni `permission denied for table users` dans les logs de l'API sur 15 minutes.
7. **En cas d'anomalie après 0107** (connexion ou Super Admin cassés) : `ALEMBIC_DATABASE_URL=<url sandbox> alembic downgrade 0106_platform_self_ui_preferences`, signaler, ne pas insister.

## 4. Les deux services PostgreSQL (après mises à jour de sécurité)

Pour **chaque** service Postgres rattaché à Sandbox, en lecture seule (connecteur Railway ou `psql`) :

```sql
SHOW server_version;
SHOW data_checksums;
SELECT current_database(), current_user;
SELECT version_num FROM alembic_version;                 -- une seule ligne attendue
SELECT rolname, rolsuper, rolbypassrls, rolcanlogin
  FROM pg_roles WHERE rolname LIKE 'avenqo\_%' ORDER BY 1; -- aucun superuser/bypassrls sauf avenqo_voice_resolver (BYPASSRLS voulu)
SELECT relname, relrowsecurity, relforcerowsecurity
  FROM pg_class WHERE relname IN ('users','crm_clients','datasets','company_sector_evidence','audit_log_entries');
SELECT count(*) FROM pg_constraint WHERE NOT convalidated;   -- 0 attendu
```

Le script `check` ci-dessus couvre déjà rôles, RLS, grants et intégrité sur la base à laquelle `DATABASE_URL` pointe. Lancer `check` (jamais `apply`) sur un second service seulement s'il héberge une base Avenqo Sandbox ; sinon se limiter aux requêtes ci-dessus.

Résultats attendus : version serveur = celle de la mise à jour de sécurité annoncée ; extensions/rôles inchangés ; `alembic_version` 1 ligne ; RLS `t/t` sur les tables tenant ; `users` : `relrowsecurity = t` après 0107 (`relforcerowsecurity = f` voulu).

## 5. Constats connus à ne pas confondre avec une panne

- `rls.tables_absent` (warning) : `crm_leads`, `crm_opportunities`, `crm_activities`, `crm_contacts`, `product_reservations` figurent dans la liste RLS du code mais aucune migration Alembic ne les crée sur une base 100 % Alembic. Si elles existent en Sandbox (créées autrement), `check` les valide comme protégées ; sinon le warning est attendu. Aucune action de ce chantier.
- Un utilisateur avec `platform_role` mais `is_platform_admin = false` ne peut pas enregistrer son thème (la policy `platform_self_mfa` exige `is_platform_admin`) ; les comptes Super Admin provisionnés par les scripts ont les deux. Hors périmètre.

## 6. Ce que le script ne fait jamais

Pas de suppression, pas de `TRUNCATE`, pas de création/modification de rôle, pas de `BYPASSRLS`, pas de lecture de contenu métier (uniquement des comptages par entreprise en liant le contexte de chaque entreprise, comme l'application), pas d'affichage d'URL ni de secret. En mode `check`, chaque requête s'exécute dans une transaction `READ ONLY`.
