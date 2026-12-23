# AVENQO — Dossier de publication commerciale (Sandbox & Production)

Dernière mise à jour : 2026-12-22 (Phase 3C)  
Branche d'intégration Sandbox : `integration/avenqo-sandbox-latest-20261113`  
Branche candidate Phase 3C : `feat/phase3c-cosmic-finalization-antigravity`  
Commit Production actuel (`api.avenqo.ca`) : `50f74479145cdd537c370baf0614d5f205112e4b` (intact, non modifié)

## Verdict de publication

- **CI native & sécurité native** : **PASS** (14/14 sur PR #256 & #257 ; re-validation Phase 3C requise avant merge)
- **CrowdStrike Falcon Cloud Security** : **BLOCKED** — licence externe payante absente (`FALCON_CLIENT_ID`, `FALCON_CLIENT_SECRET`, `FALCON_CID`). Dérogation accordée pour Sandbox uniquement. **Blocage explicite à trancher par Paul avant déploiement Production.**
- **Sandbox (`sandbox.avenqo.ca` / `avenqo-platform-sandbox.up.railway.app`)** : **PRÊT & CERTIFIÉ PHASE 3D + PHASE 4** (base `54 PASS / 0 FAIL`, Alembic `0120_align_ai_credit_pack_offers`, 5 entreprises préservées, SSE mondial 12 villes / 6 continents certifié en navigateur, Tesseract OCR ajouté dans `backend/Dockerfile`, webhook Stripe Test certifié).
- **Production (`avenqo.ca` / `api.avenqo.ca`)** : **NO-GO — EN ATTENTE DU GO EXPLICITE DE PAUL** (+ décision sur le gate CrowdStrike et la configuration Railway Production).

---

## 1. Provenance et plan de sortie Pillow (`CVE-2026-137940`)

- **Avis** : `CVE-2026-137940` / `GHSA-rr9w-vmjp-9cg9` (CWE-190, `MODERATE`, `INT32_MIN / -1` et `% -1` dans `src/_imagingmath.c`).
- **Commit officiel amont** : `python-pillow/Pillow@f1d7ae17507a9131ee5f7599dd045a6ef4d40e08` (PR #10641, `13.1.0.dev0`), fusionné le `2026-11-27T02:23:51Z`, **signature PGP GitHub vérifiée**.
- **Preuve** : PoC Linux `python:3.11-slim` sans crash (`div=-2147483648, mod=0`) ; `pip-audit --vulnerability-service osv` = `No known vulnerabilities found`.
- **Plan de remplacement (jalon Pillow `13.1.0` : `2027-01-02`)** : remplacer le pin tarball dans `backend/requirements.txt` par `pillow>=13.1.0`, simplifier `backend/Dockerfile`, retirer les libs dev temporaires dans les workflows CI, relancer `pip-audit` + Trivy + tests OCR/PDF.

---

## 2. Catalogue commercial & verrou Stripe TEST-only pour les packs IA

| Offre | Mensuel (CAD) | Annuel (CAD) | Modules | Crédits IA / mois |
|---|---:|---:|---|---:|
| Base | 39,99 | 399,99 | 2 max | 6 500 |
| Professional | 89,99 | 899,99 | 5 max | 25 000 |
| Enterprise | à partir de 249,99 | à partir de 2 499,99 | Contrat | Contrat |

- **Droits acquis préservés** : `price_schedule=legacy_2026` (`29,99 / 49,99 CAD`).
- **Essai gratuit** : 7 jours.
- **Packs IA supplémentaires (CAD avant taxes)** :
  - `credits_6500` (Starter) : `19,99 $`
  - `credits_25000` (Growth) : `69,99 $`
  - `credits_65000` (Scale) : `129,99 $`
- **Verrou logiciel Stripe TEST-only (Phase 3C)** :
  - Nouvelle variable `STRIPE_LIVE_CREDIT_PACKS_ENABLED` (défaut **`false`**).
  - En mode Stripe LIVE (`stripe_secret_key` ne commençant pas par `sk_test_`) OU lorsque `ENVIRONMENT=production`, `BillingService._credit_packs_live_blocked()` retourne `True` :
    - `GET /api/v1/billing/credit-packs` retourne `enabled: false` pour tous les packs.
    - `POST /api/v1/billing/credit-packs/checkout` refuse avec HTTP `400` sans créer de session Checkout ni de ligne `AICreditPurchase`.
  - Les packs restent donc **exclusivement testables en Stripe TEST** jusqu'à validation explicite de leur rentabilité et fiscalité.
- **Add-ons activés (`purchase_enabled=True`)** : Utilisateur `7,99/mois`, Site `14,99/mois`, Module `19,99/mois`.
- **Add-ons bloqués volontairement (`purchase_enabled=False`)** : Stockage `25 Gio` (`9,99`), Connexion externe (`9,99`), Voice `100 min` (`29,99`), Support Premium (`49,99`).

---

## 3. Comparatif Sandbox vs Production (variables Railway par NOM uniquement — zéro secret)

Projet Railway : `alert-tenderness` (`062bbe91-68e7-4e79-8de7-cffeb8a5f5cd`).  
Service principal : `Avenqo-Platform-`.

| Domaine | Sandbox (actuel) | Production (actuel — NON modifié) |
|---|---|---|
| API Origin | `https://avenqo-platform-sandbox.up.railway.app` | `https://api.avenqo.ca` |
| Frontend Origin | `https://sandbox.avenqo.ca` (Render) | `https://avenqo.ca` (Vercel) |
| Git SHA | `e6e39f14945aac8cd8706ed23b0b9f8ba4db6cc0` (→ Phase 3C SHA) | `50f74479145cdd537c370baf0614d5f205112e4b` |
| Alembic Head | `0120_align_ai_credit_pack_offers` | À migrer (`0114` → `0120` après backup) |
| RLS Tables | `102` tables actives | Vérifier avant/après migration |
| Entreprises | `5` préservées (nettoyage Sandbox effectué en Phase 2C) | **100 % préservées — JAMAIS nettoyer en Production** |
| Stripe Webhook | `we_1UpXmPGuYLaLvT3YCUt1pMIS` (`livemode: false`) certifié HTTP 400/200 | Vérifier webhook LIVE existant |
| Packs IA LIVE | Testables en `sk_test_` | **Bloqués par défaut** (`STRIPE_LIVE_CREDIT_PACKS_ENABLED=false`) |
| Variable typo | `" BACKUP_S3_ACCESS_KEY"` supprimée en Phase 2C | Absente (`BACKUP_S3_ACCESS_KEY` propre) |

### Variables présentes en Sandbox et absentes en Production (`Avenqo-Platform-`)
1. `STRIPE_PRICE_BASE_ANNUAL` — ID prix annuel Base CAD (`399,99`, `tax_behavior=exclusive`, `txcd_10103001`)
2. `STRIPE_PRICE_PROFESSIONAL_ANNUAL` — ID prix annuel Professional CAD (`899,99`, `tax_behavior=exclusive`, `txcd_10103001`)
3. `STRIPE_LEGACY_PLAN_PRICES` — map JSON préservant les droits acquis `29,99 / 49,99 CAD`
4. `STRIPE_ADDON_PRICES` — map JSON `{addon_code: {month, year}}`
5. `STRIPE_AUTOMATIC_TAX_ENABLED` — activation explicite Stripe Tax (après vérification des enregistrements fiscaux)
6. `MFA_ENCRYPTION_KEYS` — clé(s) de chiffrement TOTP/MFA
7. `CONNECTOR_AI_SCHEDULER_ENABLED` — kill switch cron Connector AI
8. `CONNECTOR_AI_SCHEDULER_TOKEN` — jeton partagé avec le service `avenqo-connector-ai-cron`
9. `COMMERCE_RECONCILIATION_ENABLED` — kill switch cron réconciliation commerce
10. `COMMERCE_RECONCILIATION_COMPANY_OPT_IN` — opt-in entreprise pour la réconciliation
11. `GOOGLE_CALENDAR_RETURN_ORIGINS` — origines autorisées pour le retour OAuth Google Calendar
12. `PLATFORM_RECONCILIATION_ENABLED` — activation explicite de la réconciliation plateforme

> Note importante : `STRIPE_PRICE_CREDIT_6500`, `STRIPE_PRICE_CREDIT_25000` et `STRIPE_PRICE_CREDIT_65000` sont déjà définies dans Railway Production, mais restent **logiciellement bloquées en mode LIVE** tant que `STRIPE_LIVE_CREDIT_PACKS_ENABLED` n'est pas explicitement passée à `true`.

---

## 4. Migrations PostgreSQL (`0114`–`0120`)

Toutes les migrations de `0114` à `0120` sont additives et non destructives :
- `0118` : garde-fou de consentement IA (aucune entreprise existante sans opt-in explicite n'est placée en mode `proactive`).
- `0119` : ajout `subsector_code` (30 secteurs, 107 sous-secteurs ; aucun changement arbitraire des secteurs existants).
- `0120_align_ai_credit_pack_offers` : alignement du catalogue des packs IA CAD (verrouillé en Stripe LIVE par `STRIPE_LIVE_CREDIT_PACKS_ENABLED=false`).

---

## 5. Sauvegarde, déploiement et procédure de rollback Production (NON exécutée)

### Prérequis avant tout déploiement Production
1. **GO explicite de Paul** pour :
   - Le déploiement de la release certifiée vers `api.avenqo.ca` et `avenqo.ca`.
   - La décision sur le blocage **CrowdStrike Falcon** (activer la licence OU accorder une dérogation écrite temporaire pour Production).
   - La confirmation que `STRIPE_LIVE_CREDIT_PACKS_ENABLED` demeure **`false`** en Production.
2. Configuration des variables Railway Production manquantes ci-dessus (sans afficher ni committer les secrets).
3. **Sauvegarde vérifiée** : exécuter `scripts/backup_db.py` sur PostgreSQL Production + vérifier checksum SHA-256 et restaurabilité sur une base isolée. (Référence Sandbox vérifiée : `20261222T182600298339Z`, `5 197 174` B SQL, `233` artefacts / `11 020 942` B).

### Séquence de déploiement (après GO)
1. Confirmer `alembic current` en Production.
2. Exécuter `alembic upgrade head` (`0114` → `0120`).
3. Déployer `Avenqo-Platform-` (`api.avenqo.ca`) puis frontend Vercel (`avenqo.ca`).
4. Vérifier `/health` (`git_sha` exact, `environment: production`, `status: healthy`), `/pricing`, auth, isolation tenant, webhook Stripe LIVE, crons et `GET /api/v1/billing/credit-packs` (vérifier `enabled: false` sur tous les packs en LIVE).
5. Ne **jamais** exécuter `sandbox_db_verify` ni aucun script de nettoyage d'entreprises sur Production.

### Procédure de rollback Production
- **Backend (Railway)** : redéployer immédiatement le commit antérieur connu sain **`50f74479145cdd537c370baf0614d5f205112e4b`**.
- **Frontend (Vercel)** : promouvoir le déploiement Vercel correspondant à `50f74479`.
- **Base de données** : les migrations `0114`–`0120` étant additives, l'ancien code tolère le schéma. En cas d'incident critique de données, restaurer depuis le dump PostgreSQL vérifié avant déploiement.
