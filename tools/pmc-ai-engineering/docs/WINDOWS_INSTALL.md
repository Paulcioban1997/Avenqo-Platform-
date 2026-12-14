# Installation de PMC AI Engineering V4 sur Windows

Ce guide installe V4 **à côté** de l'installation PMC existante. Rien de ce qui existe n'est remplacé,
arrêté ou réécrit. Le script par défaut ne change **rien** (aperçu seulement) : il faut ajouter `-Apply`.

> Statut honnête : ce script a été testé dans le cloud avec un vrai PowerShell 7 (Linux) et des
> exécutables simulés pour `docker`, `ollama`, `opencode`, `aider`. Il n'a **jamais** été exécuté sur
> le PC de Paul. Voir la section « Ce qui reste NOT_RUN ».

## Ce que le script garantit (et vérifie lui-même)

| Garantie | Comment c'est appliqué |
|---|---|
| L'installation existante (`C:\Users\paulm\PMC-AI-Engineering`) n'est jamais écrite | V4 s'installe dans `C:\Users\paulm\PMC-AI-Engineering-V4`. Une racine qui chevauche l'existant est refusée (FAIL critique). Empreinte avant/après comparée (étapes `Z01` à `Z04` après installation, `R90` après retour arrière). |
| Le checkout Sandbox (`C:\Users\paulm\Avenqo-Platform-`) et les changements locaux non publiés d'Antigravity sont préservés | Jamais écrit. Branche, HEAD et nombre de fichiers modifiés comparés avant/après. Les verrous git (`index.lock`) sont signalés, jamais supprimés. Chaque appel git a un délai maximal (pas de blocage sur une référence figée). |
| Secrets et DPAPI | Aucun secret lu, affiché ou copié. Les fichiers `.dpapi`, `.env`, jetons sont seulement empreintés (haché salé en mémoire) pour prouver qu'ils n'ont pas bougé. Ils ne sont **pas** copiés dans les sauvegardes. |
| Ports | 8772 (MCP V4 par défaut) : s'il est occupé par un autre service, l'installation est bloquée avec un port libre proposé. 8768-8771 sont seulement surveillés, jamais ouverts. |
| Tâches planifiées | Préfixe dédié `PMC-V4` (`PMC-V4-MCP`, `PMC-V4-Watchdog`). Les tâches `PMC-AI-*` existantes ne sont jamais touchées. Une tâche existante n'est jamais remplacée sans demande explicite. |
| Docker / réseaux isolés | Inventaire en lecture seule. Aucun conteneur ni réseau n'est créé, arrêté ou supprimé. |
| n8n | Workflows importés **sans écrasement** : seuls les noms inconnus sont importés, toujours **inactifs**. |
| Aucun téléchargement | Pas d'URL acceptée. Le paquet est un zip local vérifié par SHA-256 (épinglé). Les installeurs de prérequis (optionnels) doivent aussi être des fichiers locaux épinglés. |
| Réversible | Journal `backups\install-<horodatage>\journal.json`, restauration avec `-Rollback` (voir `ROLLBACK.md`). |

## La commande à lancer (PowerShell 5.1 ou 7)

1. Télécharger l'artefact `pmc-ai-engineering-bundle` du dernier run vert du workflow
   « PMC AI Engineering » (onglet Actions de la PR), le dézipper une fois (GitHub ajoute une enveloppe) pour
   obtenir `pmc-ai-engineering-4.0.0.zip`, et le placer dans `C:\Users\paulm\Downloads`.
2. Relever le SHA-256 affiché dans le résumé du job (« PMC AI Engineering bundle »).
3. **Aperçu (ne change rien)**, une seule ligne :

```powershell
$z="$env:USERPROFILE\Downloads\pmc-ai-engineering-4.0.0.zip"; $h="<SHA256_DU_RESUME_CI>"; $s="$env:TEMP\pmc-v4-installer"; Remove-Item $s -Recurse -Force -ErrorAction SilentlyContinue; Expand-Archive -LiteralPath $z -DestinationPath $s; powershell -NoProfile -ExecutionPolicy Bypass -File "$s\windows\Install-PMC-V4.ps1" -Bundle $z -ExpectedSha256 $h
```

4. Lire le rapport. S'il n'y a aucun `FAIL`, relancer la **même** commande avec `-Apply` à la fin :

```powershell
... -Bundle $z -ExpectedSha256 $h -Apply
```

`-ExecutionPolicy Bypass` ne vaut que pour ce processus ; la politique de la machine n'est pas modifiée.
Les scripts sont extraits du zip vérifié ; le script contrôle de plus que chaque `windows\*.ps1` voisin est
identique à la copie du paquet (étape `B02`).

## Ce que fait `-Apply`, dans l'ordre

1. **Détection** : installation existante, Git, Python 3.10+, Docker, Ollama, n8n, modèles réellement installés
   (`ollama list`), ports occupés, tâches planifiées, adaptateurs (OpenCode, Aider, Codex CLI, moteur V4).
2. **Porte de contrôle** : tout `FAIL` critique (conflit de port, racine dangereuse, hash invalide) bloque
   l'installation. Rien n'est écrit (`mode=apply-blocked`).
3. **Sauvegarde** de ce qui concerne l'installation (scripts et configurations, inventaire Docker/n8n/modèles,
   XML des tâches existantes) dans `PMC-AI-Engineering-V4\backups\install-<horodatage>`.
4. Installation des prérequis manquants **uniquement** si `-PrereqArtifacts <dossier> -InstallPrereqs` (installeurs
   locaux épinglés). Sinon : `NOT_RUN`, et le script dit quoi installer.
5. Environnement virtuel Python et application V4 (via `Update-PmcAi.ps1`, avec sauvegarde de l'application précédente).
6. `config\pmc-ai.json` (créé seulement s'il n'existe pas, avec les modèles réellement détectés) et
   `config\adapters.json` (voir plus bas).
7. Import n8n sans écrasement. 8. Tâches planifiées `PMC-V4-*` (Windows uniquement).
9. Démarrage des services autorisés (`-Start mcp` par défaut : uniquement le MCP V4). 10. `Run-Validation.ps1`.
11. Rapport PASS/FAIL/NOT_RUN : `PMC-AI-Engineering-V4\data\install-reports\install-<horodatage>.json` et `.md`.

La validation fait tourner une mission réelle de bout en bout, mais sur un **dépôt jetable local**
(`data\validation-repo`, sans remote), pas dans le dépôt Sandbox. Pour valider sur le Sandbox lui-même
(création d'une branche et d'un worktree dans son `.git`, jamais de modification de l'arbre de travail) il faut
passer `-ValidateOnSandbox` explicitement.

## Conflits de port

```text
[FAIL] P-MCP MCP port 8772 - CONFLICT: port is used by another service (...). Nothing was replaced. Re-run with -McpPort 8773
```

Rien n'est arrêté ni remplacé. Choisir le port proposé : `-McpPort 8773`. Le choix est écrit dans la
configuration ; une configuration existante garde son port sauf `-McpPort` explicite. Un MCP V4 déjà actif sur
le port est reconnu (`/healthz`, service `pmc-ai-engineering`) et n'est pas redémarré.

## Adaptateurs (`config\adapters.json`)

Le script détecte `opencode`, `aider`, `codex` et le moteur V4 intégré, et écrit seulement ce qui est réellement
présent. Il ne rend rien disponible par supposition.

```json
{ "adapters": { "opencode": { "detected": true, "enabled": true, "path": "..." } } }
```

`detected` est rafraîchi à chaque exécution ; `enabled` vous appartient et n'est jamais écrasé. Le code des
adaptateurs est fourni séparément : ce fichier est l'interface de configuration.

## Lire le rapport

| Statut | Sens |
|---|---|
| `PASS` | Vérifié réellement pendant cette exécution. |
| `FAIL` | Vérifié et en échec (ou conflit détecté). Un `FAIL` critique bloque `-Apply`. |
| `NOT_RUN` | Non vérifiable ici ou non demandé (ex. tâches planifiées hors Windows, Codex absent, test manuel). Jamais présenté comme réussi. |

Code de sortie : `1` s'il y a au moins un `FAIL`, sinon `0`. Un `FAIL` de validation sur les ports
8768-8771 signale simplement que les anciens services ne tournent pas à ce moment.

## Paramètres utiles

`-Root`, `-LegacyRoot`, `-SandboxRepoPath` (chemins), `-McpPort`, `-TaskPrefix`, `-N8nContainer`, `-N8nPort`,
`-OllamaPort`, `-Start mcp,...`, `-SkipN8n`, `-SkipTasks`, `-SkipValidation`, `-ValidateOnSandbox`,
`-ReportPath`, `-CommandTimeoutSec`, `-PrereqArtifacts` + `-InstallPrereqs`.

## Jeton de validation

Le jeton de validation est créé **avant** le démarrage du MCP (le serveur ne relit ses jetons qu'au
démarrage), transmis par variable d'environnement au processus de validation seulement, jamais affiché ni
écrit dans un rapport. Si un MCP V4 tourne déjà, la validation est `NOT_RUN` avec l'instruction de définir
`$env:PMC_VALIDATION_TOKEN` ou de redémarrer le MCP.

## Ce qui reste NOT_RUN (non testé sur le PC de Paul)

- Inscription réelle au Planificateur de tâches Windows et redémarrage automatique.
- DPAPI (protection/lecture des secrets) : seulement empreinte des fichiers, aucun déchiffrement.
- Compatibilité PowerShell 5.1 (les scripts sont ASCII, sans syntaxe PowerShell 7 exclusive, parsés avec
  PowerShell 7 dans le cloud ; l'exécution réelle sous 5.1 reste à confirmer).
- Docker, n8n, Ollama, OpenCode, Aider, Codex CLI réels (le cloud utilise des exécutables simulés, étiquetés).
  Le format réel de sortie de `n8n list:workflow` n'a été testé que sur une simulation.
- Connecteur ChatGPT, mission pilotée par un modèle local, relance après redémarrage du PC.
- La disposition exacte de l'installation existante sur le PC est inconnue : la détection est générique.
- Installation réelle des prérequis depuis des installeurs épinglés.

Preuves de test et validations restantes : voir `QA_EVIDENCE.md`.
