# AVENQO — audit de rentabilité des options et de la grille approuvée

Date: 2026-12-21 America/Toronto  
Statut: simulations documentées. Aucune facture fournisseur mesurée. Aucune marge inventée comme résultat réalisé.

## Hypothèses

| Hypothèse | Valeur | Source |
|---|---|---|
| Change | 1 USD = 1,4426 CAD | Banque du Canada, 2026-12-18 |
| Coût crédit IA | 0,00030 USD / crédit | configuration interne `_DEFAULT_PROVIDER_COST_PER_CREDIT_USD` |
| Sensibilité | +20 % du coût crédit | stress, pas une facture |
| Stripe Canada | 2,9 % + 0,30 CAD | grille publique Stripe CA |
| Voix | 0,111 USD / minute | estimation déjà documentée, pas une facture Telnyx |
| Stockage objet | 0,015 USD / Gio-mois | tarif public Railway object storage, non prouvé dans cet environnement |
| Volume disque | 0,15 USD / Gio-mois | tarif public Railway volume |
| Sauvegarde volume | 0,15 USD / Gio-mois | tarif public Railway backup |

`dataset_s3_enabled` n’est pas prouvé ici. Le stockage objet n’est donc pas activé commercialement.

## Grille approuvée, consommation maximale des crédits inclus

Frais Stripe inclus. Stockage, voix, connecteurs et support exclus faute de facture.

| Offre | Prix CAD | Coût crédits 100 % | Marge brute simulée | Marge si coût crédit +20 % |
|---|---:|---:|---:|---:|
| Base mensuel | 39,99 | 2,8131 | 89,32 % | 87,91 % |
| Professional mensuel | 89,99 | 8,6556 | 87,15 % | 85,22 % |
| Base annuel | 399,99 | 33,7568 sur 12 mois | 88,59 % | 86,90 % |
| Professional annuel | 899,99 | 103,8672 sur 12 mois | 85,53 % | 83,22 % |

Ces marges tombent si le stockage, la voix ou le support consomment le reste. Les minutes vocales incluses restent à 0.

## Packs IA

| Pack | Prix | Marge de base | Marge +20 % | Décision |
|---|---:|---:|---:|---|
| Starter 6 500 | 19,99 | 81,53 % | 78,71 % | Approuvé |
| Growth 25 000 | 69,99 | 81,21 % | 78,12 % | Approuvé |
| Scale 65 000 | 109,99 | 71,25 % | 66,14 % | Refusé: le stress +20 % passe sous 70 % |
| Scale 65 000 | 129,99 | 75,23 % | 70,90 % | Retenu dans le catalogue candidat |

## Options

| Option | Prix proposé | Marge simulée | Décision |
|---|---:|---:|---|
| Utilisateur supplémentaire | 7,99 / mois | Pas de coût direct mesuré hors Stripe | Achat autorisé dans le code, coût support non mesuré |
| Site supplémentaire | 14,99 / mois | Pas de coût direct mesuré hors Stripe | Achat autorisé dans le code |
| Module métier supplémentaire | 19,99 / mois | Pas de coût direct mesuré hors Stripe | Achat autorisé; recommandation Professional si Base + options atteint 89,99 |
| Stockage 25 Gio | 9,99 / mois | 88,68 % en objet; 39,95 % en volume | Non activé: stockage objet non prouvé |
| Connexion externe | 9,99 / mois | Quota non appliqué côté serveur | Non activé |
| Pack Voice 100 min | 29,99 | 42,71 % | Non activé. Plancher 70 % calculé: 60,19 CAD sous ces hypothèses |
| Support Premium | 49,99 / mois | Coût humain non mesuré | Non activé |
| Packs IA | voir ci-dessus | voir ci-dessus | Activables après paiement |

Aucune option déficitaire n’est proposée à l’achat. Les quotas 10 Gio Base et 50 Gio Professional restent proposés, non garantis.
