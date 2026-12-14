# Preuves QA de PMC AI Engineering V4 (branche de consolidation)

Ce document sépare strictement ce qui a été exécuté **pour de vrai** de ce qui est **simulé** et de ce qui reste
**NON VALIDÉ** (à faire sur le PC Windows de Paul). Le système n'est pas déclaré « 100 % opérationnel ».

Périmètre : AVENQO Sandbox uniquement. Aucun accès à Production ni FISQORA, aucun achat, aucun abonnement.

## 1. Contenu consolidé

| PR | Branche | Apport |
|---|---|---|
| #234 | `cursor/pmc-ai-engineering-v4-clean` | Coeur V4 (file SQLite, moteur d'édition, routeur, MCP, approbations, watchdog, bundle, n8n) en un seul commit propre |
| #235 | `cursor/pmc-engine-adapters` | Moteurs interchangeables : structuré, Aider, OpenCode, Codex (désactivé par défaut) + superviseur, failover, budgets |
| #236 | `cursor/pmc-windows-install-12b7` | `windows/Install-PMC-V4.ps1` (aperçu par défaut, `-Apply`, `-Rollback`), docs WINDOWS_INSTALL / ROLLBACK |
| #237 | `cursor/pmc-mcp-publish` | MCP streamable-HTTP conforme (client `mcp` officiel), anciens noms conservés en alias, PR GitHub par mission |
| #239 | `cursor/pmc-windows-hardening-585d` | Installateur : SHA-256 vérifié avant extraction, résolution sûre du conflit du port 8772, sidecar `.sha256` et revérification de l'artefact en CI |
| #241 | `cursor/pmc-mcp-oauth-clean-049f` | Couche OAuth 2.1 du serveur MCP (découverte, DCR limité à ChatGPT, code + PKCE S256, refresh rotatif), désactivée par défaut |
| #242 | `cursor/pmc-resume-proof-5c21` | Preuve de reprise au niveau processus, fencing des baux, libération du verrou lourd à la récupération, V13 kill/reprise |
| #238 | `cursor/pmc-v4-final` | Consolidation de tout ce qui précède, base = branche d'intégration Sandbox |

Fusions #235-#237 : un seul conflit (bloc d'imports de `pmc_ai/pipeline.py`, les deux jeux conservés). Fusions #239, #241, #242 : aucun conflit.

## 2. Résultats mesurés (branche finale, cloud Linux)

Commande : `python3 -m pytest -p no:cacheprovider -o addopts="" -q -rs` dans `tools/pmc-ai-engineering`, avec
`PMC_AIDER_BIN`, `PMC_OPENCODE_BIN` (vrais binaires), `pwsh` 7 réel, `PMC_E2E_SOURCE_REPO` (clone du dépôt Sandbox) et
les dépendances backend pour l'étape QA réelle.

**526 tests collectés : 525 passés + 1 ignoré lors de la passe complète (14 min 28 s), 0 échec.** Le test ignoré
(`test_psscriptanalyzer_windows_powershell_5_1_profile_is_clean`) exige PSScriptAnalyzer : après installation du module
(`Install-Module PSScriptAnalyzer`), `tests/test_windows_bootstrap.py` complet repasse (29 passés) ; soit **526 passés**,
0 échec. Sans les binaires aider/opencode (cas de la CI), les 14 tests `stub_backed` de `test_engines_real_stub.py` sont ignorés
(voulu). `pyflakes` : aucune alerte dans `pmc_ai/`.

Apport des PR #239 (durcissement Windows : hash vérifié avant extraction, port 8772), #241 (OAuth 2.1 : `test_oauth.py` 76,
`test_oauth_http.py` 45 sur vrai socket, `test_mcp_oauth_conformance.py` 8 avec client MCP officiel et `OAuthClientProvider`
du SDK) et #242 (preuve de reprise au niveau processus : `test_resume_proof.py` 10, `test_engines_proc.py` 7,
`test_ollama_routing_proc.py` 7, kill -9 réel de workers et du superviseur MCP). Aucun secret littéral : PIN, jetons et vecteurs
sont générés ou assemblés à l'exécution.

| Étiquette | Tests | Signification |
|---|---|---|
| `real_git` | 92 | dépôts git réels (remote bare), `git` réel |
| `simulated` | 80 | faux exécutables / faux fournisseurs : processus, timeouts, argv réels, moteur ou service distant simulé |
| `stub_backed` | 21 | VRAIS `aider` 0.86.2 et `opencode` 1.19.6 contre un serveur compatible OpenAI **scripté** : aucun vrai modèle |
| `e2e` | 1 | mission complète sur un clone du dépôt Sandbox |
| sans étiquette | 405 | unitaires, OAuth sur socket réel, MCP, n8n, scripts PowerShell parsés/exécutés avec `pwsh` |

Les étiquettes peuvent se cumuler, d'où un total différent de 526.

Réparti par fichier : oauth 76, publish_security 49, oauth_http 45, engines_supervisor 30, windows_bootstrap 29, engines_adapters_sim 28,
bundle_windows 26, edit_engine 22, scrub_memory 20, state 18, engines_validation 16, windows_install 15, pipeline 15, engines_real_stub 14,
mcp 13, context_router 13, recovery_deploy 11, mcp_security 11, resume_proof 10, n8n_config 9, mcp_http 9, windows_port_conflict 8,
mcp_oauth_conformance 8, mcp_conformance 8, engines_pipeline 8, engines_proc 7, ollama_routing_proc 7, e2e 1.

## 3. Ce qui est réel vs simulé

| Domaine | Réel (exécuté ici) | Simulé / non exécuté |
|---|---|---|
| Git, worktrees, push non-force | git réel, remote bare local | GitHub réel non touché |
| QA d'une mission | sous-processus `pytest` et `git diff --check` réels, y compris un test backend réel du dépôt Sandbox | - |
| MCP | client officiel `mcp` 2.3.0 sur HTTP local réel : initialize, liste des outils, appels, Origin, limites de débit | connecteur ChatGPT réel, tunnel HTTPS (la couche OAuth 2.1 est testée en HTTP réel local, y compris avec le client OAuth du SDK `mcp`, mais jamais avec le vrai ChatGPT) |
| PR par mission | logique complète (branche `pmc-ai/<mission>`, 1 PR, fusion liée au SHA approuvé) | contre une fausse API GitHub locale (`tests/fake_github.py`) ; création/fusion réelle de PR non testée |
| Moteurs Aider / OpenCode | binaires réels (versions ci-dessus) | modèle = stub scripté ; qualité, latence et VRAM d'un vrai modèle non mesurées |
| Moteur Codex | adaptateur testé avec faux exécutable | Codex CLI absent, `argv` par défaut non vérifié |
| Ollama | sondes réseau sur port fermé + faux `/api/tags` | aucun Ollama ni modèle réel |
| Scripts PowerShell | parsés et exécutés avec `pwsh` 7 (Linux), `Install-PMC-V4.ps1` en simulation complète apply/rollback avec faux `docker`/`ollama` | PowerShell 5.1, tâches planifiées, DPAPI, `taskkill`, Docker Desktop, chemins Windows : jamais exécutés |
| Sandbox vivant | sondes lecture seule : /health 200, /ready 200, frontend 200, sha identique au tip de la branche d'intégration | logs Railway, migrations, 2 crons, sauvegardes non vérifiés |

## 4. Preuve E2E

`/cursor/stores/self/docs/pmc-ai-e2e-evidence.json` (rejoué en CI par le job non bloquant `e2e-real-sandbox-repo`) :
mission -> worktree -> fichier doc -> QA (`diff-check` + `backend-pytest` : PASS) -> revue PASS -> publication vers un remote
bare **local** -> sonde Sandbox saine (sha backend = tip d'intégration `f69395b0`).

## 5. Contrôles de secrets

| Contrôle | Résultat |
|---|---|
| `gitleaks git` sur `origin/cursor/pmc-ai-engineering-v4-clean..HEAD` (4 commits) | aucune fuite |
| `gitleaks git` sur `origin/integration/avenqo-sandbox-latest-20261113..HEAD` (5 commits) | aucune fuite |
| `gitleaks git` sur tout l'historique atteignable de la branche | 31 alertes, **toutes héritées de la branche d'intégration** (fixtures de tests et scripts hors `tools/pmc-ai-engineering`), identiques à la base ; aucune sous `pmc-ai-engineering` |
| `gitleaks dir` sur l'arbre courant | aucune fuite |
| `python scripts/check_secrets.py` | OK |

Les 2 incidents GitGuardian (JWT 43243305, PostgreSQL 43243306) concernent l'ancien commit `97e04f4` de la PR #233 fermée
(fichier `tests/test_scrub_memory.py`). Ils sont à marquer « faux positif / fixture de test » dans le tableau de bord
GitGuardian. L'historique de la branche #234 et de cette consolidation ne contient pas ces littéraux.

## 6. Limites réelles rencontrées

* Pas d'accès au PC de Paul : rien n'a été exécuté sur Windows.
* Pas d'Ollama, de Codex CLI, de Cursor CLI ni de Claude CLI dans la VM cloud.
* Aider et OpenCode n'ont été pilotés que par un stub OpenAI-compatible.
* Le connecteur ChatGPT exige une URL HTTPS publique ; ni tunnel ni authentification du connecteur n'ont pu être testés.
* Le job CI « Backend Core » du dépôt dure environ 31 minutes.
* Le PIN d'approbation transite par le chat : risque connu, atténué par le verrouillage et le challenge lié au commit.

## 7. À valider localement (NON VALIDÉ tant que `Run-Validation.ps1` ne l'a pas confirmé)

Voir `WINDOWS_INSTALL.md` pour la commande exacte, puis `windows\Run-Validation.ps1` (PASS / FAIL / NOT_RUN) :
V01 ports 8768-8771, V02 MCP + authentification, V03 aucun outil d'exécution, V04 modèles Ollama, V05 mission déterministe,
V06 mission avec modèle local, V07 bascule sans Codex, V08 reprise après arrêt (`-AllowDisruptive`), V09/V10 publication
GitHub (`-RealPublish`), V11 Sandbox, V12 n8n, V13 reprise après redémarrage, V14 connecteur ChatGPT.

## 8. Preuve d'autonomie au niveau processus (reprise après `kill -9`, bascule de moteurs, routage Ollama)

Objectif : prouver, **sans aucun client MCP attaché** (« ChatGPT fermé »), qu'une mission continue, survit à un `kill -9`,
reprend depuis l'état persisté, ne duplique aucun effet de bord et ne boucle jamais. Les tests lancent de vrais processus
`python -m pmc_ai` (`tests/proc_harness.py`), les tuent avec `SIGKILL` / figent avec `SIGSTOP`, les relancent sur le même
répertoire de données et inspectent la file SQLite et les dépôts git.

Étiquettes : **réel-processus** = vrais processus OS, vrai `SIGKILL`, vraie file SQLite, vrai git, vrais sous-processus QA ;
**stub** = vrais binaires `aider` / `opencode` face au stub OpenAI scripté (aucun modèle) ; **simulé** = double HTTP local
(`FakeOllama`, `FakeGitHub`), exécutable factice (`codex`) ou saut d'horloge (`next_run_at` ramené à « maintenant » en SQL au
lieu d'attendre 30 s / 60 s ; les valeurs de backoff sont vérifiées avant le saut).

| Exigence | Test | Étiquettes |
|---|---|---|
| (1) mission soumise puis exécutée sans client attaché ; état persisté | `test_resume_proof.py::test_mission_runs_detached_with_no_mcp_client_attached_and_state_is_persisted` (un seul appel `submit_mission`, le journal d'audit ne montre aucun autre appel pendant l'exécution, le QA tourne sous le PID du serveur) ; `test_detached_cli_worker_runs_queued_mission_without_any_server` (worker `drain` sans serveur) | réel-processus |
| (2) `kill -9` du worker en plein QA | `test_kill9_worker_mid_qa_resumes_after_lease_expiry_and_backoff_without_duplicates` : bail respecté (aucun vol avant expiration), tentative comptée, **backoff réel de 30 s attendu**, reprise depuis le checkpoint, 1 commit, 1 branche, 1 événement `edits_applied` | réel-processus (temps réel) |
| (2) `kill -9` du superviseur MCP | `test_kill9_of_the_mcp_supervisor_process_mid_run_resumes_after_restart` : même jeton valide après redémarrage, état visible, reprise par le worker embarqué du nouveau processus | réel-processus + saut d'horloge |
| (2) `kill -9` pendant la création de PR | `test_kill9_during_publication_never_duplicates_branch_or_pull_request` : cas A (GitHub a traité la requête) et cas B (requête perdue) ; au final 1 PR, 1 branche distante au SHA approuvé, 1 événement `published`, push non forcé | réel-processus, git réel, **GitHub simulé** (`FakeGitHub` sur socket réel) |
| (2) mission « poison » | `test_poison_mission_that_kills_its_worker_every_time_ends_failed_not_in_a_loop` : le QA tue son propre worker à chaque exécution ; 3 morts puis `FAILED` « lease expired too many times », backoffs 30 s puis 60 s vérifiés, plus aucune exécution ensuite ; `test_mission_failing_with_a_retryable_error_stops_after_max_attempts_with_exponential_backoff` | réel-processus + saut d'horloge |
| (2) worker figé (veille du PC / `SIGSTOP`) | `test_stalled_worker_waking_after_takeover_cannot_fail_the_new_owners_run` | réel-processus |
| (2) `kill -9` pendant qu'Aider tourne | `test_engines_proc.py::test_kill9_worker_while_real_aider_runs_resumes_without_duplicates_or_leftovers` : worktree d'essai orphelin nettoyé (`engine_orphans_removed`), budget du moteur consommé avant l'exécution (le moteur interrompu compte), reprise par le moteur suivant, 1 commit, aucun répertoire `attempts/` restant | réel-processus + **stub** (aider réel) |
| (3) bascule de moteurs | `test_failover_opencode_fails_then_aider_applies` (OpenCode réel sans édition -> Aider réel) ; `test_failover_aider_fails_then_v4_structured_engine_applies` (Aider réel, SEARCH ne correspond pas -> moteur V4 structuré via Ollama simulé) ; `test_full_chain_codex_quota_then_opencode_then_aider_then_structured_and_quota_is_remembered` ; `test_codex_enabled_but_binary_absent_is_skipped_and_local_engine_is_used` | réel-processus + **stub** ; Codex = exécutable factice « usage limit reached » (**simulé**) ; Ollama simulé |
| (4) routage Ollama d'abord | `test_ollama_routing_proc.py` : modèle annoncé par `/api/tags` appelé en premier ; modèle absent jamais appelé ; seul un modèle plus faible installé -> marqué `degraded` ; modèle listé mais 404 au chat -> repli dans la même mission ; Ollama éteint -> `RETRY_WAIT` et non `FAILED` ; deux processus worker et deux modèles lourds -> jamais plus d'une génération lourde en vol (`max_heavy_inflight == 1`), le second est différé (« heavy model busy ») puis termine | réel-processus + **Ollama simulé** (`FakeOllama`, ce n'est pas Ollama) |
| (5) budget par mission | `test_engine_run_budget_exhaustion_ends_failed_with_report_and_is_recoverable` (`max_runs: 1` : `FAILED` « budget_exceeded », événement `engine_failed`, rapport `mission_report` avec `next_step`, plus aucune exécution automatique, après relèvement du budget + `retry` -> `READY_FOR_REVIEW`) ; `test_engine_time_budget_exhaustion_kills_the_engine_and_ends_the_mission` (`max_seconds`) | réel-processus + stub |
| (6) échec QA / conflit git | `test_qa_failure_ends_failed_with_report_and_is_recoverable_by_retry` ; `test_git_conflict_on_publication_is_never_forced_and_is_recoverable` (branche de mission déjà poussée par un tiers : push rejeté, jamais forcé, `RETRY_WAIT` puis `FAILED`, travail tiers intact, après suppression de la branche étrangère + `retry` -> `PUBLISHED`) | réel-processus, git réel, GitHub simulé |

### Bugs réels trouvés par ces preuves (corrigés, avec tests de non-régression)

1. **Verrou `heavy-model` conservé après la mort du worker.** Après `kill -9` pendant une génération lourde, le verrou (TTL 30 min)
   restait posé : toutes les autres missions lourdes étaient différées (« heavy model busy ») alors que rien ne tournait.
   Correctif : `Store.recover_expired` libère les verrous dont le propriétaire est la mission récupérée.
   Tests : `test_heavy_model_lock_of_a_killed_worker_is_released_on_recovery` (processus), `test_state.py::test_recovery_releases_locks_held_by_the_dead_mission_only`,
   `test_last_crash_that_ends_in_failed_also_releases_locks`.
2. **Worker figé (veille / `SIGSTOP`) qui se réveille après la reprise de sa mission.** Il pouvait marquer `FAILED` le run sain du nouveau
   propriétaire (et écrire son résultat QA périmé dans le checkpoint). Cause : identifiant de worker fixe (`worker-1`) partagé par tous les
   processus et aucune vérification du bail avant d'écrire. Correctif : identifiant unique par processus, `Store.holds_lease`, vérification du bail
   aux frontières d'étapes (`_check`, y compris juste avant d'écrire les résultats QA et revue) et pour tous les échecs (`_safe_fail`).
   Tests : `test_stalled_worker_waking_after_takeover_cannot_fail_the_new_owners_run`, `test_state.py::test_holds_lease_is_true_only_for_the_current_owner_of_a_running_mission`.
   Deux tests existants (`test_crash_mid_mission_resumes_from_checkpoint_without_redoing_work`, `test_service_restart_mid_engine_run_resumes_and_completes`)
   réclamaient la mission sous un autre nom que celui de l'orchestrateur ; ils réclament maintenant sous `orch.worker_id` (assertions inchangées).

### Comportements constatés (non modifiés)

* Une erreur de format d'édition (`ambiguous_edit`, `search_replace_mismatch`) fait passer le moteur V4 structuré en tête (c'est voulu) : « OpenCode échoue puis Aider »
  n'est donc observé qu'avec une panne non liée au format (ici « aucune modification »).
* Le run de moteur interrompu par un crash compte dans le budget : à la reprise on passe au moteur suivant au lieu de relancer le même.
* Après un échec `budget_exceeded`, `retry` ne suffit pas : il faut relever `engines.limits` (le total de runs reste plafonné).

### Windows : V13 (reprise après crash sur le PC de Paul)

`windows\Run-Validation.ps1`, étape V13, remplace l'ancien « NOT_RUN manuel » : avec `-AllowDisruptive` et un modèle Ollama installé,
elle soumet une mission pilotée par le modèle, attend `RUNNING`, tue le processus Python qui écoute sur le port MCP, relance la tâche
planifiée `<préfixe>-MCP` (à défaut le watchdog), attend `/healthz`, puis attend la reprise (bail `limits.lease_seconds`, 900 s par défaut, + 240 s).
**PASS** si la même mission atteint `READY_FOR_REVIEW`, avec `attempts` entre 1 et `max_attempts - 1` et exactement 1 commit ;
**FAIL** sinon ; **NOT_RUN** sans `-AllowDisruptive`, sans modèle installé, ou si la mission n'était plus `RUNNING` au moment du kill.
Le script est analysé sans erreur par `pwsh` 7 (Linux) mais **n'a jamais été exécuté sur Windows** (cmdlets `Get-NetTCPConnection` / `Start-ScheduledTask`).

### Limites (honnêtes)

* Aucun vrai Ollama, aucun vrai modèle, aucun vrai GitHub : tout ce qui est « Ollama » ci-dessus est un double HTTP ; la qualité des modèles et la VRAM ne sont pas mesurées.
* Le `kill -9` laisse des processus enfants orphelins (étape QA, aider) : les tests les tuent à la fin ; sur le PC, la tâche planifiée « Arrêter » tue l'arbre, un `kill -9` isolé non.
* Le fencing de bail agit aux frontières d'étapes : une étape déjà en cours chez un worker figé (ex. commit d'édition, push) va jusqu'à sa fin ; les étapes de publication restent idempotentes (branche attendue au SHA approuvé, recherche de PR avant création).
* Plusieurs backoffs sont franchis par saut d'horloge SQL (indiqué dans chaque test) ; un seul test attend réellement les 30 s.
* Non couverts : `.git/index.lock` périmé laissé par un `kill -9` en plein `git commit`, kill pendant la fusion de PR du déploiement, coupure de courant (WAL SQLite non testé hors `kill -9`).
* Lancer : `PMC_AIDER_BIN=... PMC_OPENCODE_BIN=... python -m pytest -m "real_process"` (les tests avec moteurs réels sont ignorés si les binaires sont absents).
