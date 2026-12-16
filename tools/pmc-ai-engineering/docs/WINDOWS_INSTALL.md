# Installation de PMC AI Engineering V4 sur Windows

Ce guide installe V4 **à côté** de l'installation PMC existante. Rien de ce qui existe n'est remplacé,
arrêté ou réécrit. Le script par défaut ne change **rien** (aperçu seulement) : il faut ajouter `-Apply`.

> **Mission 017 / PR #243** est fusionné dans `integration/avenqo-sandbox-latest-20261113`
> (merge `f6da43b7`). Bundle CI vert (run `49681785334`) :
> `pmc-ai-engineering-4.0.1.zip` · SHA-256
> `d5d0513c05af055a9166008f829335b1bef31b06227188e24ba83e61723d4a3e`.
> Remplacez `<SHA256_DU_RESUME_CI>` ci-dessous par cette valeur **après** avoir vérifié le résumé
> du job (ne vous fiez pas seulement au fichier `.sha256` posé à côté du zip).

> Statut honnête : la matrice CI (ubuntu+windows × 3.11/3.12) et le bootstrap documenté sont **PASS**.
> Les trois commandes n'ont **pas** été relancées depuis le cloud sur le bureau Windows de Paul
> (Docker Desktop / n8n / Ollama / Planificateur réels). Voir « Ce qui reste NOT_RUN » et la
> checklist de vérification locale après `-Apply`.

## Ce que le script garantit (et vérifie lui-même)

| Garantie | Comment c'est appliqué |
|---|---|
| L'installation existante (`C:\Users\paulm\PMC-AI-Engineering`) n'est jamais écrite | V4 s'installe dans `C:\Users\paulm\PMC-AI-Engineering-V4`. Une racine qui chevauche l'existant est refusée (FAIL critique). Empreinte avant/après comparée (étapes `Z01` à `Z04` après installation, `R90` après retour arrière). |
| Le checkout Sandbox (`C:\Users\paulm\Avenqo-Platform-`) et les changements locaux non publiés d'Antigravity sont préservés | Jamais écrit. Branche, HEAD et nombre de fichiers modifiés comparés avant/après. Les verrous git (`index.lock`) sont signalés, jamais supprimés. Chaque appel git a un délai maximal (pas de blocage sur une référence figée). |
| Secrets et DPAPI | Aucun secret lu, affiché ou copié. Les fichiers `.dpapi`, `.env`, jetons sont seulement empreintés (haché salé en mémoire) pour prouver qu'ils n'ont pas bougé. Ils ne sont **pas** copiés dans les sauvegardes. |
| Ports | 8772 (MCP V4 par défaut) : s'il est occupé par un autre service, ce service n'est **jamais** arrêté ni modifié ; son propriétaire est identifié et V4 prend automatiquement un port libre (config écrite, réversible). 8768-8771 sont seulement surveillés, jamais ouverts. |
| Tâches planifiées | Préfixe dédié `PMC-V4` (`PMC-V4-MCP`, `PMC-V4-Watchdog`). Les tâches `PMC-AI-*` existantes ne sont jamais touchées. Une tâche existante n'est jamais remplacée sans demande explicite. |
| Docker / réseaux isolés | Inventaire en lecture seule. Aucun conteneur ni réseau n'est créé, arrêté ou supprimé. |
| n8n | Workflows importés **sans écrasement** : seuls les noms inconnus sont importés, toujours **inactifs**. |
| Aucun téléchargement | Pas d'URL acceptée. Le paquet est un zip local vérifié par SHA-256 (épinglé). Les installeurs de prérequis (optionnels) doivent aussi être des fichiers locaux épinglés. |
| Réversible | Journal `backups\install-<horodatage>\journal.json`, restauration avec `-Rollback` (voir `ROLLBACK.md`). |

## Les trois commandes (PowerShell 5.1 ou 7)

Préparation (une fois) :

1. Télécharger l'artefact `pmc-ai-engineering-bundle` du dernier run vert du workflow
   « PMC AI Engineering » (onglet Actions de la PR), le dézipper une fois (GitHub ajoute une enveloppe) pour
   obtenir `pmc-ai-engineering-4.0.1.zip` et le fichier `pmc-ai-engineering-4.0.1.zip.sha256`, et placer le zip
   dans `C:\Users\paulm\Downloads`.
2. Relever le SHA-256 (64 caractères hexadécimaux) affiché dans le **résumé du job** (« PMC AI Engineering
   bundle ») et le remplacer à la place de `<SHA256_DU_RESUME_CI>` ci-dessous. Le fichier `.sha256` livré avec le
   zip doit afficher la même valeur ; le résumé du job reste la référence, car un fichier posé à côté du zip ne
   prouve rien si le zip lui-même a été remplacé.

Chaque commande tient sur **une seule ligne** (à copier-coller telle quelle) et fait, dans cet ordre :

1. calcule le SHA-256 du zip (`Get-FileHash`) et le compare à la valeur attendue ;
2. **si la valeur diffère, ou si le zip est absent : arrêt immédiat.** Rien n'est extrait, rien n'est exécuté
   (le reste de la ligne est dans la branche `else`) ;
3. sinon, `Unblock-File` retire la marque « Mark of the Web » du zip vérifié, le zip est extrait dans un dossier
   **neuf et unique** `%TEMP%\pmc-v4-<guid>` (aucun dossier fixe n'est vidé ou supprimé) ;
4. lance l'installateur extrait, qui revérifie lui-même le zip (`-Bundle` + `-ExpectedSha256`, étape `B01`) et
   que chaque `windows\*.ps1` voisin est identique à la copie du paquet (étape `B02`).

**1. DryRun (aperçu, ne change rien)**

```powershell
$z="$env:USERPROFILE\Downloads\pmc-ai-engineering-4.0.1.zip"; $h="<SHA256_DU_RESUME_CI>"; if ((Get-FileHash -LiteralPath $z -Algorithm SHA256).Hash -ne $h) { Write-Error "SHA-256 different: arret, rien n'a ete extrait ni execute." } else { Unblock-File -LiteralPath $z; $s=Join-Path $env:TEMP ("pmc-v4-"+[guid]::NewGuid().ToString("N")); Expand-Archive -LiteralPath $z -DestinationPath $s -ErrorAction Stop; powershell -NoProfile -ExecutionPolicy Bypass -File "$s\windows\Install-PMC-V4.ps1" -Bundle $z -ExpectedSha256 $h }
```

Lire le rapport. S'il n'y a aucun `FAIL`, passer à l'étape suivante.

**2. Apply (installe V4 à côté de l'existant, ou met à jour de façon idempotente)**

```powershell
$z="$env:USERPROFILE\Downloads\pmc-ai-engineering-4.0.1.zip"; $h="<SHA256_DU_RESUME_CI>"; if ((Get-FileHash -LiteralPath $z -Algorithm SHA256).Hash -ne $h) { Write-Error "SHA-256 different: arret, rien n'a ete extrait ni execute." } else { Unblock-File -LiteralPath $z; $s=Join-Path $env:TEMP ("pmc-v4-"+[guid]::NewGuid().ToString("N")); Expand-Archive -LiteralPath $z -DestinationPath $s -ErrorAction Stop; powershell -NoProfile -ExecutionPolicy Bypass -File "$s\windows\Install-PMC-V4.ps1" -Bundle $z -ExpectedSha256 $h -Apply }
```

Sur le PC de Paul, le conteneur n8n s'appelle **`pmc-n8n`**. Après un DryRun OK, relancer **Apply**
en ajoutant `-N8nContainer pmc-n8n` juste avant la fermeture `}` (même ligne, mêmes gardes SHA) :

```text
... Install-PMC-V4.ps1" -Bundle $z -ExpectedSha256 $h -Apply -N8nContainer pmc-n8n }
```

Re-Apply sur une V4 déjà présente : conserve `config\pmc-ai.json` et `adapters.json` (flags `enabled`),
n'écrase pas les workflows n8n existants, ne redémarre pas un MCP V4 déjà actif (`X07-mcp` =
`already running`), et ne touche pas Docker/legacy/Sandbox. Un second Apply avec le **même** zip
met à jour `app\` via `Update-PmcAi.ps1` (sauvegarde `app-*` dans `backups\`).

**3. Rollback (annule ce que cette installation a créé ; voir `ROLLBACK.md`)**

```powershell
$z="$env:USERPROFILE\Downloads\pmc-ai-engineering-4.0.1.zip"; $h="<SHA256_DU_RESUME_CI>"; if ((Get-FileHash -LiteralPath $z -Algorithm SHA256).Hash -ne $h) { Write-Error "SHA-256 different: arret, rien n'a ete extrait ni execute." } else { Unblock-File -LiteralPath $z; $s=Join-Path $env:TEMP ("pmc-v4-"+[guid]::NewGuid().ToString("N")); Expand-Archive -LiteralPath $z -DestinationPath $s -ErrorAction Stop; powershell -NoProfile -ExecutionPolicy Bypass -File "$s\windows\Install-PMC-V4.ps1" -Rollback -Apply }
```

(Sans `-Apply`, `-Rollback` n'affiche que le plan.)

### Pourquoi `-ExecutionPolicy Bypass`, et ce que cela ne fait pas

Les scripts du paquet ne sont pas signés Authenticode : sur une machine en `AllSigned`/`RemoteSigned`, PowerShell
refuserait de les lancer. Leur authenticité est donc garantie par le **SHA-256 épinglé**, vérifié **avant**
l'extraction. L'option est passée sur la ligne de commande du seul processus `powershell` enfant : elle
disparaît à la fin de ce processus et ne modifie ni la politique de la machine, ni celle de l'utilisateur
(`Get-ExecutionPolicy -List` est identique avant/après). Elle ne désactive pas Windows Defender, SmartScreen,
AMSI, le contrôle de compte d'utilisateur ni la marque « Mark of the Web » des autres fichiers téléchargés : le
seul `Unblock-File` est appliqué au zip que **vous** venez de vérifier. Aucune commande ne contient
`Set-ExecutionPolicy`, ni exclusion Defender, ni `Remove-Item -Recurse -Force`.

Le dossier `%TEMP%\pmc-v4-<guid>` (quelques centaines de Ko) reste après l'exécution ; l'application installée vit
dans `C:\Users\paulm\PMC-AI-Engineering-V4`, pas dans ce dossier. Pour le supprimer, dans la **même** fenêtre
(la variable `$s` est celle de la commande, le chemin est vérifié avant de supprimer exactement ce dossier) :

```powershell
if ((Split-Path -Parent $s) -eq $env:TEMP -and (Split-Path -Leaf $s) -match '^pmc-v4-[0-9a-f]{32}$') { Remove-Item -LiteralPath $s -Recurse }
```

Les commandes ci-dessus sont testées dans le cloud par `tests/test_windows_bootstrap.py` (pwsh 7 réel, zip réel,
zip altéré refusé sans aucune extraction). Elles n'ont **jamais** été lancées dans Windows PowerShell 5.1 sur le
PC de Paul (voir NOT_RUN) ; la syntaxe est vérifiée compatible 5.1 par PSScriptAnalyzer (`PSUseCompatibleSyntax`,
`PSUseCompatibleCommands`, profil Windows PowerShell 5.1) et par un test d'opérateurs réservés à PowerShell 7.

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

## Conflits de port (8772)

Si le port MCP par défaut (8772) est occupé, l'installateur **ne l'arrête, ne le désactive et ne le modifie
jamais**. Il identifie d'abord le propriétaire, sans rien changer :

- PID, nom du processus et ligne de commande (les valeurs après `--token`, `--key`, `--password`, `--secret`,
  `--auth`... et les chaînes qui ressemblent à un secret sont remplacées par `[REDACTED]`) ;
- signature de santé (`/healthz`) : MCP V4 déjà actif (conservé, pas de second démarrage), autre service PMC/AVENQO
  (champ `service` du JSON), service HTTP non PMC, ou écouteur TCP non identifié.

```text
[PASS] P-MCP MCP port 8772 -> 8773 - CONFLICT on port 8772: used by an HTTP service that is not PMC ...; owner: pid 4242, process python, command line: ... --token=[REDACTED]. The old service is left running and untouched. V4 will use free port 8773 instead; ...
```

Puis, **sans** `-McpPort` explicite, V4 choisit le premier port libre au-dessus (jamais 8768-8771) :

| Où le port est exposé | Détail |
|---|---|
| `config\pmc-ai.json` | `ports.mcp` et l'URL `/healthz` du service `mcp` (le MCP, le watchdog et `Test-PmcHealth.ps1` lisent ce fichier). Config déjà existante : seuls ces deux champs changent, l'ancienne copie est sauvegardée. |
| `config\port-resolution.json` | Enregistrement lisible : port demandé, port choisi, propriétaire (ligne de commande masquée), URL MCP et URL n8n. |
| Workflows n8n importés | `host.docker.internal:8772` est remplacé par le port choisi dans les copies importées (inactives). Les workflows déjà présents dans n8n ne sont jamais réécrits : s'ils visent V4, changer leur URL à la main. |
| `install-state.json`, journal, rapport | `mcp_port` = port choisi ; le rapport contient `port_resolution` (ligne `P-MCP`, étapes `X04a`, `X04d`, `X05b`). |

Tout est annulé par `-Rollback -Apply` (config précédente restaurée depuis la sauvegarde, enregistrement déplacé
à côté, MCP arrêté seulement s'il a été lancé par l'installateur). Les missions et services existants ne sont pas
concernés : les missions vivent dans `data\`, les anciens services 8768-8771 ne sont que surveillés.

Un `-McpPort` **explicite** occupé n'est jamais remplacé automatiquement : `FAIL` critique, rien n'est écrit, avec
le port libre proposé (`Re-run with -McpPort 8773`). Une configuration V4 existante garde son port sauf conflit,
et un MCP V4 déjà actif sur le port est reconnu (`/healthz`, service `pmc-ai-engineering`) et n'est pas redémarré.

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

## Checklist locale après `-Apply` (PASS / FAIL / NOT_RUN)

À remplir depuis le rapport `data\install-reports\install-<horodatage>.md` **sur le PC** (le cloud
ne peut pas cocher ces lignes pour vous) :

| Composant | Étapes typiques | Attendu |
|---|---|---|
| Git / dépôt Sandbox | G01, Z02, S01 | PASS ; Sandbox non modifié |
| Python 3.10+ / venv / SQLite | G02, X03a | PASS |
| Docker (inventaire seul) | G03, Z04 | PASS ; aucun stop/rm réseau |
| n8n (`-N8nContainer pmc-n8n`) | X05 | PASS ; workflows existants intacts ; nouveaux inactifs |
| Ollama / modèles | G04, config models | PASS ou NOT_RUN si absent |
| Aider / OpenCode | AD-* | PASS si détectés ; sinon NOT_RUN |
| MCP + healthz | X07-mcp, X08-V02 | PASS (`pmc-ai-engineering` 4.0.1) |
| OAuth / ChatGPT | — | NOT_RUN tant que tunnel + PIN non faits |
| Mission manager / workers | — | NOT_RUN tant que MCP OAuth non branché |
| Watchdog / tâches `PMC-V4-*` | X06 | PASS sur Windows ; reprise après reboot = NOT_RUN jusqu'au test manuel |
| Rollback | R90 | PASS si vous testez `-Rollback -Apply` |

## Ce qui reste NOT_RUN (non testé depuis le cloud sur le PC de Paul)

- Relance des **trois commandes** ci-dessus dans Windows PowerShell 5.1 sur le bureau de Paul
  (CI = pwsh 7 + shims ; un Apply local antérieur a réussi, mais le SHA CI actuel doit être rejoué).
- Inscription réelle au Planificateur de tâches Windows et redémarrage automatique.
- DPAPI (protection/lecture des secrets) : seulement empreinte des fichiers, aucun déchiffrement.
- Recherche du propriétaire d'un port sous Windows (`Get-NetTCPConnection` + `Win32_Process`, nécessite parfois
  les droits administrateur pour lire la ligne de commande d'un autre compte) : testée seulement avec la lecture
  `/proc` de Linux dans le harness cloud.
- Docker Desktop, n8n, Ollama, OpenCode, Aider, Codex CLI **réels** dans *cette* session cloud
  (la matrice utilise des exécutables simulés). Un Apply local Mission 017 a déjà vu les vrais outils —
  revalider après mise à jour du zip `d5d0513c…`.
- Connecteur ChatGPT, mission pilotée par un modèle local via OAuth distant.
- Installation réelle des prérequis depuis des installeurs épinglés (`-InstallPrereqs`).

Preuves de test et validations restantes : voir `QA_EVIDENCE.md`.
