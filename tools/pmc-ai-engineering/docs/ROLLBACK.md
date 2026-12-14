# Retour arrière de PMC AI Engineering V4

Le retour arrière annule ce que **cette** installation a créé, en s'appuyant sur le journal écrit par
`Install-PMC-V4.ps1 -Apply`. Il ne supprime jamais de données : les fichiers retirés sont **déplacés** dans
`backups\install-<horodatage>\rolled-back-<horodatage>`, et peuvent être remis en place à la main.

Il ne touche jamais : l'installation PMC existante, le dépôt Sandbox, les secrets/DPAPI, Docker, les tâches
`PMC-AI-*`, ni les workflows n8n existants.

## Commande

Aperçu (ne change rien), avec les mêmes scripts extraits du paquet :

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:TEMP\pmc-v4-installer\windows\Install-PMC-V4.ps1" -Rollback
```

Puis, si le plan est correct, ajouter `-Apply` :

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:TEMP\pmc-v4-installer\windows\Install-PMC-V4.ps1" -Rollback -Apply
```

Par défaut le dernier journal est utilisé. Pour un autre : `-Journal "C:\Users\paulm\PMC-AI-Engineering-V4\backups\install-<horodatage>\journal.json"`.
Si V4 a été installé dans une autre racine, ajouter `-Root`.

## Ce que fait le retour arrière (ordre inverse de l'installation)

| Élément | Action |
|---|---|
| Processus MCP lancé par l'installateur | Arrêté, seulement si le PID et l'heure de démarrage correspondent au journal (un PID réutilisé n'est pas touché). |
| Tâches `PMC-V4-*` créées par cette installation | Désinscrites (Windows). |
| Workflows n8n importés | **n8n n'a pas de commande de suppression** : ils restent importés mais **inactifs**. Les supprimer à la main dans l'interface n8n si besoin. |
| Fichiers et dossiers créés (`app\`, `venv\`, scratch de validation...) | Déplacés dans `rolled-back-<horodatage>`. |
| Fichiers modifiés depuis l'installation (config, adaptateurs, état) | **Conservés** (vos modifications ne sont pas perdues) ; le rapport l'indique (`KEPT`). |
| Dossiers non vides (`data`, `config`, `backups`) | Conservés : missions, journaux, jetons et sauvegardes restent. |
| Application précédente (mise à jour d'une V4 existante) | Remise en place depuis la sauvegarde de l'étape `X03b`. |

À la fin, l'étape `R90` recompare l'empreinte de l'installation existante : elle doit être identique à celle
d'avant l'installation.

## Retour arrière manuel (si le script ne peut pas tourner)

1. Arrêter le processus `python` lancé depuis `PMC-AI-Engineering-V4\venv` et, si créées, les tâches
   `PMC-V4-MCP` / `PMC-V4-Watchdog` (`Unregister-ScheduledTask`).
2. Renommer `C:\Users\paulm\PMC-AI-Engineering-V4` (par exemple en `...-V4.retire`). L'installation existante
   n'est pas dans ce dossier.
3. Dans n8n, désactiver/supprimer les workflows `PMC 01/02/03` importés (ils sont inactifs par défaut).

## Vérifier qu'il ne reste rien d'actif

```powershell
Get-ScheduledTask -TaskName 'PMC-V4-*' -ErrorAction SilentlyContinue
Get-NetTCPConnection -LocalPort 8772 -State Listen -ErrorAction SilentlyContinue
```

Les deux commandes ne doivent rien renvoyer. Les jetons éventuels vivent dans `data\tokens.json` (conservé) ;
supprimez le dossier `-V4.retire` pour les effacer.

## Non testé sur le PC de Paul (NOT_RUN)

Désinscription réelle des tâches planifiées, arrêt du MCP sous Windows, comportement avec des fichiers
verrouillés par un antivirus. Le retour arrière complet (journal, déplacement, conservation des fichiers
modifiés, arrêt du MCP, empreintes inchangées) est testé dans le cloud avec un vrai PowerShell 7.

Preuves de test et validations restantes : voir `QA_EVIDENCE.md`.
