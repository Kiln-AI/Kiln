# Agent feature parity: capability map

**Goal.** A coding agent (Claude Code, Codex, OpenCode and others) connected to Kiln should be able to do everything a person can do in the Kiln app. This folder is the first step: a map of every feature and every action the app allows, with what an agent needs to know to take each action. The next step will use it to update the MCP server, the API and the `kiln` skill.

**Scope.** These files document the levers only: what each action does, its route, inputs, effects, preconditions and traps. They do not say when or why to use an action. That guidance belongs to the skill's playbooks, techniques and knowledge files.

**Baseline.** Branch `docs/kiln-capability-map`, forked from `codex/retire-tuner-gateway` (PR [Kiln-AI/Kiln#2120](https://github.com/Kiln-AI/Kiln/pull/2120)) at `8f73e7ea8`.

## How an agent reaches Kiln today

| Channel | What it gives an agent |
|---|---|
| MCP `/mcp` (default chat role) | `kiln_skill` reads the packaged skill. `call_kiln_api` calls the local REST API with `method`, `url_path`, a JSON `body`, `query_params`, `jq_filter` and `save_to_tmpfile`. The role withholds val/test items and test scores. See `app/mcp/README.md`. |
| MCP `/mcp/open` | The same tools with no split restrictions. The owner selects it outside the agent session. |
| MCP `/mcp/tuner_*` | Role-scoped connections for Harness Tuner jobs. Out of scope here except where a route is tuner-only. |
| Project files on disk | Readable directly. The skill says to write only through the API (`references/knowledge/working_with_project_files.md`). |
| Links into the UI | The agent hands the user a `http://localhost:8757/...` link for anything it cannot or should not do itself. |

Two policies are attached to every route (`libs/server/kiln_server/utils/agent_checks/`):

- **MCP roles** (`x-kiln-roles`) decide which MCP connections can call it, plus an `eval_data` rule that protects held-out splits.
- **Assistant policy** (`x-agent-policy`) is the in-app Kiln Assistant's permission: allow, deny, or allow after user approval. It does not apply to MCP callers. MCP has no approval step.

### Route exposure at a glance

The full table is in [route_inventory.md](route_inventory.md). Regenerate it with `specs/projects/agent_feature_parity/scripts/regenerate_routes.sh` from the repo root.

| | Routes |
|---|---:|
| Callable on the default chat MCP connection | 257 |
| Not callable over any MCP connection | 39 (5 are FastAPI docs pages) |
| Chat-callable routes that have a skill endpoint doc | 256 of 257 |

Almost every route is reachable and documented one by one. The parity gaps are mostly elsewhere: in what `call_kiln_api` can carry, in logic and state that live only in the browser, in missing workflow knowledge, and in deliberate policy.

## Area maps

Each file lists the UI pages, one entry per action, the routes with no UI, and a tagged gap list.

| File | Area | Actions |
|---|---|---:|
| [01_projects_tasks_settings.md](areas/01_projects_tasks_settings.md) | Onboarding, projects, tasks, providers and models, settings, Git Auto Sync, Kiln Assistant | 62 |
| [02_run_dataset_jobs.md](areas/02_run_dataset_jobs.md) | Running tasks (single- and multi-turn), dataset, ratings, feedback, repairs, CSV import, issues, background jobs | 61 |
| [03_prompts_run_configs_optimize.md](areas/03_prompts_run_configs_optimize.md) | Prompts and generators, run configs, Optimize, experiment lineage, smell checks, Harness Tuner entry points | 37 |
| [04_specs_evals.md](areas/04_specs_evals.md) | Specs, issues, evals, judges, eval runs and comparison, Eval Builder, eval inputs, statistics, copilot | 68 |
| [05_synthetic_data.md](areas/05_synthetic_data.md) | Synthetic data, topic trees, Kiln Pro batch generation, Q&A, Data Guides, multi-turn synthetic users | 42 |
| [06_fine_tuning.md](areas/06_fine_tuning.md) | Fine-tunes, dataset splits, JSONL export, using a tuned model | 20 |
| [07_documents_rag.md](areas/07_documents_rag.md) | Document library, extractors, chunking, embeddings, RAG configs, search tools | 40 |
| [08_tools_skills_memory.md](areas/08_tools_skills_memory.md) | MCP tool servers, Kiln task tools, code tools and code trust, OpenEnv, skills, memory | 54 |

### Action entry format

```
### <Verb-first action name>
- UI:           page and control
- API:          METHOD /path (in call order); MCP reach; Assistant policy
- Inputs:       fields, types, enums, defaults (including defaults the UI injects), validation
- Effects:      what changes on disk; sync, background job or stream; paid calls; reversibility
- Preconditions
- Agent notes:  traps, logic the UI does that an agent must repeat, where IDs come from
- Skill coverage: the skill files that explain it, or "none"
```

Gap tags: **[NO-API]** the capability has no route. **[NOT-MCP]** a route exists but an agent on the chat connection cannot use it. **[UI-LOGIC]** the browser computes or orchestrates something an agent must repeat. **[NO-SKILL]** no skill file explains it, or the skill is wrong. **[HUMAN-ONLY?]** possibly meant for people only; flagged, not judged.

## Cross-cutting gaps

These themes recur across areas. Fixing one theme closes gaps in several areas at once, so they are the natural units for the next phase.

### 1. `call_kiln_api` carries only JSON, and streams collapse to a count

- **No file upload.** The tool always sends `Content-Type: application/json` (`libs/core/kiln_ai/tools/built_in_tools/kiln_api_call_tool.py:232`). Three routes take multipart files, so an agent cannot use them although their roles include chat:
  - `POST .../documents/bulk` (document upload)
  - `POST .../runs/bulk_upload` (CSV dataset import, the only way to import multi-turn conversations)
  - `POST .../copilot/parse_import_file`

  No route takes a local path or a URL instead. The `bulk_upload` endpoint doc also says its body is JSON, which is wrong.
- **Server-sent event streams return `{event_count, message}` only** (same file, line 171). Per-event payloads are dropped, and for document and RAG streams a client disconnect cancels the work (`CancellableStreamingResponse`). This affects RAG and extractor runs and `run_cases_batch` (multi-turn synthetic users). The agent must poll a separate status route afterwards, where one exists. The UI's Run Eval button also streams (`GET .../run_comparison`), and that stream is refused on chat because it reads the test split. An agent runs evals through the jobs route `POST /api/jobs/evals/run` instead.
- `GET /api/jobs/events` has no MCP role.

### 2. Background work is tracked in five different ways

| Work | Where its state lives | Agent can list it | Survives restart | Cancel |
|---|---|---|---|---|
| Jobs registry (`eval`, `noop`) | Server memory | Yes, `/api/jobs` | No | Yes |
| Synthetic input/output batch jobs | Server memory, separate from the registry | No | No | No |
| Data Guide draft jobs | Kiln server (hosted), ids kept in browser localStorage | No | n/a | No |
| Fine-tune jobs | Provider; status refreshed by a GET | Yes | Yes | No |
| RAG / extraction runs | Server-sent event stream; progress routes | Progress only | No | Disconnect cancels |

`GET /api/jobs/{id}/errors` returns an empty list to the chat role for eval jobs, though `references/knowledge/specs_and_evals.md` tells agents to read it.

### 3. Logic and constants that exist only in the browser

This is the largest category (about 100 [UI-LOGIC] items). Representative examples:

- **Defaults the UI injects** that the server does not apply:
  - run configs: structured output mode and thinking level taken from the model list
  - extractors: four default prompts, and the `.txt`/`.md` passthrough list. Without it those files go to a paid extraction model.
  - custom models: `structured_output_mode: json_schema`
  - every manual run: the `manual_run` tag
  - fine-tune create: `run_config_properties`. The schema marks it optional; leaving it out returns a 500.
- **Catalogs hard-coded in UI code:**
  - the 5 RAG templates
  - the pre-made MCP server templates
  - synthetic-data guidance templates and eval split weights (40/25/25/10)
  - the prompt-generator list
  - fine-tune split labels (one of them is mislabeled)
- **Multi-call orchestration:**
  - clone task (no route)
  - prompt generator → saved prompt
  - re-indexing every RAG config after document changes
  - "Run Tool Directly"
  - the Q&A pipeline
  - the 8-call git import wizard
  - the whole Eval Builder flow: batch sizes, split shares, judge-prompt checks, claim grading, the calibration loop and the final save
  - creating a check-type eval: 3 calls, plus a rollback on failure
  - eval-input routing by split
  - fork a multi-turn run
- **ID grammars built on the client:**
  - `mcp::{remote|local}::<server>::<tool>`
  - `kiln_tool::skill::<id>`
  - `kiln_fine_tune` with `<p>::<t>::<f>`
  - `fine_tune_prompt::…` and `finetune_run_config::…`
  - dataset filter strings such as `multi_filter::tag::X&high_rating`
  - eval score ids `named::<score>`
- **Derived views with no route:**
  - experiment lineage and per-edge diffs
  - dataset sort, filter and pagination
  - RAG status labels
  - fine-tune dashboard links

### 4. State that lives only in the browser

- The current project and task (localStorage `ui_state`).
- Synthetic-data sessions: the topic tree, unsaved samples and per-sample split draws (IndexedDB `synth_data_{p}_{t}_v2`), and Q&A sessions.
- Fine-tune wizard state (IndexedDB) and the repair-model override (localStorage).

An agent cannot read, resume or contribute to work a user started in these flows, and the user cannot see the agent's in-progress work in the UI.

### 5. Capabilities with no route, in the UI or the API

- No delete or archive for run configs. Prompt delete does not check references, so a run config using that prompt breaks.
- No edit or delete for skills (archive only), and no way to add `references/` or `assets/` after create. The UI's skill clone drops them.
- No delete for RAG configs, and no edit, archive or delete for chunker, vector-store or reranker configs.
- No delete for fine-tunes, no cancel for a running job, no explicit deploy step.
- No job retry and no list of job types.
- No route to favourite an eval. After an eval is created, nothing can add a val split, change its test split or golden filter, or edit its `output_scores`. Deleting an eval directly leaves its spec pointing at a missing eval.
- No route for Harness Tuner: it is CLI-only.

### 6. Policy asymmetry between the Assistant and MCP

Many routes are `deny` or need approval for the in-app Assistant, yet are open on chat MCP with no approval step:

- task delete (permanent `rmtree`)
- run delete, which also deletes earlier turns of a conversation
- prompt and code-tool delete
- `connect_local_mcp`, which runs any local command
- `import_project?trusted=true`

A paid action is also hidden in a read: `GET .../finetunes/{id}` deploys a completed Fireworks tune and can create a billed dedicated deployment, with an Assistant policy of plain `allow`.

On the split side, run tagging, run delete and tag counts have no `eval_data` rule, so the chat role can change val/test runs it cannot read.

### 7. Deliberately human-only today

These are not reachable over MCP, and `references/client_guidance/chat/using_kiln_from_chat.md` sends the user to the UI:

- provider API keys and OpenAI-compatible providers
- Kiln Pro sign-in (OAuth)
- all 14 Git Auto Sync routes (GitHub OAuth and tokens)
- granting code trust (held in memory; lost on restart)
- `POST /api/settings`
- opening folders and logs
- downloading an original document
- the Assistant chat stream

A parity decision is needed for each: keep it human-only, expose a safe subset (for example read-only git sync status), or add an approval step.

### 8. Skill policies that keep agents out of features that do have routes

The skill sends agents to the UI on purpose for the Eval Builder, adding eval data ("never create eval data"), synthetic data generation and Data Guide creation. All of their routes are chat-reachable. Parity means revisiting these rules or turning them into explicit user-confirmation steps.

The chat role's split rules also block parts of these flows outright. Examples:

- `POST .../eval_builder/judge_traces` is a bulk read, so chat always gets a 403. That breaks the Eval Builder's calibration loop.
- Chat agents can't read test scores or val/test result rows, so they can't see the Compare page's test numbers.

Parity there needs a decision on which role an agent should use for each flow, not just a docs change.

### 9. Skill files that are wrong today

Found while mapping; each area file gives the details.

- `knowledge/fine_tuning.md`:
  - lists OpenAI as a provider (it isn't one)
  - says Kiln doesn't run Vertex jobs (it does)
  - recommends a data strategy that create rejects
  - names a hyperparameter `n_epochs` that doesn't exist
  - builds the model name the wrong way
- `knowledge/tools.md`: says `/tool_servers/{id}/config` returns the tools (it never does), and its demo list and tool ID list are stale.
- `knowledge/rag.md`: claims Office files are supported, and says `.txt`/`.md` skip extraction, which is true only with the UI's default passthrough list.
- `docs/documents-and-search-rag.md`: names old template models.
- `knowledge/data_guides.md`: says topic generation always uses the saved guide, which is true only for the UI.
- `knowledge/prompt_rewrite.md`: lists two of the seven prompt generators.
- `knowledge/specs_and_evals.md` step 5: tells agents to read eval-job errors, which the chat role always gets as an empty list.
- Endpoint docs:
  - `post_api_..._runs_bulk_upload.md` says the body is JSON (it is a multipart upload).
  - the `generate_outputs_batch` status doc says it returns saved runs (they are unsaved).

## Method

1. Listed all 103 UI pages under `app/web_ui/src/routes`.
2. Dumped every route from `make_app()` with its tags, Assistant policy, MCP roles and split rule (`scripts/dump_routes.py`).
3. For each area, read each page and its components and traced every control to its API calls and backend handlers. Recorded inputs, effects and UI-side logic, and checked each path against the route inventory.
4. Judged skill coverage by reading the skill files, not by matching paths.
5. Spot-checked the strongest claims against the code: the JSON-only transport and stream handling in `kiln_api_call_tool.py`, the Fireworks deploy on status GET, the missing run-config delete route, and the skill PATCH that only accepts `is_archived`.

No app run or tests were part of this pass. A few behaviours, such as costs and provider-side effects, come from reading code and are marked as such in the area files.
