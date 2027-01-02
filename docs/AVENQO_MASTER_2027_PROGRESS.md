# AVENQO MASTER 2027 — Point de contrôle P0 + Finance
Date de reprise : 2027-01-01 (Montréal). État non final. Production NO-GO jusqu'à nouveau GO explicite.

## Candidat et preuves conservées
- PR #355 fusionnée : `d0b6705673df5d5c93d2e983c9e70cfc5c0b28b3`, branche `integration/avenqo-sandbox-latest-20261113`.
- CI post-fusion [53178298145](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/53178298145) : cinq jobs success (Web, Flutter, backend, cron, secret guard). [53178298150](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/53178298150) : trois jobs success, dont un contrôle CrowdStrike conditionnel qui ne prouve pas une licence active.
- Railway Sandbox déploiement `35f134e2-c282-4e3d-8c0c-917c8bbf4547` SUCCESS ; Render `dep-dcruno3ncjis73c5tbcg` live ; même SHA. Railway logs : démarrage complet et 73 réponses health HTTP 200 observées. Ancienne commande temporaire pré-déploiement Stripe dry-run retirée de la configuration Sandbox, rétablie à `alembic upgrade head`, sans redéploiement immédiat.
- Archive Antigravity originale retrouvée en lecture seule : `AVENQO_MASTER_CERTIFICATION.zip`, 78 256 224 octets, 200 entrées, SHA256 `A66CCFF9743B9CC795852EE64168FE8063E2E83FBED9CAF0493C2104648346D6`. Six rapports et dix captures sous `17_P0_FINAL_2027`. Pas de publication d'artefacts potentiellement sensibles dans Git.
- Rapports P0 existants : six prix CAD 2027 et sept contrôles Stripe TEST, quatre sondes API fournisseurs IA sans fallback, charge lectures métier 1/10/25/50/100 (P95 1910,1 ms à 100), isolation document 404, dix validations publiques, S3 multipart 16 Mio SHA256, EICAR. Ces résultats rapportés ne prouvent pas à eux seuls les parcours complets, streaming/appels d'outils via AVENQO, charge lourde, ni capacité multi-Go.
- Factures fournisseurs : 0/13 dans le rapport. Marge estimée, non certifiée (B2 minimum 69,96 % sous choc, R2 61,5 %, Tigris 60,4 %). `CAPACITY_CERTIFIED=False` maintenu. Aucun achat, aucune transaction LIVE, aucune modification Production ni des tenants protégés.

## Premier correctif P0 + Finance
- Alias exact OpenAI `gpt-5.4-mini-2026-03-17` : profils, tarifs versionnés, paramètres canoniques configurés et lookup explicite du rate card. Pas d'alias générique pour snapshots inconnus.
- États financiers dérivés existants : les montants et taxes sont convertis ensemble au taux explicitement enregistré pour la devise cible, ou exclus avec motif de rapprochement. Les montants invalides et taxes incohérentes sont exclus. Le montant d'origine et sa devise sont conservés dans les lignes GL. L'état de complétude indique les exclusions ; la balance vérifie l'égalité exacte des totaux.
- Factures déjà liées à une écriture intégrale reconnue : ne pas reposter le solde comme revenu ou charge supplémentaire. Liens ambigus signalés et non réadditionnés. Aucun changement de données ou de permissions.
- Tests locaux sur sources téléchargées au SHA P0 + modifications : 14 tests ciblés PASS ; compilation Python réussie. Ce n'est pas la CI complète ni la validation fonctionnelle sur Sandbox. La nouvelle lignée GitHub doit encore être testée.

## Reste à réaliser
- Activation 10 étapes sur les six offres, cycle Stripe TEST réel avec rejouabilité signée, IA réelle via API AVENQO avec streaming et outils, 44 langues/249 pays, 54 secteurs et accès serveur, charge métier incluant écritures/imports/IA, antivirus asynchrone véritable, capacités physiques et coûts fournisseurs vérifiés.
- Finance : moteur journal persistant partie double, précision monétaire par ISO 4217 et FX historique horodaté, périodes/verrouillage, réserves de rapprochement, avoirs/contrepassations/partiels, réconciliation bancaire read-only, fiscalité versionnée, prévisions, documents OCR, contrôle agents, portail comptables multi-entreprises explicitement autorisé, onze modules, interface, 10 secteurs, calculateur d'économies. Le premier correctif ne certifie aucun de ces chantiers intégralement.
- Trois verdicts distincts : P0 technique Sandbox, Finance fonctionnel et financier, préparation Production. Ne pas déclarer de PASS global ni promouvoir avant preuves et nouveau GO.
