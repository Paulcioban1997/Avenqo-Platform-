# AVENQO — matrice de certification finale

SHA de départ: `c9fd4098622d5901b9c7ad35f20f9d262217a308`  
SHA d’audit local: `0027981aa6d9575cc87ae4fa80faf6f56e16dfd3`  
SHA de reprise: `003831e6a41634d9ab914bf33d60be6159e1f664`  
SHA pricing local: `431f4a69fb7535e9b0e939c89b50ff93efbcfb9b`  
FULL GREEN: **non déclaré**  
Publication: **NO-GO**

| Domaine | Résultat | Preuve |
|---|---|---|
| Catalogue 29,99 / 49,99 | PASS | `payments/plans.py`, tests plans |
| Fichier 250 Mio | PASS antérieur | certification SHA c9fd4098 |
| Stockage commercial | NO-GO | `storage_commercially_approved=false` |
| Crédits temps réel | PASS antérieur | grand livre local, pas un appel payant |
| Rentabilité Super Admin | PASS local ciblé | `tests/backend/test_platform_profitability.py` |
| Zero Access | PASS ciblé | route profitability allowlistée; routes métier 403 |
| Phase 8 | SKIP par défaut | opt-in `AVENQO_ALLOW_PHASE8=1`; preview 410 historique |
| Phase 9 | SKIP par défaut | opt-in `AVENQO_ALLOW_PHASE9=1`; hôtes avenqo.ca refusés |
| Flutter | BLOCKED | binaire `flutter` absent |
| Stripe Test Mode complet | BLOCKED | clés locales absentes |
| Landing candidate | PASS local aperçu | `/pricing` local, catalogue et Stripe inchangés |
| Intention d’inscription | PASS local | plan, intervalle, langue, devise conservés; prix facturé officiel |
| Essai carte test | PASS unitaire | checkout `sk_test_` exige la carte; pas d’appel Stripe réel |
| Pack Scale / voix / 10-50 Gio | non appliqués | attendent Paul; stockage objet non prouvé |
| CI GitHub | NOT_RUN | pas de push |
| Sandbox deploy | NOT_RUN | pas d’autorisation |
| Production | non touchée | interdiction |
| ACPG-66 / JARVIS / PMC | hors périmètre | non modifié |
| ACPG-96 | dossier local | NO-GO |

Les 15 tâches restantes du compteur 73/88 restent celles du tracker: revue ACPG-93, 95, 92, 83, 82, 79, 78, 72, 70, 71; en cours ACPG-73 et ACPG-14; queued ACPG-96, 66, 67. Ce worker ne peut pas modifier le tracker.
