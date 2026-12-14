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

Un seul conflit lors des fusions : le bloc d'imports de `pmc_ai/pipeline.py` (les deux jeux d'imports ont été conservés).
`pyproject.toml`, workflow et README ont fusionné sans conflit.

## 2. Résultats mesurés (cette branche, cloud Linux)

Commande : `python3 -m pytest -p no:cacheprovider -o addopts="" -q -rs` dans `tools/pmc-ai-engineering`, avec
`PMC_AIDER_BIN`, `PMC_OPENCODE_BIN` (vrais binaires), `pwsh` 7 réel, `PMC_E2E_SOURCE_REPO` (clone du dépôt Sandbox) et
les dépendances backend pour l'étape QA réelle.

**333 tests passés, 0 échec, 0 ignoré** (durée 8 min 45 s). Sans les binaires aider/opencode (cas de la CI), les 14 tests
`stub_backed` sont ignorés (voulu). `pyflakes` : aucune alerte dans `pmc_ai/`.

**Ajout OAuth 2.1 (branche `cursor/pmc-mcp-oauth-049f`)** : 129 tests nouveaux (462 collectés au total), tous exécutés sans aucune
modification des 333 précédents : `test_oauth.py` 76 (noyau, horloge simulée), `test_oauth_http.py` 45 (vrai serveur sur socket réel + client
HTTP brut : DCR, code + PKCE, refresh rotatif, tests négatifs : mauvais verifier, code rejoué, jeton expiré/révoqué, mauvaise audience,
élévation de portée, redirection invalide, Host/Origin/X-Forwarded-Proto, surface de routes fermée, CLI) et `test_mcp_oauth_conformance.py` 8
(client MCP officiel avec jetons OAuth, **et** `OAuthClientProvider` du SDK qui réalise seul découverte, DCR, PKCE, échange et refresh). Aucun
secret littéral : PIN et jetons sont générés à l'exécution. Ce qui n'est pas prouvé : le vrai ChatGPT (voir `CHATGPT_CONNECTION.md`, section 9).

| Étiquette | Tests | Signification |
|---|---|---|
| `real_git` | 68 | dépôts git réels (remote bare), `git` réel |
| `simulated` | 66 | faux exécutables / faux fournisseurs : la gestion de processus, timeouts, argv sont réels, le moteur ou le service distant est simulé |
| `stub_backed` | 14 | VRAIS `aider` 0.86.2 et `opencode` 1.19.6 contre un serveur compatible OpenAI **scripté** : aucun vrai modèle |
| `e2e` | 1 | mission complète sur un clone du dépôt Sandbox |
| sans étiquette | 236 | unitaires (état, contexte, routeur, MCP, n8n, scripts PowerShell parsés/exécutés avec `pwsh`) |

Les étiquettes peuvent se cumuler (un test peut être `real_git` et `simulated`), d'où un total différent de 333.

Réparti par fichier : publish_security 49, engines_supervisor 30, engines_adapters_sim 28, bundle_windows 26, edit_engine 22,
scrub_memory 20, engines_validation 16, windows_install 15, state 15, pipeline 15, engines_real_stub 14, mcp 13,
context_router 13, recovery_deploy 11, mcp_security 11, n8n_config 9, mcp_http 9, mcp_conformance 8, oauth 76, oauth_http 45, mcp_oauth_conformance 8, engines_pipeline 8, e2e 1.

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
