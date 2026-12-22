# AVENQO — dossier de publication commerciale

Date: 2026-12-22 America/Toronto  
Branche: `cursor/avenqo-commercial-release-9d53`  
Décision: **NO-GO Sandbox tant que CI, Price IDs et déploiement ne sont pas prouvés. NO-GO Production.**

## Prix approuvés

| Offre | Mensuel | Annuel |
|---|---:|---:|
| Base | 39,99 | 399,99 |
| Professional | 89,99 | 899,99 |
| Enterprise | à partir de 249,99 | à partir de 2 499,99 |

CAD avant taxes. Les abonnements déjà liés à Stripe conservent 29,99 / 49,99.

## Packs

Starter 19,99. Growth 69,99. Scale 129,99, parce que 109,99 ne tient pas 70 % si le coût crédit monte de 20 %.

## Quotas

| Limite | Base | Professional | Enterprise |
|---|---|---|---|
| Fichier individuel | 250 Mio | 250 Mio | 250 Mio |
| Stockage cumulé cible | 10 Gio | 50 Gio | contrat |
| Activation du cumul | non | non | non |

Le fichier et le stockage cumulé sont distincts. 500 Go, 2 To et 100 To ne sont plus des offres. Les cibles 10 / 50 Gio restent inactives tant que le stockage objet n’est pas validé techniquement et économiquement. Les extensions de stockage payantes restent fermées.

## Blocages

Stripe Test Mode non certifié: secrets absents de cette VM. Le candidat PR #252 `ef15902b` n’est pas servi par Sandbox. avenqo.ca sert encore l’ancienne grille. Vercel `web` est Ready sur `ef15902b`; les journaux bruts restent illisibles sans jeton. PR #252 est en conflit avec la branche Sandbox `fcf547c1`. Voir `docs/AVENQO_FINAL_DEPLOYMENT_REPORT.md`.
