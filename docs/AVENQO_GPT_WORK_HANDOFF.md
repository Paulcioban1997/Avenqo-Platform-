# AVENQO — dossier de reprise GPT Work


## 2026-12-21 — authorized Sandbox convergence and provider test

- PR #254 exact tested HEAD `f545ac1834488d571ddc272b41eb75f1e4aa0bdf`, CI run 50897710426 (backend job 157109946655), security/SBOM run 50897710290, all ten GitHub checks SUCCESS. GitGuardian no secret detected. Falcon actual scan BLOCKED, missing license/credentials; no purchase or bypass.
- Following Paul's explicit conditional authorization, #254 merged only into `integration/avenqo-sandbox-latest-20261113`, merge `fcf547c15ab6cbf7ab4c6bf6748233cf4cd5eb41`, tree `0013fac3acf19190cf2490b4e2b1bb66700e52ec` identical to CI-tested tree. Railway autonomous deploy (no manual duplicate): connector Cron `759da08d-61b6-4c80-9508-d52cabfa0a47`, commerce reconciliation `616e8fce-5bb7-4ba1-b0e3-306ffb3ad361`, backend `f46338e1-7f01-47d8-ae0c-d8088f7439d2` all SUCCESS, all exact merge SHA. Render web remains live on #253 merge `890f4a80c7a1fcd3b7545c63271581e1653d5127` deployment `dep-dckoluq9lscs73f69nmg`; no frontend changes in #254.
- Real scheduled execution, Railway Sandbox 21:30:07 UTC:
  `AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=2026-12-21T21:30:07Z build=fcf547c1 claimed=0 http_status=200 attempts=1 duration_ms=2324 target_path=/internal/connector-ai/evaluate api_status=ok`.
  Scoped Railway error query returned zero rows. INFRA/CONN runtime readiness PASS for this actual scheduled execution; numerical process exit telemetry not available (local exit tests distinct), external connector work and runtime simultaneous runs not certified. No forced external calls.
- Stripe Test only, synthetic customer `cus_VqvyoZw3KR7hiD` not assigned to any Avenqo company, subscription `sub_1UpE6HK4vojCzpX2aryC4pCJ`: Base CAD 39.99 monthly trialing, automatic tax true, trial start 1797888393/end 1798493193 (exactly 7 days). Same item `si_VqvyPJVAx09ILi` upgraded to Professional monthly CAD 89.99, then Professional yearly CAD 899.99, no proration, trial end preserved. Explicit cancellation of this test subscription only, provider returned canceled at 1797888424. No real charge. BILL-04/09/10 provider subchecks evidenced, app end-to-end status not promoted; no customer or tenant business data mutated.
- Commercial candidate: disallow newly purchased/increased extra_module, retain paid extras and legacy prices; enforce 2/5 caps on new onboarding and checkout, allow fewer, prompt upgrades, do not apply unverified Stripe updates. Existing-only add-on reduction and validated subscription core-item changes; preserve billing interval unless explicitly changed. Four actual standalone module policy tests PASS (no mocks for plans/addons); Python compileall PASS, full app integration and new candidate CI pending. Enterprise contract-specific module ceiling still requires a persistent signed contract entitlement model; not certified. 44-language business copy, full browser E2E, renewal/failure webhooks, LOYALTY ledger and all permissions still not certified.
- GO for tested #254 Sandbox recovery scope only. NO-GO for complete commercial activation and Production until all mandatory checks, LIVE configuration, rollback and backup are verified. No LIVE changes or infrastructure payment.

## 2026-12-21 — Stripe Test and Cron CI follow-up (newer evidence)

See [AVQ-CERT-001 BILLING / LOYALTY evidence](certification/AVQ_CERT_001_BILLING_LOYALTY_20261221.md). Stripe Test provider catalogue now has all four exclusive CAD Base/Professional recurring prices, real Québec tax calculation (39.99 + 5.99 = 45.98 CAD), and a provider-only unpaid trial Checkout session. No real payment or activation. Railway Sandbox annual/legacy map configured without deploy; monthly mappings and automatic-tax activation still gated. Latest unified candidate code SHA `4c594e6fe9d1470616e38e581fb43eda39750d00` adds the landing and pricing monthly/annual CAD toggle, comparison and theme-scoped styling plus pure loyalty proposal policy. Not deployed; no real browser screenshots or complete 44-language translation. BILLING 3 provider PASS / 2 FAIL / 9 BLOCKED / 6 NOT_RUN. Professional module and paid-extra limits need reconciliation without changing existing contracts. LOYALTY not fully implemented; no reward financial grants. PR #254 readiness-fixture fix `f545ac1834488d571ddc272b41eb75f1e4aa0bdf` fast Backend gate PASS; GitGuardian PASS (2 commits, no secrets); native security/SBOM PASS; paid CrowdStrike scan BLOCKED; final backend CI pending at evidence capture. No merge, no redeploy, no Production, no change to counter 73/88.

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

## 2026-12-21 — Choix des modules, Équipe, hiérarchie et confidentialité (exigences fondateur)

Statut : exigences validées par Paul, **implémentation et certification supplémentaires NOT_RUN**. Préserver la priorité P0 authentification (PR #253) et les conditions de publication. Aucun envoi réel, aucun document signé, aucune modification des tarifs, aucune modification Production. Ne pas refaire les audits existants.

### Inscription : secteurs puis modules

- Le catalogue des secteurs et sous-secteurs appartient au parcours d'inscription de l'entreprise, pas aux tableaux de bord. Élargir le catalogue existant couvrant les activités internationales, permettre la recherche et un secteur personnalisé, sans ajouter de faux indicateurs ni sélectionner silencieusement un secteur inadapté. Conserver une identité sectorielle persistée et utiliser son code pour les trois espaces Intelligence.
- Constat sur le candidat actuel : `web/src/lib/sectors/company-sector-taxonomy.generated.json` possède 30 entrées et 44 locales, reliées à 13 secteurs moteur distincts; ne pas confondre ces comptes avec le catalogue de profils `shared/sector_profiles.py`. Étendre le référentiel existant et ses traductions cohérentes; ne pas créer un deuxième catalogue divergent.
- Proposer les modules pertinents au secteur, mais laisser le propriétaire choisir les modules réellement souhaités parmi les modules autorisés. Ne pas activer automatiquement tous les modules. Réutiliser la sélection `selected_modules` et `module_limit` de `web/src/components/auth-form.tsx`, ainsi que `backend/app/services/module_entitlement_service.py`. La limite et les droits sont imposés côté serveur d'après le forfait approuvé, sans changer les prix, ni les quotas, ni activer les options non certifiées.

### Équipe : invitation, poste et organigramme

- Optimiser la page Équipe pour ajouter un employé (nom, adresse professionnelle, poste du référentiel ou intitulé personnalisé, service, superviseur, établissement/périmètre si applicable), présenter les accès résultants avant confirmation et envoyer une invitation par courriel sur action du gestionnaire autorisé. Pas d'envoi réel dans une recette synthétique. Réutiliser les invitations et les relations `reports_to_user_id` existantes : `web/src/components/workspace/team-workspace.tsx`, `backend/app/routers/workspace.py`, `backend/app/services/workspace_service.py`, `backend/app/models/workspace.py`.
- Invitation nominative avec token aléatoire à durée limitée, à usage unique, liaison à l'entreprise, au destinataire et aux droits approuvés, contrôle de l'identité à l'acceptation, renvoi/révocation gérés, limitation des tentatives et idempotence. N'afficher que le statut de livraison effectivement observé (en attente, accepté par le fournisseur si applicable, échec, expiré, accepté par l'employé, révoqué); ne jamais présenter une acceptation fournisseur comme preuve de réception. Ne jamais journaliser de secret, OTP de signature ou jeton.
- L'employé rejoint uniquement l'entreprise prévue, ne passe pas par un nouvel onboarding commercial de propriétaire. Son espace et les trois modes Intelligence montrent uniquement les modules et données qu'il peut consulter et les actions qu'il peut accomplir. Le calcul côté serveur combine droits du plan et modules sélectionnés, adhésion active à l'entreprise, droits explicites associés au rôle/poste, portée hiérarchique et périmètre opérationnel, ainsi que les prérequis applicables. Aucun droit acquis uniquement parce qu'un lien est visible, qu'un titre est saisi ou qu'une personne est plus haut dans l'organigramme. Le gestionnaire ne peut déléguer plus que son authority et le propriétaire conserve le contrôle de son entreprise, pas des autres entreprises.
- Refus par défaut, RBAC côté serveur (API, export, événements, IA, accès objet/champ et actions), PostgreSQL RLS et isolation de tout cache. La promotion, mutation, désactivation et révocation prennent effet sans élargir les droits d'une session ancienne. Aucun accès métier privé via Super Admin. Ne pas modifier les permissions de Produits_Ero ou d'employés réels pour la recette.

### Avis de confidentialité et contrats restants

- Au premier accès de l'employé, présenter les avis applicables, politiques de confidentialité et engagements individuels exigés par son entreprise dans une étape dédiée, accessible et localisée; possibilité de consulter et télécharger les documents, d'accepter ou refuser explicitement. Statut de lecture distinct de l'acceptation et de la signature. En cas de refus ou d'obligation manquante, appliquer le périmètre restreint prévu par la politique approuvée sans empêcher de consulter les documents et demander de l'aide. L'avis est versionné : conserver les preuves minimales pertinentes (identité, tenant, document/version/empreinte, action volontaire, horodatage, trace d'audit protégée et durable); ne pas récolter des données inutiles.
- Distinguer les contrats de la société (uniquement le représentant légal ou signataire dûment habilité) des engagements personnels de l'employé. Ni une invitation, ni la fonction d'administrateur, ni un simple bouton de consentement n'accorde une autorité de signature commerciale. Le signataire choisit et effectue lui-même l'acte, aucune signature automatique, aucune signature à sa place. Réutiliser `backend/app/services/contract_signature_service.py`, `backend/app/routers/contracts.py`, `web/src/components/settings/contracts-view.tsx` et le workflow d'approbation des versions. Ne pas inventer de nouveaux contrats ou modifier leur contenu sans approbation juridique/propriétaire; ne pas supprimer les preuves ou contourner les challenges. Les documents non signables, versions non approuvées et signatures échouées restent explicitement en attente.
- Visibilité admin seulement sur les statuts autorisés et journal d'audit; l'employé a accès à ses propres documents et copies signées. Rappel manuel/autorisé pour les obligations en attente; pas de message ou de signature en production sans action autorisée. Aucune allégation de conformité juridique automatique.

### Tests d'acceptation après stabilisation P0 (tous NOT_RUN dans cette passe)

1. Secteur et modules persistés à l'inscription; catalogue non affiché en vrac après connexion; module hors forfait, désactivé ou non autorisé refusé même via API.
2. Invitation email validée sur transport Sandbox ou capture de test, statut exact et acceptation uniquement par l'identité invitée; rejets lien expiré, révoqué, répété, mauvais tenant, adresse incorrecte et modification des privilèges. Aucun email réel de test à un employé réel.
3. Entreprises synthétiques isolées : propriétaire, responsable, employé de terrain et employé comptable; données et actions pertinentes uniquement, pas d'accès croisé entre équipes/tenants, ni escalade de rôle, ni accès direct par URL/ID/export/IA, ni cache partagé. Respect de la hiérarchie et révocation effective. Vérifier bureau/mobile, thèmes clair/sombre et locales.
4. Avis versionné accepté/refusé avec parcours de reprise; signature obligatoire en attente, signature non autorisée refusée, challenge expiré/rejeu refusé, version non approuvée bloquée, copies et audit uniquement accessibles aux parties autorisées; documents d'entreprise signés uniquement par leur signataire habilité. Les tests sur signatures et courriels restent synthétiques; aucune signature réelle exécutée par un agent.
5. Contrôles S03/S04/S08/S10/S12/S19/S22/S26–S28 pertinents de PMC_GLOBAL_SECURITY_001, sans relancer ni modifier la plateforme PMC. Pas de contournement et pas de nouvelle donnée client. Certification commerciale uniquement sur preuves réelles et gates existantes.

## P0 update 2026-12-21 — verified authentication deployment and connector cron recovery

See `docs/certification/AVQ_CERT_001_EVIDENCE.md` and `docs/certification/AVQ_CERT_001_CRON_CONTROLS.json`. PR #253 exact HEAD 06cb8b3 passed GitGuardian per founder's direct verification and mandatory CI; merged Sandbox only on `890f4a80c7a1fcd3b7545c63271581e1653d5127`, Railway SUCCESS, Render live, no file difference from checked hotfix. Produits_Ero real login remains blocked on authorized user session. Connector AI Cron original four 502 during API rollout; same-SHA recovery deployment `62323e66-4a84-4f74-9098-607a7f3e642c` actually executed at 15:32:25 Montréal: HTTP 200, API ok, claimed=0, attempts=1, 1820 ms, no errors. This is scoped operational PASS on current Sandbox SHA, not the entire INFRA/CONN domains. Durable readiness patch PR #254 `57bab03647b1f86a7ca6ec4a81c0bee4b1c21813` is separate and unmerged; nine new mocked tests plus three existing regression functions pass locally. Mandatory CI/GitGuardian/new-SHA execution pending. No code/configuration changes to other Railway services, no production changes, no payments. The full AVQ-CERT-001 matrix remains to be defined and validated; provided domain counts sum 335 vs stated 340. Do not increase certification or 73/88 board counters without individually verified records.


## 2026-12-21 — commercial catalog and sector integrations (AVQ-CERT-001 BILL / CONN)

- PR #252 HEAD `ef15902b38c83f7db5afa6ac6c1a9ff92761757a` was inspected: OPEN, mergeable=false. Do not merge over current Sandbox; reconcile the existing candidate and run full required checks first.
- Stripe MCP on **Bac à sable de PMC Solutions AI**, `livemode=false`, verified Professional CAD 89.99/month and 899.99/year (both active, tax-exclusive) using actual Price retrieval. IDs `price_1UpA5KK4vojCzpX2vgf2AkuI` and `price_1UpA5PK4vojCzpX2wLemqAXA`. Base 39.99/month and 399.99/year absent. Existing legacy Demo/Base 29.99 and Professional 49.99 CAD monthly are preserved; no subscription changes. Enterprise remains contractual, no automatic Checkout. Stripe Tax settings active with test CA/QC registrations; default exclusive, no preset product tax code. A new branded Base product needs founder confirmation of tax classification before creation; candidate retrieved via Stripe tax code search: `txcd_10103001` (web SaaS business use) or `txcd_10103101` (electronic download business use). No tax registration mutation or live charge. Backend Sandbox Railway OAuth returns variable **names only**: STRIPE_PRICE_BASE / DEMO / PROFESSIONAL exist, annual and legacy map names absent. Do not overwrite existing mappings or redeploy until the candidate supports the approved amounts, existing ID/legacy preservation is verified, and CI is green. No runtime variable changes made. BILL catalog partial; Checkout/webhook/visual certifications NOT_RUN.
- New source `backend/app/connectors/samsara.py` and tests `tests/backend/test_samsara_gps_adapter.py` on this candidate. Seven isolated offline tests passed (unittest, httpx MockTransport; no credentials or live API calls). Read-only fixed HTTPS GPS snapshot endpoint with provider timestamp, valid coordinates, km/h conversion, cursor validation, rejected count and sanitized failures. Snapshot is last-known data, not a live event. No fake coordinates. No commerce-order mapping. **NOT REGISTERED / NOT CONNECTED / NOT CERTIFIED**: must integrate via authorized encrypted tenant credentials, dedicated telemetry schema/provenance, dataset isolation, freshness, RBAC/assigned vehicles, backoff, feed cursor checkpoint and historical backfill, signed webhook if used, cache isolation, and tests before any live synchronization. API scope: Read Vehicle Statistics. Official refs: https://developers.samsara.com/reference/getvehiclestats and https://developers.samsara.com/docs/telematics.
- Sector policy: recommended integrations only for the onboarding-selected sector/subsector and enabled modules; no assumption all businesses need GPS or loyalty. Transport/logistics: Samsara GPS/fleet, dispatch/TMS, shipping; retail/e-commerce: Shopify, WooCommerce, approved POS; beauty/appointments: calendar and booking; restaurant: POS, reservations, inventory; construction: project/jobsite, time, authorized accounting; services: CRM, calendars, invoicing; international/multisite: authorized local connectors, currency and region. Existing adapters must keep real readiness; new candidates remain unavailable until provider authorization and acceptance. No new paid service.
- Loyalty scope pending founder confirmation (customer loyalty per tenant vs subscription loyalty vs both). No automatic discount, credit or financial commitment without approved rules; use explicit rewards eligibility, append-only idempotent ledger, refunds/reversals, tenant and permission isolation, no shared cross-tenant points. Do not increase certification counters for unimplemented features.


## Subsequent fix — per-product Stripe Tax classification

Candidate commit `6f53fc9750a19cec0b7925b35aee3b429b013f23` fixes a blocking guard discovered while comparing actual Stripe Test setup to `backend/app/services/stripe_gateway.py`. The Stripe account default tax_code is unset, but both AVENQO subscription products have the founder-approved SaaS code txcd_10103001. Do not change the default of the shared PMC account and affect other platforms. Subscription Checkout now verifies the actual Stripe Price product, requires exactly the approved SaaS classification, explicitly exclusive price behavior, active Stripe Tax configuration and registration, exclusive account default behavior, required billing address, automatic tax, tax ID collection. The existing fail-closed default guard for non-subscription credit packs remains unchanged; those need separate tax/Checkout proof. No provider mutations, payments or deploy in this commit. Tested seven positive/negative unittest cases with the StripeClient boundary mocked (Stripe SDK absent in local VM; lightweight import stub only); actual SDK and integration CI still required. BILL-05 and BILL-06 stay BLOCKED; no false upgrade. This commit descends from reviewed UI and loyalty SHA so those previous test files remain unchanged.

## Subsequent live browser, security and invoice evidence

- `2026-12-21 21:36:14 UTC`: public `sandbox.avenqo.ca` landing and login loaded, browser submitted securely provided credentials; frontend `POST /api/auth/login` HTTP 401 and matching Railway backend `POST /api/v1/auth/login` 401. User-facing “Adresse e-mail ou mot de passe incorrect.” Auth service intentionally returns the same response for unknown/inactive account or failed password verification; no evidence identifying which condition. No credentials printed, account reset, or security bypass. AUTH successful Produits_Ero sign-in remains FAIL for the observed attempt / BLOCKED for further authenticated checks until valid credentials are confirmed. Current public pricing remains historical 29.99/49.99; new candidate not deployed.
- Real Stripe Test invoices limited to synthetic test subscription: `in_1UpE6HK4vojCzpX2k2MB9Z8e`, `in_1UpE6VK4vojCzpX2NDEssbm4`, `in_1UpE6bK4vojCzpX2yctnYU9B`: all CAD, livemode=false, amount_paid=0, amount_due=0. No real payment.
- Candidate `df9d13c910e0c73896e8fee944186c421351d788` PR #255 draft, mergeable, CI 50904567838 running (Flutter, frontend Next, cron images, secret guard SUCCESS at observed time; backend still running). Security run 50904567593 SBOM SUCCESS but Node high CVE audit FAIL, job 157133348232. Real npm registry fix with `npm audit fix --package-lock-only --ignore-scripts`, then `npm ci --ignore-scripts` and `npm audit --audit-level=high` exited 0, 0 vulnerabilities on adjusted lockfile. Exactly five lock entries changed: parse5 8.0.1→8.1.1, entities 8.1.0→9.0.0, semver 6.3.1→6.3.2 and two nested 7.8.5→7.8.6. No manifest dependency changes, no audit suppression. New full CI must validate updated SHA. CrowdStrike license still BLOCKED.
- Railway Sandbox API service Avenqo-Platform- variable names inspected via OAuth with values redacted, no secrets read. `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_BASE`, `STRIPE_PRICE_DEMO`, `STRIPE_PRICE_PROFESSIONAL`, `STRIPE_PRICE_BASE_ANNUAL`, `STRIPE_PRICE_PROFESSIONAL_ANNUAL`, `STRIPE_LEGACY_PLAN_PRICES`, `STRIPE_PRICE_CREDIT_DEMO`, `STRIPE_PRICE_CREDIT_PROFESSIONAL` present (presence is not proof value is correct). Absent: `STRIPE_AUTOMATIC_TAX_ENABLED`, `STRIPE_PRICES_BY_CURRENCY`, `STRIPE_PRICE_CREDIT_6500`, `STRIPE_PRICE_CREDIT_25000`, `STRIPE_PRICE_CREDIT_65000`, `STRIPE_PRICE_CREDIT_PROFESSIONAL_6500`, `STRIPE_PRICE_CREDIT_PROFESSIONAL_25000`, `STRIPE_PRICE_ENTERPRISE`, `STRIPE_ADDON_PRICES`. Required new base/pro CAD mappings and automatic Tax enablement must be coordinated with validated candidate; legacy aliases and contractual Enterprise optional, credit/add-on mappings require actual approved enabled offers. Do not put secret/webhook key on Render web or Vercel frontend. No LIVE keys requested or copied.
