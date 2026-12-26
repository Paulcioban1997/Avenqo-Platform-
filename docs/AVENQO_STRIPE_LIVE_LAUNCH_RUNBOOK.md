# AVENQO — Procédure de validation commerciale Stripe LIVE (Phase 9.2)

> [!CAUTION]
> **AUCUN débit réel Stripe LIVE ne doit être déclenché sans autorisation explicite (GO) du fondateur.**
> À la date de la Phase 9.2 : `STRIPE_LIVE_CREDIT_PACKS_ENABLED=false`, `STRIPE_AUTOMATIC_TAX_ENABLED=false`, `MINOR_ENTREPRENEUR_EXCEPTION_ENABLED` non défini, et `Produits Ero` (`9c97cb94-e9f9-46fb-afd4-8a1d21019cff`) demeure strictement isolé en Stripe TEST (`billing_mode='test'`).

## 1. Grille commerciale cible (CAD)

| Offre / Pack | Prix mensuel | Prix annuel | Crédits IA inclus | Statut commercial Phase 9.2 |
| :--- | ---: | ---: | ---: | :--- |
| **Base** | 39,99 \$ CAD | 399,99 \$ CAD | 6 500 / mois | Verrouillé LIVE (testé en TEST) |
| **Professional** | 89,99 \$ CAD | 899,99 \$ CAD | 25 000 / mois | Verrouillé LIVE (testé en TEST) |
| **Enterprise** | À partir de 249,99 \$ CAD | À partir de 2 499,99 \$ CAD | Sur contrat | Devis personnalisé |
| **Pack Starter** | 19,99 \$ CAD (unique) | — | 6 500 | `TEST` uniquement |
| **Pack Growth** | 69,99 \$ CAD (unique) | — | 25 000 | `TEST` uniquement |
| **Pack Scale** | 129,99 \$ CAD (unique) | — | 65 000 | `TEST` uniquement |

*Les tarifs et allocations acquis des abonnés historiques doivent rester intégralement préservés.*

## 2. Prérequis juridiques et fiscaux (Bloquants avant LIVE)

1. **Statut d'incorporation du fournisseur (`provider_incorporation_status`)** : actuellement `UNVERIFIED_PENDING_INCORPORATION`. Le fondateur doit confirmer la dénomination juridique exacte, le NEQ / numéro fédéral, l'adresse légale et les numéros TPS/TVQ avant toute émission de facture LIVE officielle ou signature finale de contrat SaaS exécutoire.
2. **Taxes applicables (TPS/TVQ / HST / TVA)** : `STRIPE_AUTOMATIC_TAX_ENABLED=false` tant que les inscriptions fiscales et l'origine de facturation ne sont pas validées dans Stripe Tax. Ne jamais afficher une déclaration fiscale comme « prête à transmettre » sans révision professionnelle.
3. **Politique de remboursement et d'annulation** : publier les modalités finales (délai de rétractation, prorata, conservation/exportation des données après fermeture).

## 3. Protocole de validation en 10 points (à exécuter uniquement après GO explicite)

1. **Offre & Price ID LIVE** : vérifier que le Price ID cible correspond exactement au montant CAD, à la récurrence (mois/an) et à la devise du catalogue centralisé (`payments/plans.py`).
2. **Taxes & facturation** : confirmer `automatic_tax` (si activé) ou la ventilation manuelle TPS (5 %) / TVQ (9,975 %) selon la juridiction réelle du client.
3. **Isolation TEST vs LIVE** : confirmer que le tenant pilote n'est **pas** `Produits Ero` (sauf décision explicite), que `billing_mode='live'`, et que le Super Admin sépare strictement `active_paid_customers` vs `active_test_customers`.
4. **Encaissement contrôlé** : effectuer un paiement pilote sur une carte autorisée par le fondateur pour le montant minimal validé (ou pack Starter 19,99 \$ CAD), avec trace `payment_intent.id`.
5. **Webhook signé & idempotent** : vérifier `POST /api/v1/billing/webhook` :
   - Signature HMAC `Stripe-Signature` vérifiée (`400` si invalide).
   - Résolution tenant sous `FORCE RLS` (`avenqo_app`).
   - Rejeu du même `event.id` retournant `duplicate: true` sans double activation ni double crédit.
6. **Activation de l'abonnement** : vérifier `billing_accounts.status='active'`, `lifecycle_state='SUBSCRIPTION_ACTIVE'`, `current_period_end` cohérent, et accès immédiat aux modules autorisés.
7. **Attribution des crédits IA** : vérifier le crédit exact du lot dans `tenant_ai_credit_balances` et l'écriture immuable dans `tenant_ai_credit_ledger_entries` (mensuel pour abonnement annuel).
8. **Facture commerciale** : vérifier la génération de la facture PDF/Stripe (`billing_invoices`), l'identité légale exacte, la ventilation des taxes et le numéro séquentiel.
9. **Renouvellement** : vérifier la simulation/cycle `invoice.paid` et la réinitialisation mensuelle des crédits inclus (sans effacer les crédits achetés).
10. **Annulation & remboursement** : vérifier `cancel_at_period_end=true` + réactivation possible avant échéance, puis remboursement intégral contrôlé (`refund.created`) avec révocation propre des crédits du pack remboursé et rapprochement comptable Super Admin.

## 4. Critères d'arrêt / Rollback immédiat

- Désactiver immédiatement `STRIPE_LIVE_CREDIT_PACKS_ENABLED=false` en cas d'écart de montant, taxe incorrecte, échec webhook `>= 1`, ou double débit/crédit.
- Conserver `AVENQO` et `Produits Ero` intacts; ne jamais supprimer de ligne `billing_invoices` ni d'écriture d'audit.
