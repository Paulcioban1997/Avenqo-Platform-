# Retour arrière de PMC AI Engineering V4

Le retour arrière annule ce que **cette** installation a créé, en s'appuyant sur le journal écrit par
`Install-PMC-V4.ps1 -Apply`. Il ne supprime jamais de données : les fichiers retirés sont **déplacés** dans
`backups\install-<horodatage>\rolled-back-<horodatage>`, et peuvent être remis en place à la main.

Il ne touche jamais : l'installation PMC existante, le dépôt Sandbox, les secrets/DPAPI, Docker, les tâches
`PMC-AI-*`, ni les workflows n8n existants.

## Commande

Il faut le zip d'origine (`pmc-ai-engineering-4.0.1.zip` dans `C:\Users\paulm\Downloads`) et son SHA-256 (résumé du
job CI, voir `WINDOWS_INSTALL.md`). Après Mission 017 / PR #243, le SHA-256 du run vert `49681785334` est
`d5d0513c05af055a9166008f829335b1bef31b06227188e24ba83e61723d4a3e` (à recopier dans `<SHA256_DU_RESUME_CI>`
uniquement après contrôle du résumé de job). La commande, sur **une seule ligne**, vérifie d'abord le SHA-256 du zip
(`Get-FileHash`) : si la valeur diffère ou si le zip est absent, elle s'arrête avant toute extraction et toute
exécution. Sinon elle extrait le zip dans un dossier temporaire neuf et unique (aucune suppression récursive d'un
chemin fixe), retire la marque « Mark of the Web » du zip vérifié (`Unblock-File`) et lance l'installateur avec
`-ExecutionPolicy Bypass` limité à ce seul processus (la politique de la machine n'est pas modifiée ; voir
`WINDOWS_INSTALL.md` pour le pourquoi).

**Rollback** (remplacer `<SHA256_DU_RESUME_CI>`) :

```powershell
$z="$env:USERPROFILE\Downloads\pmc-ai-engineering-4.0.1.zip"; $h="<SHA256_DU_RESUME_CI>"; if ((Get-FileHash -LiteralPath $z -Algorithm SHA256).Hash -ne $h) { Write-Error "SHA-256 different: arret, rien n'a ete extrait ni execute." } else { Unblock-File -LiteralPath $z; $s=Join-Path $env:TEMP ("pmc-v4-"+[guid]::NewGuid().ToString("N")); Expand-Archive -LiteralPath $z -DestinationPath $s -ErrorAction Stop; powershell -NoProfile -ExecutionPolicy Bypass -File "$s\windows\Install-PMC-V4.ps1" -Rollback -Apply }
```

Pour **voir le plan sans rien changer**, retirer `-Apply` à la fin (dernier argument de la ligne). Les commandes
DryRun et Apply de l'installation sont dans `WINDOWS_INSTALL.md`.

Par défaut le dernier journal est utilisé. Pour un autre : `-Journal "C:\Users\paulm\PMC-AI-Engineering-V4\backups\install-<horodatage>\journal.json"`.
Si V4 a été installé dans une autre racine, ajouter `-Root`.

## Ce que fait le retour arrière (ordre inverse de l'installation)

| Élément | Action |
|---|---|
| Processus MCP lancé par l'installateur | Arrêté, seulement si le PID et l'heure de démarrage correspondent au journal (un PID réutilisé n'est pas touché). |
| Tâches `PMC-V4-*` créées par cette installation | Désinscrites (Windows). |
| Workflows n8n importés | **n8n n'a pas de commande de suppression** : ils restent importés mais **inactifs**. Les supprimer à la main dans l'interface n8n si besoin. |
| Fichiers et dossiers créés (`app\`, `venv\`, scratch de validation...) | Déplacés dans `rolled-back-<horodatage>`. |
| Config V4 existante dont le port a changé après un conflit de port (`ports.mcp`) | Restaurée depuis la sauvegarde, octet pour octet. L'enregistrement `config\port-resolution.json` (s'il n'a pas été modifié) est déplacé à côté. L'ancien service qui occupait le port n'est jamais touché. |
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

Les deux commandes ne doivent rien renvoyer (si l'installation avait dû choisir un autre port après un conflit, remplacer 8772 par le port de `config\port-resolution.json` ; l'ancien service qui occupe 8772 reste évidemment actif). Les jetons éventuels vivent dans `data\tokens.json` (conservé) ;
supprimez le dossier `-V4.retire` pour les effacer.

## Non testé sur le PC de Paul (NOT_RUN)

Désinscription réelle des tâches planifiées, arrêt du MCP sous Windows, comportement avec des fichiers
verrouillés par un antivirus, exécution de la commande ci-dessus dans Windows PowerShell 5.1 (testée seulement avec
pwsh 7 dans le cloud). Le retour arrière complet (journal, déplacement, conservation des fichiers
modifiés, arrêt du MCP, empreintes inchangées) est testé dans le cloud avec un vrai PowerShell 7.

Preuves de test et validations restantes : voir `QA_EVIDENCE.md`.
