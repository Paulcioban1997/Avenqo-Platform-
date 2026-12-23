# AVENQO — économie unitaire des crédits IA

Date: 2026-12-21 America/Toronto  
Moteur conservé: `TenantAICreditBalance` + `TenantAICreditLedgerEntry`.  
Conversion configurée: `AVENQO_PROVIDER_COST_PER_CREDIT_USD` = 0,00030 USD.  
Aucun appel IA payant n’a été lancé pour cet audit.

## Relation crédit / coût

Un crédit est débité comme le plafond entier de `coût fournisseur USD / 0,00030`.  
6 500 crédits = au plus 1,95 USD = 2,81 CAD si la conversion est respectée.  
20 000 crédits = au plus 6,00 USD = 8,66 CAD.

Ce plafond protège la marge seulement si chaque opération coûteuse passe par le grand livre: tokens, outils, OCR, documents, agents et traitements longs.

## Barème de consommation recommandé

Les taux modèles ci-dessous sont des tarifs publics, pas des factures Avenqo.

| Opération | Base de coût | Crédits indicatifs |
|---|---|---|
| 1 000 tokens entrée Gemini 2.5 Flash | 0,00030 USD | 1 |
| 1 000 tokens sortie Gemini 2.5 Flash | 0,00250 USD | 9 |
| 1 000 tokens entrée GPT-4o mini | 0,00015 USD | 1 |
| 1 000 tokens sortie GPT-4o mini | 0,00060 USD | 2 |
| 1 000 tokens entrée Claude Sonnet 4.6 | 0,003 USD | 10 |
| 1 000 tokens sortie Claude Sonnet 4.6 | 0,015 USD | 50 |
| Appel d’outil | coût réel du fournisseur + traitement | au coût converti, jamais 0 si le fournisseur facture |
| OCR / document | coût OCR réel, aujourd’hui non mesuré | débiter au coût mesuré dès qu’une facture existe |
| Agent autonome | somme des étapes, plafonnée | arrêt au quota, journal d’audit |
| Voix | 0,111 USD/min estimé | **hors crédits IA**, forfait minutes séparé |

## Packs

Les prix live 10 / 35 / 25 / 80 CAD restent en vigueur. À consommation pleine du plafond interne, leurs marges estimées sont sous 70 %. Les candidats 19,99 et 69,99 remontent au-dessus de 80 % sous la même hypothèse. Ils ne sont pas publiés.

## Essai

Les quotas d’essai 1 000 / 3 000 limitent l’abus multi-comptes. Non appliqués. Pendant l’essai actuel, le code attribue encore les crédits du plan lorsque l’abonnement test est confirmé. À corriger seulement après approbation.

## Interdits

- Consommation illimitée
- Téléphonie illimitée dans Base 29,99 ou 39,99
- Débit réel non autorisé
- Présenter 0,00030 USD comme un coût facturé
