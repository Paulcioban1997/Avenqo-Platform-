# AVENQO — Phase 5 : Universal Adaptive Business Engine (Matrice des 30 secteurs & Audit Quotas)

> **Principe fondamental** : Aucun module facturable supplémentaire n'est créé artificiellement. L'entreprise choisit son secteur à l'inscription (sous-secteur facultatif / « Non précisé ») ; AVENQO adapte ses fonctionnalités, KPI, postes, procédures et connecteurs recommandés via une configuration persistante, versionnée (`v1`) et strictement isolée par RLS PostgreSQL.
> **Sécurité anti-escalade** : Un intitulé de poste ne confère jamais automatiquement de privilège RBAC élevé.

## 1. Audit de l'option Utilisateur supplémentaire (`7,99 $ CAD / mois`)

| Option | Plafond absolu (sans add-on) | Quota extensible actuel (`payments/addons.py`) |
|---|---|---|
| **Base (`39,99 $/mois`)** | 3 utilisateurs inclus (propriétaire inclus), aucune extension | 3 inclus + `extra_user` à `7,99 $ CAD/mois` (recommande *Professional* dès que le total atteint `89,99 $`) |
| **Professional (`89,99 $/mois`)** | 10 utilisateurs inclus (propriétaire inclus), aucune extension | 10 inclus + `extra_user` à `7,99 $ CAD/mois` |
| **Enterprise (`249,99 $+/mois`)** | Déterminé contractuellement | Déterminé contractuellement (`EnterpriseOverride.quota_overrides`) |

- **Statut** : L'offre `extra_user` à `7,99 $ CAD/mois` et les droits acquis existants sont **préservés intacts** en attente de votre arbitrage explicite (plafond absolu vs quota extensible).
- **Transparence** : `GET /api/v1/billing/addons/capacity` retourne désormais `included_users`, `addon_users`, `max_users`, `active_users`, `pending_invitations`, `available_seats`, `extra_user_addon_price_cad`, et `extensible_via_addon`.

## 2. Architecture technique

```
Inscription 8 étapes (secteur obligatoire, sous-secteur facultatif)
   └─► CompanySectorConfiguration (v1, RLS forcé)
          ├─► CompanyOrgPosition (anti-escalade RBAC)
          ├─► Transport & Logistique : Samsara (config), ISAAC (partenaire), Geotab (partenaire)
          │     ├─► AVENQO Driver (/sector/transport/driver) — HOS/ELD lecture seule
          │     ├─► AVENQO Fleet Control (/sector/transport/dispatch) — garde fraîcheur 15 min
          │     └─► Documents BOL / POD ─► OCR ─► Rapprochement comptable
          ├─► Pharmacie (Prototype synthétique : /sector/pharmacy)
          │     ├─► Inventaire & comptage assisté (validation humaine obligatoire)
          │     └─► File administrative ordonnances (validation pharmacien requise)
          └─► LiveIntelligenceEngine ─► Planète interactive 3D (données réelles uniquement)
```

## 3. Matrice des 30 secteurs canoniques (`shared/company_sectors.py`)

| # | Code | Fonctionnalités prioritaires | Postes modèles | Connecteurs cibles | Validations humaines | Statut réel |
|---|---|---|---|---|---|---|
| 1 | `transport` | Dispatch Center, BOL/POD/OCR, AVENQO Driver HOS/ELD | Président, Dir. opérations, Dispatcher, Chauffeur, Comptable, Mécanicien | Samsara, ISAAC, Geotab, POC Connect | Assignation finale, ELD lecture seule | **Prototype Sandbox** (`ISAAC`/`Geotab` partenaire requis) |
| 2 | `delivery_courier` | Dispatch tournées, POD signés | Dir. logistique, Dispatcher, Livreur | Samsara, ShipStation, POC Connect | Confirmation signée | **Prototype Sandbox** |
| 3 | `pharmacy` | Inventaire/comptage assisté, file admin ordonnances | Pharmacien propriétaire, Pharmacien, Tech, Assistant, Caissier, Comptable | POS, QuickBooks, Xero | Pharmacien obligatoire ; zéro diagnostic | **Prototype Sandbox** (synthétique uniquement) |
| 4 | `retail` | Transactions & Reçus, Gestion des stocks | Propriétaire, Gérant, Caissier, Inventaire, Comptable | Shopify, WooCommerce, Square, Clover, Lightspeed | Remboursements, écritures | **Opérationnel** |
| 5 | `restaurant` | Gestion commandes, Inventaire ingrédients | Propriétaire, Chef/Gérant, Serveur, Caissier | Toast, Lightspeed Rest., TouchBistro | Clôture caisse | À développer |
| 6 | `construction` | Planification chantiers, Suivi matériaux | Entrepreneur, Chargé projet, Contremaître, Estimateur | QuickBooks, Sage, Xero | Bons de commande | À développer |
| 7 | `medical` | Rendez-vous admin, Organisation administrative | Directeur, Secrétaire, Professionnel, Comptable | Google/Outlook Calendar | Zéro décision clinique auto | À développer |
| 8 | `auto` | Ordres réparation, Gestion pièces | Propriétaire, Chef atelier, Mécanicien, Conseiller | Square, QuickBooks | Devis client | À développer |
| 9 | `manufacturing` | Suivi production, Contrôle qualité | Dir. usine, Superviseur, Inspecteur qualité | Odoo, SAP, QuickBooks | Libération lots | À développer |
| 10 | `hospitality` | Réservations, Gestion chambres | Directeur, Réceptionniste, Entretien | Stripe, Calendar, QuickBooks | Surclassements/remb. | À développer |
| 11 | `agriculture` | Suivi activités, Inventaire équipements | Exploitant, Chef culture, Technicien | QuickBooks, Xero | Validation lots | À développer |
| 12 | `real_estate` | Gestion propriétés, Suivi demandes/baux | Courtier, Gestionnaire, Adjoint | Calendar, QuickBooks, Stripe | Validation baux | À développer |
| 13 | `it_services` | Tickets support, Interventions/projets | Dir. TI, Ingénieur, Chef projet | Calendar, Stripe, QuickBooks | Mise en production | À développer |
| 14 | `beauty` | Rendez-vous, Gestion produits | Propriétaire, Styliste, Réceptionniste | Square, Calendar, Meta Ads | Annulations facturées | À développer |
| 15 | `consulting` | Gestion mandats, Heures facturables | Associé, Consultant, Analyste | Calendar, QuickBooks, Xero | Feuilles de temps | À développer |
| 16–30 | `finance`, `insurance`, `legal`, `education`, `hr_recruitment`, `wholesale`, `veterinary`, `public_services`, `telecom`, `commercial_real_estate`, `property_management`, `fitness_gym`, `events`, `cleaning_services`, `custom` | Tableau de bord sectoriel & KPI, Transactions/documents & suivi opérationnel | Propriétaire, Resp. opérations, Spécialiste métier, Comptable | API AVENQO, QuickBooks, Stripe | Validation humaine métier & financière | Planifié (config générale `v1` prête) |

## 4. Propositions de maquettes avant déploiement massif
- **Transport** : déjà prototypé sur `/sector/transport/driver` et `/sector/transport/dispatch` (conforme aux maquettes fournies par le fondateur).
- **Pharmacie** : déjà prototypé sur `/sector/pharmacy` (bandeau réglementaire + données synthétiques exclusivement).
- **Autres secteurs** : prioriser ensuite **Restauration**, **Construction**, **Cliniques (admin)** et **Manufacturier** selon la demande commerciale vérifiée.
