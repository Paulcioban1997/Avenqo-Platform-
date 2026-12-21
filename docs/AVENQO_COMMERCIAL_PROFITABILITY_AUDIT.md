# AVENQO — audit de rentabilité commerciale

Date: 2026-12-21, America/Toronto  
Branche: `cursor/avenqo-v3-certification-closeout-9d53`  
SHA de départ: `c9fd4098622d5901b9c7ad35f20f9d262217a308`  
Publication: **NO-GO**

Cet audit ne présente aucun bénéfice réalisé. Aucune facture Railway, Vercel, Render, Stripe, Telnyx, Retell ou fournisseur LLM n’était accessible dans cet environnement. Aucun achat n’a été effectué.

## Classification des sources

| Classe | Signification |
|---|---|
| Mesuré | Facture, métrique ou grand livre réel de PMC. **Aucun montant mesuré n’a été obtenu.** |
| Tarif public | Page tarifaire fournisseur lue le 2026-12-21. |
| Estimation | Calcul à partir d’un tarif public et d’une hypothèse d’usage. |
| Hypothèse | Scénario de simulation, pas une dépense observée. |

Taux de change: Banque du Canada, 18 décembre 2026, **1 USD = 1,4426 CAD**. Le taux du 21 décembre n’était pas encore publié.

## Coûts fournisseurs

| Poste | Statut | Valeur retenue | Source |
|---|---|---|---|
| Railway Pro | Tarif public | 20 USD/mois, dont 20 USD d’usage inclus | docs.railway.com/pricing/plans |
| Railway RAM / CPU | Tarif public | 10 USD/Go-mois ; 20 USD/vCPU-mois | idem |
| Railway volume | Tarif public | 0,15 USD/Go-mois | idem |
| Railway objet | Tarif public | 0,015 USD/Go-mois, egress bucket gratuit | railway.com/features/volumes et railway.com/pricing |
| Railway egress service | Tarif public | 0,05 USD/Go | docs.railway.com/pricing/plans |
| Railway backup volume | Tarif public | 0,15 USD/Go-mois unique | railway.com/features/volumes |
| Vercel Pro | Tarif public | 20 USD/mois, crédit d’usage 20 USD | vercel.com/docs/plans/pro-plan |
| Vercel Blob | Tarif public | 0,023 USD/Go | vercel.com/docs/vercel-blob/usage-and-pricing |
| Render | Tarif public | workspace Pro 25 USD + compute dès 7 USD ; disque 0,25 USD/Go-mois | render.com/pricing |
| PostgreSQL | Tarif public | Sur Railway, la base est un service facturé au CPU/RAM plus le volume. Aucune facture Avenqo. | docs.railway.com |
| Stockage fichiers Avenqo | Code local | Les artefacts sont écrits sur disque local (`artifact_root`). Le coût réel dépend du volume Railway ou du stockage objet réellement monté. Non mesuré. | `artifact_service.py` |
| Stripe Canada | Tarif public | 2,9 % + 0,30 CAD par carte domestique | stripe.com/en-ca/payments/pricing |
| Gemini 2.5 Flash | Tarif public | 0,30 USD / 1M entrée ; 2,50 USD / 1M sortie | ai.google.dev/gemini-api/docs/pricing |
| GPT-4o mini | Tarif public | 0,15 / 0,60 USD par 1M | developers.openai.com/api/docs/pricing |
| Claude Sonnet 4.6 | Tarif public | 3 / 15 USD par 1M | platform.claude.com/docs/en/about-claude/pricing |
| Telnyx Voice API | Tarif public | 0,002 USD/min + trunk | telnyx.com/pricing/voice-api |
| Telnyx Canada entrant local | Tarif public | à partir de 0,0016–0,004 USD/min selon l’origine | telnyx.com/pricing.md |
| Retell | Tarif public | 0,07–0,44 USD/min ; exemple équilibré 0,105 USD/min hors téléphonie | retellai.com/pricing |
| OCR, géocodage, courriel, monitoring, support, sécurité | Non mesuré | Aucune facture accessible. Non inventé. | — |
| Render comme hôte actuel | Non confirmé | Le dépôt décrit Vercel + Railway. Render reste un tarif de référence seulement. | AGENTS.md |

Conversion crédit configurée dans le code: **0,00030 USD par crédit**. C’est une politique interne, pas une facture.

## Catalogue officiel conservé

| Offre | Prix live | Crédits | Fichier | Stockage technique |
|---|---|---|---|---|
| Base | 29,99 CAD/mois | 6 500 | 250 Mio | 500 Gio, non approuvé commercialement |
| Professional | 49,99 CAD/mois | 20 000 | 250 Mio | 2 048 Gio, non approuvé commercialement |
| Enterprise | Sur devis | Contrat | 250 Mio | 102 400 Gio, non approuvé commercialement |

Packs live: 6 500 crédits à 10 CAD ; 25 000 à 35 CAD ; 65 000 à 80 CAD ; alias legacy 25 000 à 25 CAD.

## Grille candidate, non appliquée

Base 39,99 / 399,99 ; Professional 89,99 / 899,99 ; Enterprise à partir de 249,99 / 2 499,99. Stockage candidat 10 Gio / 50 Gio. Cette grille n’a pas modifié Stripe, le catalogue, ni les droits des entreprises.

## Marges simulées

Hypothèses communes, toutes estimées: crédits convertis à 0,00030 USD, stockage objet Railway à 0,015 USD/Go, Stripe domestique, voix = 0. Les coûts fixes mutualisés ne sont pas imputés à un seul client.

Budget de coût direct pour 70 % de marge: 30 % du revenu.

| Offre | Revenu mensuel | Budget 70 % | 25 % | 50 % | 75 % | 100 % |
|---|---|---|---|---|---|---|
| Base actuelle | 29,99 | 9,00 | 93,6 % | 91,0 % | 88,5 % | 86,0 % |
| Professional actuelle | 49,99 | 15,00 | 91,6 % | 86,7 % | 81,8 % | 76,9 % |
| Base candidate mensuelle | 39,99 | 12,00 | 94,4 % | 92,5 % | 90,6 % | 88,7 % |
| Base candidate annuelle, équivalent | 33,33 | 10,00 | voir note | | | 87,9 % après frais Stripe annuels mensualisés |
| Professional candidate mensuelle | 89,99 | 27,00 | 94,0 % | 91,3 % | 88,6 % | 85,9 % |
| Professional candidate annuelle, équivalent | 75,00 | 22,50 | | | | 83,6 % avec frais Stripe mensualisés du calcul objet |

Les pourcentages 25–100 % ci-dessus utilisent le stockage objet et aucune minute vocale. Ce ne sont pas des marges comptables.

### Scénarios défavorables

| Scénario | Marge estimée | Lecture |
|---|---|---|
| Professional annuelle candidate, 50 Gio pleins sur volume Railway + backup | 54,2 % | Sous 70 %. Ne pas promettre 50 Gio sur volume + sauvegarde. |
| Base candidate 39,99, 100 % crédits, 60 min voix | 64,7 % | Sous 70 %. |
| Base candidate, 120 min voix | 40,7 % | Déficitaire par rapport à l’objectif. |
| Professional actuelle 49,99, 100 % crédits, stockage objet, 30 min voix | 67,3 % | Sous 70 %. |
| Professional annuelle candidate, objet, 60 min voix | 70,8 % | Tient seulement si la voix reste plafonnée. |
| Hausse USD/CAD à 1,50 | coût IA Base 100 % = 2,93 CAD au lieu de 2,81 | Sensible, encore dans le budget si le reste est contenu. |
| Hausse fournisseurs +20 % | à appliquer aux tarifs publics avant publication | Non mesurée. |

Les anciens plafonds 500 Gio / 2 048 Gio / 102 400 Gio sur volume Railway coûteraient environ 116 CAD, 476 CAD et bien plus, avant sauvegarde. Ils ne sont pas des garanties commerciales.

## Voix

Estimation: Retell 0,105 USD/min + environ 0,006 USD/min de téléphonie = 0,111 USD/min, soit environ 0,16 CAD/min. 60 minutes ≈ 9,61 CAD. Aucun forfait d’appels illimités.

Recommandation, non appliquée: Base 30 minutes incluses, Professional 90 minutes, surplus facturé à part. Enterprise selon contrat.

## Packs

À consommation pleine du plafond 0,00030 USD et frais Stripe:

| Pack | Prix live | Marge estimée | Prix candidat | Marge estimée |
|---|---|---|---|---|
| 6 500 | 10 CAD | 66,0 % | 19,99 CAD | 81,5 % |
| 25 000 | 35 CAD | 65,3 % | 69,99 CAD | 81,2 % |
| 25 000 legacy | 25 CAD | 52,6 % | — | ne pas vendre à ce prix si le plafond tient |
| 65 000 | 80 CAD | 61,6 % | à recalculer | sous 70 % |

## Simulation multi-clients

Hypothèse, pas un résultat: mix 60 % Base / 35 % Professional / 5 % Enterprise au plancher 249,99 ; usage crédits et stockage objet à 50 % ; 10 minutes voix ; frais Stripe ; coût fixe hypothétique Vercel Pro + Railway Pro = 40 USD = 57,70 CAD. Enterprise variable utilise 40 000 crédits et 100 Gio, hypothèse de simulation seulement. Hébergement variable hors forfait, support et salaires exclus.

MRR mixte estimé: 67,99 CAD par client. Coût direct estimé: 7,00 CAD. Marge brute variable estimée: 89,7 %.

| Clients | MRR estimé | ARR estimé | Résultat après coût fixe hypothétique |
|---|---|---|---|
| 1 | 67,99 | 815,88 | 3,29 |
| 5 | 339,95 | 4 079,40 | 247,25 |
| 10 | 679,90 | 8 158,80 | 552,20 |
| 25 | 1 699,75 | 20 397,00 | 1 467,05 |
| 50 | 3 399,50 | 40 794,00 | 2 991,80 |
| 100 | 6 799,00 | 81 588,00 | 6 041,30 |
| 250 | 16 997,50 | 203 970,00 | 15 189,80 |
| 500 | 33 995,00 | 407 940,00 | 30 437,30 |
| 1 000 | 67 990,00 | 815 880,00 | 60 932,30 |

Seuil estimé sous cette hypothèse: environ 1 client. Ce seuil ignore salaires, support, impôts et usage réel. Il ne doit pas être présenté comme un bénéfice.

Capacité actuelle: non mesurée. Aucune métrique Railway/Vercel n’était disponible. Mise à l’échelle future: séparer le stockage fichiers du volume base, plafonner la voix, et n’augmenter les quotas qu’après factures réelles.

## Décision

Les tarifs candidats améliorent la marge par rapport à 29,99 / 49,99, surtout pour Professional. Ils restent **non publiables** tant que Paul n’a pas approuvé prix, quotas, packs et plafonds vocaux, et tant que les factures réelles manquent.
