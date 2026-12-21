# AVENQO — rapport de déploiement

Date: 2026-12-21 America/Toronto

## Sandbox

- Branche Sandbox active: `integration/avenqo-sandbox-latest-20261113`
- SHA distant Sandbox: `e853dbde09aa9c3be5c3816d1e3a690e20b89721`
- `https://sandbox.avenqo.ca/api/health`: healthy, environment sandbox, `git_sha` identique
- Frontend Sandbox: Render (`x-render-origin-server: Render`)
- Candidat local: `00c1cdff5ad3ea2460798b9ec9cc60a9b472b4fa`. Il n’est pas encore servi par Sandbox.

Déploiement Railway Sandbox et Render Sandbox: non exécuté. Aucun jeton Railway, Render ou Stripe n’est présent dans cette VM. Les secrets Sandbox déjà configurés chez les hébergeurs n’ont pas été lus.

## Production

- `https://avenqo.ca/pricing` répond 200 et affiche encore 29,99 / 49,99.
- Aucun déploiement Production.
- Aucune modification Stripe LIVE.
- GO/NO-GO Production: **NO-GO** tant que Sandbox n’est pas certifiée et que Paul n’a pas donné l’autorisation finale.

## Rollback

Conserver le SHA Sandbox `e853dbde09aa9c3be5c3816d1e3a690e20b89721` comme point de retour. La migration `0116` est additive; son downgrade ne supprime ni colonne ni table.

## Sauvegardes

Aucune sauvegarde Production n’a été lancée dans cette passe. Une sauvegarde reste obligatoire avant toute migration Production.
