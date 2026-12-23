# AVENQO — guide Paul pour la grille commerciale

Ce guide décrit ce qui est prouvé localement. Il ne certifie ni Sandbox ni Production.

## Prix

- Base: 39,99 CAD / mois, 399,99 CAD / an
- Professional: 89,99 CAD / mois, 899,99 CAD / an
- Enterprise: à partir de 249,99 CAD / mois et 2 499,99 CAD / an, facturé après contrat
- Abonnements déjà liés à Stripe: 29,99 et 49,99 conservés

Page locale: `http://127.0.0.1:3000/pricing`. Le sélecteur Mensuel / Annuel change le montant affiché.

## Quotas

- Fichier individuel: 250 Mio sur toutes les offres
- Stockage cumulé cible: Base 10 Gio, Professional 50 Gio, Enterprise selon contrat
- Ces cibles cumulées ne sont pas une garantie active
- 500 Go, 2 To et 100 To ne sont pas des offres
- Extension de stockage 9,99: fermée

## Ce que Paul peut vérifier maintenant

1. Ouvrir `/pricing` et basculer Mensuel / Annuel.
2. Ouvrir la FAQ stockage et lire 250 Mio, 10 Gio, 50 Gio, contrat Enterprise, cibles non activées.
3. Confirmer que les boutons mènent à `/signup` avec l’offre et l’intervalle.

## Ce qui n’est pas prouvé

- Stripe Test Mode: clés `sk_test_` absentes de l’environnement d’implémentation
- sandbox.avenqo.ca sert encore l’ancienne grille
- avenqo.ca n’est pas déployé
- CI Backend Core et Vercel `web` sur `ef15902b`: succès au recontrôle du 22 décembre. Journaux bruts Vercel toujours illisibles sans jeton
- Certification Stripe Test Mode et publication commerciale: non faites

Ne pas fusionner vers `main`. Ne pas déployer Production.
