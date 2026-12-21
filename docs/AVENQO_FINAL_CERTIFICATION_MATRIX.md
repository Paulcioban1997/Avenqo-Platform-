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
| Vitest web | PASS local | 84 fichiers, 828 tests |
| TypeScript web | PASS local | `npx tsc --noEmit` |
| Suites sécurité, billing, plans | PASS local après correction du référentiel catalogue | 347 passed, 99 skipped dans la relance ciblée; le test catalogue attend maintenant 39,99 / 89,99 et le plancher Enterprise 249,99 sans l’utiliser comme MRR |
| CI GitHub | NOT RUN sur le nouveau commit | branche pas encore poussée au moment de cette matrice, à relire après push |
| GitGuardian | NOT RUN | aucun workflow GitGuardian dans `.github` |
| sandbox.avenqo.ca | NOT UPDATED | santé actuelle SHA `e853dbde09aa9c3be5c3816d1e3a690e20b89721`, anciens prix encore servis |
| avenqo.ca | NOT DEPLOYED | page Pricing publique montre encore 29,99 / 49,99 |
| Production GO | NO-GO | autorisation finale Paul requise après Sandbox |
