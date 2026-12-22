# AVENQO — matrice de certification

Date: 2026-12-22 America/Toronto  
FULL GREEN: non déclaré.

| Contrôle | Résultat | Preuve |
|---|---|---|
| Catalogue CAD approuvé 39,99 / 89,99 / 249,99 | PASS local | `payments/plans.py`, tests plans et billing |
| Annuels 399,99 / 899,99 / 2 499,99 | PASS local | catalogue et page Pricing locale |
| Abonnements Stripe déjà liés | PASS local | `price_schedule=legacy_2026`, affichage 29,99 / 49,99 |
| Packs 19,99 / 69,99 / 129,99 | PASS local | Scale 109,99 refusé par le stress +20 % |
| Add-ons rentables utilisateur / site / module | PASS local code | droits seulement si `status=active` |
| Voix 29,99, stockage, connexion, Support Premium | BLOCKED volontaire | marge ou capacité non prouvée |
| Fichier 250 Mio, distinct du cumul | PASS local | `COMMERCIAL_MAX_FILE_MIB`, tests quota |
| Cibles cumulées 10 / 50 Gio et Enterprise contrat | NOT ACTIVATED | `storage_commercially_approved=False` |
| 500 Go / 2 To / 100 To comme offres | RETIRÉ | catalogue et tests refusent ces plafonds |
| Checkout refuse un intervalle Stripe divergent | PASS local après correctif de test | `test_stripe_sdk_price_shape.py` |
| Stripe Test Mode réel | BLOCKED | `STRIPE_SECRET_KEY`, webhook et Price IDs absents de cette VM |
| Essai, annulation, renouvellement, échec de paiement live test | NOT RUN | clés test absentes |
| Page Pricing interactive locale | PASS local | Playwright: annuel 399,99 / 899,99 / 2 499,99, FAQ 250 Mio et 10 / 50 Gio |
| Pyright local | PASS | `npx pyright@1.1.414 backend/app` : 0 erreur |
| CI GitHub sur `ef15902b` | PASS | Backend Core job `156959232355`: Pyright 0 erreur, Voice Master 691 passed, PostgreSQL 105 passed |
| Vercel `web` sur `cf4bc665` | FAIL | `dpl_565eieCmtFmsjoSBD4hEoFNnUKSs`. Build Linux: TS2307 si `/shared` est absent |
| Vercel `web` sur `ef15902b` | PASS | Ready `H5TywVsyvxivuapDrwnFBBW8yv4Q`. Journaux bruts Vercel non lus sans jeton |
| Build Linux `npm run build` équivalent Vercel | PASS | catalogues présents, TypeScript terminé, 82 pages, exit 0. Garde `vercel-shared-catalogs.test.ts` |
| Autres projets Vercel | PASS | `avenqo_platform`, `avenqo-platform-ohw6`, `avenqo-release-sandbox` |
| GitGuardian | PASS sur `ef15902b` | « No secrets detected », 32 commits |
| sandbox.avenqo.ca | NOT THIS CANDIDATE | worker login: frontend `890f4a80`, API `fcf547c1`. PR #252 non déployée |
| avenqo.ca | NOT DEPLOYED | ancienne grille encore servie |
| Production GO | NO-GO | autorisation finale Paul requise après Sandbox |
