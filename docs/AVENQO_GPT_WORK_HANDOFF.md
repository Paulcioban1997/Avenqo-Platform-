# AVENQO — dossier de reprise GPT Work

## 1. Résumé exécutif

Paul a approuvé la grille CAD du 2026-12-21. Le code local applique Base 39,99 / 399,99, Professional 89,99 / 899,99, Enterprise à partir de 249,99 / 2 499,99, packs 19,99 / 69,99 / 129,99, et des add-ons. Sandbox n’est pas redéployée. Production n’est pas touchée. FULL GREEN non déclaré.

## 2. Architecture

- Web Next.js: production `https://avenqo.ca` sur Vercel; Sandbox `https://sandbox.avenqo.ca` sur Render
- API FastAPI: production `https://api.avenqo.ca` sur Railway
- Catalogue: `payments/plans.py`
- Options: `payments/addons.py`, `backend/app/services/addon_service.py`
- Droits: uniquement `billing_addons.status=active`

## 3. Dépôt

`Paulcioban1997/Avenqo-Platform-`

## 4. Branches

- Travail: `cursor/avenqo-commercial-release-9d53`
- Sandbox: `integration/avenqo-sandbox-latest-20261113`
- Production: `main`

## 5. SHA

- Départ de cette reprise: `fdf466ffcee6a0acbce4d90ce231935a443b0dee`
- Sandbox servi: `e853dbde09aa9c3be5c3816d1e3a690e20b89721`
- `main` distant au fetch: `50f74479145cdd537c370baf0614d5f205112e4b`
- HEAD poussé avant le correctif CI: `bb793513b856a13e243cae30d7d3e15e3fde776e`
- Après le prochain commit, lire `git rev-parse HEAD`.

## 6. Pull requests

PR Sandbox: https://github.com/Paulcioban1997/Avenqo-Platform-/pull/252
Base: `integration/avenqo-sandbox-latest-20261113`. Non fusionnée. Aucune fusion Production.

## 7. Modifications

Catalogue, checkout annuel, garde de montant Stripe, grandfathering, add-ons, migration `0116`, pages Pricing / onboarding / personnalisation, rentabilité Super Admin sans revenus inventés.

## 8. Terminé localement

Grille approuvée dans le code. Scale à 129,99. Voix incluse à 0. Fichier 250 Mio. Options déficitaires ou non applicables désactivées.

## 9. Partiel

Stripe Test Mode, webhooks add-on réels, Price IDs Sandbox, déploiement, certification E2E Sandbox.

## 10. Tests

Voir la matrice. Les suites ciblées billing, plans, migrations et add-ons ont été relancées pendant cette passe.

## 11. GitHub Actions

Sur `bb793513`: Backend Core en échec, Pyright, 7 erreurs. Les autres jobs observés ont réussi, y compris Frontend Web, Flutter, secret guard et scans. Vercel `web` a échoué; les projets `avenqo_platform`, `avenqo-platform-ohw6` et `avenqo-release-sandbox` ont réussi. Le build Next local réussit. Les journaux Vercel `web` ne sont pas lisibles sans accès Vercel.

## 12. GitGuardian

Contrôle GitHub `GitGuardian Security Checks` sur `bb793513`: succès, « No secrets detected », 26 commits scannés. Aucune alerte mot de passe sur cette tête. Ne pas désactiver le contrôle.

## 13. Catalogue

Candidat approuvé, pas encore servi par Sandbox ni Production. Les comptes `legacy_2026` gardent 29,99 / 49,99.

## 14. Add-ons

Activables dans le code: utilisateur 7,99, site 14,99, module 19,99, packs IA. Désactivés: stockage 9,99, connexion 9,99, Voice 29,99, Support 49,99.

## 15. Rentabilité

`docs/AVENQO_ADDONS_PROFITABILITY_AUDIT.md`. Simulations, pas factures.

## 16. Stripe

Noms requis, valeurs jamais copiées: `STRIPE_SECRET_KEY` (`sk_test_`), `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_BASE`, `STRIPE_PRICE_PROFESSIONAL`, `STRIPE_PRICE_BASE_ANNUAL`, `STRIPE_PRICE_PROFESSIONAL_ANNUAL`, `STRIPE_PRICE_CREDIT_6500`, `STRIPE_PRICE_CREDIT_25000`, `STRIPE_PRICE_CREDIT_65000`, `STRIPE_ADDON_PRICES`. Absents de cette VM. Ne pas utiliser de clé LIVE.

## 17–21. Hébergement

Railway, Render, Vercel: non redéployés ici. Sandbox sert encore `e853dbde`. Production sert encore 29,99 / 49,99.

## 22–23. Sauvegarde et rollback

Rollback Sandbox: revenir à `e853dbde`. Sauvegarde Production obligatoire avant migration.

## 24. Tâches restantes

`docs/AVENQO_REMAINING_TASKS.md`.

## 25. Blocages

Clés Stripe test absentes sur cette VM. Price IDs annuels et add-ons absents. Jetons Railway / Render absents. Stockage objet non prouvé. Backend Core à recorriger puis relancer.

## 26. Décisions approuvées

Grille, packs Starter et Growth, Scale recalculé, voix prépayée, fichier 250 Mio, pas de nouvelle infrastructure payante.

## 27. Autorisations encore nécessaires

Secrets Stripe Test et Price IDs Sandbox à configurer hors de cette VM, sans afficher les valeurs. Jetons de déploiement Railway et Render. Fusion Sandbox seulement après CI verte et certification Test Mode. Production seulement après certification Sandbox. Activation Voice, stockage, connexions et Support seulement après preuves.

## 28. Reprise

Lire ce fichier, la matrice, l’audit et `git status`. Ne pas recommencer l’audit de marge. Ne pas modifier JARVIS, PMC, FISQORA, JAVENO.

## 29. Commandes

```bash
git rev-parse HEAD
python3 -m pytest tests/backend/test_billing.py tests/backend/test_billing_addons.py tests/payments -q
curl -s https://sandbox.avenqo.ca/api/health
curl -s https://avenqo.ca/pricing | grep -E '29,99|39,99'
```

## 30. Prochaine action

Pousser le candidat, ouvrir la PR vers `integration/avenqo-sandbox-latest-20261113`, exécuter la CI, puis seulement ensuite déployer Sandbox si les contrôles passent et si les Price IDs test correspondent à la grille affichée.

## Prompt GPT Work

Tu reprends AVENQO sur `cursor/avenqo-commercial-release-9d53`. Lis `docs/AVENQO_GPT_WORK_HANDOFF.md`, la matrice, l’audit add-ons et le rapport de déploiement. La grille 39,99 / 89,99 / 249,99 est approuvée dans le code, pas encore certifiée sur sandbox.avenqo.ca. Ne change pas les abonnements `legacy_2026`. N’utilise pas Stripe LIVE. Ne déploie pas avenqo.ca sans le GO final de Paul. Ne modifie pas JARVIS, PMC AI Engineering, FISQORA ni JAVENO. Si les clés `sk_test_` manquent, arrête la certification Stripe et nomme les secrets manquants sans afficher de valeur. Ne déclare pas FULL GREEN.
