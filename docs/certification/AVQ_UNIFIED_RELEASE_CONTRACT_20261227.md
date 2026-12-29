# AVENQO — contrat de livraison unifié 9.2E + 9.3 + 9.3C

Décision fondateur, 27 décembre 2026 (Montréal) : un produit, un candidat de livraison, deux environnements isolés. Aucune promotion Production ni activation Stripe LIVE sans autorisations distinctes. Aucun paiement ni changement des autres plateformes.

## Reprise vérifiée
- PR #323, HEAD `be4bffbfb9358514a67fa94b9e5ee75107af2845`, base `8f681216378cbd4caa4ed68bded3ee8f9f49fc0e`.
- CI #1454 [52200413786](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/52200413786) : 5/5 jobs PASS, incluant Pyright global, suites Backend, isolation, sécurité et répétition des migrations PostgreSQL. GitGuardian 49 commits sans secrets (check 161420659588). [Sécurité/SBOM](https://github.com/Paulcioban1997/Avenqo-Platform-/actions/runs/52200413772) : natif PASS, SBOM PASS, scanner Falcon BLOCKED (étapes réelles ignorées, licence non disponible).
- PR #322 déjà squash-merged vers `8f681216`; HEAD historique `bd5142fe` présente une divergence de graphe normale après squash. Ne pas fusionner/rejouer cette branche historique.
- Sept certifications fonctionnelles restent ouvertes : neuf étapes PARTIAL; Stripe TEST NOT_RUN; 44 langues PARTIAL; 54 secteurs et professions PARTIAL; quatre IA NOT_RUN; charge HTTP hébergée NOT_RUN; commercial PARTIAL. Les preuves antérieures ne sont ni effacées ni requalifiées.
- Le parcours card-first est actuellement un pilote strictement Sandbox/Test; sa mise en parité Production nécessite une évolution contrôlée et des tests avant toute activation LIVE. Ne jamais assouplir le garde-fou existant pour contourner l'autorisation.

## Livraison unique
1. Achever 9.2E, y compris essais navigateur et Stripe TEST sur entreprise QA isolée, et documenter tout blocage externe. Déploiement de validation intermédiaire à confirmer avec Paul; aucune version intermédiaire présentée comme finale.
2. Consolider les écarts 9.3/9.3C décrits dans AVQ_CERT_001_PHASE92E_RECOVERY_20261227.md : rôles et modules professionnels, invitations et codes, contrats, monde 3D et données live/historique, Super Admin, responsive, 44 locales, charge et fournisseurs IA. Pas de réimport de PR #322; préserver les droits acquis.
3. Une seule chaîne d'intégration et un manifeste unique de livraison (SHA complet et arbre Git, résultats CI et preuves, versions de schéma, images et artefacts, procédure de rollback). Aucun force push ou déploiement de branche concurrente.
4. Déployer la référence certifiée en Sandbox, vérifier backend, frontend, crons et migrations réellement actifs. Le calendrier de mise en production reste distinct.
5. Après certification fonctionnelle intégrale et GO explicite du fondateur : préparer la promotion du même SHA/arbre (ne pas reconstruire à partir d'une branche divergente). En cas de commit technique de merge, vérifier l'identité d'arbre Git, enregistrer les SHA et refaire les vérifications requises. Les seuls écarts autorisés concernent les bases, secrets, configurations, comptes, données, endpoints et modes Stripe propres à chaque environnement.
6. Vérifier sauvegarde fraîche et restauration répétée, migrations additives et compatibles, sauvegarde/rollback des artefacts, configuration isolée et domaines corrects avant toute promotion. Ne pas cloner les données ni les clés de Production vers Sandbox. Ne pas acheter de licence ni déclencher de transaction LIVE de test.

## Garde-fou reproductible
`python scripts/verify_unified_release.py --environment sandbox --expected-sha <SHA-complet>`

Le script effectue trois GET publics, sans jeton ni changement de données, vérifie identité de release, environnement, disponibilité, DB, stockage et migration exacte. Codes 0 PASS identité uniquement, 1 NO-GO. Répéter après une promotion Production autorisée avec `--environment production`. Aucun HTTP 200 seul n'est une preuve commerciale. Les preuves RBAC/RLS, Stripe, crons, connecteurs, IA, modules et localisation restent indispensables. Les champs environnement doivent être explicites pour chaque service; un fallback NODE_ENV=production ne peut pas certifier Sandbox.

11 tests unitaires locaux réussis pour ce garde-fou, incluant SHA discordant, environnement discordant, migration pending/unverified et erreur réseau. Exécution hébergée du garde-fou non effectuée. Aucun merge, changement de ref, déploiement, transaction Stripe ou modification d'environnement réalisé par cet ajout.
