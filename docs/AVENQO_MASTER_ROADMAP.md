# AVENQO — Master Roadmap & Audit de Parité Commerciale (Phase 6)

> **Dernière mise à jour** : 2026-12-23 (Amérique/Toronto)  
> **Base technique** : Commit Production `a7b52f53596104242c148874e12f128cc888a5cf` · Alembic `0123_phase5b_whitelabel_receipts_document_vault` · Entreprises préservées : **5 Sandbox / 18 Production**.  
> **Principe absolu** : Aucune fonctionnalité n'est déclarée opérationnelle sans preuve réelle vérifiée (code, tests, CI GitHub, base de données ou capture authentifiée). Aucun projet frère PMC (FISQORA, JAVENO, PMC AI Engineering) n'est affecté.

---

## 1. Synthèse des Phases 1 à 6

| Phase | Contenu clé | Révisions Alembic | PR / Statut | Preuve |
|---|---|---|---|---|
| **Phase 1–2** | Correction sécurité Pillow (`CVE-2026-137940`), tarification CAD, nettoyage Sandbox (206 → 5 entreprises protégées), Stripe Test | `0114–0119` | PR #252 — **Déployé Sandbox & Prod** | CI 14/14 PASS, DB vérifiée |
| **Phase 3** | Cosmic Premium Global, séparation Historique / Live, Universal Real-Time Event Engine, SSE mondial, KPI multisectoriels | `0119` | Fusionné & certifié Sandbox | Tests E2E & captures |
| **Phase 4 (Lots A & B)** | Source unique de données, moteur Qualité cohérent, planète 3D stabilisée (`earth-globe.tsx`, rotation 360° sans oscillation), Comptabilité Entrepreneur/Comptable, RH (sans Organigramme), Modules, Connexions, Équipe, Paramètres & logo entreprise, résiliation/suppression | `0120` | PR #259..#268 — **Déployé Sandbox & Prod** | CI verte, captures authentifiées |
| **Phase 5** | Universal Sector Intelligence (30 secteurs canoniques, Transport/ELD Samsara/ISAAC/Geotab, Pharmacie prototype synthétique) | `0121` | PR #271 — **Déployé Prod (`0121`)** | `sandbox_db_verify.py` 0 FAIL |
| **Phase 5A** | Enterprise Configuration Engine, `/signup` Cosmic Premium en **9 étapes**, Sector Template Engine, vue **« Ma journée »** (`/my-day`, 0 crédit IA) | `0122` | PR #272 — **Déployé Sandbox & Prod** | 14/14 CI, captures desktop/mobile |
| **Phase 5B / 5B.1** | **Transactions & Reçus** marque blanche pure (ReportLab `58mm`/`80mm`/`A4`, paiements fractionnés `7,00 = 5,00 + 2,00`, zéro branding Avenqo) + **Documents & Stockage** (`/documents-storage`, quotas par forfait, URLs HMAC, ZIP) | `0123` | PR #273 / #274 — **Déployé Sandbox (`eaebd481`) & Prod (`a7b52f53`)** | 14/14 CI, PDF `pypdf` vérifiés, 5 captures |
| **Phase 6** | Déblocage Vercel Production (`"main": true`), Stripe LIVE CAD (`39.99/89.99/249.99+` + packs `19.99/69.99/129.99 CAD`), webhook 10 événements, buckets S3 privés dédiés (`DOCUMENT_S3_*`), crons Railway Production, Master Roadmap | `0123` (aucun DDL) | En cours (PR Phase 6) | Voir section 4 |

---

## 2. Audit détaillé par domaine fonctionnel

### 2.1 Fonctionnalités sectorielles (`shared/sector_profiles.py`, `shared/company_sectors.py`)
- **Catalogue** : **30 secteurs canoniques** + sous-secteurs optionnels (« Non précisé » autorisé), aucun secteur Retail attribué par défaut.
- **Configuration** : choix exclusivement lors de l'inscription (`/signup` étape 4) et structure organisationnelle à l'étape 5 (persistée dans `company_enterprise_configurations` + journal `company_enterprise_config_audits`, RLS forcé).
- **Opérationnel / certifié** : `retail` (Transactions & Reçus, stocks, KPI), `my-day` (tableau de bord par rôle/secteur, 0 crédit IA).
- **Prototype Sandbox** : `transport` (`/sector/transport/driver`, `/sector/transport/dispatch`, garde fraîcheur ELD 15 min), `delivery_courier`, `pharmacy` (`/sector/pharmacy`, données synthétiques exclusivement, validation pharmacien obligatoire, zéro diagnostic/posologie).
- **Planifié (configuration générale `v1` prête)** : restauration, construction, clinique (admin), auto, manufacturier, hôtellerie, agriculture, immobilier, TI, beauté, conseil, finance, assurance, juridique, éducation, RH/recrutement, grossiste, vétérinaire, services publics, télécoms, immobilier commercial, gestion locative, fitness, événements, nettoyage, personnalisé.

### 2.2 Planète 3D — Cosmic Global Intelligence
- **Composant** : `earth-globe.tsx` (scène WebGL stable, non recréée sur SSE/KPI) + `business-global-intelligence.tsx` avec secours cartographique lorsque WebGL/textures échouent.
- **Fonctionnalités implémentées** : rotation continue 360° indépendante du framerate, pause, manipulation tactile/souris, zoom fluide, fuseaux IANA, éclairage jour/nuit, boussole, navigation Monde → Continent → Pays → Région → Ville → Établissement.
- **Deux onglets stricts** : *Données historiques* (dataset importé unique) vs *Données en temps réel* (connecteurs autorisés uniquement ; jamais de faux statut Live).
- **Isolation géographique** : aucune localisation inventée ni attribuée au siège social (ex. Jilin reste en Chine, sinon « Localisation non déterminée »).
- **Zero AI cost** : aucun appel LLM pour les actualisations, filtres ou mouvements du globe.

### 2.3 Contrats, signatures & essai gratuit de 7 jours
- **Essai gratuit** : 7 jours (remplace l'ancienne logique 15 jours pour les nouvelles inscriptions ; contrats existants préservés).
- **3 documents obligatoires** : Contrat d'abonnement, NDA, Licence privée d'utilisation.
- **Deux parcours** : signature électronique auditée (identité, consentement, horodatage, version) ou téléchargement PDF + signature manuscrite + réimportation + validation administrateur.
- **Restriction post-expiration** : maintien de l'accès aux contrats, paramètres, annulation, assistance et export des données.

### 2.4 Quotas employés & abonnements (`payments/plans.py`, `PlanLimitsService`)
- **Base (`39,99 CAD/mois` · `399,99 CAD/an`)** : 3 utilisateurs inclus (propriétaire inclus), 2 modules métier max, 6 500 crédits IA/mois, 500 Gio stockage.
- **Professional (`89,99 CAD/mois` · `899,99 CAD/an`)** : 10 utilisateurs inclus (propriétaire inclus), 5 modules métier max, 25 000 crédits IA/mois, 2 Tio stockage.
- **Enterprise (`à partir de 249,99 CAD/mois`)** : limites, modules, sites et crédits contractuels (`EnterpriseOverride`), 100 Tio stockage.
- **Arbitrage ouvert (`extra_user` à `7,99 CAD/mois`)** : offre existante et droits acquis préservés intacts ; décision fondateur en attente entre plafond absolu et quota extensible par add-on.

### 2.5 Crédits IA & économie unitaire (`payments/plans.py`, `AVENQO_AI_CREDITS_UNIT_ECONOMICS.md`)
- **Conversion interne configurée** : `AVENQO_PROVIDER_COST_PER_CREDIT_USD = 0,00030 USD/crédit` (plafond conservateur à `1,44 CAD/USD` = `0,000432 CAD/crédit`).
- **Modes IA facultatifs** : Gestion classique (défaut des nouvelles entreprises), IA à la demande, IA proactive (consentement explicite requis). **0 crédit consommé** pour la synchronisation, les transactions, reçus PDF, stockage, planète 3D et statistiques descriptives.
- **Marges nettes vérifiées sur les nouveaux packs CAD LIVE** (après coût IA plafond + frais Stripe `2,9 % + 0,30 CAD`) :

| Pack | Crédits | Prix CAD (HT) | Coût IA max (CAD) | Frais Stripe (CAD) | Marge nette (CAD) | Marge (%) |
|---|---:|---:|---:|---:|---:|---:|
| **Starter** | 6 500 | 19,99 $ | 2,81 $ | 0,88 $ | 16,30 $ | **81,6 %** |
| **Growth** | 25 000 | 69,99 $ | 10,80 $ | 2,33 $ | 56,86 $ | **81,2 %** |
| **Scale** | 65 000 | 129,99 $ | 28,08 $ | 4,07 $ | 97,84 $ | **75,3 %** |

### 2.6 Comptabilité, Transactions & Reçus, Documents & Stockage
- **Registre unique partagé** : *Transactions & Reçus* accessible depuis Global, Temps réel, Historique, Retail et Comptabilité, sans duplication comptable ni écriture supplémentaire lors de la réimpression.
- **Marque blanche pure** : ReportLab dédié (`58mm`/`80mm`/`A4`), zéro logo/mention « Avenqo », instantané immuable de l'identité commerciale, support multi-paiements (validé : `7,00 CAD = Interac 5,00 + Cash 2,00`), rejet strict PAN/CVV.
- **Modes Comptabilité** : Mode Entrepreneur (résumé, ventes/dépenses, pièces) & Mode Comptable (propositions, Grand Livre, balance, rapprochement, audit, préparation fiscale).
- **Documents & Stockage (`/documents-storage`)** : stockage objet privé S3 dédié (`DOCUMENT_S3_*`, refus explicite de `BACKUP_S3_BUCKET`), URLs signées HMAC expirables, contrôle MIME/extensions/magic bytes, export ZIP.

### 2.7 Paramètres, sécurité & 44 langues
- **Sections** : Profil, Entreprise (incluant logo), Préférences, IA, Notifications, Sécurité, Équipe & permissions, Confidentialité, Abonnement (désactivation renouvellement, date effective, réactivation), Suppression sécurisée avec réauthentification et conservation légale.
- **Séparation DB Production** : `DATABASE_URL` sur `avenqo_app` (non-superuser, non-bypassrls) ; `ALEMBIC_DATABASE_URL` sur `avenqo_migrate` (non-superuser, non-bypassrls, DDL dédié) ; `129` tables en forced-RLS ; `avenqo_backup` en lecture seule pour sauvegardes S3.
- **44 langues & thèmes clair/sombre** : conservés.

### 2.8 Matrice honnête des connecteurs

| Catégorie | Connecteur | État réel | Notes / Prérequis |
|---|---|---|---|
| **E-commerce** | Shopify | **Configurable / Opérationnel** | OAuth + webhooks signés existants |
| **E-commerce** | WooCommerce | **Configurable / Opérationnel** | Clés API + webhooks configurés en Prod |
| **Paiements** | Stripe | **Opérationnel (LIVE & Test)** | Abonnements + packs CAD v2, webhook 10 événements |
| **Calendrier** | Google Calendar | **Configurable / Opérationnel** | OAuth multi-origines |
| **Imports / API** | CSV / XLSX / JSON, API AVENQO, Webhooks | **Opérationnel** | Ingestion normalisée, déduplication, pagination serveur |
| **Transport / ELD** | Samsara | **Configurable (API officielle)** | Jeton entreprise requis |
| **Transport / ELD** | ISAAC Instruments, Geotab, POC Connect | **En développement / Partenaire requis** | Accès partenaire et API officiels requis |
| **POS / Marketplaces / ERP** | Square, Clover, Lightspeed, Toast, Amazon, SHEIN, Temu, AliExpress, QuickBooks, Xero, Sage, SAP, Odoo, Moneris, Adyen, etc. | **Catalogue cible / Non certifié** | Ne jamais afficher comme connecté sans clés et tests réels |

---

## 3. Décisions du fondateur actées
1. **CrowdStrike Falcon** : dérogation temporaire autorisée uniquement pour promouvoir Production ; le contrôle reste honnêtement marqué **`BLOCKED`** tant que `FALCON_CLIENT_ID`, `FALCON_CLIENT_SECRET` et `FALCON_CID` ne sont pas fournis.
2. **Tarification CAD** : `Base 39,99/399,99`, `Pro 89,99/899,99`, `Enterprise 249,99+`, packs `19,99 / 69,99 / 129,99 CAD`, droits acquis historiques préservés via `STRIPE_LEGACY_PLAN_PRICES`.
3. **Stockage documentaire** : buckets privés S3 dédiés (`avenqo-documents-jv1osf5w` Prod, `avenqo-sandbox-documents-neo5n5` Sandbox), strictement séparés des sauvegardes PostgreSQL.
4. **Workers Production** : `PLATFORM_RECONCILIATION_ENABLED=false` (réservé Sandbox) ; `avenqo-commerce-reconciliation-cron` (`*/15`) et `avenqo-connector-ai-cron` (`*/5`) déployés en respectant `COMMERCE_RECONCILIATION_COMPANY_OPT_IN=true`.
5. **Gouvernance migration** : interdiction d'exécuter `alembic upgrade head` en Production depuis un worktree non certifié et non promu sur `main`.

---

## 4. Infrastructure & Bloqueurs externes restants (Phase 6)
- **Stripe Tax** : `stripe.tax.Registration.list()` retourne **`0` enregistrement fiscal** (TPS/TVQ non encore déclarés dans Stripe Dashboard). `STRIPE_AUTOMATIC_TAX_ENABLED` reste **`false`** jusqu'à enregistrement des numéros TPS/TVQ par le fondateur.
- **CrowdStrike Falcon** : licence payante requise (`FALCON_CLIENT_ID`, `FALCON_CLIENT_SECRET`, `FALCON_CID`).
- **Arbitrage `extra_user` (`7,99 CAD/mois`)** : confirmer plafond absolu vs extension facturable.
- **Partenaires externes** : approbations API ISAAC, Geotab, POS Enterprise, marketplaces et ERP comptables.
- **Frontend Production Vercel (`avenqo.ca`)** : `vercel.json` et `web/vercel.json` avaient `"deploymentEnabled": { "main": false }`. Corrigé à `"main": true` en Phase 6 ; si Vercel reste bloqué au niveau du tableau de bord après fusion sur `main`, aucune modification DNS ne sera faite sans accord du fondateur (plan de repli Render prêt à soumettre).
