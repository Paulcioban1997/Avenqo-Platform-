# PMC ChatGPT Command Center — outils MCP et schémas

Périmètre : **AVENQO Sandbox uniquement**. Aucun outil n'exécute de commande, ne lit un chemin arbitraire
ni ne télécharge d'URL. Production / FISQORA refusés par construction (`publish_guard` + instructions serveur).

Transport : streamable HTTP `POST /mcp` (voir `CHATGPT_CONNECTION.md`). Auth : bearer `pmc_…` et/ou OAuth
`pmca_…` selon `mcp.auth_mode`.

## Inventaire Phase 3 (brief)

| Nom brief / canonique | Scope | Rôle |
|---|---|---|
| `system_health` (= `health`) | read | Santé file, quota, audit, services watchdog |
| `agent_status` (= `agents`) | read | 12 rôles agents |
| `model_status` (= `models`) | read | Modèles, install, quota |
| `submit_mission` | write | Enfiler une mission |
| `mission_status` | read | Statut / stage / tentatives |
| `list_missions` | read | Liste récente |
| `mission_logs` | read | Journal scrubbé |
| `mission_errors` | read | Erreurs / retries |
| `diff_preview` | read | Diff git scrubbé (untrusted) |
| `qa_results` | read | Résultats QA / revue |
| `resume_mission` | write | Reprendre une mission suspendue |
| `cancel_mission` | write | Annuler (destructive) |
| `publication_preview` | read | Aperçu push/PR + challenge (ne pousse rien) |
| `authorize_publish` | approve | Autoriser push+PR (PIN + challenge + SHA) |

Outils supplémentaires (hors liste brève, déjà livrés) : `mission_report`, `retry`, `suspend_mission`,
`deployment_preview`, `authorize_deploy`, `memory_add`, `memory_search`, `orchestrator_tick`.

## Schémas d'entrée (`inputSchema`)

Tous : `type: object`, `additionalProperties: false`. Champs marqués **requis**.

### `health` / `system_health`
```json
{ "type": "object", "properties": {}, "required": [], "additionalProperties": false }
```

### `agents` / `agent_status` / `list_agents`
```json
{ "type": "object", "properties": {}, "required": [], "additionalProperties": false }
```

### `models` / `model_status` / `list_models`
```json
{ "type": "object", "properties": {}, "required": [], "additionalProperties": false }
```

### `submit_mission` (**title**, **goal**, **repo**)
| Champ | Type | Contraintes |
|---|---|---|
| title | string | max 200, requis |
| goal | string | max 8000, requis |
| repo | string | max 60, alias configuré, requis |
| qa_profile | string | max 60, profil configuré |
| files_hint | string[] | max 30 items |
| size | string | enum S,M,L,XL |
| role | string | enum rôles agents |
| base_ref | string | pattern ref git sûr, max 120 |
| est_lines | integer | 0…100000 |
| priority | integer | 1…9 |
| commit_message | string | max 200 |
| edits | object | éditions structurées validées |

### `mission_status` / `mission_report` / `qa_results` / `mission_errors` / `retry` / `suspend_mission` / `resume_mission` / `cancel_mission` / `publication_preview` / `deployment_preview`
| Champ | Type | Contraintes |
|---|---|---|
| mission_id | string | pattern `^m-[0-9a-f]{12}$`, requis |

### `list_missions`
| Champ | Type | Contraintes |
|---|---|---|
| status | string | enum états mission |
| limit | integer | 1…100 |

### `mission_logs`
| Champ | Type | Contraintes |
|---|---|---|
| mission_id | string | requis (pattern ci-dessus) |
| after_id | integer | ≥ 0 |
| limit | integer | 1…500 |

### `diff_preview`
| Champ | Type | Contraintes |
|---|---|---|
| mission_id | string | requis |
| max_chars | integer | 1000…60000 |

### `authorize_publish` / `authorize_deploy` (**mission_id**, **head_sha**, **challenge**, **owner_pin**)
| Champ | Type | Contraintes |
|---|---|---|
| mission_id | string | requis |
| head_sha | string | 40 hex, requis |
| challenge | string | max 40, requis |
| owner_pin | string | max 100, requis |
| environment | string | max 20 ; seul `sandbox` accepté |

### `memory_add` (**kind**, **text**)
| Champ | Type | Contraintes |
|---|---|---|
| kind | string | enum lesson,decision,error_pattern,command_hint,architecture |
| text | string | max 1500 |
| tags | string[] | max 8 |

### `memory_search` (**query**)
| Champ | Type | Contraintes |
|---|---|---|
| query | string | max 200, requis |
| limit | integer | 1…20 |

### `orchestrator_tick`
```json
{ "type": "object", "properties": {}, "required": [], "additionalProperties": false }
```

## Profils `mcp.chatgpt_tool_profile`

| Profil | Outils listés | Usage |
|---|---|---|
| `full` (défaut) | Tous + alias (~30+) | Cursor Local, n8n, tests |
| `command_center` | Exactement le brief Phase 3 (14 noms) | Scan ChatGPT Business / plugin dédié Command Center |
| `plus_readonly` | 10 outils read du brief (`system_health`…`publication_preview`) | Découverte minimale / plan souvent read-only ; **pas** de write/approve |

Un outil hors profil répond `unknown tool` même si le nom existe en `full`. Fragment OAuth : `config/pmc-ai.chatgpt-oauth.example.json`. Diagnostic workflow Published + Plus : `CHATGPT_CONNECTION.md` §0b.

## Portées et téléphone

| Scope | Usage téléphone typique |
|---|---|
| `read` | Suivi missions, diffs, santé |
| `write` | Soumettre / reprendre / annuler |
| `approve` | **Ne pas** accorder par défaut au téléphone ; PIN + challenge toujours requis |
| `orchestrate` | Réservé n8n / worker local |

Procédure OAuth + tunnel : `CHATGPT_CONNECTION.md` §3–5. Accès téléphone : §4.

## Statut honnête

| Élément | Statut |
|---|---|
| Outils + alias + schémas (CI / SDK MCP) | PASS (tests `test_mcp*`) |
| Profils `chatgpt_tool_profile` | PASS (tests `test_mcp_chatgpt_profile.py`) |
| OAuth 2.1 local (bac à sable cloud) | PASS (tests `test_oauth*` / conformité) |
| Connecteur n8n existant (MSI : openai-mcp historique) | PASS local / NOT_RUN live session |
| Bridge `:8772/mission015` → V4 `:8773` | PASS (code + tests) ; déploiement PC NOT_RUN |
| Reachability ChatGPT cloud/phone | FAIL (127.0.0.1 only, no tunnel) |
| ChatGPT téléphone | NOT_RUN jusqu'à tunnel + pastebacks |
| Limite plan Plus | NOT_RUN (259/259 historiques ≠ entitlement fail) |
| Free mobile Command Center | GATED |
| Annonce « remote phone opérationnel » | INTERDITE sans preuve Paul |
