# AVENQO — matrice de certification

Date: 2026-12-22 America/Toronto  
Branche candidate: `cursor/avenqo-commercial-release-9d53` (PR #252, état `MERGEABLE` vers `integration/avenqo-sandbox-latest-20261113` à `fcf547c15ab6cbf7ab4c6bf6748233cf4cd5eb41`)  
FULL GREEN: **non déclaré** (CrowdStrike externe payant, Stripe Test catalog complet et E2E authentifiés Sandbox restent ouverts).

| Contrôle | Résultat | Preuve |
|---|---|---|
| Catalogue CAD approuvé 39,99 / 89,99 / 249,99 | PASS local | `payments/plans.py`, tests plans et billing |
| Annuels 399,99 / 899,99 / 2 499,99 | PASS local | catalogue et page Pricing locale |
| Abonnements Stripe déjà liés | PASS local | `price_schedule=legacy_2026`, affichage 29,99 / 49,99 |
| Packs IA 19,99 / 69,99 / 129,99 | PASS local | Scale 109,99 refusé par le stress +20 % ; `credits_6500` / `credits_25000` / `credits_65000` |
| Add-ons rentables utilisateur (7,99) / site (14,99) / module (19,99) | PASS local code | `payments/addons.py`, droits seulement si `status=active` |
| Voix 29,99, stockage 25 Gio (9,99), connexion (9,99), Support Premium (49,99) | BLOCKED volontaire | `purchase_enabled=False` (marge ou capacité non prouvée) |
| Fichier 250 Mio, distinct du cumul | PASS local | `COMMERCIAL_MAX_FILE_MIB`, tests quota |
| Cibles cumulées 10 / 50 Gio et Enterprise contrat | NOT ACTIVATED | `storage_commercially_approved=False` |
| 500 Go / 2 To / 100 To comme offres | RETIRÉ | catalogue et tests refusent ces plafonds |
| Correctif Pillow `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`) | **PASS prouvé** | Commit officiel signé GitHub `python-pillow/Pillow@f1d7ae17507a9131ee5f7599dd045a6ef4d40e08` (PR #10641, `13.1.0.dev0`). Patch C vérifié dans `src/_imagingmath.c` (`DIV_I` / `MOD_I` gardent `INT32_MIN / -1` et `% -1`). PoC Linux Docker: `div=-2147483648, mod=0`, aucun `SIGFPE`. Roundtrip JPEG/PNG/`reportlab 5.2.0`/`pypdf 7.4.2`/`matplotlib 3.11.2` OK. `pip-audit --vulnerability-service osv` = 0 vulnérabilité. **Action future obligatoire**: remplacer par `pillow>=13.1.0` et retirer le stage `pillow-builder` dès publication de Pillow `13.1.0` stable sur PyPI (jalon prévu `2027-01-02`). |
| Sécurité Web (`parse5` / `entities` / `semver`) | **PASS** | `web/package-lock.json` mis à jour (`parse5 8.1.1`, `entities 9.0.0`, `semver 6.3.2 / 7.8.6`) — `npm audit --audit-level=high`: `found 0 vulnerabilities` |
| Migration `0118` IA facultative (consentement explicite) | **PASS local & CI** | Backfill massif supprimé : seules les entreprises avec `company_scheduler_opt_ins(job='connector_ai_evaluation')` conservent `proactive` ; nouvelles et non-consenties démarrent en `classic`. |
| Migration `0119` taxonomie sectorielle v2 | **PASS local & CI** | 30 secteurs / 107 sous-secteurs (`shared/company_sector_taxonomy.generated.json`), aucun Retail par défaut |
| Réconciliation PR #255 (`d4e9f5c8`) | **PASS** | Tous les correctifs additifs non-doc repris proprement : `samsara.py` (`7ea22094`, `fbb22e37`), garde code fiscal produit Stripe (`6f53fc97`), `parse5`/`semver` (`d4e9f5c8`), `loyalty_policy.py` (`4c594e6f`). Les prix/textes 20 000 crédits obsolètes de `4c594e6f` n'ont pas écrasé PR #252 (25 000 crédits). |
| Planète 3D Cosmic Premium (maquettes 1–4) | **PASS local** | `EarthGlobe` Three.js promu au-dessus de `TenantActivityMap`, support `arcs` 3D (strictement réels, jamais fictifs), `focusTarget`, bouton Recentrer et légende `Ventes · Paiements · Livraisons`. Layout Retail 2 colonnes aligné maquette 4. |
| CI native GitHub Actions sur `d761e7e0` | **PASS (14/14 checks verts)** | Run `51103193478` (`Backend Core` 23m25s, `Frontend Web` 1m43s, `Flutter` 1m24s, `Secret guard` 2m36s, `Railway cron images` 18s), run `51103193083` (`SBOM CycloneDX` 20s, `Native Security Scans` 6m4s — `pip-audit`, `Bandit`, `npm audit`, `Trivy config + image`), `GitGuardian` PASS, 4 projets Vercel PASS |
| **CrowdStrike Falcon Cloud Security** | **BLOCKED (licence externe)** | Secrets payants `FALCON_CLIENT_ID`, `FALCON_CLIENT_SECRET`, `FALCON_CID` absents. Ne pas déclarer PASS ; seuls les scans natifs bloquants ont été exécutés. |
| Catalogue Stripe Test Railway Sandbox | **INCOMPLET (bloquant checkout Test)** | Clé `sk_test_` présente. Seuls 2 prix Test actifs trouvés (`29,99 CAD` et `49,99 CAD`, tous deux avec `product.tax_code=None` alors que le garde exige `txcd_10103001`). Prix manquants dans Stripe Test : `39,99 / 89,99 / 399,99 / 899,99 / 249,99 / 2 499,99`, packs `19,99 / 69,99 / 129,99`, add-ons `7,99 / 14,99 / 19,99`. Aucun paiement déclenché, aucune clé LIVE touchée. |
| Authentification & E2E Sandbox (`Produits_Ero`) | **NOT RUN** | `TEST_USER_EMAIL` / `TEST_USER_PW` absents de cette VM ; aucun mot de passe réinitialisé. PR #252 pas encore déployée sur `sandbox.avenqo.ca`. |
| `sandbox.avenqo.ca` | **NOT THIS CANDIDATE** | API `https://avenqo-platform-sandbox.up.railway.app/api/v1/health` sert `fcf547c15ab6cbf7ab4c6bf6748233cf4cd5eb41` ; Frontend sur **Render** (`x-render-origin-server: Render`). |
| `avenqo.ca` (Production) | **NO-GO** | API `https://api.avenqo.ca/api/v1/health` sert `50f74479145cdd537c370baf0614d5f205112e4b`. Aucun changement Production sans GO explicite après certification Sandbox. |


## Addendum 2026-12-27 — phase 9.2E

Les résultats historiques ci-dessus sont conservés; ils ne constituent pas la certification du nouveau candidat. Voir [matrice de reprise 9.2E](certification/AVQ_CERT_001_PHASE92E_RECOVERY_20261227.md) pour les contrôles identifiés avec SHA et preuves. CI baseline Sandbox #322 PASS, déploiements Sandbox cohérents, test de charge contrôlé NOT_RUN, CrowdStrike BLOCKED, xAI inférence BLOCKED d'après la PR #322, parcours Stripe Test intégral NOT_RUN, aucun GO Production. Le nouveau candidat carte-first est désactivé par défaut et doit être certifié avant activation.

### Master commercial extension — evidence scope

| Criterion | Local evidence | Hosted certification |
|---|---|---|
| Base/Professional/Enterprise module caps, current downgrade and verified add-on removal, legacy preservation | Targeted backend regression suite: 58 passed | NOT_RUN on new candidate |
| Concurrent module activation on PostgreSQL | Permanent localhost-only integration test added; CI execution required | NOT_RUN |
| Ten commercial module identifiers and labels for 44 locales | Vitest checks every locale/key; not a linguistic validation of all copy | NOT_RUN |
| Pricing comparison, plan selection and About page | TypeScript passed; targeted Web suite 12 passed | NOT_RUN |
| Stripe TEST / native wallets / 44-language commercial UX / all roles and Flutter | Full end-to-end certification still required | NOT_RUN |

CrowdStrike remains externally deferred; all other security controls retained. No Production GO or Stripe LIVE transaction.

### Final commercial presentation correction

Local evidence only: TypeScript PASS; Voice 21/21 PASS; Web 982/983 on initial complete run, isolated rerun of the one Dashboard failure PASS. Catalog counts also tested for future expansion. Flutter SDK unavailable in this workspace; native test and compile evidence must come from CI. New FR/EN commercial descriptions and 44-locale names do not establish full translation certification. No new hosted evidence, no Stripe LIVE and no Production GO. Certification remains dependent on the exact final SHA and all seven real Sandbox functional validations.
