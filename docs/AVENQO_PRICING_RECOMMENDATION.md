# AVENQO — recommandation tarifaire

Date: 2026-12-21 America/Toronto  
Statut: recommandation pour Paul. **Non appliquée.**  
Catalogue live inchangé: Base 29,99 CAD, Professional 49,99 CAD, Enterprise sur devis.

## Prix recommandés, CAD avant taxes, après approbation seulement

| Offre | Mensuel | Annuel | Économie annuelle |
|---|---|---|---|
| Base | 39,99 | 399,99 | 79,89 |
| Professional | 89,99 | 899,99 | 179,89 |
| Enterprise | à partir de 249,99 | à partir de 2 499,99 | 499,89 au plancher |

Ces prix sont ceux de la grille candidate. L’audit montre qu’ils tiennent l’objectif de 70 % seulement si:

1. le stockage fichiers passe en stockage objet, pas en volume + sauvegarde au quota plein;
2. la voix est plafonnée et facturée à part;
3. les packs de crédits montent au moins à 19,99 et 69,99 CAD;
4. les quotas 10 Gio / 50 Gio ne sont publiés qu’avec cette condition de stockage.

## Quotas recommandés

| Limite | Recommandation | Appliqué |
|---|---|---|
| Fichier individuel | 250 Mio | Oui, certification locale |
| Base cumulé | 10 Gio si stockage objet | Non |
| Professional cumulé | 50 Gio si stockage objet; sinon 20–25 Gio | Non |
| Enterprise | contrat | Oui, sur devis |
| 500 Gio / 2 Tio / 100 Tio | ne pas publier | Non approuvé |

## Packs et extensions recommandés, non appliqués

| Extension | Prix candidat | Condition |
|---|---|---|
| Pack 6 500 | 19,99 | Remplace 10 CAD seulement après approbation |
| Pack 25 000 | 69,99 | Remplace 35 CAD et l’alias 25 CAD |
| Pack Scale 65 000 | 109,99 | Prix candidat calculé pour viser 70 %; non appliqué |
| Utilisateur supplémentaire | 9,99 / mois | Ne contourne pas les modules |
| Module supplémentaire | 14,99 / mois | Interdit sans changement commercial approuvé |
| 10 Gio supplémentaires | 9,99 / mois | Seulement si le coût objet reste sous le budget |
| Connecteur standard | 9,99 / mois | Selon connecteur réellement opérable |

## Essai

Recommandation non appliquée: Base 1 000 crédits, Professional 3 000, Enterprise selon accord. Le code actuel n’active l’essai de 7 jours qu’avec Stripe test / sandbox. La carte est désormais exigée sur ce checkout test. La certification Stripe Test Mode bout en bout reste bloquée sans clés test locales. La production Live ne doit pas être décrite comme offrant déjà cet essai.

## Voix

Plafonds candidats non appliqués: Base 30 minutes, Professional 90 minutes. Les minutes incluses ne doivent pas être illimitées. Un système prépayé reste à approuver avant activation.

## Ce qui ne change pas sans Paul

- Prix Stripe
- Droits des entreprises existantes
- Landing sandbox.avenqo.ca et avenqo.ca
- Page locale `/pricing`, qui affiche un aperçu candidat non appliqué; le catalogue officiel et Stripe restent 29,99 / 49,99

## Landing demandée

Les maquettes 39,99 / 89,99 / 249,99 sont des références visuelles. Elles ne sont pas publiées sur sandbox.avenqo.ca ni sur avenqo.ca. La publication reste NO-GO.
