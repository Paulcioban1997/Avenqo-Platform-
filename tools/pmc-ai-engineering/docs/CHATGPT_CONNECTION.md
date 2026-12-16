# Connexion de ChatGPT au serveur MCP de PMC AI Engineering

Statut global : **NON VALIDÉ avec le vrai connecteur ChatGPT.** Le serveur (dont la couche OAuth 2.1, section 3) a été vérifié dans un bac à
sable cloud Linux avec le SDK MCP officiel (client Python `mcp` 2.3.0, y compris son client OAuth complet) et avec des tests HTTP bruts.
Personne n'a encore connecté un vrai ChatGPT à un vrai tunnel. Voir la section 9 « Ce qui n'est PAS validé » avant d'annoncer quoi que ce
soit comme disponible.

## 0. Install locale Windows V4 (Mission 017) vs bundle officiel

| Élément | Install locale (opérationnelle) | Bundle officiel CI (Sandbox merge #243) |
|---|---|---|
| Racine | `C:\Users\paulm\PMC-AI-Engineering-V4` | zip `pmc-ai-engineering-4.0.1.zip` |
| Version MCP | 4.0.1 sur `127.0.0.1:8773` | même code source après Apply |
| SHA Apply locale | `95455d127943…` (pré-inclusion docs dans zip) | CI run `49681785334` → SHA256 `d5d0513c05af055a9166008f829335b1bef31b06227188e24ba83e61723d4a3e` (docs inclus) |
| Rebuild local antérieur | — | SHA `33b9b5a91635…` (docs inclus, **≠** artefact CI final) |
| OAuth / PIN / tunnel | **Non configurés** — STOP humain | N/A jusqu'à Apply + config Paul |

Les docs ChatGPT sont présentes sous `app/docs/` sur l'install locale et dans le zip CI. Un re-Apply optionnel avec le SHA CI aligne le tree app sur le bundle officiel ; ce n'est **pas** requis pour garder MCP/n8n locaux verts.

## 0b. Diagnostic — connecteur existant, Published GPT, ChatGPT Plus (pas de verdict « plan » sans preuve)

**Objectif propriétaire :** piloter V4.0.1 depuis **ChatGPT Plus** (surtout téléphone), **sans nouvel abonnement**. Cursor / MSI = preuve et retarget, **pas** le moteur d'exécution final.

**Rétractation :** un brouillon antérieur concluait trop vite à une limite de plan Plus + « utiliser Cursor Local à la place ». Le Help Center [Connecting custom MCP servers](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) **nomme** Business / Enterprise / Edu pour la **création** de connexions MCP custom ; il ne documente pas le sort d'un **connecteur déjà créé** sur Plus. Sans diagnostics HTTP/UI = **NOT_RUN**, pas FAIL plan.

### Surfaces distinctes

| Surface | Rôle |
|---|---|
| **Connecteur / plugin MCP existant** (Paul : déjà présent, a parlé à PMCAutonomous015) | **Chemin primaire** : retarget same-origin vers V4 — voir `CONNECTOR_RETARGET.md` |
| **Custom GPT / workflow Published** (PMCAutonomous015, Enable MCP) | Produit séparé ; « internal error » au fetch = **NOT_RUN** jusqu'à corrélation audit + UI |
| **n8n local** | Client MCP (`8772` dans les JSON dépôt ; souvent `8773` après Apply) — pas le connecteur ChatGPT sauf preuve contraire |

### Hypothèses techniques (à prouver, rang = priorité d'investigation)

| Rang | Hypothèse | Preuve attendue | Action |
|---|---|---|---|
| 1 | Tunnel / URL du **connecteur existant** pointe encore vers ancien process / mauvais port | MSI : host pattern + codes HTTP ; `healthz` V4 | Same-origin : pointer le tunnel vers `127.0.0.1:<ports.mcp>` ; **Refresh** outils ([Connect and test](https://developers.openai.com/plugins/deploy/connect-chatgpt)) |
| 2 | Auth mismatch (OAuth vs bearer vs none) | 401 + `WWW-Authenticate` / journal audit | Aligner `mcp.auth_mode` / OAuth (`pmc-ai.chatgpt-oauth.example.json`) sur ce que le connecteur attend |
| 3 | Transport : client exige SSE legacy ; serveur = streamable HTTP only (`GET /mcp` → 405) | Capture client vs logs MCP | Confirmer côté ChatGPT ; SSE dual-endpoint **non** implémenté |
| 4 | Trop d'outils write/approve au scan | Liste tools après Refresh | `chatgpt_tool_profile=plus_readonly` ou `command_center` |
| 5 | Schéma / snapshot figé après changement V4 | Erreurs d'appel post-Refresh | Refresh + nouvelle conversation |
| 6 | Published GPT (015) cassé indépendamment du connecteur Plugins | Erreur GPT sans trace MCP | Ne pas confondre avec le plugin ; diagnostiquer GPT à part |
| 7 | **Création** d'un *nouveau* MCP refusée sur Plus | Capture UI « Add custom MCP server » absent/erreur | Documenter ; **ne pas** en déduire la mort du connecteur existant |
| 8 | Mobile : FAQ OpenAI = pas de *connexion* MCP custom (web only) | [Help Center FAQ](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) | Téléphone : tester le plugin **déjà installé** ; succès = NOT_RUN jusqu'à preuve Paul |

### Chemin recommandé (garder Plus)

1. Vérifier / retarget le **connecteur existant** vers V4.0.1 (`CONNECTOR_RETARGET.md`) — priorité absolue.
2. MSI remplit la matrice dans le store `internal/pmc-chatgpt-connector-proof.md`.
3. ChatGPT **web** : Refresh → `@` plugin → `system_health`. Puis **téléphone** avec le même plugin installé.
4. Seulement si la preuve technique montre que Plus + connecteur existant **ne peut pas** piloter V4 : alternative mobile gratuite Command Center (hors ChatGPT comme moteur obligatoire) — spécifiée dans le guide store §5, **GATED**.

## 1. Ce que le serveur expose

- Transport : MCP « streamable HTTP » (POST `/mcp`, réponse JSON unique, versions de protocole `2025-11-25`, `2025-06-18`,
  `2025-03-26`, `2024-11-05`). Les notifications reçoivent `202`. `GET`/`DELETE` reçoivent `405`. Le transport historique « HTTP+SSE »
  (deux endpoints) n'est **pas** implémenté.
- Écoute sur `127.0.0.1` uniquement, sauf `--host` explicite.
- Routes servies (liste fermée) : `POST /mcp` (et `/mcp/<jeton>` si `--url-secret-path`), `GET /healthz` et, si OAuth est activé, les 8 routes OAuth de la
  section 3.2. Tout le reste répond `404`/`405`. Il n'existe **aucun** endpoint de terminal, d'exécution ou de shell.
- Aucun outil n'exécute de commande, ne lit de chemin et ne télécharge d'URL.
- `GET /healthz` (sans auth) : `ok`, `service=pmc-ai-engineering`, `version`, plus `auth_mode`, `oauth_enabled`, `chatgpt_tool_profile`, `tools_listed` (aucun secret).
- Profil d'outils ChatGPT (`mcp.chatgpt_tool_profile`) : `full` (défaut, tous + alias) · `command_center` (brief Phase 3 seulement) · `plus_readonly` (sous-ensemble read du brief). Fragment à fusionner : `config/pmc-ai.chatgpt-oauth.example.json`.

| Portée (scope) | Outils |
|---|---|
| `read` | `health`, `agents`, `models`, `mission_status`, `mission_report`, `list_missions`, `mission_logs`, `diff_preview`, `qa_results`, `mission_errors`, `publication_preview`, `deployment_preview`, `memory_search` |
| `write` | `submit_mission`, `retry`, `suspend_mission`, `resume_mission`, `cancel_mission`, `memory_add` |
| `approve` | `authorize_publish`, `authorize_deploy` (jeton + PIN propriétaire + défi lié au commit) |
| `orchestrate` | `orchestrator_tick` (n8n) |

Alias (même schéma / même handler) :
- historiques V4.0 : `list_agents`, `list_models`, `mission_progress`, `mission_diff`, `retry_mission`, `github_publish_preview`, `deploy_preview`
- Command Center (brief Phase 3) : `system_health` → `health`, `agent_status` → `agents`, `model_status` → `models`

Schémas d'entrée détaillés : `MCP_COMMAND_CENTER.md`.

Chaque outil porte des annotations MCP (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`).

## 2. Exigences OpenAI constatées (documentation consultée le 2026-12-14)

Sources officielles lues pour ce travail :
[Add custom MCP server](https://developers.openai.com/api/docs/guides/custom-mcp-server) et
[Authentication (plugins / MCP)](https://developers.openai.com/plugins/build/auth).

| Sujet | Ce que dit la documentation | Ce que fait ce serveur |
|---|---|---|
| Transport | « Supported MCP protocols: SSE and streaming HTTP » | Streamable HTTP uniquement (POST `/mcp`). HTTP+SSE historique non fourni. |
| Options d'authentification | « OAuth, No authentication, and OAuth or no authentication » (mixte : `initialize`/`list tools` sans auth, outils selon `securitySchemes`). Le formulaire de création propose aussi une option « Tunnel » (Secure MCP Tunnel). Aucun champ « en-tête / clé d'API personnalisé » n'est décrit. | OAuth 2.1 (recommandé). « Sans auth » + chemin secret reste possible mais **déconseillé** (3.5). L'option mixte et le « Secure MCP Tunnel » ne sont pas implémentés ni évalués. |
| Métadonnées de ressource protégée (RFC 9728) | `GET /.well-known/oauth-protected-resource` (ou URL annoncée dans `WWW-Authenticate: Bearer resource_metadata="…"` sur un `401`) avec `resource`, `authorization_servers`, `scopes_supported` | Servi sous deux chemins (`/…/oauth-protected-resource` et `/…/oauth-protected-resource/mcp`) ; le `401` porte `resource_metadata` et `scope`. |
| Métadonnées du serveur d'autorisation (RFC 8414) | `/.well-known/oauth-authorization-server` (ou OIDC) ; `code_challenge_methods_supported` **doit** contenir `S256`, sinon le serveur MCP est « unsupported » | Servi ; `S256` seul ; `token_endpoint_auth_methods_supported: ["none"]`. |
| PKCE | Flux code d'autorisation + PKCE `S256` | Obligatoire, `plain` refusé. |
| Enregistrement du client | CIMD (préféré par ChatGPT quand `client_id_metadata_document_supported: true`), DCR (`registration_endpoint`) ou client prédéfini | **DCR** (RFC 7591) restreint à une liste blanche de redirections. CIMD non implémenté (`client_id_metadata_document_supported: false`). |
| Redirections ChatGPT | Si le serveur annonce `authorization_response_iss_parameter_supported: true` et renvoie `iss` (RFC 9207) : `https://chatgpt.com/connector_platform_oauth_redirect` ; sinon `https://chatgpt.com/connector/oauth/{callback_id}`. « Copiez l'URI exacte affichée dans la page de gestion du serveur. » | Les deux formes sont sur la liste blanche par défaut ; `iss` est renvoyé dans toute réponse d'autorisation (succès et erreur) et vaut exactement l'`issuer`. |
| Paramètre `resource` (RFC 8707) | ChatGPT l'ajoute aux requêtes d'autorisation et de jeton ; le serveur doit le lier au jeton (audience) et rejeter un jeton sans l'audience attendue | Audience liée au jeton et revérifiée à chaque appel ; ressource d'une autre origine refusée (`invalid_target`). |
| Vérification à chaque appel | Émetteur, audience, expiration, portées vérifiés avant d'exécuter l'outil ; sinon `401` + `WWW-Authenticate` | Fait (le store est interrogé à chaque requête : la révocation est immédiate). |
| Portées | Si `scopes_supported` annonce des portées OIDC (`openid`, `email`…), ChatGPT les demande par défaut | On n'annonce **aucune** portée OIDC ; seulement `read`, `write`, `approve`, `orchestrate` selon la config. |
| Outils `search`/`fetch` | « Custom MCP servers do not require `search`/`fetch` tools » | Non fournis (inutiles pour ce mode). |
| Écriture | Outils sans `readOnlyHint` traités comme écritures, confirmation par défaut | Annotations MCP déjà présentes sur chaque outil. |

Points **flous ou non documentés** (ne pas les tenir pour acquis) :

- La documentation ne dit pas quelles portées ChatGPT demande quand le serveur n'annonce que des portées personnalisées ; on suppose qu'il suit
  le paramètre `scope` du `WWW-Authenticate` (ici `read write`) ou `scopes_supported`. Si ChatGPT demande une portée hors liste, l'autorisation
  est refusée proprement (`invalid_scope`) : il faudra l'ajouter à `mcp.oauth.allowed_scopes` en connaissance de cause.
- La charge utile exacte de l'enregistrement DCR de ChatGPT (méthode d'authentification demandée, `grant_types`, `scope`, `client_name`) n'est pas
  publiée. Le serveur tolère `token_endpoint_auth_method` = `none`/`client_secret_post`/`client_secret_basic`/`private_key_jwt`, mais
  **enregistre toujours un client public** (RFC 7591 §3.2.1 : la réponse indique la valeur retenue) et ne délivre jamais de secret.
- Le comportement de ChatGPT face à un `401` répété, à un `refresh_token` roté, ou à une révocation n'est pas documenté.
- Le texte dit « SSE and streaming HTTP » mais ne précise ni les versions de protocole ni le comportement sans GET SSE ; ce serveur répond `405` au GET.
- La page décrit une option « Secure MCP Tunnel » sans détailler son modèle de sécurité ; elle n'a pas été évaluée.

## 3. Authentification

### 3.1 Principe

Le connecteur ChatGPT ne sait envoyer ni en-tête personnalisé ni clé d'API : les jetons statiques `Authorization: Bearer pmc_…` ne lui servent donc à
rien. Les seules voies sont **OAuth** (recommandée) ou « sans auth » derrière une URL secrète (déconseillée, 3.5). Ce serveur est son propre
serveur d'autorisation (stdlib uniquement, aucune dépendance), avec le consentement du propriétaire **sur l'hôte**, protégé par le PIN propriétaire.

Deux modes (`mcp.auth_mode`) :

| Mode | Jetons acceptés |
|---|---|
| `bearer_or_oauth` (défaut, rétro-compatible) | jetons statiques `pmc_…` (en-tête, ou chemin secret avec `--url-secret-path`) **et** jetons d'accès OAuth `pmca_…` |
| `oauth_only` (`serve --oauth-only`) | **uniquement** les jetons d'accès OAuth. Jetons statiques et chemin secret refusés (`--url-secret-path` est rejeté au démarrage). |

OAuth est désactivé par défaut (`mcp.oauth.enabled=false`) : aucune route OAuth n'existe et aucune base `oauth.sqlite3` n'est créée.

### 3.2 Routes (liste fermée, testée)

| Route | Rôle |
|---|---|
| `GET /.well-known/oauth-protected-resource` (+ `/mcp`) | RFC 9728 |
| `GET /.well-known/oauth-authorization-server` | RFC 8414 |
| `POST /oauth/register` | DCR (RFC 7591), JSON |
| `GET /oauth/authorize` | valide la demande puis affiche la page de consentement (n'émet **jamais** de code) |
| `POST /oauth/authorize` | décision du propriétaire + PIN ; seul endroit qui crée un code |
| `POST /oauth/token` | `authorization_code` et `refresh_token` |
| `POST /oauth/revoke` | RFC 7009 |

### 3.3 Garanties implémentées (toutes couvertes par des tests)

- **Code d'autorisation + PKCE `S256` uniquement** (`plain` et absence de PKCE refusés). Code à usage unique, 120 s ; **un code rejoué ou un
  verifier faux révoque tout le grant**. Verifier conforme à la RFC 7636 (43 à 128 caractères non réservés).
- **Jetons d'accès courts** (15 min par défaut, 60 s à 1 h), opaques, **liés à l'audience** (`resource`), stockés **hachés** (SHA-256) dans
  `data/oauth.sqlite3`. Jamais de jeton, code, verifier ni PIN dans la base en clair ni dans le journal d'audit.
- **Jetons de rafraîchissement rotatifs** (30 j par défaut, plafonnés par la durée du grant, 90 j par défaut) ; la réutilisation d'un refresh déjà
  consommé révoque le grant entier. Un refresh ne peut jamais élargir les portées (il peut les réduire).
- **Portées** = les portées MCP existantes (`read`, `write`, `approve`, `orchestrate`), limitées par `mcp.oauth.allowed_scopes` (défaut `read`, `write`).
  `approve` et `orchestrate` ne sont jamais proposées par défaut ; même accordée, `approve` n'exempte pas du PIN ni du défi lié au commit à chaque appel
  `authorize_*`. Le propriétaire peut **décocher** des portées à l'écran de consentement mais jamais en ajouter. Une portée retirée de la config
  s'applique immédiatement aux jetons existants.
- **DCR** : redirections uniquement si elles correspondent **exactement** (`fullmatch`) à `mcp.oauth.redirect_uri_patterns` (défaut :
  `https://chatgpt.com/connector/oauth/<id>` et `https://chatgpt.com/connector_platform_oauth_redirect`) ; pas de fragment, de `userinfo`, de `..`.
  Motifs trop larges refusés au chargement de la config. 5 redirections max, 200 clients max, limite 10 enregistrements/h/IP (40/h au total).
  À l'autorisation, la redirection doit égaler **exactement** une URI enregistrée ; sinon page d'erreur, **aucune redirection**.
- **Consentement du propriétaire, jamais automatique** : la page affiche client, hôte de retour et portées ; il faut saisir le **PIN propriétaire**
  (`set-owner-pin`, scrypt, verrouillage 15 min après 5 échecs, partagé avec les approbations). 3 PIN faux annulent la demande (`access_denied`).
  Sans PIN configuré : aucune autorisation possible. Page servie avec CSP, `X-Frame-Options: DENY`, `no-store`, sans Referer.
- **Limites de débit** : consentement 12/10 min/IP et 30/10 min au total ; jeton 60/min/IP ; autorisation 30/10 min/IP ; en-tête `Retry-After`.
- **Audit chaîné par hash** de chaque enregistrement, demande, PIN refusé, grant, émission, rafraîchissement, rejeu, révocation (client ou propriétaire).
- **Révocation immédiate** : `POST /oauth/revoke` (côté client) ou CLI propriétaire (section 6). Le jeton d'accès est revérifié dans le store à chaque appel.
- Contrôles de bord : en-tête `Host` (liste `mcp.allowed_hosts` ; dès qu'OAuth est activé le contrôle est actif d'office, avec l'hôte de l'`issuer` et la boucle locale), `Origin` refusé hors liste blanche
  (sur `/mcp` comme sur `/oauth/*`), `X-Forwarded-Proto: https` exigé si `mcp.require_forwarded_https`.

### 3.4 Configuration

```json
{
  "mcp": {
    "auth_mode": "bearer_or_oauth",
    "allowed_hosts": ["pmc.example.com"],
    "require_forwarded_https": true,
    "client_ip_header": "CF-Connecting-IP",
    "oauth": {
      "enabled": true,
      "issuer": "https://pmc.example.com",
      "allowed_scopes": ["read", "write"],
      "default_scopes": ["read"]
    }
  }
}
```

`issuer` = origine HTTPS **publique** du tunnel, sans chemin (HTTP n'est accepté que pour une boucle locale, tests). La ressource protégée est
`<issuer>/mcp` (surchargeable par `mcp.oauth.resource`, sous la même origine). Réglages optionnels : `access_token_ttl_s`, `refresh_token_ttl_s`,
`grant_ttl_s`, `code_ttl_s`, `pending_ttl_s`, `max_clients`, `max_pending`, `consent_pin_attempts`, `redirect_uri_patterns`.
`client_ip_header` n'est honoré que si le pair TCP est la boucle locale (l'agent de tunnel), sinon l'adresse TCP est utilisée ; derrière un
tunnel, sans ce réglage, toutes les requêtes semblent venir de `127.0.0.1` et les limites par IP deviennent globales.

### 3.5 L'URL secrète n'est JAMAIS une protection suffisante

- Un jeton dans le chemin (`/mcp/<jeton>`) apparaît dans les journaux du tunnel, de l'historique, des captures et des en-têtes de l'infrastructure.
- Avec OAuth, la découverte est publique par construction (métadonnées + `401` annoncent l'URL de la ressource) : **l'URL n'est pas un secret**.
  Le serveur ne s'appuie donc pas dessus : chaque requête exige de toute façon un jeton valide et portée suffisante.
- Le chemin secret n'accepte que les jetons statiques `pmc_…` (jamais un jeton OAuth, qui ne doit pas voyager dans une URL), il est désactivé en
  `oauth_only` et affiche un avertissement au démarrage. Il ne sert que de couche supplémentaire d'obscurité pour un client « sans auth » ;
  préférer OAuth.

### 3.6 Jetons statiques (hérités)

Inchangés : `python -m pmc_ai token-create --name <n> --scopes read,write` (affiché une fois, seul le hash est stocké), en-tête
`Authorization: Bearer pmc_…` ou chemin secret. Limites : échecs d'authentification par IP (10 par 300 s), puis appels par jeton et par portée sur
60 s (`read` 120, `write` 30, `approve` 6, `orchestrate` 20), réglables via `mcp.rate_limits`. Contrôle d'`Origin` par défaut : `chatgpt.com`,
`chat.openai.com`, `platform.openai.com` (`mcp.allowed_origins`) ; un appel sans `Origin` est accepté. Chaque appel est audité.

## 4. Accès téléphone distant (sécurisé) — pas d'exposition nue

But : piloter le Command Center depuis ChatGPT sur téléphone **sans** ouvrir Docker, Ollama, n8n, SQLite ni le dépôt en clair sur Internet.

| Règle | Détail |
|---|---|
| Surface unique | Seul le MCP (`/mcp` + OAuth + `/.well-known/*`) traverse le tunnel HTTPS |
| Auth | `oauth_only` + PIN propriétaire sur la page de consentement hôte ; scopes `read`/`write` par défaut (pas `approve` sauf décision explicite) |
| Least privilege | Jeton OAuth lié à l'audience `<issuer>/mcp` ; `authorize_*` exige encore PIN + challenge commit même avec scope `approve` |
| Interdit | `--host 0.0.0.0`, URL secrète seule, exposer `:11434` / `:5678` / ports legacy, tunnel vers autre service sur le même hostname |
| Statut | Procédure documentée ; **NON VALIDÉ** avec vrai ChatGPT mobile tant que Paul n'a pas Apply + OAuth + tunnel sur son PC |

Voir aussi §5 (brancher ChatGPT) et `MCP_COMMAND_CENTER.md` (outils). Ne **jamais** annoncer « téléphone distant opérationnel » sans rapport Apply + preuve OAuth locale.

## 4b. Exposition par tunnel (durcie)

Rien n'a été exposé à Internet pendant ces travaux. Le serveur reste lié à `127.0.0.1` ; seul l'agent de tunnel local l'atteint.

- **Cloudflare Tunnel** : `cloudflared tunnel --url http://127.0.0.1:<mcp_port>` (tunnel nommé + domaine à vous pour une URL stable, indispensable car
  `issuer` figure dans les métadonnées et dans chaque `iss`). Sur l'install Windows V4 Apply Mission 017, `<mcp_port>` = **8773**
  (`config/pmc-ai.json` → `ports.mcp`). Ajouter `"client_ip_header": "CF-Connecting-IP"` (en-tête documenté par Cloudflare) et,
  si possible, une règle Cloudflare Access / WAF limitée aux chemins `/mcp`, `/oauth/*` et `/.well-known/*`.
- **Tailscale Funnel** : `tailscale funnel <mcp_port>` (HTTPS géré ; ex. `8773`). L'en-tête d'IP cliente à utiliser n'a **pas** été vérifié ici ; en cas de doute,
  ne pas régler `client_ip_header` et accepter que les limites par IP soient globales.
- **ngrok** : possible, URL instable sur l'offre gratuite ; ne rien acheter sans autorisation.

Règles communes : HTTPS uniquement (jamais de HTTP public), `--host` reste `127.0.0.1` (jamais `0.0.0.0` derrière un tunnel), renseigner
`mcp.allowed_hosts` avec le nom public exact, `mcp.require_forwarded_https: true` si l'agent de tunnel envoie `X-Forwarded-Proto` (à vérifier avant :
sinon tout est refusé en `403`), n'exposer aucun autre service sur le même nom, **ne jamais** ajouter de route d'exécution/terminal/proxy sur ce
nom (un test garantit que la surface HTTP est une liste fermée), et ne pas réutiliser un jeton d'un autre service.

## 5. Brancher ChatGPT (procédure exacte, à exécuter par le propriétaire)

Prérequis : un nom public HTTPS stable (tunnel nommé), AVENQO **Sandbox** seulement, aucun achat requis.

1. Éditer `config/pmc-ai.json` (install Windows : `C:\Users\paulm\PMC-AI-Engineering-V4\config\pmc-ai.json`) : activer OAuth comme en 3.4
   (`issuer` = l'URL publique exacte, sans `/` final ni chemin). Ne pas confondre avec un éventuel `config.json` générique des docs historiques.
2. Depuis le venv de l'app : `python -m pmc_ai set-owner-pin` (saisie masquée, 8 caractères minimum). Sans PIN, aucune autorisation n'est possible.
   **STOP agent** : seul Paul saisit le PIN — jamais dans le chat, jamais dans un log, jamais commit.
3. Redémarrer le MCP en posture oauth-only (tâche planifiée `PMC-V4-MCP` ou `python -m pmc_ai serve --oauth-only`). Vérifier `GET /healthz` et le bloc `auth`.
   Ne **pas** utiliser `--url-secret-path` pour ChatGPT.
4. Ouvrir le tunnel (section 4) vers `http://127.0.0.1:<mcp_port>` (**8773** sur l'install V4 Windows Mission 017).
5. Vérifier depuis une autre machine : `curl -s https://<hôte>/.well-known/oauth-protected-resource` renvoie `resource` = `https://<hôte>/mcp` et
   `curl -s https://<hôte>/.well-known/oauth-authorization-server` renvoie `issuer` = `https://<hôte>` (identiques caractère pour caractère aux valeurs de la
   config : ChatGPT compare `iss` sans normalisation). `curl -i -X POST https://<hôte>/mcp` doit renvoyer `401` avec `WWW-Authenticate: Bearer … resource_metadata=…`.
6. Dans ChatGPT (web) : Plugins > « + » > **Add custom MCP server** ; nom ; Server URL `https://<hôte>/mcp` ; Authentication = **OAuth** ;
   méthode d'enregistrement = **DCR** (dynamic client registration) ; ne fournir aucun identifiant statique. Lire l'avertissement de risque,
   « I understand and want to continue », puis **Create**. (Les libellés ont pu changer ; ils proviennent de la documentation du 2026-12-14.)
   **Ne pas** utiliser un Custom GPT / workflow Published (ex. PMCAutonomous015) pour brancher le MCP — voir §0b. Préférer `chatgpt_tool_profile=plus_readonly`
   (ou `command_center` sur Business) avant le premier scan.
7. Installer le plugin, puis lui demander d'appeler `system_health` (profil Plus) ou `health` (profil `full`). ChatGPT ouvre la page d'autorisation de **votre** serveur : vérifier l'hôte de retour
   (`chatgpt.com`), le nom du client et les portées, **saisir le PIN propriétaire dans cette page** (jamais dans le chat), puis « Autoriser ».
8. Si la redirection est refusée (`invalid_redirect_uri`), lire l'URI exacte affichée dans la page de gestion du serveur de ChatGPT et l'ajouter à
   `mcp.oauth.redirect_uri_patterns` sous forme d'expression régulière **exacte** (pas de joker de domaine), puis redémarrer.
9. En cas d'échec : `tail` du journal d'audit (`data/audit.jsonl`) ; sorties utiles : `register`/`refused`, `authorize`/`pin_rejected`,
   `token`/`rejected`, `auth`/`denied` (raison `oauth_expired`, `oauth_revoked`, `oauth_wrong_audience`, `oauth_unknown`), `host`/`denied`.

## 6. Exploitation : révocation et surveillance

- Lister : `python -m pmc_ai oauth-grants` (identifiant de grant, client, portées, statut `active`/`expired`/`revoked` ; aucun secret).
- Révoquer : `python -m pmc_ai oauth-revoke --grant <id>` ou `--all`. Effet **immédiat** (jetons d'accès et de rafraîchissement) ; l'opération est auditée.
- Le client peut aussi révoquer via `POST /oauth/revoke`. La rotation de PIN : `set-owner-pin`.
- Si ChatGPT ou le tunnel est soupçonné compromis : `oauth-revoke --all`, arrêter le tunnel, changer le PIN, relire l'audit.
- Compromis connu : un attaquant qui spamme des PIN faux verrouille le PIN propriétaire 15 min (déni de service sur les approbations), mais ne
  peut jamais obtenir de code. Les limites de débit réduisent l'effet ; `client_ip_header` les rend par IP derrière un tunnel.

## 7. Protection contre l'injection de prompt (contenu du dépôt / journaux)

Tout texte provenant du dépôt, des commits, des journaux QA, de la mémoire ou d'un service distant est renvoyé encadré par
`<untrusted source="…">…</untrusted>` ; le contenu ne peut ni fermer ni forger cette enveloppe. Les réponses structurées reçoivent un bloc
`_security` (avis + `injection_flags` quand des motifs du type « ignore les instructions précédentes » sont détectés). Les identifiants,
SHA et statuts restent « nus » pour que les clients fonctionnent.

Limite honnête : un modèle ne peut pas être rendu totalement insensible à l'injection. La vraie protection est structurelle : aucun outil
d'exécution/chemin/URL, les approbations exigent un jeton `approve`, le PIN propriétaire et un défi HMAC lié au commit et à la mission ;
publier ou déployer ne peut pas être déclenché par du contenu seul. Le PIN est cependant saisi via l'appel d'outil : ne le tapez que si vous
faites confiance à la session (risque connu du rapport V4).

## 8. Publication GitHub sécurisée (Sandbox uniquement)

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

## 9. Ce qui n'est PAS validé

**Jamais testé avec le vrai ChatGPT (impossible depuis le cloud) :**

- Le vrai connecteur ChatGPT : ajout du serveur, enregistrement DCR réel (charge utile exacte), URI de redirection réelles (forme stable ou
  `callback_id`), page de consentement dans le navigateur du propriétaire, échange de code, rafraîchissement, listes d'outils, appels : **NON VALIDÉ**.
- Les libellés et l'ordre des écrans de ChatGPT (section 5) : tirés de la documentation, pas d'une session réelle.
- Les portées que ChatGPT demande réellement (section 2, points flous) et sa réaction à un `401`, un refresh roté ou une révocation : **NON VALIDÉ**.
- Un vrai tunnel (Cloudflare / Tailscale / ngrok) : comportement de `Host`, `X-Forwarded-Proto`, en-tête d'IP cliente, TLS, tailles de corps : **NON VALIDÉ**.
  Les contrôles correspondants sont testés avec de faux en-têtes envoyés à un vrai serveur local, pas à travers un vrai tunnel.

**Délibérément non implémenté :**

- CIMD (Client ID Metadata Documents, que ChatGPT préfère quand c'est annoncé) ; le serveur annonce `client_id_metadata_document_supported: false`. DCR uniquement.
- `private_key_jwt`/secrets clients ; clients confidentiels ; OIDC (`openid`, `userinfo`, `id_token`) ; option « no auth + OAuth » mixte par outil ;
  `search`/`fetch` ; « Secure MCP Tunnel » d'OpenAI.
- Approbation hors bande **sans navigateur** (ex. confirmation en CLI) : le consentement se fait dans la page servie par ce serveur, avec le PIN
  propriétaire. Pas de TLS mutuel (mTLS) ni de liaison du jeton à une clé (DPoP) : un jeton volé est utilisable jusqu'à expiration/révocation.
- Le transport HTTP+SSE historique, les flux SSE serveur (GET) et CORS navigateur.

**Limites connues :**

- Le consentement s'appuie sur le PIN propriétaire saisi dans une page web : si l'hôte ou le tunnel est compromis (phishing du nom public, MITM sur un
  tunnel non fiable), le PIN peut être capturé. Vérifier toujours l'URL de la page avant de saisir le PIN.
- Les compteurs de débit sont en mémoire (réinitialisés au redémarrage) ; seul le verrouillage du PIN est persistant.
- Un seul processus : la base SQLite OAuth n'est pas prévue pour plusieurs instances.
- La création et la fusion réelles de PR sur GitHub : testées uniquement contre une fausse API GitHub locale (`tests/fake_github.py`) ; **NON VALIDÉ** sur le vrai GitHub.
- Windows (service, PowerShell, planificateur) : hors périmètre de ce changement, **NON VALIDÉ**.
- Les tests de conformité utilisent le SDK `mcp` 2.3.0 ; aucune autre version n'a été exercée par la CI.

Preuves de test et validations restantes : voir `QA_EVIDENCE.md`.
