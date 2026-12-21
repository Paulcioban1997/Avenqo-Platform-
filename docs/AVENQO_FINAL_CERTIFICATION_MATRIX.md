# AVENQO — matrice de certification

Date: 2026-12-21 America/Toronto  
FULL GREEN: non déclaré.

| Contrôle | Résultat | Preuve |
|---|---|---|
| Catalogue CAD approuvé 39,99 / 89,99 / 249,99 | PASS local | `payments/plans.py`, tests plans et billing |
| Annuels 399,99 / 899,99 / 2 499,99 | PASS local | catalogue et pages onboarding |
| Abonnements Stripe déjà liés | PASS local | `price_schedule=legacy_2026`, affichage 29,99 / 49,99 |
| Packs 19,99 / 69,99 / 129,99 | PASS local | Scale 109,99 refusé par le stress +20 % |
| Add-ons rentables utilisateur / site / module | PASS local code | droits seulement si `status=active` |
| Voix 29,99, stockage, connexion, Support Premium | BLOCKED volontaire | marge ou capacité non prouvée |
| Stockage 10 / 50 Gio | NOT APPROVED | stockage objet non prouvé |
| Fichier 250 Mio | PASS antérieur | `COMMERCIAL_MAX_FILE_MIB` |
| Checkout refuse un tarif Stripe divergent | PASS unitaire | `test_checkout_refuses_stripe_amount_that_differs_from_catalog` |
| Stripe Test Mode réel | BLOCKED | `STRIPE_SECRET_KEY`, webhook et Price IDs absents de cette VM |
| Essai, annulation, renouvellement, échec de paiement live test | NOT RUN | clés test absentes |
| Page Pricing interactive locale | PASS local | sélecteur annuel, économies, boutons signup, FAQ |
| Pyright local | PASS | `npx pyright@1.1.414 backend/app` : 0 erreur |
| TypeScript web | PASS local | `npx tsc --noEmit` |
| Suites billing, auth, onboarding, add-ons | PASS local | 76 passed |
| CI GitHub | FAIL sur `bb793513` | Backend Core, Pyright, 7 erreurs; correctif local ensuite |
| GitGuardian | PASS sur `bb793513` | « No secrets detected », 26 commits |
| sandbox.avenqo.ca | NOT UPDATED | santé actuelle SHA `e853dbde09aa9c3be5c3816d1e3a690e20b89721`, anciens prix encore servis |
| avenqo.ca | NOT DEPLOYED | page Pricing publique montre encore 29,99 / 49,99 |
| Production GO | NO-GO | autorisation finale Paul requise après Sandbox |
