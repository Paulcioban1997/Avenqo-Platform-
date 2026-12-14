# Interchangeable editing engines

The V4 structured editing engine is **one engine among four**. OpenCode and Aider are not replaced: the supervisor picks
the engine per task, runs it in an isolated git worktree, validates the result and fails over to the next engine when it
fails. Everything is **opt-in**: with `engines.enabled = false` (the default) the V4 single-model path is unchanged.

Scope is still AVENQO Sandbox only. No engine can publish, push, deploy or touch production: it only edits files in a
throw-away worktree; the existing pipeline (QA, review gate, owner approval) decides what happens next.

## What was really tested (read this first)

| Label | Meaning | Tests |
|---|---|---|
| `real_git` | real `git` repositories/worktrees/patches, no engine binary | `test_engines_validation.py`, supervisor and pipeline tests |
| `simulated` | fake executables (`tests/engine_fakes.py`) or in-process fake engines. Process handling (timeout, process-tree kill, env allow-list, argv) is real, **the engine is not**. Output strings of failure modes were copied from real captures. | `test_engines_adapters_sim.py`, `test_engines_supervisor.py`, `test_engines_pipeline.py` |
| `stub_backed` | the **real** `aider` / `opencode` binaries driven through our adapters against a scripted local OpenAI-compatible server (`tests/stub_llm.py`). **No real model**: this proves the tool, adapter, validation and failover work together, not the quality of any model. Skipped when the binary is absent (CI has none). | `test_engines_real_stub.py` |

Never verified in this repository's cloud VM (not installed / no account): **real Ollama models**, **Codex CLI**,
**Cursor**, **Claude**. The Codex argv template is unverified (see Limits). Nothing here claims a real-model run.

## The four engines

| Engine | Kind | Needs | Edit mechanism | Default role |
|---|---|---|---|---|
| `structured` (V4) | in-process | a model through the V4 router (Ollama first), or explicit `edits` | JSON edit list applied all-or-nothing by the unique-match edit engine, bounded repair rounds | small fixes, explicit edits, repair after another engine's edit-format failure |
| `aider` | CLI | `aider` >= 0.60 | SEARCH/REPLACE (`--edit-format diff`), `--no-auto-commits`, no shell suggestions, no analytics/update checks, no `.gitignore` edits | medium tasks |
| `opencode` | CLI | `opencode` >= 0.5 | agentic `edit`/`write` tools with a generated config denying `bash`, `webfetch`, `external_directory` | medium/large tasks |
| `codex` | CLI, **optional, disabled by default** | `codex` + the owner's account | `codex exec --sandbox workspace-write` (argv overridable) | large tasks only, at most 1 run per mission, never assumed free or unlimited |

Extra external CLIs (Cursor, Claude, ...) can be added as `engines.custom.<name>` with an `argv` template
(`{workdir}`, `{bin}`, prompt on stdin). They are external, quota-guarded, and tried last.

Every engine exposes `detect(task)` -> `Availability(available, reason, path, version, version_ok, model)` and
`run(task)` -> `EngineResult(ok, kind, message, duration_s, model, version, returncode, external, retry_after_s, details)`.

## Per-engine guarantees

* **Availability + version**: binary resolved from env var (`PMC_AIDER_BIN`, `PMC_OPENCODE_BIN`, `PMC_CODEX_BIN`,
  `PMC_<NAME>_BIN`), then config `bin`, then `PATH`; `--version` probed (30 s) and compared to `min_version`.
  Environment variables win over config.
* **Model availability**: for an Ollama endpoint the configured model list is intersected with the installed models
  (exact name match; `name` without tag matches `name:latest`). No model installed -> `model_unavailable`; server down ->
  `ollama_unreachable`. For an OpenAI-compatible endpoint, `GET /models` is probed (`endpoint_unreachable`).
* **Permission control**: allow-listed environment only (`PATH`, `HOME`, temp dirs, locale ...). No secret reaches the
  engine unless its variable name is listed in `env_pass` (or `endpoint.api_key_env`). `PWD` is forced to the worktree.
  OpenCode runs with a generated config (outside the worktree) denying shell, web fetch and paths outside the worktree.
  Aider is started with no auto-commit, no shell commands, no gitignore edit. Tool droppings (`.aider*`, `.opencode`,
  `.codex`, `.pmc-engine*`, and a new `.gitignore` that only hides them) are removed before validation.
* **Timeout**: per-engine `timeout_s` (default 600/900), capped by the task timeout and the remaining mission time.
  Processes run in their own session / process group; on timeout the **whole tree** is killed (tested with a grandchild).
* **Budget**: Aider and OpenCode have no native cost cap, so the budget is enforced by the supervisor (runs, seconds,
  external runs, see below). Local engines cost nothing; external engines are counted and quota-tracked.
* **Isolated workspace**: every attempt runs in a detached `git worktree` under `<data_dir>/attempts/<mission>-a<n>`.
  Only a validated patch is transferred to the mission worktree (`git apply --check` then `git apply`). A failed or
  crashed attempt cannot leave partial edits in the mission worktree.
* **Validation** (`engines/workspace.py: validate_changes`), applied to every engine including `structured`:
  `no_change`, max files, max diff lines, path traversal/unsafe path, secret file paths (`.env`, keys...), protected
  paths, `allowed_paths`, symlinks, binary files, unreadable / too large files, **UTF-8 required**, **BOM never
  introduced or removed**, leftover SEARCH/REPLACE or merge-conflict markers (not checked in `.md/.rst/.txt`), and secrets
  in the diff. The unique-match / no-ambiguous-edit guarantee comes from the edit engine for `structured`; for CLI engines
  the equivalent is the ambiguous-edit detection below plus validation of the resulting diff.
* **Structured results + errors**: failures are classified into `ambiguous_edit`, `search_replace_mismatch`,
  `json_error`, `timeout`, `quota`, `auth`, `model_unavailable`, `endpoint_unreachable`, `unavailable`, `no_change`,
  `validation`, `git_conflict`, `budget_exceeded`, `busy`, `edit_rejected`, `engine_error`. Messages are secret-scrubbed.

## Known failure modes handled

| Failure | Detected how | Supervisor reaction |
|---|---|---|
| OpenCode `Invalid or ambiguous edit` / `Found multiple matches for oldString` / `oldString not found` (also when the tool exits 0 and nothing changed) | text of the tool-error event / stderr | `ambiguous_edit`: the structured engine is promoted to the next attempt |
| Aider SEARCH/REPLACE mismatch (`SearchReplaceNoExactMatch`, `did not conform to the edit format`), **Aider exits 0** | output text | `search_replace_mismatch`: structured engine promoted |
| JSON errors (model or tool output) | `JSONDecodeError`, `Expecting value` ... | `json_error`: structured engine promoted |
| 120 s (or any) timeout | hard timeout + tree kill | `timeout`: fail over (a slow engine is not re-run) |
| Quota / rate limit of an external engine | `usage limit`, `429`, `rate limit` ... | recorded in the shared quota table; later missions skip the engine and use local ones |
| Ollama model missing / Ollama down | detection before running | `model_unavailable` / `ollama_unreachable`: engine skipped; if nothing else is usable the mission is **deferred**, not failed |
| Connection refused during a run | output text | one same-engine retry after backoff, then fail over |
| Git conflict while transferring the patch | `git apply --check` | one retry on a fresh base (backoff), then fail over |
| Validation rejection (BOM, secret, too large...) | `validate_changes` | attempt discarded, fail over |
| Adapter bug / unexpected exception | caught per attempt | `engine_error`, fail over |

## Selection policy

`EngineSupervisor.select()` returns the ordered candidates and the reason for every skipped engine (also logged as the
`engine_selection` mission event and available through `python -m pmc_ai.engines status`).

| Task size | Order (default) |
|---|---|
| S (small fix) | structured, aider, opencode |
| M | aider, opencode, structured |
| L / XL (complex) | codex, opencode, aider, structured |
| explicit `edits` in the payload | structured only (deterministic, no model) |

Rules applied on top: disabled engines are skipped; **external engines are only considered from size L**
(`external_min_size`) and never when `local_only` is true; an engine whose quota is exhausted (shared quota table) is
skipped until the window ends; an engine in cooldown (circuit breaker: 3 consecutive failures -> 10 min, doubling, max
1 h, persisted in `<data_dir>/engine-health.json`) is skipped; an unavailable engine is skipped. After an edit-format
failure the structured engine moves first. An engine is not retried within a mission, except one retry after a
transient failure (`endpoint_unreachable`, `git_conflict`). So when Codex or another external quota is hit, the
supervisor continues with the local Ollama-compatible engines (OpenCode/Aider/structured).

## No infinite loops

Limits (config `engines.limits`), stored in the mission checkpoint (`engine_state`) so a restart cannot reset them:

| Limit | Default |
|---|---|
| `max_runs` engine runs per mission | 4 |
| `per_engine_runs` | 2 (only for transient failures) |
| `max_seconds` of engine time per mission | 1800 |
| `max_external_runs` per mission | 1 |
| `backoff_base_s` / `max_inline_backoff_s` | 5 s / 30 s (longer waits become a **deferral**) |
| `max_defers` | 20 |
| `cooldown_after` / `cooldown_s` / `cooldown_max_s` | 3 / 600 s / 3600 s |

The run is counted **before** the engine starts, so a crash mid-run still consumes budget. An operator retry of the
mission (attempt counter reset) starts a new budget epoch. Orphan attempt worktrees from a killed process are removed on
the next run (`engine_orphans_removed` event).

## Configuration

See `config/pmc-ai.engines.example.json` (merge its `engines` section into `pmc-ai.json`). Minimal:

```json
{"engines": {"enabled": true, "codex": {"enabled": false}}}
```

Secrets are never stored in config: `endpoint.api_key_env` and `env_pass` name environment variables.

Operator view (no side effects): `python -m pmc_ai.engines status [--size L] [--config path]`.

## Scenarios and where they are tested

| Scenario | Test | Label |
|---|---|---|
| Cursor / Codex / Claude unavailable | `test_custom_external_engine_unavailable_when_binary_missing`, `test_disabled_engine_and_codex_default_off`, `test_cursor_codex_claude_unavailable_chain_still_reaches_a_local_engine` | simulated |
| OpenCode fails (ambiguous edit) -> next engine | `test_opencode_ambiguous_edit_fails_over_to_structured_not_aider`; real binary: `test_real_failover_opencode_ambiguous_then_aider_succeeds_through_supervisor` | simulated; stub-backed |
| Aider fails (mismatch) -> next engine | `test_aider_search_replace_mismatch_fails_over_to_structured`; real binary: `test_real_failover_aider_mismatch_then_structured_engine_via_stub_provider` | simulated; stub-backed |
| Ollama model unavailable / Ollama down | `test_ollama_model_unavailable_and_server_down`, `test_ollama_model_unavailable_defers_instead_of_failing`, `test_real_ollama_unreachable_closed_port_and_model_missing` (real closed port + tiny fake `/api/tags`) | simulated; real network, no real Ollama |
| Engine timeout | `test_timeout_kills_the_whole_process_tree`; `test_real_aider_timeout_kills_process`, `test_real_opencode_timeout_kills_process_tree` | simulated; stub-backed |
| Service restart / interrupted mission resume | `test_interrupted_mission_resume_cleans_orphan_attempt_and_keeps_budget`, `test_service_restart_mid_engine_run_resumes_and_completes`, `test_max_runs_budget_is_a_hard_stop_and_survives_restart_and_mission_retry` | simulated engine, real git + real sqlite |
| Git conflict | `test_git_conflict_is_retried_on_fresh_base_then_succeeds`, `test_persistent_git_conflict_fails_over_and_leaves_worktree_consistent` | simulated engine, real git |
| CI failure | `test_ci_failure_style_qa_failure_stops_the_mission_before_publish` (real pytest QA of the produced change fails -> `FAILED`, nothing published) | simulated engine, real QA |
| Quota exhausted -> local fallback | `test_codex_quota_exhausted_falls_back_to_local_engines_then_returns`, `test_quota_hit_during_run_is_recorded_and_next_engine_is_local` | simulated |

## Limits and honest caveats

* Codex CLI is **not installed** here. `DEFAULT_ARGV` (`codex exec --sandbox workspace-write -C {workdir} -`, prompt on
  stdin) is **unverified**; override with `engines.codex.argv` after checking `codex exec --help` on your machine.
* Without `endpoint`, Aider/OpenCode are treated as local; if they are in fact configured for a cloud provider, set
  `endpoint` explicitly (or `local: false`) so the supervisor treats them as external and quota-guards them.
* Aider and OpenCode were run for real (`aider 0.86.2`, `opencode 1.19.6`) but only against the scripted stub: model
  quality, real Ollama latency/VRAM behaviour and long-context behaviour are untested here.
* The default `aider`/`opencode` model lists are examples; make them match `ollama list` on the Windows PC.
* Windows: process-tree kill uses `taskkill /T /F`; this path was written but could not be executed in this Linux VM.
* `python -m pmc_ai.engines status` creates the default `data_dir` if the config does not set one.

Test evidence for this branch (counts, simulated vs real): see `QA_EVIDENCE.md` (French).
