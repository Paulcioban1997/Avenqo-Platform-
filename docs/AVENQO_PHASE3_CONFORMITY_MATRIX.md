# AVENQO Phase 3D & Phase 4 — Matrice de conformité complète (Exigence → Code → Test → Capture → Résultat)

Dernière mise à jour : 2026-12-22 (Phase 4 Lot B)  
Branche d'intégration Sandbox : `integration/avenqo-sandbox-latest-20261113` (`10d757ffd3910a0751bf500ba5a7830e7132afde` → PR #260)  
Production (`avenqo.ca` / `api.avenqo.ca`) : **NO-GO — EN ATTENTE DU GO EXPLICITE DE PAUL** (SHA actuel `50f74479145cdd537c370baf0614d5f205112e4b`, intact)

> **Transparence sécurité** : **CrowdStrike Falcon Cloud Security** reste honnêtement documenté **BLOCKED** (licence payante `FALCON_CLIENT_ID`/`FALCON_CLIENT_SECRET` absente). Tous les scans natifs bloquants (`pip-audit`, `npm audit`, Bandit, Trivy IaC + Container, SBOM CycloneDX, Secret Guard, GitGuardian) sont **PASS**.

## Phase 3D — Certification mondiale, SSE P0, KPI multisectoriels & OCR

| Exigence | Code | Preuve / Test | Résultat |
|---|---|---|---|
| **P0 SSE mondial via Render** | `live_event_bus.py` (`call_soon_threadsafe`), `global_intelligence.py` (`after_seq_id` + catch-up PostgreSQL), `web/src/app/api/v1/global-intelligence/stream/route.ts`, `web/src/app/api/v1/live/stream/route.ts`, reconnexion auto `business-global-intelligence.tsx` | `test_phase3d_sse_and_sectors.py` + certification Playwright live 12 villes / 6 continents (`p3d_01..p3d_04.png`, `phase3d_worldwide_sse.webm`) | **PASS LIVE** (`0 → 12` sans rechargement, 9 villes visibles en direct, fly-to `Auckland, NZ` + `Retour à Montréal`) |
| **Globe 3D visible 24/7 (correction globe noir)** | `earth-globe.tsx` (éclairage ambiant nocturne + fallback `onError`) | `p3d_01_globe_night_visible.png`, `p3d_02_worldwide_sse_notifs.png` | **PASS LIVE** (continents, océans et lumières nocturnes visibles) |
| **KPI multisectoriels (`professional_services` inclus)** | `industry_intelligence_catalog.py` (`payment_received`), `finish-data.ts` (41 langues natives), fallback `live_intelligence_engine.py` | `enterprise-intelligence-i18n-consistency` (`138/138`) + Sandbox live `professional_services_kpis: ["payment_received"]` | **PASS LIVE** |
| **OCR PNG / TIFF / JPEG haute lisibilité** | `backend/Dockerfile` (`tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-fra`) | Re-test Sandbox post-PR #260 (Trivy + upload PNG/TIFF/JPEG + exports DOCX/PDF/TXT + Tenant B `404`) | **À re-certifier post-PR #260** |

## Phase 4 — Recette complète Produits Ero & refontes Cosmic Premium

| Priorité | Domaine | État / Preuve |
|---|---|---|
| **1** | Dataset & Transactions (`Superstore-utf8.csv`) | `GET /datasets/{id}/rows` enrichi (`search`, `sort_by`, `sort_dir`, `distinct_orders`, `valid_transactions`, `total_revenue`) + `cleaned-dataset-preview.tsx` paginé serveur. Réconciliation lecture seule **Produits Ero** : **`9 994` lignes, `5 009` commandes distinctes, `9 994` transactions valides, CA `2 297 200,86`, profit `286 397,02`**. |
| **2** | Qualité des données | `quality-v2` 3 piliers séparés (qualité intrinsèque, couverture analytique, fraîcheur/historique). `Superstore-utf8.csv` : `quality_score = 1.0` (`100/100`), jamais pénalisé pour ancienneté. |
| **3** | Données globales (`delivery_jl.csv`) | Globe nocturne corrigé + `_dataset_geo_markers` alimentant `global`/`history` uniquement (`delivery_jl.csv` : **`31 415` lignes géolocalisées valides**, jamais présentées comme Live). |
| **4** | Données en temps réel & Transactions & Reçus | Flux connecté, 12 événements mondiaux affichés en direct (`p3d_04_live_worldwide.png`), lien direct canonique `Transactions & Reçus`. |
| **5** | Comptabilité Entrepreneur / Comptable | Mode `entrepreneur` / `accountant` déjà présent sur un seul Grand Livre partagé (`accounting-view.tsx`). |
| **6** | Documents fiscaux interactifs | `tax-intelligence-panel.tsx` (49+ pays, formulaires préparatoires, validation, exports ZIP/PDF). |
| **7** | Ressources humaines | Zéro contraste blanc sur blanc détecté ; connecteurs RH/paie honnêtes (`Partenaire requis` / `En développement`). |
| **8** | Modules Cosmic Premium | `modules-view.tsx` refondu : icônes Cosmic, jauge de capacité (`Base 2 / Pro 5 / Ent. contrat / Central hors quota`), **zéro bouton blanc sur blanc**. |
| **9** | Connexions | Lien redondant supprimé (`connections/page.tsx`) + pagination serveur complète des datasets (`cleaned-dataset-preview.tsx`). |
| **10** | Équipe & Plafonds d'abonnement | `team-workspace.tsx` connecté à `/api/v1/billing/addons/capacity` (`PlanLimitsService` : Base 3 / Pro 10 / Ent. contrat, note non destructive). |
| **11** | `/billing/customize` | Refonte Cosmic clair/sombre dans `<AppShell>`, séparation récurrent vs ponctuel, garde `STRIPE_LIVE_CREDIT_PACKS_ENABLED=false`. |
| **12** | Crédits IA (audit Produits Ero + refonte) | Audit réel lecture seule **Produits Ero** : **`20 000`** inclus (`acquired_monthly_ai_credits`, droit acquis `legacy_2026`), **`6 500`** `purchased_balance` (0 achat Stripe enregistré), **`0` consommé** (`included_central: true`). Libellés techniques (`generate`, `generate_with_tools`, `unassigned`, `tenant_capabilities`, `cross_agent`) remplacés par des libellés clients. |
| **13** | Contrats & Signatures | Panneau `Contrats de mon entreprise (X / 3)` (NDA, Abonnement, Licence privée), bannière **Période de régularisation : 15 jours**, avertissement vérification humaine manuscrite (aucune validation auto OCR). |
| **14** | Certification finale & déploiement Sandbox | PR #260 → CI 100 % native PASS → Sandbox `54 PASS / 0 FAIL` (`5` entreprises préservées) → **STOP avant Production en attente du GO explicite de Paul**. |
