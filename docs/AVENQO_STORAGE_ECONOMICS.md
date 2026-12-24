# AVENQO — Économie du stockage objet & Quotas commerciaux (Phase 6.1)

> **Date** : 2026-12-23 · **Buckets dédiés** : `avenqo-documents-jv1osf5w` (Production) & `avenqo-sandbox-documents-neo5n5` (Sandbox), strictement distincts de `BACKUP_S3_BUCKET`.

## 1. Quotas approuvés (affichés en Mo / Go / To, appliqués en octets exacts côté serveur)

| Forfait | Stockage inclus (commercial) | Limite serveur (octets) | Fichier individuel max | Limite serveur (octets) |
|---|---|---|---|---|
| **Base (`39,99 CAD/mois`)** | **500 Go** | `500 × 1024³ = 536 870 912 000` o | **250 Mo** | `250 × 1024² = 262 144 000` o |
| **Professional (`89,99 CAD/mois`)** | **2 To** | `2 × 1024⁴ = 2 199 023 255 552` o | **1 Go** | `1 × 1024³ = 1 073 741 824` o |
| **Enterprise (`249,99+ CAD/mois`)** | **Jusqu'à 100 To (contrat)** | `100 × 1024⁴` o (surchargé par contrat) | **5 Go** | `5 × 1024³ = 5 368 709 120` o |

## 2. Modèle de coûts réels (estimation conservatrice à 1,44 CAD/USD)

Références fournisseurs S3-compatibles (Railway Storage / Cloudflare R2 / AWS S3 Standard) :
- **Stockage pur** : `$0,015 USD/Go·mois` (`0,0216 CAD/Go·mois`, R2/Railway) à `$0,023 USD/Go·mois` (`0,0331 CAD/Go·mois`, AWS S3).
- **Trafic sortant (egress)** : `$0` (R2) à `$0,09 USD/Go` (AWS S3).
- **Requêtes PUT/GET** : négligeables à l'échelle PME (`< 0,50 CAD/mois` / entreprise).
- **Sauvegardes PostgreSQL** : **séparées** dans `avenqo-backups-u7bgklgz2` (les fichiers binaires ne gonflent pas les dumps SQL).

| Scénario | Utilisation réelle typique | Coût stockage estimé (CAD/mois) | Marge restante sur forfait (avant IA) | Risque à 100 % du quota |
|---|---|---:|---:|---|
| **Base (PME typique)** | 5–25 Go | `0,11 – 0,83 $` | **> 97 %** | À **500 Go** pleins : `10,80 – 16,56 CAD/mois` (surveiller dès 70 %) |
| **Professional (PME active)** | 20–100 Go | `0,43 – 3,31 $` | **> 96 %** | À **2 To** pleins : `44,24 – 67,83 CAD/mois` (surveiller dès 70 %) |
| **Enterprise (sur contrat)** | Selon SLA | Facturé au contrat | **Protégé par contrat** | **Ne jamais vendre 100 To à 249,99 $** : 100 To coûtent `2 212+ CAD/mois` en stockage brut |

## 3. Garde-fous techniques implémentés en Phase 6.1
- **Téléversement streaming multipart S3 (8 Mio/bloc)** dans `DocumentVaultService.store_document_stream` : zéro mise en mémoire tampon intégrale (`abort_multipart_upload` automatique si quota/taille/erreur).
- **Vérification stricte HTTP `413`** en cours de flux dès dépassement de `PLAN_MAX_FILE_BYTES` ou `available_bytes`.
- **Alertes préventives recommandées** : notifications à `70 %`, `85 %`, `95 %` du quota (`buildNotifications`).
- **Contractualisation Enterprise** : le quota Enterprise est « **jusqu'à 100 To selon contrat** », jamais illimité ni inclus par défaut à `249,99 $ CAD/mois`.
