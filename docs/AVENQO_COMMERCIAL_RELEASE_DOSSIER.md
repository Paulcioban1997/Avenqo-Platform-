# AVENQO — dossier de publication commerciale (Sandbox & Production)

Date: 2026-12-22 America/Toronto  
Branche candidate: `cursor/avenqo-commercial-release-9d53` (PR #252, `MERGEABLE`)  
Décision actuelle:
- **CI native & sécurité native**: **PASS** (commit `d761e7e0`, à re-valider sur le nouveau HEAD après polish Cosmic Premium)
- **CrowdStrike Falcon Cloud Security**: **BLOCKED** (licence externe `FALCON_CLIENT_ID` / `FALCON_CLIENT_SECRET` / `FALCON_CID` absente)
- **Sandbox (`sandbox.avenqo.ca`)**: **EN PRÉPARATION** (catalogue Stripe Test incomplet + sauvegarde DB + merge PR #252 + migrations `0114`–`0119` + tests authentifiés)
- **Production (`avenqo.ca`)**: **NO-GO** jusqu'à certification Sandbox complète et **GO explicite du propriétaire**

## 1. Provenance et plan de sortie Pillow (`CVE-2026-137940`)

- **Avis**: `CVE-2026-137940` / `GHSA-rr9w-vmjp-9cg9` (CWE-190, `MODERATE`, `INT32_MIN / -1` et `% -1` dans `src/_imagingmath.c` provoquant `SIGFPE`).
- **Commit officiel amont**: `python-pillow/Pillow@f1d7ae17507a9131ee5f7599dd045a6ef4d40e08` (PR #10641, `13.1.0.dev0`), auteur Aaron Elijah Mars, fusionné le `2026-11-27T02:23:51Z`, **signature PGP GitHub vérifiée (`verified: true`)**.
- **Patch C vérifié**:
  - `DIV_I`: `((v2) == 0) ? 0 : ((v2) == -1 && (v1) == INT32_MIN) ? INT32_MIN : (v1) / (v2)`
  - `MOD_I`: `((v2) == 0 || (v2) == -1) ? 0 : (v1) % (v2)`
- **Preuve d'exécution**: dans un conteneur Linux `python:3.11-slim`, le PoC `INT32_MIN / -1` et `INT32_MIN % -1` retourne `div=-2147483648, mod=0` sans crash ; `pip-audit --vulnerability-service osv` retourne `No known vulnerabilities found` (ce résultat ne repose donc pas sur la seule absence de la version dans la base PyPI).
- **Remplacement futur obligatoire (jalon Pillow `13.1.0` : `2027-01-02`)**:
  1. Remplacer la ligne `pillow @ https://github.com/python-pillow/Pillow/archive/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08.tar.gz` dans `backend/requirements.txt` par `pillow>=13.1.0`.
  2. Simplifier `backend/Dockerfile` en supprimant le stage `pillow-builder` et le `grep -v '^pillow @ '`.
  3. Retirer l'installation `zlib1g-dev libjpeg-dev libfreetype6-dev` devenue inutile dans `.github/workflows/ci.yml` et `.github/workflows/crowdstrike-fcs-scan.yml`.
  4. Relancer `pip-audit`, `Trivy image`, les tests PDF/OCR et la CI complète.

## 2. Catalogue commercial approuvé (CAD avant taxes)

| Offre | Mensuel | Annuel | Modules | Crédits IA / mois |
|---|---:|---:|---|---:|
| Base | 39,99 | 399,99 | 2 max | 6 500 |
| Professional | 89,99 | 899,99 | 5 max | 25 000 |
| Enterprise | à partir de 249,99 | à partir de 2 499,99 | Contrat | Contrat |

- Abonnements déjà liés à Stripe : droits acquis préservés (`price_schedule=legacy_2026`, `29,99 / 49,99 CAD`).
- Essai gratuit : 7 jours.
- Packs IA prépayés (Stripe Test uniquement) : Starter `19,99` (`6 500`), Growth `69,99` (`25 000`), Scale `129,99` (`65 000`).
- Add-ons activés (`purchase_enabled=True`) : Utilisateur `7,99/mois`, Site `14,99/mois`, Module `19,99/mois`.
- Add-ons bloqués volontairement (`purchase_enabled=False`) : Stockage `25 Gio` (`9,99`), Connexion externe (`9,99`), Voice `100 min` (`29,99`), Support Premium (`49,99`).
- Quotas fichiers : `250 Mio` par fichier individuel ; cibles cumulées `10 / 50 Gio` encore inactives (`storage_commercially_approved=False`).

## 3. Variables Railway manquantes (noms uniquement — zéro secret)

Projet Railway : `alert-tenderness` (`062bbe91-68e7-4e79-8de7-cffeb8a5f5cd`).

### Sandbox (`sandbox.avenqo.ca` — Render frontend + Railway backend)
- `Avenqo-Platform-` :
  - `STRIPE_PRICE_CREDIT_6500`, `STRIPE_PRICE_CREDIT_25000`, `STRIPE_PRICE_CREDIT_65000`
  - `STRIPE_ADDON_PRICES` (JSON `{addon_code: {month, year}}`)
  - `STRIPE_PRICE_ENTERPRISE`
  - `STRIPE_AUTOMATIC_TAX_ENABLED`
  - `CONNECTOR_AI_SCHEDULER_ENABLED`, `COMMERCE_RECONCILIATION_ENABLED`
  - Nettoyage : supprimer la variable en doublon `" BACKUP_S3_ACCESS_KEY"` (espace en tête)
  - Note Stripe Test : seuls 2 prix actifs (`29,99` / `49,99 CAD`, `product.tax_code=None`) existent actuellement dans le compte Stripe Test. Les nouveaux prix `39,99 / 89,99 / 399,99 / 899,99 / 249,99 / 2 499,99`, packs IA et add-ons doivent être créés avec `tax_behavior=exclusive` et `product.tax_code=txcd_10103001`.
- `avenqo-connector-ai-cron` : `RAILWAY_DOCKERFILE_PATH` explicite (dernier déploiement `759da08d` = `SUCCESS`).

### Production (`avenqo.ca` — **ne rien modifier sans GO explicite**)
- `Avenqo-Platform-` :
  - `STRIPE_PRICE_BASE_ANNUAL`, `STRIPE_PRICE_PROFESSIONAL_ANNUAL`, `STRIPE_LEGACY_PLAN_PRICES`, `STRIPE_ADDON_PRICES`
  - `STRIPE_PRICE_CREDIT_6500`, `STRIPE_PRICE_CREDIT_25000`, `STRIPE_PRICE_CREDIT_65000` (vérifier IDs LIVE)
  - `STRIPE_AUTOMATIC_TAX_ENABLED`
  - `MFA_ENCRYPTION_KEYS`
  - `CONNECTOR_AI_SCHEDULER_TOKEN`, `CONNECTOR_AI_SCHEDULER_ENABLED`
  - `COMMERCE_RECONCILIATION_ENABLED`, `COMMERCE_RECONCILIATION_COMPANY_OPT_IN`
- `avenqo-connector-ai-cron` & `avenqo-commerce-reconciliation-cron` :
  - `ENVIRONMENT`, `CONNECTOR_AI_SCHEDULER_TOKEN`, `CONNECTOR_AI_SCHEDULER_URL` / `COMMERCE_RECONCILIATION_SCHEDULER_URL`, `RAILWAY_DOCKERFILE_PATH`, `CRON_STRICT_CONFIG`

## 4. Procédure de déploiement et rollback Production (prête, NON exécutée)

1. Sauvegarde complète PostgreSQL Production via `scripts/backup_db.py` + vérification restauration isolée.
2. Vérification `alembic current` et répétition de `alembic upgrade head` (migrations additives `0114`–`0119` : aucun drop de colonne/table ; `0118` laisse les entreprises sans opt-in explicite en `classic`).
3. Préparation des variables Railway Production listées ci-dessus + vérification des Price IDs Stripe LIVE (`tax_code=txcd_10103001`, `tax_behavior=exclusive`, préservation `STRIPE_LEGACY_PLAN_PRICES`).
4. Fusion PR certifiée (avec GO explicite) et déploiement contrôlé Railway (`api.avenqo.ca`) + Vercel (`avenqo.ca`).
5. Smoke checks post-déploiement : `/api/v1/health` (SHA exact), `/pricing`, auth, isolation tenant, Stripe webhook, crons.
6. **Rollback Production** :
   - Commit Production actuel : `50f74479` (redéployer l'image/commit précédent Railway).
   - Web : promouvoir le déploiement Vercel précédent.
   - Base de données : les migrations `0114`–`0119` sont additives ; les downgrades laissent les colonnes intactes pour ne perdre aucune donnée. En cas d'incident critique, restauration depuis le dump vérifié à l'étape 1.
