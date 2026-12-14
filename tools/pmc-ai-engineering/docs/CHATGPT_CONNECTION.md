# Connexion de ChatGPT au serveur MCP de PMC AI Engineering

Statut global : **NON VALIDÉ avec le vrai connecteur ChatGPT.** Le serveur a été vérifié dans un bac à sable cloud Linux avec le SDK MCP
officiel (client Python `mcp` 2.3.0) et avec des tests HTTP bruts. Personne n'a encore connecté un vrai ChatGPT à un vrai tunnel.
Voir la section « Ce qui n'est PAS validé » avant d'annoncer quoi que ce soit comme disponible.

## 1. Ce que le serveur expose

- Transport : MCP « streamable HTTP » (POST `/mcp`, réponse JSON unique, versions de protocole `2025-11-25`, `2025-06-18`,
  `2025-03-26`, `2024-11-05`). Les notifications reçoivent `202`. `GET`/`DELETE` reçoivent `405`. Le transport historique « HTTP+SSE »
  (deux endpoints) n'est **pas** implémenté.
- Écoute sur `127.0.0.1` uniquement, sauf `--host` explicite.
- Aucun outil n'exécute de commande, ne lit de chemin et ne télécharge d'URL.

| Portée (scope) | Outils |
|---|---|
| `read` | `health`, `agents`, `models`, `mission_status`, `mission_report`, `list_missions`, `mission_logs`, `diff_preview`, `qa_results`, `mission_errors`, `publication_preview`, `deployment_preview`, `memory_search` |
| `write` | `submit_mission`, `retry`, `suspend_mission`, `resume_mission`, `cancel_mission`, `memory_add` |
| `approve` | `authorize_publish`, `authorize_deploy` (jeton + PIN propriétaire + défi lié au commit) |
| `orchestrate` | `orchestrator_tick` (n8n) |

Alias historiques conservés : `list_agents`, `list_models`, `mission_progress`, `mission_diff`, `retry_mission`,
`github_publish_preview`, `deploy_preview`.

Chaque outil porte des annotations MCP (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`).

## 2. Authentification

1. Créer un jeton (affiché une seule fois, seul son hash SHA-256 est stocké) :
   `python -m pmc_ai token-create --name chatgpt --scopes read,write`
   Ne donner `approve` qu'à un jeton distinct, jamais à celui de ChatGPT si vous voulez que l'approbation reste hors de la conversation.
2. Deux modes :
   - **En-tête** `Authorization: Bearer <jeton>` (recommandé pour tout client qui sait envoyer des en-têtes).
   - **Chemin secret** `https://<hôte>/mcp/<jeton>` avec `python -m pmc_ai serve --url-secret-path`, pour un client qui ne peut pas
     envoyer d'en-tête. Le jeton figure alors dans l'URL : il peut apparaître dans les journaux du tunnel. Régénérer le jeton si l'URL fuit.
3. Limites : échecs d'authentification par IP (10 par 300 s), puis appels par jeton et par portée sur 60 s
   (`read` 120, `write` 30, `approve` 6, `orchestrate` 20). Réponse `429` + `Retry-After` / erreur JSON-RPC `-32002`.
   Réglable dans la config : `mcp.rate_limits`.
4. Contrôle d'`Origin` (anti DNS-rebinding) : par défaut `chatgpt.com`, `chat.openai.com`, `platform.openai.com`.
   Réglable : `mcp.allowed_origins`. Un appel sans en-tête `Origin` (client non navigateur) est accepté.
5. Chaque appel est journalisé dans un journal d'audit chaîné par hash (`health` vérifie la chaîne). Les arguments sont purgés des secrets.

## 3. Exposition par tunnel (options)

Rien n'a été exposé à Internet pendant ces travaux. Choisir une option puis la valider soi-même :

- **Cloudflare Tunnel** (`cloudflared tunnel --url http://127.0.0.1:8772`) : URL HTTPS publique. Ajouter une règle Cloudflare Access si possible.
- **Tailscale Funnel** (`tailscale funnel 8772`) : URL HTTPS publique, certificat géré.
- **ngrok** : possible, mais l'URL change à chaque lancement sur l'offre gratuite ; ne rien acheter sans autorisation.

Dans tous les cas : HTTPS obligatoire, ne jamais publier `--host 0.0.0.0` directement, ne jamais réutiliser le jeton d'un autre service.

## 4. Brancher ChatGPT (procédure à valider par le propriétaire)

1. Lancer : `python -m pmc_ai serve --url-secret-path` (ou sans l'option si ChatGPT envoie l'en-tête).
2. Ouvrir le tunnel (section 3).
3. Dans ChatGPT : Paramètres > Connecteurs (mode développeur) > ajouter un connecteur MCP personnalisé, URL
   `https://<hôte>/mcp/<jeton>` (ou `https://<hôte>/mcp` avec en-tête si l'interface le permet).
4. Demander à ChatGPT d'appeler `health` puis `agents`. Si la liste d'outils est vide ou si l'ajout échoue, consulter le journal d'audit
   (`outcome` = `denied`, `rate_limited`, `unknown_tool`).

Les libellés exacts de l'interface ChatGPT changent ; cette étape n'a **pas** pu être exécutée depuis le cloud.

## 5. Protection contre l'injection de prompt (contenu du dépôt / journaux)

Tout texte provenant du dépôt, des commits, des journaux QA, de la mémoire ou d'un service distant est renvoyé encadré par
`<untrusted source="…">…</untrusted>` ; le contenu ne peut ni fermer ni forger cette enveloppe. Les réponses structurées reçoivent un bloc
`_security` (avis + `injection_flags` quand des motifs du type « ignore les instructions précédentes » sont détectés). Les identifiants,
SHA et statuts restent « nus » pour que les clients fonctionnent.

Limite honnête : un modèle ne peut pas être rendu totalement insensible à l'injection. La vraie protection est structurelle : aucun outil
d'exécution/chemin/URL, les approbations exigent un jeton `approve`, le PIN propriétaire et un défi HMAC lié au commit et à la mission ;
publier ou déployer ne peut pas être déclenché par du contenu seul. Le PIN est cependant saisi via l'appel d'outil : ne le tapez que si vous
faites confiance à la session (risque connu du rapport V4).

## 6. Publication GitHub sécurisée (Sandbox uniquement)

- Une branche dédiée `pmc-ai/<mission_id>` et **une** pull request par mission, créée via l'API GitHub (idempotent).
- Poussée exacte `<sha_approuvé>:refs/heads/pmc-ai/<mission_id>`, sans force. Jamais de push direct sur la branche d'intégration.
- Le déploiement (`deploy_mode = pr_merge`, défaut) fusionne la PR via l'API avec `sha=<commit approuvé>` : les protections de branche,
  les contrôles requis et les revues restent appliqués. Une fusion bloquée met la mission en attente puis en échec ; une fusion
  manuelle par un humain est détectée. Le Sandbox est ensuite vérifié sur le commit de fusion.
- `deploy_mode = fast_forward` (push direct) n'est accepté que si `publish.allow_direct_integration_push = true` ET jamais vers un dépôt GitHub.
- Approbation liée à : `mission_id`, SHA complet (40 hex), action, environnement (`sandbox` seulement), cible. Un commit modifié ou amendé,
  une autre mission, un autre environnement, un enregistrement falsifié ou expiré (`publish.approval_ttl_s`, 3600 s) invalident l'approbation,
  qui est alors révoquée.
- Refusés dès la validation de la config : tout environnement autre que Sandbox, tout dépôt contenant `fisqora`, `main`/`master`/`prod*`/
  `release/*`… comme branche d'intégration, tout préfixe de branche dangereux, toute base d'API autre que `https://api.github.com`.
- Jeton GitHub : variable d'environnement `PMC_GITHUB_TOKEN` (jamais dans un fichier du dépôt ni dans un journal). Utiliser un jeton
  « fine-grained » limité au dépôt Sandbox, avec seulement `Contents: write` (branches `pmc-ai/*`) et `Pull requests: write`. Pas de droit admin.
  La protection de branche de la branche d'intégration doit exiger au moins un contrôle ou une revue, sinon `pr_merge` fusionnera dès que
  l'API l'autorise.

## 7. Ce qui n'est PAS validé

- Le vrai connecteur ChatGPT (ajout, liste d'outils, appels, comportement des en-têtes personnalisés) : **NON VALIDÉ**.
- Un vrai tunnel (Cloudflare / Tailscale / ngrok) et son comportement avec ce serveur : **NON VALIDÉ**.
- L'authentification OAuth 2.1 (que certains connecteurs exigent) : **NON IMPLÉMENTÉE** ; seuls le jeton en en-tête et le chemin secret existent.
- Le transport HTTP+SSE historique, les flux SSE serveur (GET) et CORS navigateur : **NON IMPLÉMENTÉS**.
- La création et la fusion réelles de PR sur GitHub : testées uniquement contre une fausse API GitHub locale (`tests/fake_github.py`) qui simule
  le comportement documenté ; **NON VALIDÉ** sur le vrai GitHub et ses protections de branche.
- Windows (service, PowerShell, planificateur) : hors périmètre de ce changement, **NON VALIDÉ**.
- Les tests de conformité utilisent le SDK `mcp` 2.3.0 ; aucune autre version n'a été exercée par la CI.

Preuves de test et validations restantes : voir `QA_EVIDENCE.md`.
