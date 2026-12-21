# AVENQO — dossier de reprise GPT Work

Ce fichier est autonome. Il ne dépend pas du disque Windows local.

## Identité Git

- Dépôt: `Paulcioban1997/Avenqo-Platform-`
- Branche: `cursor/avenqo-commercial-release-9d53`
- Branche de reprise: `cursor/avenqo-v3-certification-closeout-9d53`
- SHA de départ de cette passe: `c9fd4098622d5901b9c7ad35f20f9d262217a308`
- SHA du commit d’audit: `0027981aa6d9575cc87ae4fa80faf6f56e16dfd3`
- SHA de reprise vérifié: `003831e6a41634d9ab914bf33d60be6159e1f664`
- SHA du commit pricing local: `431f4a69fb7535e9b0e939c89b50ff93efbcfb9b`
- SHA final: `bab9f425b37fd95e4d92bb7783fd357c5b6a3c69` au moment de cette note. Si un commit documentaire suit, lire `git rev-parse HEAD`. La branche n’est pas poussée.
- Remote: ne pas pousser, merger ni déployer sans autorisation de Paul. La branche de reprise n’existe pas encore sur origin.

## État

Publication **NO-GO**. FULL GREEN non déclaré. Catalogue live: Base 29,99 CAD, Professional 49,99 CAD, Enterprise sur devis. Grille candidate non appliquée.

## Architecture

- Web: Next.js, production `https://avenqo.ca` sur Vercel
- API: FastAPI, production `https://api.avenqo.ca` sur Railway
- Crédits: `TenantAICreditBalance` et `TenantAICreditLedgerEntry`
- Catalogue: `payments/plans.py`
- Proposition non appliquée: `payments/candidate_commercial_policy.py`

## Fichiers de cette passe

- `payments/candidate_commercial_policy.py`
- `backend/app/services/platform_profitability.py`
- `backend/app/routers/platform_admin.py`
- `backend/app/core/platform_privacy.py`
- `web/src/components/admin/platform-sections.tsx`
- `web/src/components/pricing-content.tsx`
- `web/src/lib/commercial-preview.ts`
- `web/src/lib/signup-intent.ts`
- `web/src/components/auth-form.tsx`
- `web/src/app/onboarding/subscription/page.tsx`
- `web/src/app/onboarding/checkout/page.tsx`
- `backend/app/services/stripe_gateway.py`
- `backend/app/services/onboarding_service.py`
- `tests/remote_certification_guard.py`
- tests Phase 8/9 gardés
- docs d’audit commercial listés plus bas

## Tests de cette passe

- `tests/backend/test_platform_profitability.py`
- `tests/backend/test_remote_certification_guard.py`
- `tests/payments/test_candidate_commercial_policy.py`
- `tests/payments/test_plans.py`
- Phase 8 et 9: skipped sans opt-in
- Vitest `web/tests/platform-console.test.tsx`: 29 passed

Passe pricing locale:
- pytest ciblé plans, politique candidate, checkout test, onboarding: 20 passed
- Vitest aperçu et intention d’inscription: 2 passed
- `tsc --noEmit`: passé
- Navigateur local `127.0.0.1:3000`: annuel 399,99 et équivalent Enterprise 208,33; inscription `/signup?plan=base&interval=year&lang=fr&currency=CAD`

Les 3 845 pytest et 826 Vitest de la certification précédente n’ont pas été relancés en entier ici.

## Certifié localement auparavant

Quotas fichier 250 Mio, crédits live, Zero Access, Command Center Avenqo, phases 6 et 7 locales. Voir les audits du 2026-12-21 déjà présents dans le store de mission.

## Incomplet

- Factures réelles
- Approbation tarifaire
- Pack Scale 109,99 CAD
- Plafonds vocaux 30 / 90 minutes, ou minutes prépayées
- Quotas 10/50 Gio, stockage objet non prouvé
- Stripe Test Mode bout en bout, clés test absentes
- Crédits d’essai 1 000 / 3 000, non appliqués
- Flutter
- CI GitHub
- Déploiement Sandbox
- Preview Vercel 410
- Phase 9 Production, volontairement non exécutée

## Tâches

Restantes 15 / 88 sur ACPG-2. ACPG-96: dossier local NO-GO. ACPG-66 et la partie PMC d’ACPG-67: hors périmètre, ne pas modifier JARVIS ni PMC AI Engineering.

## Décisions en attente de Paul

1. Approuver ou corriger 39,99 / 89,99 / 249,99 et les annuels.
2. Approuver packs 19,99 et 69,99.
3. Approuver stockage 10 / 50 Gio seulement avec stockage objet.
4. Approuver ou corriger le pack Scale à 109,99 CAD.
5. Approuver les plafonds vocaux Base 30 / Professional 90, ou un prépaiement.
6. Autoriser ou non un push, une CI, un déploiement Sandbox.
7. Ne pas publier sur avenqo.ca avant ces décisions et le GO final.

## Reprise locale

```bash
cd /agent/repos/Avenqo-Platform-
git checkout cursor/avenqo-commercial-release-9d53
python3 -m pytest tests/backend/test_platform_profitability.py tests/backend/test_remote_certification_guard.py tests/payments/test_candidate_commercial_policy.py tests/payments/test_plans.py -q
```

API locale précédente: `DATABASE_URL=sqlite:////agent/repos/Avenqo-Platform-/var/avenqo-v3-local.db`, uvicorn `127.0.0.1:8000`. Web: `127.0.0.1:3000`.

## CI

Préparer seulement. Ne pas pousser. Les suites Phase 8/9 ne doivent plus partir toutes seules contre un hôte distant. `AVENQO_ALLOW_PHASE8=1` et `AVENQO_ALLOW_PHASE9=1` restent requis, et tout hôte `*.avenqo.ca` est refusé.

## Sandbox

Aucun déploiement. Quand Paul autorisera: déployer uniquement la branche approuvée vers Sandbox, jamais Production, puis rejouer les preuves Sandbox séparément des preuves locales.

## Rollback

Revenir au SHA `c9fd4098622d5901b9c7ad35f20f9d262217a308` sur la même branche locale. Aucune migration destructive n’a été ajoutée dans cette passe.

## Restrictions

Pas de push, merge, déploiement, paiement, Stripe Live, Vercel, Production, avenqo.ca, sandbox.avenqo.ca, FISQORA, JAVENO, JARVIS, PMC AI Engineering. Aucun secret dans ce dossier.

## Documents

- `docs/AVENQO_COMMERCIAL_PROFITABILITY_AUDIT.md`
- `docs/AVENQO_PRICING_RECOMMENDATION.md`
- `docs/AVENQO_AI_CREDITS_UNIT_ECONOMICS.md`
- `docs/AVENQO_COMMERCIAL_RELEASE_DOSSIER.md`
- `docs/AVENQO_FINAL_CERTIFICATION_MATRIX.md`

## Prompt GPT Work

Tu reprends AVENQO sur `cursor/avenqo-commercial-release-9d53`, successeur de `cursor/avenqo-v3-certification-closeout-9d53` au SHA `003831e6a41634d9ab914bf33d60be6159e1f664`. Lis ce fichier et les cinq documents commerciaux. Ne recommence pas les phases déjà validées. Conserve le catalogue 29,99 / 49,99 tant que Paul n’a pas approuvé la grille candidate. L’aperçu local `/pricing` peut montrer 39,99 / 89,99 / 249,99, sans changer Stripe. N’invente aucun coût. N’exécute pas Phase 9 contre avenqo.ca. Ne pousse, ne merge, ne déploie pas. Ne modifie pas JARVIS, PMC AI Engineering, FISQORA ni JAVENO. Termine seulement le travail local encore ouvert: factures si Paul les fournit, certification Stripe Test si les clés test sont fournies, Flutter si le SDK est installé. Garde NO-GO tant que ces preuves manquent.
