# AVENQO — dossier de reprise GPT Work

## 1. Résumé exécutif

Paul a approuvé la grille CAD du 2026-12-21 et les quotas: fichier 250 Mio sur toutes les offres; stockage cumulé cible Base 10 Gio, Professional 50 Gio, Enterprise selon contrat. Ces cibles cumulées ne sont pas activées. 500 Go, 2 To et 100 To ne sont plus des offres. Cette passe n’a redéployé ni Sandbox ni Production. FULL GREEN non déclaré. La publication commerciale reste bloquée tant que la certification n’est pas complète.

## 2. Architecture

- Web Next.js: production `https://avenqo.ca` sur Vercel; Sandbox `https://sandbox.avenqo.ca` sur Render
- API FastAPI: production `https://api.avenqo.ca` sur Railway
- Catalogue: `payments/plans.py`
- Options: `payments/addons.py`, `backend/app/services/addon_service.py`
- Droits: uniquement `billing_addons.status=active`
- Quotas: `payments/plans.py`, `backend/app/services/data_import_policy.py`

## 3. Dépôt

`Paulcioban1997/Avenqo-Platform-`

## 4. Branches

- Travail: `cursor/avenqo-commercial-release-9d53`
- Sandbox: `integration/avenqo-sandbox-latest-20261113`
- Production: `main`

## 5. SHA

- Sandbox frontend observé par le worker login: `890f4a80c7a1fcd3b7545c63271581e1653d5127`
- Sandbox API observée par le worker login: `fcf547c15ab6cbf7ab4c6bf6748233cf4cd5eb41`
- Branche Sandbox distante au fetch: `fcf547c15ab6cbf7ab4c6bf6748233cf4cd5eb41`
- `main` distant au fetch: `50f74479145cdd537c370baf0614d5f205112e4b`
- HEAD de reprise de cette passe: `ef15902b38c83f7db5afa6ac6c1a9ff92761757a`
- Correctif catalogues Vercel déjà présent: `3fb6f5adc85b0fb6bcaf77314375df4cc2172268`
- Échec Vercel `web` précédent: `cf4bc66599f682c6ce52d24395aa1d8bd316053a`
- HEAD courant: lire `git rev-parse HEAD`

## 6. Pull requests

PR Sandbox: https://github.com/Paulcioban1997/Avenqo-Platform-/pull/252
Base: `integration/avenqo-sandbox-latest-20261113`. Non fusionnée. Aucune fusion Production.

## 7. Modifications

Catalogue, checkout annuel, garde de montant Stripe, grandfathering, add-ons, migration `0116`, pages Pricing / onboarding / personnalisation. Quotas: fichier 250 Mio séparé des cibles cumulées 10 / 50 Gio non activées.

## 8. Terminé localement

Grille approuvée. Scale à 129,99. Voix incluse à 0. Fichier 250 Mio. Cibles cumulées enregistrées et non appliquées. Options déficitaires ou non applicables désactivées.

## 9. Partiel

Stripe Test Mode, webhooks add-on réels, Price IDs Sandbox, déploiement, certification E2E Sandbox. ACPG-66 reste une tâche PMC non exécutée ici.

## 10. Tests

Voir la matrice. Tests quota, billing et forme Stripe relancés pendant cette passe.

## 11. GitHub Actions

Sur `ef15902b`, Backend Core job `156959232355` a réussi: Pyright 0 erreur, quotas 62 passed, Voice Master 691 passed, PostgreSQL 105 passed. Frontend Web GitHub a compilé, typé et généré 82 pages. Vercel `web` est Ready (`H5TywVsyvxivuapDrwnFBBW8yv4Q`). Sur `cf4bc665`, Vercel `web` avait échoué (`dpl_565eieCmtFmsjoSBD4hEoFNnUKSs`). Les journaux bruts Vercel restent illisibles sans jeton. Le build Linux isolé a reproduit l’échec TypeScript lorsque `/shared` est absent, puis a réussi avec les catalogues présents. Détail en section 32.

## 12. GitGuardian

Contrôle GitHub sur `ef15902b`: succès, « No secrets detected », 32 commits. Ne pas désactiver le contrôle.

## 13. Catalogue

Candidat approuvé, pas encore servi par Sandbox ni Production. Les comptes `legacy_2026` gardent 29,99 / 49,99.

## 14. Add-ons

Activables dans le code: utilisateur 7,99, site 14,99, module 19,99, packs IA. Désactivés: stockage 9,99, connexion 9,99, Voice 29,99, Support 49,99. Extensions de stockage seulement après rentabilité certifiée.

## 15. Rentabilité

`docs/AVENQO_ADDONS_PROFITABILITY_AUDIT.md`. Simulations, pas factures.

## 16. Stripe

Noms requis, valeurs jamais copiées: `STRIPE_SECRET_KEY` (`sk_test_`), `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_BASE`, `STRIPE_PRICE_PROFESSIONAL`, `STRIPE_PRICE_BASE_ANNUAL`, `STRIPE_PRICE_PROFESSIONAL_ANNUAL`, `STRIPE_PRICE_CREDIT_6500`, `STRIPE_PRICE_CREDIT_25000`, `STRIPE_PRICE_CREDIT_65000`, `STRIPE_ADDON_PRICES`. Absents de cette VM. Ne pas utiliser de clé LIVE.

## 17–21. Hébergement

Cette passe n’a redéployé ni Railway, ni Render, ni Vercel, ni Sandbox, ni Production. Le worker login a observé le frontend Sandbox `890f4a80` et l’API `fcf547c1`. Production sert encore 29,99 / 49,99. Les aperçus Vercel de la PR ne sont pas un déploiement Sandbox.

## 22–23. Sauvegarde et rollback

Rollback Sandbox: le worker login a observé `890f4a80` (frontend) et `fcf547c1` (API). Sauvegarde Production obligatoire avant migration.

## 24. Tâches restantes

`docs/AVENQO_REMAINING_TASKS.md`. Guide Paul: `docs/AVENQO_PAUL_COMMERCIAL_GUIDE.md`.

## 25. Blocages

Clés Stripe test absentes de cette VM. Price IDs annuels et add-ons non certifiés ici. Jetons Vercel absents, donc journaux bruts Vercel non lus. Stockage objet non prouvé. PR #252 `dirty` contre la branche Sandbox avancée à `fcf547c1`; `.vercelignore` Sandbox exclut encore `/shared`. Certification commerciale incomplète. Sandbox commerciale et Production non déployées par cette passe.

## 26. Décisions approuvées

Grille, packs, Scale recalculé, voix prépayée, fichier 250 Mio, cibles cumulées 10 / 50 Gio non activées, pas de 500 Go / 2 To / 100 To, pas de nouvelle infrastructure payante.

## 27. Autorisations encore nécessaires

Secrets Stripe Test et Price IDs Sandbox hors de cette VM. Jeton Vercel pour lire les journaux `web`. Jetons Railway et Render. Fusion Sandbox seulement après CI verte et certification Test Mode. Production seulement après certification Sandbox. Activation du stockage cumulé seulement après validation du stockage objet.

## 28. Reprise

Lire ce fichier, la matrice, le guide Paul et `git status`. Ne pas recommencer l’audit de marge. Ne pas modifier JARVIS, PMC, FISQORA, JAVENO.

## 29. Commandes

```bash
git rev-parse HEAD
python3 -m pytest tests/backend/test_import_quota_units.py tests/backend/test_storage_quotas_bytes_enforcement.py tests/backend/test_stripe_sdk_price_shape.py tests/backend/test_billing.py -q
curl -s https://sandbox.avenqo.ca/api/health
curl -s https://avenqo.ca/pricing | grep -E '29,99|39,99'
```

## 30. Prochaine action

Recontrôler la CI après le commit de documentation. Ne pas fusionner tant que les conflits Sandbox, dont `.vercelignore`, ne sont pas résolus en conservant les catalogues JSON. Ne déployer Sandbox commercial que si Price IDs test et certification Test Mode sont prouvés. Ne pas déployer Production.

## Prompt GPT Work

Tu reprends AVENQO sur `cursor/avenqo-commercial-release-9d53`. Lis `docs/AVENQO_GPT_WORK_HANDOFF.md`, la matrice, le guide Paul, l’audit add-ons et le rapport de déploiement. La grille 39,99 / 89,99 / 249,99 est approuvée dans le code, pas encore certifiée sur sandbox.avenqo.ca. Le fichier est limité à 250 Mio. Les cibles de stockage cumulé 10 Gio / 50 Gio / contrat ne sont pas activées. Ne change pas les abonnements `legacy_2026`. N’utilise pas Stripe LIVE. Ne déploie pas avenqo.ca sans le GO final de Paul. Ne modifie pas JARVIS, PMC AI Engineering, FISQORA ni JAVENO. Si les clés `sk_test_` manquent, arrête la certification Stripe et nomme les secrets manquants sans afficher de valeur. Ne déclare pas FULL GREEN.

## 31. Reprise du 21 décembre 2026 — contrôles indépendants

- PR #252 ouverte, base Sandbox `e853dbde09aa9c3be5c3816d1e3a690e20b89721`, candidat inspecté `cf4bc66599f682c6ce52d24395aa1d8bd316053a`.
- CI 50848594377 : Flutter, Next.js Enterprise, images cron Railway et Secret Guard réussis au moment du contrôle ; Backend Core encore en cours (suite Voice Master). CrowdStrike/SBOM 50848594430 réussi. Recontrôler tous les statuts, y compris GitGuardian, sur le nouveau HEAD.
- Vercel `web` en échec, trois autres contextes Vercel en succès sur le SHA inspecté. Le connecteur ne donne accès qu'à `avenqo_platform` ; les journaux du projet `web` restent inaccessibles (404/403). Les fichiers JSON canoniques existent dans Git avec la bonne casse ; `.vercelignore` excluait entièrement `/shared`. Le correctif conserve les catalogues de données tout en excluant les sources Python backend. Validation locale de 9 chemins via `git check-ignore` (5 inclusions et 4 exclusions correctes). Build Vercel complet NON VALIDÉ, ne pas déclarer PASS avant la nouvelle CI.
- Railway Sandbox : déploiement `108babd6-10b2-4895-a7ad-b85468bff8a3` SUCCESS et Render `dep-dck5r4hnl9ls739lruq0` live, tous deux sur `e853dbde`. Aucun redéploiement effectué.
- Incident login : Railway a enregistré 11 POST /api/v1/auth/login HTTP 200 le 21 décembre (dont 10 entre 11 h 48 et 11 h 54 Montréal), et /auth/me HTTP 200 à 11 h 54 et 11 h 58 (un 401 à 11 h 46). La santé générale répond 200. Ces preuves ne démontrent pas l'identité du tenant ; validation réelle Produits_Ero par Paul indispensable. Ne pas réinitialiser le mot de passe ni contourner MFA/RLS.
- Stripe : le connecteur expose uniquement le bac à sable PMC Solutions AI (`livemode=false`). Prix CAD Avenqo 29,99 et 49,99 legacy observés, nouveaux tarifs approuvés absents au premier inventaire. Webhook Avenqo Sandbox actif avec événements checkout, subscription, invoice et refund. Railway contient les noms des variables historiques, y compris clé et webhook, mais ne permet pas de lire leur valeur/mode. Les noms annuels, les trois packs nouveaux et `STRIPE_ADDON_PRICES` sont absents. Ne pas substituer aux prix du déploiement ancien avant certification du candidat et confirmation du mode TEST.
- Crons Sandbox : reconciliation commerce toutes les 15 min et évaluation IA connecteur toutes les 5 min, déploiements SUCCESS ; cela ne prouve pas une synchronisation effective ni une connexion des 22 fournisseurs. Stockage actuel des artefacts sur volume `/data/artifacts` ; les buckets observés sont de sauvegarde. Les cibles cumulées restent inactives.
- NO-GO Sandbox commercial / NO-GO Production. Aucun merge, aucune modification de Production, aucun paiement et aucune modification d'une autre plateforme.

### Protection complémentaire des abonnements historiques

Le contrôle du chemin webhook a révélé que remplacer `STRIPE_PRICE_PROFESSIONAL` par le nouveau montant sans conserver l'ancien Price ID ferait échouer `_sync_subscription` (« Exactly one known Avenqo core plan is required »). Le nouveau paramètre optionnel `STRIPE_LEGACY_PLAN_PRICES` est un JSON prix Stripe historique → `base` / `professional` (alias `demo` normalisé). Il sert exclusivement à la résolution entrante ; il ne modifie pas les prix proposés au checkout. Avant déploiement, inventorier tous les Price IDs historiques de l'environnement et remplir cette variable en même temps que les nouveaux tarifs, sans modifier les abonnements Stripe. Tester livraison et rejeu webhook pour les deux prix acquis. Trois contrôles isolés Settings ont réussi ; suite Stripe/CI complète encore à exécuter. Ne pas appliquer la configuration au SHA Sandbox ancien.

## 32. Reprise du 22 décembre 2026 — Vercel web et CI

HEAD réel au début de cette passe: `ef15902b38c83f7db5afa6ac6c1a9ff92761757a`, successeur de `cf4bc665`. Aucun reset. Le correctif de quotas n’a pas été refait. Le compte Produits Ero, le login et les mots de passe n’ont pas été touchés.

### Avant

- `cf4bc665`: Vercel `web` failure, `dpl_565eieCmtFmsjoSBD4hEoFNnUKSs`. Les trois autres contextes Vercel étaient en succès, y compris `avenqo_platform` dont la racine est `frontend` et qui n’importe pas ces JSON.
- `.vercelignore` à ce SHA excluait `/shared`.
- Les fichiers `shared/occupations/occupation_display.json` et `shared/locales/canonical_locales.json` étaient déjà suivis par Git, avec la même casse que les imports `../../shared/...` de `web/tests/occupation-display.test.ts`.
- `web/tsconfig.json` a `resolveJsonModule: true` et inclut `**/*.ts`. `next.config.ts` n’a pas `ignoreBuildErrors`.
- `git check-ignore` ne décrit pas `.vercelignore`.
- Les journaux bruts `npx vercel inspect ... --logs` n’ont pas pu être lus: aucun jeton Vercel, la CLI a demandé une connexion interactive. Le texte d’erreur TypeScript ci-dessous vient du build Linux isolé, pas d’un journal Vercel inventé.

Build Linux, racine `web`, `/shared` retiré:

```
✓ Compiled successfully in 10.1s
Running TypeScript ...
tests/occupation-display.test.ts(8,21): error TS2307: Cannot find module '../../shared/occupations/occupation_display.json' or its corresponding type declarations.
tests/occupation-display.test.ts(10,21): error TS2307: Cannot find module '../../shared/locales/canonical_locales.json' or its corresponding type declarations.
Failed to type check.
```

### Après

- `3fb6f5ad` a retiré l’exclusion `/shared` et conserve `/shared/ai_engine` plus `/shared/*.py`. `ef15902b` n’a pas modifié `.vercelignore`.
- Les réglages Vercel `web` (Root Directory `web`, fichiers hors racine inclus) n’ont pas été changés.
- GitHub sur `ef15902b`: Backend Core, Frontend Web, Flutter, Secret Guard, cron Railway, scans, SBOM, CrowdStrike, GitGuardian et les quatre contextes Vercel en succès. Run CI `50854270073`.
- Vercel `web` Ready: `H5TywVsyvxivuapDrwnFBBW8yv4Q`, commentaire bot mis à jour le 21 décembre 2026 à 12:09 PM America/Toronto.
- Build Linux `npm run build` avec `.vercelignore` courant, catalogues présents, `shared/ai_engine` exclu: `Finished TypeScript in 18.5s`, 82 pages, exit 0. Tests non supprimés. TypeScript non désactivé.
- Garde ajoutée: `web/tests/vercel-shared-catalogs.test.ts`. Vitest: 2 tests passed. Second build Linux après cette garde: TypeScript terminé, 82 pages, exit 0.

### Blocages restants

- Journaux bruts Vercel toujours inaccessibles sans jeton.
- PR #252 `mergeable_state=dirty` contre la branche Sandbox `fcf547c1`. La base affichée par l’API PR restait `e853dbde` au moment du contrôle. `.vercelignore` Sandbox exclut encore `/shared`.
- Stripe Test Mode non certifié dans cette VM.
- Login Produits Ero: incident traité par un autre worker, reproduit à 08:47 America/Toronto selon la coordination. Cette passe n’a pas retouché ce compte.
- NO-GO publication commerciale. NO-GO Production. FULL GREEN non déclaré.

## 33. Reprise du 22 décembre 2026 — sécurité, crédits 25 000 et Cosmic

HEAD de départ de cette passe: `5b38cb4e91f48c9294ed9ed5c09a03e5dfc790f4`. PR mergeable contre `fcf547c1`, état `unstable`. Aucun déploiement. Aucune fusion.

### Pourquoi les Actions n’avaient pas démarré sur `dc6a13c8`

Les workflows `pull_request` vérifient `refs/pull/252/merge`. Tant que la PR était `dirty`, GitHub ne pouvait pas créer cette ref de fusion, donc les runs Actions restaient à zéro. Vercel et GitGuardian, eux, tournent sur le SHA de tête. Après la fusion de Sandbox dans la branche de la PR (`5b38cb4e`), la PR est devenue mergeable et les Actions ont démarré. Aucun workflow n’a été désactivé.

### Native Security Scans

Job `5b38cb4e`: https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/51075951493/job/157708338152

Job `9e9771a6`: https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/51078035305/job/157715514121

Job `0eb2a57a`: https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/51080292022/job/157723352560

Job `45894833`: https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/51082658366/job/157731610707

Les journaux réels montrent l’échec de l’étape `Python dependency CVE audit & Bandit High SAST` : `pip-audit -r backend/requirements.txt` rapporte `pillow 13.0.0` / `CVE-2026-137940`, colonne Fix Versions vide. Les annotations d’échec sont `Process completed with exit code 1`. L’avertissement Node.js 20 n’est pas la cause. Bandit n’a pas tourné parce que `bash -e` s’est arrêté après pip-audit. npm audit et Trivy ont été sautés. Le scan n’a pas été désactivé, sauté ni affaibli.

L’avis GHSA-rr9w-vmjp-9cg9 marque toutes les versions `<= 13.0.0` comme vulnérables. Un retour à Pillow 12 ne corrige donc pas la cause. La version corrigée annoncée est 13.1.0. Au recontrôle du 22 décembre 2026, PyPI et les tags GitHub s’arrêtent à `13.0.0`. `main` est `13.1.0.dev0`, un instantané de développement non publié. Aucun bump vers cet instantané, aucun ignore pip-audit, et aucun affaiblissement du scan n’ont été appliqués.

CrowdStrike Falcon est resté `skipped` faute de licence. Ce n’est pas un PASS Falcon.

### CI sur `9e9771a6`

- Native Security Scans: échec, cause Pillow ci-dessus.
- Frontend Web: échec. Journal réel: `web/tests/accounting-mode-resume.test.tsx` cherche l’onglet `General Ledger` alors que le mode Entrepreneur, devenu le défaut, masque le grand livre. Le test ouvre maintenant le mode Comptable avant cet onglet. Le grand livre n’a pas été supprimé.
- Flutter, Secret guard, cron Railway, SBOM, GitGuardian: succès. GitGuardian: aucun secret, 35 commits.
- Vercel `web`, `avenqo_platform`, `avenqo-platform-ohw6` et `avenqo-release-sandbox`: succès.
- Backend Core de `9e9771a6` a été `cancelled` après le push de `0eb2a57a`. Ne pas le traiter comme un succès ni comme un échec de validation.

### CI sur `0eb2a57a`

HEAD live au recontrôle de cette passe: `0eb2a57a`, et non `9e9771a6`. PR mergeable contre `fcf547c1`, état `unstable`.

- Native Security Scans: échec. Journal réel du job 157723352560: `pillow 13.0.0` / `CVE-2026-137940`, Fix Versions vide, exit 1. PyPI latest reste `13.0.0`; `13.1.0` n’est pas publié.
- Frontend Web: succès.
- Flutter: succès.
- Secret guard: succès.
- Railway cron: succès.
- SBOM: succès.
- GitGuardian: succès, aucun secret, 36 commits.
- Vercel `web`, `avenqo_platform`, `avenqo-platform-ohw6` et `avenqo-release-sandbox`: succès.
- CrowdStrike Falcon: `skipped`, pas un PASS.
- Backend Core: encore en cours sur `Run backend validation suite` au dernier recontrôle de ce SHA. Un nouveau commit remplacera ce HEAD.

### CI sur `45894833`

HEAD live au recontrôle Native Security Scans: `45894833`. PR mergeable contre `fcf547c1`, état `unstable`.

- Native Security Scans: échec. Journal réel du job 157731610707: `pillow 13.0.0` / `CVE-2026-137940`, Fix Versions vide, exit 1. PyPI latest reste `13.0.0`; `https://pypi.org/pypi/Pillow/13.1.0/json` répond 404; le tag GitHub `13.1.0` répond 404. Le scan n’a pas été désactivé, sauté ni affaibli.
- SBOM, Railway cron, GitGuardian: succès. GitGuardian: aucun secret, 37 commits.
- Vercel `web`, `avenqo_platform`, `avenqo-platform-ohw6` et `avenqo-release-sandbox`: succès.
- CrowdStrike Falcon: `skipped`, pas un PASS.
- Frontend Web: succès.
- Secret guard: succès.
- Flutter: échec. Journal réel du job 157731830824: `routing_regression_test.dart` cherche `signup-module-retail` après deux clics Continuer, alors que le secteur n’est plus présélectionné et que la validation bloque l’étape. 392 tests ont réussi, 1 a échoué. Le test choisit maintenant un secteur canonique avant de continuer. Aucun secteur par défaut n’a été rétabli.
- Backend Core était encore en cours au recontrôle de ce SHA. Un commit ultérieur a remplacé ce HEAD.

### CI sur `2dae8328`

HEAD live au recontrôle Native Security Scans: `2dae8328`.

- Native Security Scans: échec. Journal réel du job 157744311218: `pillow 13.0.0` / `CVE-2026-137940`, Fix Versions vide, exit 1. PyPI latest reste `13.0.0`; `https://pypi.org/pypi/Pillow/13.1.0/json` répond 404; le tag GitHub `13.1.0` répond 404. Le scan n’a pas été désactivé, sauté ni affaibli.
- Frontend Web: succès.
- Flutter: succès. Le correctif du test d’inscription sans secteur par défaut a tenu.
- Secret guard: succès.
- Railway cron: succès.
- SBOM: succès.
- GitGuardian: succès.
- Vercel `web`, `avenqo_platform`, `avenqo-platform-ohw6` et `avenqo-release-sandbox`: succès. Ce sont des aperçus, pas un déploiement Sandbox ou Production.
- CrowdStrike Falcon: `skipped`, pas un PASS.
- Backend Core était encore en cours au dernier recontrôle de ce SHA. Ne pas le traiter comme un succès ni comme un échec de validation tant qu’il n’est pas terminé. Un commit Cosmic ultérieur peut le remplacer.

### Suite Cosmic de cette passe

- L’inscription web et Flutter n’assigne plus `retail` par défaut. Le secteur doit être choisi explicitement.
- L’onboarding entreprise n’utilise plus le repli `Commerce & Détail` / `INDUSTRY_CATALOG[3]`.
- Un texte d’industrie inconnu n’assigne plus un secteur. Le propriétaire complète ensuite le profil.
- L’onboarding Flutter choisit un code canonique plutôt qu’un texte libre qui réécrivait le secteur.
- `/invoices/{id}/pdf` ne sert plus une copie AVENQO à la place de l’original Stripe. La copie reste sur `/avenqo-pdf` et le bouton est libellé `Copie AVENQO`.

### Crédits Professional

Paul a confirmé 25 000 crédits IA inclus dans Professional. Base reste à 6 500. Les prix CAD n’ont pas changé. Le pack `credits_25000` à 69,99 CAD reste un achat séparé, `included_in_monthly_plan=false`.

Les abonnements Stripe déjà liés conservent les crédits déjà acquis via `billing_accounts.acquired_monthly_ai_credits` (migration additive `0117`). Un changement de forfait adopte ensuite l’allocation du nouveau catalogue. Les nouveaux comptes sans valeur acquise utilisent le catalogue, donc 25 000 pour Professional.

### Cosmic Premium Global

Les captures de référence restent illustratives. Aucun chiffre de ces captures n’a été copié dans un écran locataire.

Implémenté, sans déclarer le chantier terminé:
- le globe 3D existant est conservé;
- exploration Monde → continent dérivé du pays enregistré → pays → région seulement si une province ou un état est déjà stocké → ville → établissement;
- le mode Live de la carte n’affiche plus de marqueur sans fraîcheur prouvée (`LIVE`, `NEAR_REALTIME` ou `SYNCED`); une source `STALE` vide la carte côté serveur et côté écran;
- le registre comptable s’appelle exactement `Transactions & Reçus`;
- le grand livre reste dans le mode comptable avancé; le mode entrepreneur est le défaut;
- `/retail` n’a plus de surface de prévisions; la vue d’ensemble montre ventes brutes, remboursements et net seulement si la source les fournit, le nombre de transactions, une table des commandes enregistrées, et un mini globe des sites déjà géolocalisés;
- le tableau de bord Live Retail, seulement si `is_live` est vrai, montre ventes brutes, remboursements, ventes nettes, transactions, une table des événements réels, et le mini globe;
- Adobe Commerce, Squarespace, PrestaShop et ShipStation sont `coming_soon` dans le catalogue canonique et le marketplace; le bouton Connecter n’est plus proposé pour ces quatre fiches;
- le sélecteur de secteur permanent a été retiré des paramètres; l’étape de complètement n’apparaît que si le profil doit encore être confirmé, sans présélection d’un secteur inféré.

Les nouvelles entreprises démarrent en mode IA `classic`: aucune analyse automatique des jeux connecteurs. Le propriétaire peut passer à `on_demand` ou `proactive` dans les paramètres. Les entreprises déjà présentes au moment de la migration `0118` restent `proactive` pour conserver le comportement automatique déjà en place. Le profil secteur expose maintenant `taxonomy_version` et un pack de configuration versionné qui recommande des modules sans les activer.

Suite de cette passe:
- `/retail` n’annonce plus « Connecté et synchronisé » seulement parce qu’une boutique est connectée. Sans fraîcheur `LIVE`, `NEAR_REALTIME` ou `SYNCED`, le badge reste « Connecté — fraîcheur non prouvée ».
- le mini globe du tableau de bord Live Retail demande `mode=live` et masque les marqueurs si la fraîcheur n’est pas prouvée.
- le registre Flutter Comptabilité s’appelle exactement `Transactions & Reçus`.
- `DEFAULT_COMPANY_SECTOR = "retail"` a été retiré du catalogue web; il n’était plus utilisé à l’inscription.

Restent incomplets: sous-secteur (la taxonomie n’en a pas), séparation complète Historical/Live sur toutes les surfaces restantes, et captures des écrans authentifiés. `/retail`, `/accounting`, `/dashboard` et `/settings` locaux redirigent vers la connexion; aucun compte n’a été utilisé. Les paramètres IA ne sont visibles qu’après connexion.

### Blocages

- Pillow 13.1.0 non publié: le scan CVE Python ne peut pas passer sans affaiblir la porte.
- Stripe Test Mode non certifié: noms de secrets absents de cette VM.
- NO-GO publication commerciale. NO-GO Production. FULL GREEN non déclaré.


## Reprise 9.2E → 9.3C — 2026-12-27

Source Antigravity `bd5142fe6018a17efe396fa9a7884af70b5c7cb6` vérifiée comme HEAD de la PR #322, squash `8f681216378cbd4caa4ed68bded3ee8f9f49fc0e` déployé en Sandbox. Les cinq jobs CI du commit fusionné sont verts. CrowdStrike scanner reste BLOCKED. Branche de reprise isolée `codex/phase92e-93c-certification-20261227`; aucun changement de Production ni opération Stripe LIVE. Correctifs billing et candidat inscription carte-first derrière un verrou Sandbox Test désactivé. La preuve détaillée, la distinction tests CI / preuves hébergées et les blocages actuels figurent dans [AVQ-CERT-001 Phase 9.2E](certification/AVQ_CERT_001_PHASE92E_RECOVERY_20261227.md). Les anciens travaux et les droits acquis sont préservés.
### Phase 9.2E — trial consent hardening (continuation)
PR #323 CI #1452 is green on `7163ae337d8819b43b5113dc56b434ab434271ea`, not yet deployed. Further isolated candidate removes automatic paid continuation from card-first signup: Stripe Test Setup Checkout followed by a non-renewing trial, explicit billing confirmation required. See updated [certification evidence](certification/AVQ_CERT_001_PHASE92E_RECOVERY_20261227.md). Targeted evidence only; preserve the official HEAD until complete CI and actual Sandbox certification. CrowdStrike BLOCKED; no Production or LIVE action.
