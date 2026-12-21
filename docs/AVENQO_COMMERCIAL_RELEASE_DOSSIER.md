# AVENQO — dossier de publication commerciale

Date: 2026-12-21 America/Toronto  
SHA de départ: `c9fd4098622d5901b9c7ad35f20f9d262217a308`  
SHA d’audit local: `0027981aa6d9575cc87ae4fa80faf6f56e16dfd3`  
SHA de reprise: `003831e6a41634d9ab914bf33d60be6159e1f664`  
SHA du commit pricing: `431f4a69fb7535e9b0e939c89b50ff93efbcfb9b`  
Branche: `cursor/avenqo-commercial-release-9d53`  
Décision: **NO-GO**

Ce dossier local prépare ACPG-96. Il n’autorise ni Sandbox ni Production.

## Prix

Catalogue live conservé: 29,99 / 49,99 CAD.  
Grille candidate 39,99 / 89,99 / 249,99: analysée, non publiée.  
Voir `docs/AVENQO_PRICING_RECOMMENDATION.md` et `docs/AVENQO_COMMERCIAL_PROFITABILITY_AUDIT.md`.

## Marges

Aucune marge réalisée n’est disponible: factures absentes. Les simulations sont dans l’audit. Professional actuel à 49,99 CAD devient fragile dès que crédits, stockage et voix sont tous élevés.

## Quotas

- 250 Mio par fichier: confirmé localement.
- Stockage cumulé commercial: non approuvé.
- Candidats 10 / 50 Gio: préparés dans `payments/candidate_commercial_policy.py`, `applied=false`.

## Fonctionnalités certifiées localement, preuves antérieures

Certification locale précédente au SHA `c9fd4098`: pytest local hors phases 6–9 = 3 845 passed; Vitest = 826 passed; Phase 6 = 9 passed; Phase 7 = 40 passed, 1 skipped. Ces suites n’ont pas été relancées en entier dans cette passe. Les nouveaux tests ciblés de rentabilité et de garde distante ont passé.

## Coûts opérationnels

Aucun coût mesuré. Tarifs publics seulement. Super Admin affiche indisponible plutôt qu’un coût fictif.

## Sécurité

Super Admin Zero Access conservé. La nouvelle route `/api/v1/platform/profitability` est sur l’allowlist et ne lit aucun document métier.

## Parcours client

Inscription, onboarding, modules, checkout Stripe et essai existent dans le code. La page locale `/pricing` montre l’aperçu candidat 39,99 / 89,99 / à partir de 249,99, avec sélecteur mensuel/annuel. L’inscription conserve plan, périodicité, langue et devise. Le montant facturé reste le catalogue officiel mensuel. L’essai de 7 jours n’est branché que pour Stripe test / sandbox, et le checkout test exige maintenant une carte. Certification Stripe Test Mode complète: **BLOCKED**, clés absentes localement. Aucun prélèvement.

Pack Scale candidat: 65 000 crédits pour 109,99 CAD, non appliqué. Plafonds vocaux candidats non appliqués: Base 30 minutes, Professional 90 minutes. Quotas 10 / 50 Gio non activés: stockage objet non prouvé.

## Support

Non vérifié comme opérationnel. Ne pas l’annoncer.

## Déploiement

CI GitHub: non exécutée, branche non poussée.  
Sandbox: non déployé. Preview Vercel précédente: 410, blocage externe.  
Production et avenqo.ca: inchangés.

## Checklist GO / NO-GO

| Contrôle | État |
|---|---|
| Catalogue et Stripe inchangés | PASS local |
| Factures réelles | BLOCKED |
| Prix candidats approuvés par Paul | BLOCKED |
| Pack Scale 109,99 CAD | BLOCKED, soumis à Paul |
| Plafonds vocaux 30 / 90 | BLOCKED, soumis à Paul |
| Quotas commerciaux approuvés | BLOCKED |
| Stripe Test Mode bout en bout | BLOCKED |
| Phase 8 distante | BLOCKED, preview 410, suite désormais opt-in |
| Phase 9 Production | non exécutée, et refusée par défaut |
| Flutter | BLOCKED, SDK absent |
| CI GitHub | NOT_RUN |
| Publication | **NO-GO** |
