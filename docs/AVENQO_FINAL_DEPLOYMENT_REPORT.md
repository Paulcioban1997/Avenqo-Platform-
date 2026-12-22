# AVENQO — rapport de déploiement

Date: 2026-12-22 America/Toronto

## Sandbox

- Branche Sandbox active: `integration/avenqo-sandbox-latest-20261113`
- SHA distant Sandbox au fetch: `fcf547c15ab6cbf7ab4c6bf6748233cf4cd5eb41`
- Observation du worker login, 08:47 America/Toronto: frontend `890f4a80c7a1fcd3b7545c63271581e1653d5127`, API `fcf547c15ab6cbf7ab4c6bf6748233cf4cd5eb41`
- Candidat PR #252: `ef15902b38c83f7db5afa6ac6c1a9ff92761757a`. Il n’est pas servi par Sandbox.
- Cette passe n’a pas redéployé Sandbox et n’a pas touché le compte Produits Ero.

Déploiement Railway Sandbox et Render Sandbox: non exécuté ici. Aucun jeton Railway, Render ou Stripe n’est présent dans cette VM. Les secrets Sandbox déjà configurés chez les hébergeurs n’ont pas été lus.

## Production

- `https://avenqo.ca/pricing` répond 200 et affiche encore 29,99 / 49,99.
- Aucun déploiement Production.
- Aucune modification Stripe LIVE.
- GO/NO-GO Production: **NO-GO** tant que Sandbox n’est pas certifiée et que Paul n’a pas donné l’autorisation finale.

## Rollback

Point de retour observé par le worker login: frontend `890f4a80`, API `fcf547c1`. La migration `0116` est additive; son downgrade ne supprime ni colonne ni table.

## Sauvegardes

Aucune sauvegarde Production n’a été lancée dans cette passe. Une sauvegarde reste obligatoire avant toute migration Production.
