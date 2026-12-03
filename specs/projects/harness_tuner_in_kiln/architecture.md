---
status: draft
---

# Architecture: Harness Tuner in Kiln

The historical phases include the gateway baseline. The [cutover record](phase_5_coherence_record.md) covers the current runtime, parity decisions and release evidence.

The [functional spec](functional_spec.md) describes two release points. Kiln `350342a88` and HT `d410c12b` are the comparison pair. Older file/line numbers and diagnostic counts in the implementation notes are historical measurements.

## 1. Runtime and content

```text
Release A     loop agent → job's stdio gateway → Kiln REST
              loop agent → installed files for its CLI

Release B     loop agent → shared role on Kiln’s MCP server
                kiln_skill → packaged role procedure and shared references
                call_kiln_api → permitted Kiln REST operations

Both          trusted tuner Python → Kiln REST and shared calculations
              chat → Kiln MCP → canonical skill and role-limited Kiln REST
```

The gateway supplies the behavioral reference until phase 6. The four shared Kiln roles enforce route and data access. Trusted launcher code configures the assigned role and sandbox. The role procedure and dispatch input carry the individual assignment, model limits and budget. Trusted loop code retains its direct REST reads and shared measurement functions.

## 2. Phase 1: the move

### 2.1 Where the code goes

- A new workspace member in the folder `app/harness-tuner/`, added the way `app/mcp/` was. (Decided by the owner.)
- **HT keeps its own layout inside the folder**: `src/kiln_harness_tuner/`, `tests/`, `docs/`, `examples/`, its `pyproject.toml`. This is the "minimal rewrites" rule. About 20 of its tests read these paths, and they keep working.
- The distribution in the workspace is named `kiln-harness-tuner`. The name `harness-tuner` is kept for the launcher of phase 7, and a workspace cannot hold two packages with one name. HT reads its own version from that distribution; the version is Kiln's.
- HT's contributor rules (Simplified Technical English, nothing measured in `agent_files/`, fences without a language) become an `AGENTS.md` in its folder. Kiln's root `AGENTS.md` applies as well.
- HT's `specs/` folder is not moved. Its open backlog entries move to one file in HT's folder.
- `.gitattributes` pins LF for `agent_files/`, as it does for Kiln's skill: HT compares those files byte for byte at the start of each run.

### 2.2 Python version

HT's code needs Python 3.11. Main requires 3.11 since it dropped 3.10, so nothing changes in HT for this.

### 2.3 Kiln's checks on HT's code

| Check | What it finds in HT today | Decision |
|---|---|---|
| ruff lint | 269 findings with Kiln's rules. 165 are "ambiguous unicode character" for `×`, `−` and `–`, which HT prints on purpose | HT's own ruff section is removed, so Kiln's rules apply. The three unicode rules are turned off for HT's folder. Of the other 104, 12 are in HT's `specs/` folder, which is not moved. The 92 that remain are fixed in this phase |
| ruff format | Clean, if HT's agent files stay excluded | The exclude moves to Kiln's root config. Seven wrapper templates are copied by agents exactly as they are, so they are not formatted |
| ruff import order | About 120 findings in `tests/` without a first-party setting | A `src` setting for HT's folder |
| ty type check | 143 diagnostics in `src` at 3.11, 49 of them imports of `textual` that go away when the dependency is in the lock; 26 more in HT's test support files | **One phase of its own, directly after the move** (decided by the owner). The move excludes the whole folder `app/harness-tuner/` from ty. Phase 1b is one clear commit that fixes every diagnostic and removes the exclude. No behaviour changes in it. One narrow exclude stays until phase 4: `agent_files/`, where seven wrapper templates import a module named `kiln` and must not change by a byte |
| Debug detector (`print(`) | 35 hits: 21 in `src/`, which are the command line's output, and 14 in `tests/`, which are fake programs and text that a test writes on purpose | The 21 go through one small function in one file, and that file is exempt, as one Kiln file is today. The 14 are not rewritten: HT's `tests/` folder is exempt by its path |
| pytest | Not run under Kiln's set-up yet. Known differences: Kiln runs tests in parallel; HT's `conftest` module name clashes with Kiln's; HT's tests import `fcntl` and `pty` | HT's suite runs as its own pytest call, from HT's folder, in `checks.sh` and in a CI job of its own. It is skipped on Windows. Whether it runs in parallel is found in this phase |

- The lock gains `textual` and moves `rich` from 13 to 14 for the whole app. That starts the desktop build workflow on the pull request, which is the check that the app still builds.
- **The first thing this phase does** is run HT's suite inside the workspace. Nothing else is planned until that is green.

### 2.4 What does not change

- HT talks to a running Kiln app over REST, as today. It imports nothing new from Kiln in this phase.
- Its five commands exist when it is installed from the repository (`uv run harness-tuner`).
- The PyPI package `harness-tuner` is not touched. It keeps being the old repository's release until phase 7.
- No release of HT is made from the Kiln repository before phase 7. So users change over once.

## 3. Phase 2: Kiln APIs

### 3.1 Where the code goes

| Part | Location |
|---|---|
| Floor arithmetic, and the `significance_floor` operation | `libs/server/kiln_server/statistics_lib.py` and `statistics_api.py`, beside the four existing operations |
| The fix of `mcnemar_exact_p` | `statistics_lib.py` |
| Shared measurement code: rows by item with the replicate fold, comparable scores, room, the detectability rows, the paired comparison of two sets of rows | New `libs/server/kiln_server/eval_measure/` (pure functions over loaded models or plain values; no HTTP, no `HTTPException`) |
| The seven configuration checks and their limits | New `libs/server/kiln_server/smell_checks.py` (pure functions over the collected inputs) |
| Routes: detectability, smell check, `split` on the four summary routes, `paired_comparison` | `app/desktop/studio_server/`: service code under `services/`, models under `api_models/`, routes in `eval_api.py` and a new `smell_check_api.py` |
| Skill bundle routes | `app/desktop/studio_server/skill_api.py`, with the folder rules in `services/skill_bundle.py` |
| The trace as text | `libs/server/kiln_server/trace_text.py` (reuse compatible parsing from HT’s `gateway/trace_files.py` and preserve its separate multi-item file contract), and a route beside the run routes |
| The parameter `exclude_eval_sets` on the two run lists | `libs/server/kiln_server/run_api.py` |
| Running a task without a judge, for any kind of judge config | `libs/core/kiln_ai/adapters/eval/`: the code that runs the task is split from the judge's class, and the eval runner uses it for a job with `judge: false` |
| Small additions to existing code | `skill_name_errors` in `libs/core/kiln_ai/utils/validation.py` (every failure of a skill name, for the bundle route); the model info service gains a read of one model's release facts, and its connect function returns the service |
| Skill text | `app/mcp/kiln_mcp_server/skill/` |

- **Why `libs/server`.** The shared functions must be importable by Kiln's routes, which are in `app/desktop`, and by HT's loop code. `libs/server` is the lowest package that already holds the statistics code. HT gains a dependency on `kiln-server`.
- The functions are pure. HT's loop code keeps fetching rows over REST and calls the same function on them that Kiln's route calls. No HT caller is rewritten to make a new HTTP call.
- Existing lookups (`task_run_config_from_id`, `eval_from_id`) stay in `eval_api.py` and are imported from there, as the job code does today. This follows the local pattern (conventions H24).
- Each new route is added before `connect_kiln_mcp_server` runs, because `call_kiln_api` indexes the routes once at that point. Each has a description whose first sentence is at most 100 characters; a Kiln test requires it.

### 3.2 Decisions on single routes

- **The trace as text** is one task run's trace, whole, answered as plain text, so that a saved answer is a file an agent can search. The system prompt is at the top. The text has no tool definitions: Kiln stores a trace as a list of messages, without them, and an agent reads the run config's tools with the tool routes. The per-run-config statistics files that HT writes are not part of the route: loop code keeps writing them for the analyst and existing trace consumers.
- **Running a train item by id** is the eval job with `judge: false`, `split: "train"` and `item_ids`. Today that job needs a judge config of the V2 kind, because the old kind of judge runs the task and judges it in one call. **The gap is closed in this phase, as the functional spec says:** a job with `judge: false` runs the task with the drive path that V2 uses, whatever kind the named judge config is. No judge runs in such a job, so the kind of the judge does not matter to it. The component doc gives the change in the eval runner.
- **Skill bundle create** writes with Kiln's datamodel: build the `Skill`, write `SKILL.md` with `save_skill_md`, write the reference files, and write `skill.kiln` last. On any failure the new folder is removed.
- **The old-model smell** reads the release date from the model info service of the MCP project. That service's connect function returns the service, so the smell check route can use it.

### 3.3 What HT does in this phase

Phase 2 can ship independently. In phase 4 HT may import the equivalent pure calculations after the parity tests pass. Preserve the response meanings, trace formats and run-specific checks when moving their consumers off the gateway.

## 4. Phase 3: roles

### 4.1 The definitions

One new package, `libs/server/kiln_server/access/`. It is in `libs/server` because the handlers that need it are in both `libs/server` and `app/desktop`, and `app/mcp` needs the list of names.

```
@dataclass(frozen=True)
class Role:
    name: str
    withheld_item_splits: frozenset[str]     # per-item data of these splits is withheld
    withheld_number_splits: frozenset[str]   # numbers of these splits are withheld
    hidden_memory_tags: frozenset[str]       # records with these tags are hidden
    unwritable_memory_tags: frozenset[str]   # these tags cannot be written

ROLES: dict[str, Role]   # chat, open, tuner_build, tuner_plan, tuner_review, tuner_val
NO_ROLE: Role            # withholds nothing; used when a request names no role
```

| Role | URL | Item data withheld | Numbers withheld | Memory tags hidden | Memory tags not writable |
|---|---|---|---|---|---|
| `chat` | `/mcp` | val, test | test | — | — |
| `open` | `/mcp/open` | — | — | — | — |
| `tuner_build`, `tuner_plan`, `tuner_review` | `/mcp/<name>` | val, test | val, test | `val` | `val`, `baseline`, `owner_question` |
| `tuner_val` | `/mcp/tuner_val` | val, test | test | — | — (it has no route that writes) |

- The two memory settings keep the gateway's rules of today, with the tag logic of the retained gateway. The gateway hides the `val` record from HT's train-side roles and refuses a write of the `val` tag. It also protects `baseline` and `owner_question` from writes, including updates to existing protected records. A chat client may read the `val` record, under the default chat policy.
- No code outside this package compares a role's name. A test searches the source for it.
- **The owner's rule for rules inside a route:** the route map is what limits which routes a role may call, and it is safe by default. Beyond the map, a rule on what a call may ask for or return exists only where it protects the withholding of val and test data. Everything else is guidance, in the role files. So the build role, which has the eval job route, has no rule on the jobs it starts: an agent that runs a val or test job against its instructions still cannot read the job's traces or numbers.

### 4.2 The route map

- Each route declares its roles in its `openapi_extra`, beside the agent policy it declares today. New helpers in `kiln_server/utils/agent_checks/` build the value, so a route line stays one line, for example `openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_ALL)`.
- Named groups keep the choice short: in no role; chat and open; all four tuner roles; the train-side tuner roles; and the single role names. The component doc gives the names.
- Today's block list for MCP (`x-mcp-policy`, 30 routes) becomes `NO_MCP`. The old key and its helpers are removed. The generator of the skill's API reference, which leaves blocked routes out, reads the new declaration: a route that is not in `chat` gets no endpoint doc.
- All 272 operations get a declaration in this phase. Most are `CHAT`. The lists of the four tuner roles are in the component doc; they are separate scoped profiles under `CHAT`: 51 routes for `tuner_build`, 37 for `tuner_plan`, 24 for `tuner_review` and 14 for `tuner_val`, with the routes of phase 2.
- The new key appears in `/openapi.json` only. The web client's schema and the API reference ignore unknown keys, so they do not change.

### 4.3 The guard

- **One async dependency for the whole app**, added where the FastAPI app is made (`libs/server/kiln_server/server.py`). It covers the desktop app and the library server.
- It reads the header `X-Kiln-Role` from `request.headers`. It does not declare a header parameter, because that would add a parameter to every operation of the published API.
- No header: `NO_ROLE`, and the request goes on. An unknown name: 400.
- It reads the matched route's declaration from `request.scope["route"].openapi_extra`. A route that is not in the role: 403, with a message that names the role and the route.
- It puts the `Role` on `request.state`. **It never uses a context variable.** A job that a request starts copies the request's context variables, and would then filter its own reads; `request.state` is not copied.
- A refusal by the guard has Kiln's normal error body (`{"message": …}`).
- The guard does not run for `/mcp`, `/openapi.json` or the web UI's files. They are not API routes.
- An unknown path or a wrong method never reaches the guard. The router answers 404 or 405, as today.

### 4.4 The shared helper

`kiln_server/access/eval_access.py`. A handler gets it with `Depends(eval_access)`, which reads `request.state`. It is the only way a handler learns anything about the caller.

```
class EvalAccess:
    async def require_safe_retrieval(self, project, rag_config) -> None
    def require_rows(self, split: str) -> None            # raises 403 when item data of the split is withheld
    def require_numbers(self, split: str) -> None         # raises 403 when numbers of the split are withheld
    def require_item(self, task, item_key) -> None        # raises 403 when the item is in a withheld split of any eval of the task
    def require_items(self, task, item_keys) -> None      # the same for a list: fails in full
    def require_excluded_splits(self, excluded) -> None   # the two run lists: raises 403 unless the request excludes each split whose item data is withheld
    def require_no_withheld_items(self, what) -> None     # the bulk routes: raises 403 for a role that withholds any item data
    def hidden_memory_tags(self) -> frozenset[str]
    def require_visible_tags(self, tags) -> None          # raises 403 when a memory request asks for a hidden tag
    def require_writable_tags(self, tags) -> None
```

- For `NO_ROLE` and `open` every method returns at once. So a caller with no role runs the same code and gets today's result. **The raw API pays nothing** (decided by the owner): a check that needs extra work, such as a load of the task, of its evals or of an item, runs only for a role whose settings can withhold something on that call.
- **Is an item withheld?** For each eval of the task and each withheld split name, the item is tested with the split's filter. Kiln's filters are tests on one item, so no store is read. The evals of the task are loaded once for each request.
- A task run that an eval made points at its item (`eval_source`). The helper follows it, so a trace of a withheld item is withheld.
- The helper raises a 403 with a message in three parts: what was refused, why, and what to call in its place.
- Loaders that the job workers share with the routes get no check. The check is in the route handler, after the load.

### 4.5 The handlers that call it

| Handler | Call |
|---|---|
| RAG search | Check the search corpus for held-out inputs before executing a restricted search. Return a refusal if the scope is indeterminate. |
| Eval result rows | `require_rows(split)` for the request, then `item_visible(task, item)` for rows in the allowed split |
| Judge trace; one eval input; one run; a run's chain, feedback and repair; a run with a parent run | `require_item`, on the loaded record |
| Edits that return the item (`PATCH` of a run or an eval input) | `require_item`, before the edit |
| Eval-input list | `require_items`, on the loaded list: the request fails in full. The error says to filter by a tag of a split the caller can read |
| The two run lists | They have the parameter `exclude_eval_sets` from phase 2. When the caller's role withholds item data, the request must name at least those splits. Then the runs of those splits are left out, with no count. Without it the request is refused, and the error names the parameter and the value to pass |
| Dataset download; the judge-trace stream of the eval builder | Refused for a role that withholds any item data |
| The four summary routes; the paired comparison; `run_comparison` | `require_numbers(split)`. No `split` means `test` |
| Memory: list, by ids, summary, create, update | Hidden tags go into the store's query, so pages and counts are right. Writes call `require_writable_tags`, which refuses a tag the role cannot write |
| Eval job start | No check: a job on a withheld split is allowed (run, then link). The docstring says so |

- Each of these routes carries a mark in its declaration (`eval_data=…`) that names its rule. A test fails for a route that is in a role that withholds data, returns eval data by its mark, and has no call.
- The calibration routes read the golden set, which is not a split. They get no rule.
- Check the separate prompt-generator fix before the first role release and repeat before release B. Record and disclose the residual exposure if it is still present. Apply the retrieval overlap check described in the roles component to restricted RAG searches.

### 4.6 The MCP side

- The MCP server stays one stateless server. The mount gains one route, `/mcp/{role}`, on the same server.
- An unknown role name is refused where the endpoint already answers 405 today, before the MCP library sees the request.
- `ConnectionScope` becomes the role's name: `chat` for `/mcp`, else the path's name.
- `KilnApiCallTool` (in `libs/core`, public code) gains an optional `headers` argument. Nothing else about it changes. The pipeline passes `{"X-Kiln-Role": <name>}`.
- The MCP server's own check of the block list is removed. The guard refuses, and the tool returns the guard's message, as it returns any error body.
- `kiln_skill` does not depend on the role.

### 4.7 Saved files

- `TmpFileStore.save` takes the role's name and writes into `kiln_mcp/<role>/`. The clean-up walks the sub-folders.
- Create each role's saved-files folder at startup. The raw `GET /api/mcp/info` describes the running app's paths for callers configuring a sandbox. Release A uses the tuner's existing run folders. In phase 4, trusted dispatch discovers Kiln’s role endpoints and saved-file locations during preflight and confines each session to the configured role’s response folder and its own scratch directory.

### 4.8 Tests and upkeep

- **One pytest walks every route of the real app**, in place of today's CI step that needs a live server: each route has an agent policy, a roles declaration, and a description.
- **For each role, one test walks every route**: a route that is out answers 403; a route that is in does not answer 403 from the guard.
- Each rule of 4.5 has a test on the REST API with the header, for every role from `ROLES`, and one test through the MCP URL.
- `.agents/code_review_guidelines.md` and the kiln-conventions rules for API code gain the check for val and test leaks, and the rule for choosing a new route's roles.
- `app/mcp/README.md` is new: the roles, their URLs, what each withholds, the header, and how to add a route.

## 5. Phase 4. Canonical content and Kiln MCP dispatch

Use the [gateway and shared skills design](components/gateway_and_shared_skills.md) for the content inventory and the transition from each typed operation. Keep the trusted loop, evaluation gates and artifact producers. Configure exactly one role-bound Kiln MCP connection per tool-using agent. The dispatcher puts the canonical role-file path in the prompt. CLI sessions read that file and its references with `kiln_skill`; actions use `call_kiln_api`. Keep no-tool review jobs isolated. Preserve the parent trace files needed for generality checks.

## 6. Phases 5 and 6. Coherence and proof

Run the current gateway as the baseline and the candidate through Kiln MCP. Validate content and every job's positive and negative behavior, including files it may open. Record the three CLI trials and the owner's review before switching the default and removing superseded commands. The [implementation plan](implementation_plan.md) defines the release boundaries.

## 7. Phase 7. Packaging

Trial a Kiln subcommand, a second executable and packaged Python on Apple silicon macOS and Linux including WSL. From a clean install, verify the trusted runtime resources, sandbox, skill reads and API actions through Kiln MCP. The [packaging design](components/move_and_packaging.md) covers the launcher and owner publication.
