# AVENQO — dossier de reprise GPT Work

## 1. Résumé exécutif

Paul a approuvé la grille CAD du 2026-12-21 et les quotas: fichier 250 Mio sur toutes les offres; stockage cumulé cible Base 10 Gio, Professional 50 Gio, Enterprise selon contrat. Ces cibles cumulées ne sont pas activées. 500 Go, 2 To et 100 To ne sont plus des offres. Sandbox n’est pas redéployée. Production n’est pas touchée. FULL GREEN non déclaré.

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

- Sandbox servi: `e853dbde09aa9c3be5c3816d1e3a690e20b89721`
- `main` distant au fetch: `50f74479145cdd537c370baf0614d5f205112e4b`
- HEAD distant au début de cette passe: `25483fa78478986eaeeb8b9b8f10058110b9d5dc`
- HEAD de cette passe quotas: `a7582abe90f048ef6993d5ef4aab0acb3f041b5d`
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

Sur `25483fa7`, recontrôle: Pyright succès. Backend Core échec dans Voice Master: `test_voice_booking_confirmation_boundary` (`float` lu comme UUID) et deux cas `test_stripe_sdk_price_shape` encore calés sur « must recur monthly ». Le test Stripe est corrigé localement pour accepter l’annuel correspondant et refuser l’intervalle divergent. Le test Voice a réussi localement, y compris après le préfixe de suite; il n’est pas déclaré corrigé sur CI. Vercel `web` a échoué (`dpl_AJcey7C8rSPL2jzMA8VdAoZR9xpy`); les autres projets Vercel ont réussi. Journaux Vercel `web` illisibles sans jeton. Frontend Web GitHub a réussi.

## 12. GitGuardian

Contrôle GitHub sur `25483fa7`: succès, « No secrets detected », 27 commits. Ne pas désactiver le contrôle.

## 13. Catalogue

Candidat approuvé, pas encore servi par Sandbox ni Production. Les comptes `legacy_2026` gardent 29,99 / 49,99.

## 14. Add-ons

Activables dans le code: utilisateur 7,99, site 14,99, module 19,99, packs IA. Désactivés: stockage 9,99, connexion 9,99, Voice 29,99, Support 49,99. Extensions de stockage seulement après rentabilité certifiée.

## 15. Rentabilité

`docs/AVENQO_ADDONS_PROFITABILITY_AUDIT.md`. Simulations, pas factures.

## 16. Stripe

Noms requis, valeurs jamais copiées: `STRIPE_SECRET_KEY` (`sk_test_`), `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_BASE`, `STRIPE_PRICE_PROFESSIONAL`, `STRIPE_PRICE_BASE_ANNUAL`, `STRIPE_PRICE_PROFESSIONAL_ANNUAL`, `STRIPE_PRICE_CREDIT_6500`, `STRIPE_PRICE_CREDIT_25000`, `STRIPE_PRICE_CREDIT_65000`, `STRIPE_ADDON_PRICES`. Absents de cette VM. Ne pas utiliser de clé LIVE.

## 17–21. Hébergement

Railway, Render, Vercel: non redéployés ici. Sandbox sert encore `e853dbde`. Production sert encore 29,99 / 49,99.

## 22–23. Sauvegarde et rollback

Rollback Sandbox: revenir à `e853dbde`. Sauvegarde Production obligatoire avant migration.

## 24. Tâches restantes

`docs/AVENQO_REMAINING_TASKS.md`. Guide Paul: `docs/AVENQO_PAUL_COMMERCIAL_GUIDE.md`.

## 25. Blocages

Clés Stripe test absentes. Price IDs annuels et add-ons absents. Jetons Railway / Render / Vercel absents. Stockage objet non prouvé. Backend Core en échec sur `25483fa7`. Vercel `web` en échec. Sandbox et Production non déployées.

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

Relancer la CI sur le prochain SHA. Ne déployer Sandbox que si Backend Core, Price IDs test et certification Test Mode sont prouvés. Ne pas déployer Production.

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

## 2026-12-21 — Unified Data Intelligence / sector-scoped acceptance

Preserved immutable PR heads #252 `ef15902b38c83f7db5afa6ac6c1a9ff92761757a` and #253 `06cb8b3d865f4e68f83e3b8af68a22f10a0924bf`, both based on `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. #252 CI 50854270073 and security/SBOM 50854270085 SUCCESS; #253 CI 50882593508 (all five jobs SUCCESS, including Next.js/TS/44 locales, Flutter and backend migration rehearsal) and security/SBOM 50882593500 SUCCESS. The four Vercel commit-status contexts on both heads report success (not proof of production publication). Secret Guard passed; GitGuardian app-specific check on these two exact SHAs was not exposed by the connector and remains unverified. No audit or CI rerun was requested.

Three auth files changed on both branches: `auth-form.tsx`, `proxy.ts`, `session.test.tsx`. Reconciled by three-way merge using the common base. One conflict in proxy was resolved by retaining #252's explicit public `/billing/customize` exception in #253's early protected-page predicate; actual private routes remain protected. Restored auth recovery behavior and kept commercial onboarding intent and existing subscription assertions. Added regression for public billing customization not rotating stale refresh. Isolated Node control-flow reproduction passed: six auth/public routes do not refresh, protected billing redirects without session, protected dashboard refreshes, temporary outage returns 503. Full integrated CI not run. Candidate not deployed.

Browser read of `https://sandbox.avenqo.ca/api/v1/ready` returned ready, database ok, artifact storage ok, migrations ok, SHA `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. This is the previous release, not proof of a new hotfix or Produits_Ero login. Confirm app-specific GitGuardian, rollback and real tenant login before progressing to functional changes. Stripe Test Mode and object storage capacity still not certified. No payment, production, other-platform changes, or credential reset.

**Sector selection is a mandatory invariant:** the company sector selected at signup (persisted tenant profile, existing `company.industry`/authorized sector profile) must drive the available KPI vocabulary, events, chart types and geographic layers in Live, Historical and Global views. Do not expose unrelated sector indicators or a cross-industry dashboard. A company's source schema only determines whether a relevant metric is available; imports must not silently change its registered sector. Multiple sites/countries do not imply multiple sectors. If the stored sector is missing/unknown, show an honest generic source-derived view plus configuration guidance; never guess from a tenant name, city, or imported column. Preserve allowed modules, server-side RBAC/RLS, source and cache scoping. Synthetic datasets and acceptance tests must use isolated test tenants with their selected sector.

Acceptance after authentication is stable: reuse existing sector catalog, source registry, prepared dataset service/cache and global marker APIs; evaluate loading/freshness, quality numerator/denominator, dynamic column mapping and dedup, source/period filters, explicit consolidation, true stored geographic coordinates, distinct import vs actual event timestamps. Confirm 10 independent synthetic scenarios across the three modes; assert no irrelevant sector metrics, no invented locations, no duplicate revenue, no cross-tenant/cache leaks. UI fixes, shared-engine consolidation, map drill-down, real screenshots and remote E2E are NOT RUN in this pass. No claim of FULL GREEN.

Counter reconciliation: 73/88 is a prior board observation (15 not completed if denominator is unchanged), not a certified status. The repository's existing separate V3 matrix recorded G 27 PASS/1 FAIL/2 BLOCKED, I18N 15 PASS, M 69 PASS/2 FAIL/7 BLOCKED/2 NOT_RUN, on its documented historical SHA. Do not combine these overlapping matrices into the board or increment 73/88 without the exact 88 item IDs and evidence of completion. Commercial/Sandbox gates remain open; no board item closed in this pass.
