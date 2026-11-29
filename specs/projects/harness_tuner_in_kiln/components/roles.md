---
status: complete
---

# Component: Roles

This document is the design of phase 3 of the project "Harness Tuner in Kiln": roles for callers of Kiln's REST API. It covers the role definitions, the map of routes, the guard, the shared helper for withheld eval data, each handler that changes, the MCP side, the saved files, the tests and the upkeep. It adds detail to the [architecture](../architecture.md) (section 4) and to the [functional spec](../functional_spec.md) (section 5). It may not change a decision of the architecture.

Words used here:

- **HT** is Kiln Harness Tuner.
- **A role** says which routes a caller may call and which eval data it may see. "HT's roles" are something else: the jobs of HT's agents (planner, builder and the others).
- **An operation** is one method on one path. Kiln has 272 operations today (271 under `/api/` and `GET /ping`).
- **An item** is one entry of an eval's dataset: an `EvalInput` or a dataset `TaskRun`. **An item key** is the pair `(source, id)`, the type `ItemKey` of `libs/core/kiln_ai/datamodel/eval_splits.py:40`.
- **A withheld split** is a split that a role may not read. A role has two lists: splits whose per-item data is withheld, and splits whose numbers are withheld.
- **The guard** is the one piece of code that reads a request's role and refuses a route that is not in it.
- **The helper** is the object `EvalAccess`, which a handler asks about eval data.
- **A mark** is the value `eval_data=…` in a route's declaration. It names the withheld-data rule that the route applies.

Path short forms: `LS/` is `libs/server/kiln_server/`. `SS/` is `app/desktop/studio_server/`. `GS/` is `app/desktop/git_sync/`. `MCP/` is `app/mcp/kiln_mcp_server/`. `BASE` is `/api/projects/{project_id}/tasks/{task_id}`. `PROJ` is `/api/projects/{project_id}`.

A line number of a route is the line of its decorator. All line numbers are those of the code at commit `c05ba31ba`; the only commits after it change files under `specs/`.

**The owner's rule for rules inside a route:** the route map is what limits which routes a role may call, and it is safe by default. Beyond the map, a rule on what a call may ask for or return exists only where it protects the withholding of val and test data. Everything else is guidance.

- The route map is section 3. It follows the functional spec (5.2). It is the map, and not a rule inside a route, that keeps deletes and edits out of the tuner roles.
- A rule in a handler refuses a call only when its answer would give the caller data of a split that its role withholds. The hidden `val` memory record is such a rule: the record holds val numbers. The memory tags that a role cannot write (1.1) are a decision of their own: the owner decided to keep the gateway's rules of today.
- What an agent should do with a route that it has is said in the skill, in an HT role file or in an HT prompt. Kiln does not check it.
- This document names the rule where it says why a call is or is not refused: the eval-input reads of the review role (3.3), the two run lists (6.1), the eval job route (section 10) and test scores (11.1).

The owner's decisions are applied. No point of this document waits for a decision of the owner. What is not known is in section 14.2.

## 1. The package

One new package, `LS/access/`. It is in `libs/server` because the handlers that need it are in `libs/server` and in `app/desktop`, and `app/mcp` needs the list of names. `app/mcp` already imports from `kiln_server` (`MCP/api_tool/route_index.py:16`).

| File | Holds |
|---|---|
| `roles.py` | `Role`, `ROLES`, `NO_ROLE`, `DEFAULT_MCP_ROLE`, and the route groups. It imports nothing from `kiln_server` |
| `guard.py` | `ROLE_HEADER`, `role_guard` |
| `eval_access.py` | `EvalAccess`, `eval_access` |
| `withheld.py` | The pure test "is this item in a withheld split?". It calls the functions of `kiln_server.eval_measure.splits` (5.2). No HTTP, no `HTTPException` |
| `messages.py` | The error texts of the guard and of the helper |
| `__init__.py` | Re-exports the names of `roles.py` only |

The declaration helpers are in `LS/utils/agent_checks/roles.py`, beside the agent policy (section 2).

`__init__.py` re-exports `roles.py` only, because `agent_checks/roles.py` imports `access.roles`, and `access/guard.py` imports `agent_checks`. An `__init__.py` that imported the guard would make an import cycle. Code imports the guard and the helper by their module path.

### 1.1 `roles.py`

```
@dataclass(frozen=True)
class Role:
    name: str
    withheld_item_splits: frozenset[str]     # per-item data of these splits is withheld
    withheld_number_splits: frozenset[str]   # numbers of these splits are withheld
    hidden_memory_tags: frozenset[str]       # records with these tags are hidden
    unwritable_memory_tags: frozenset[str]   # these tags, and records that carry them, cannot be written

ROLES: Mapping[str, Role]    # read-only; keys: chat, open, tuner_build, tuner_plan, tuner_review, tuner_val
NO_ROLE: Role                # withholds nothing; a request that names no role gets it
DEFAULT_MCP_ROLE: Role       # ROLES["chat"]; the role of an MCP connection whose URL names none
```

| Role | MCP URL | Item data withheld | Numbers withheld | Memory tags hidden | Memory tags not writable |
|---|---|---|---|---|---|
| `chat` | `/mcp` | val, test | test | none | none |
| `open` | `/mcp/open` | none | none | none | none |
| `tuner_build` | `/mcp/tuner_build` | val, test | val, test | `val` | `val`, `baseline` |
| `tuner_plan` | `/mcp/tuner_plan` | val, test | val, test | `val` | `val`, `baseline` |
| `tuner_review` | `/mcp/tuner_review` | val, test | val, test | `val` | `val`, `baseline` |
| `tuner_val` | `/mcp/tuner_val` | val, test | test | none | none (it has no route that writes) |

- `NO_ROLE` is not in `ROLES`. No header value selects it. Its four sets are empty.
- `ROLES` is a `MappingProxyType`, so no code can add a role at run time (conventions C7).
- **A hidden memory tag.** A record that carries the tag is hidden from the role: the role sees the store as if the record did not exist. A list that asks for the tag is refused.
- **An unwritable memory tag.** The role cannot create a record with the tag, cannot add the tag in an update, and cannot update a record that carries the tag.
- The two memory settings keep the gateway's rules of today, with the same logic (decided by the owner). The gateway hides the `val` record from HT's train-side roles and refuses a write of the `val` tag. It refuses a write of the `baseline` tag and any update of the `baseline` record, and it does not hide that record.
- So a record tagged `baseline` stays readable for the three train-side tuner roles. Their prompts tell them not to read it. That is guidance.
- The `chat` role has no memory setting. A chat client may read the `val` record.
- The six `Role(...)` values are built at module level. The conventions gate reports this as a `module-level-construct` warning. It is the same pattern as the policy constants of `LS/utils/agent_checks/policy.py:28-32`, and the pull request says so.

The route groups are sets of role names, for the route declarations:

| Group | Roles | Use |
|---|---|---|
| `NO_MCP` | none (the empty set) | A route in no role. Only a request with no role can call it |
| `CHAT` | `chat`, `open` | Every route that an MCP client may call |
| `TUNER_ALL` | the four tuner roles | Reads that every tuner role has |
| `TUNER_TRAIN` | `tuner_build`, `tuner_plan`, `tuner_review` | Reads of train data and of the task's definition |
| `TUNER_BUILD` | `tuner_build` | The creates, the eval job, the job reads, and the reads of a skill's files |
| `TUNER_PLAN`, `TUNER_REVIEW`, `TUNER_VAL` | one role each | A route line names `TUNER_PLAN` beside `TUNER_BUILD`, and `TUNER_VAL` alone. No route line names `TUNER_REVIEW` today: each route of the review role is in `TUNER_ALL` or `TUNER_TRAIN` |

Section 3.3 says which rows have which groups.

### 1.2 Where a role's name may appear

- **As a string: in `LS/access/roles.py` only.** Every other file uses `ROLES`, `NO_ROLE`, `DEFAULT_MCP_ROLE`, a group, or a `Role` object.
- **A route line names groups**, not strings (section 2).
- **No handler and no other code reads `role.name` to decide anything.** `role.name` is used in these places, as data:
  - The guard tests it against a route's declared set.
  - The error texts print it.
  - The MCP server uses it as a header value and as the name of the folder of saved files.
  - The info route of section 9 returns it, as the role's name and as the last part of the role's URL path.
- Tests may name roles: the expected route lists are data of the tests.
- The test `LS/access/test_no_role_names.py` enforces this (section 12).

## 2. The declaration helpers

### 2.1 The helper

New module `LS/utils/agent_checks/roles.py`. `LS/utils/agent_checks/__init__.py` exports its names, and the group names, so a router imports the agent policy and the roles from one place.

```
ROLES_KEY = "x-kiln-roles"

class EvalData(StrEnum):
    ROWS = "rows"        # result rows of the split that the request names
    ITEM = "item"        # one item, or a record made from one item
    ITEMS = "items"      # a list of items: the request fails in full
    EXCLUDE = "exclude"  # a list of dataset runs: the request must exclude the withheld splits
    BULK = "bulk"        # copies many items out: refused for a role that withholds any item data
    NUMBERS = "numbers"  # scores of one split
    MEMORY = "memory"    # memory records: hidden tags and unwritable tags

def roles(agent_policy: dict, *groups: frozenset[str], eval_data: EvalData | None = None) -> dict
def route_roles(openapi_extra: Mapping | None) -> frozenset[str] | None
def route_eval_data(openapi_extra: Mapping | None) -> EvalData | None
```

- `roles(...)` returns a new dict: the agent policy's key, plus `"x-kiln-roles": {"roles": [<sorted names>], "eval_data": "<mark>"}`. The `eval_data` field is left out when there is no mark. The input dict is not changed.
- `roles(...)` raises `ValueError` when: no group is given; `NO_MCP` is given with another group; a name is not in `ROLES`; `agent_policy` has no `x-agent-policy` key. So a wrong line fails when the module's `connect_*` function runs, which every test that builds the app does.
- `route_roles` returns `None` for a route that declares nothing. That is different from the empty set of `NO_MCP`. The guard treats both as "in no role"; the build test fails only for `None`.
- The two keys share `openapi_extra` as two entries of one dict. `x-agent-policy` keeps its meaning and its value. `dump_annotations` reads `x-agent-policy` only (`LS/utils/agent_checks/dump_annotations.py:52`), so no file under `annotations/` changes.
- The new key appears in `/openapi.json`. It does not appear in `app/web_ui/src/lib/api_schema.d.ts` or in the skill's API reference: neither holds an `x-` key today (verified by search for `x-agent-policy`).

### 2.2 A route line, before and after

`LS/run_api.py:454-459`, before:

```
    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}",
        summary="Get Run",
        tags=["Runs"],
        openapi_extra=ALLOW_AGENT,
    )
```

After (only the last argument changes; `ruff format` may wrap it):

```
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN, eval_data=EvalData.ITEM),
```

`SS/jobs/api.py:201-206`, before:

```
    @app.get(
        "/api/jobs/events",
        summary="Stream Job Events",
        tags=["Jobs"],
        openapi_extra=with_mcp_deny(ALLOW_AGENT),
    )
```

After:

```
        openapi_extra=roles(ALLOW_AGENT, NO_MCP),
```

The two module constants of `SS/jobs/api.py:38-44` keep their names and become `roles(agent_policy_require_approval(...), <groups>)`; where two routes with one constant need different groups, the constant holds the agent policy only and each route line calls `roles(...)`.

### 2.3 What happens to the MCP block list

Today's block list is the key `x-mcp-policy`. Only the MCP tool and the API reference generator read it; no REST code does. All of it goes.

| Item | Where today | Becomes |
|---|---|---|
| `MCP_POLICY_KEY`, `DENY_MCP` | `LS/utils/agent_checks/policy.py:46-49` | Removed |
| `with_mcp_deny` | `policy.py:52-55`; 30 route lines | Removed. Each route line becomes `roles(<agent policy>, NO_MCP)` |
| `is_mcp_denied` | `policy.py:58-61` | Removed. Readers call `route_roles(...)` |
| The exports | `LS/utils/agent_checks/__init__.py:4-9`, `:19-26` | The four names go; `roles`, `route_roles`, `route_eval_data`, `EvalData`, `ROLES_KEY` and the groups come |
| `RouteEntry.mcp_blocked` | `MCP/api_tool/route_index.py:24`, `:50`; import `:16` | Removed. The index keeps `path`, `methods`, `regex` |
| `ConnectionPolicy.check`, `ApiCall`, `PolicyDecision`, `ALLOWED`, `OPEN_SCOPE` | `MCP/api_tool/policy.py:19-51` | Removed. `scope_for_request` stays (section 8) |
| `messages.blocked_endpoint` | `MCP/api_tool/messages.py:24-29` | Removed. The guard's text is in `LS/access/messages.py` |
| The policy check of the pipeline | `MCP/api_tool/pipeline.py:114-128` | Removed. The scope is still read at `:114`, for the header and the folder |
| `_is_blocked`, `drop_blocked` | `MCP/skill_checks/api_reference.py:68-99`, call at `:239` | Renamed `drop_not_in_chat`. It removes an operation whose `x-kiln-roles` does not hold the default MCP role. The check of methods (`:89-98`) stays |
| The README section "MCP policy" | `LS/utils/agent_checks/README.md:13-24` | Replaced by a section "Roles" that points to `app/mcp/README.md` |
| The conventions line | `.agents/skills/kiln-conventions/references/server_desktop.md:7` | New text (section 13) |

The tests that read these names:

| Test | Where today | Becomes |
|---|---|---|
| `TestMcpPolicy` cases | `LS/utils/agent_checks/test_policy.py:122-149` | Removed. New `test_roles.py` beside it (section 12) |
| `test_the_mcp_policy_key_does_not_change_the_annotations` | `LS/utils/agent_checks/test_dump_annotations.py:288-300` | Same test with the key `x-kiln-roles` |
| The whole file | `SS/test_mcp_block_list.py` | Replaced by `SS/test_route_roles.py`. `EXPECTED_MCP_BLOCKED` (`:14-50`) becomes `EXPECTED_NO_MCP`, with one more row. `EXPECTED_MCP_ALLOWED` (`:54-70`) becomes rows of the expected `chat` checks. The rule for git sync routes (`:107-121`) stays |
| `operations_for_agents`, `test_blocked_routes_are_not_checked` | `SS/test_route_descriptions.py:4`, `:22-30`, `:58-68` | Keeps an operation whose `x-kiln-roles` holds the default MCP role |
| `test_each_route_is_open_to_agents_and_not_mcp_blocked` | `SS/test_model_info_api.py:7`, `:191-194` | Asserts the declared roles of the three routes |
| `test_committed_docs_match_the_block_list`, `test_no_skill_file_names_a_blocked_endpoint`, `test_the_blocked_endpoint_matcher` | `app/desktop/test_skill_api_reference.py:24`, `:44-62`, `:76-139` | Same checks, split by "in `chat`" and "not in `chat`" |
| The whole file | `MCP/api_tool/test_policy.py` | Rewritten for `scope_for_request` (section 8) |
| The three block cases | `MCP/api_tool/test_route_index.py:6`, `:43-69` | Removed with the field |
| `test_a_blocked_endpoint_is_never_called`, `test_the_other_route_of_a_blocked_pair_is_called` | `MCP/api_tool/test_pipeline.py:165-177` | One test: a route that is out of the role answers the guard's 403 as data, and its handler does not run |
| `drop_blocked` cases | `MCP/skill_checks/test_api_reference.py:14`, `:28`, `:61-94`, `:258-310` | Same cases with `drop_not_in_chat` and the new key |
| The test API app | `MCP/conftest.py:12`, `:60-118` | Its routes use `roles(...)`, and it is built with the guard |
| The `blocked` result | `SS/test_kiln_mcp_mount.py:191-193`, `:215-217` | The result is data with `status_code` 403 and the guard's text |

## 3. The route map

### 3.1 The rules that decide a route's roles

1. **`NO_MCP`**: a route that no agent may call over MCP. These are the 30 routes of today's block list (section 3.4) and the new `GET /api/mcp/info`.
2. **`CHAT`**: every other route. So `chat` and `open` have every route that MCP allows today. Most routes have `CHAT` alone.
3. **A tuner group is added** only when an HT agent needs the route for its job (section 3.3). A new route is never in a tuner role until its author puts it there.
4. **No tuner role has** a route that deletes; a route that edits the task, an eval, a judge, an eval input or a dataset item; or the plain run route `POST BASE/run`, which takes free input text. The build role has three writes that change an existing record of the harness (W2, W5 and W7 in section 3.3). The update of a memory record, `PATCH PROJ/memories/{memory_id}` (W10), is a fourth write that changes an existing record. It is in the build role and in the plan role, and the unwritable memory tags limit it (section 7).
5. **Every role's routes are also in `chat`.** The API reference holds an endpoint doc only for a route in `chat`, and a tuner agent reads the same docs. A test checks this.

### 3.2 Operations by source file

Counted from the built desktop app (the 272 operations of today). `chat only` means `CHAT` with no tuner group. The other columns say which tuner group a route has beside `CHAT`.

| File | Ops | `NO_MCP` | chat only | `TUNER_ALL` | `TUNER_TRAIN` | build + plan | `TUNER_BUILD` | `TUNER_VAL` |
|---|---|---|---|---|---|---|---|---|
| `LS/document_api.py` | 41 | 2 | 35 | | | 4 | | |
| `LS/run_api.py` | 12 | | 11 | | | 1 | | |
| `LS/task_api.py` | 7 | | 6 | 1 | | | | |
| `LS/memory_api.py` | 6 | | 1 | 3 | | 2 | | |
| `LS/spec_api.py` | 6 | | 4 | | 2 | | | |
| `LS/project_api.py` | 5 | | 5 | | | | | |
| `LS/prompt_api.py` | 5 | | 3 | | 1 | | 1 | |
| `LS/feedback_api.py` | 3 | | 3 | | | | | |
| `LS/statistics_api.py` | 1 | | | | | | | 1 |
| `LS/server.py` (`/ping`) | 1 | | | 1 | | | | |
| `SS/eval_api.py` | 34 | 1 | 20 | 3 | 4 | | 2 | 4 |
| `SS/provider_api.py` | 18 | 5 | 13 | | | | | |
| `SS/tool_api.py` | 17 | | 14 | | 2 | 1 | | |
| `SS/data_gen_api.py` | 15 | | 15 | | | | | |
| `GS/git_sync_api.py` | 15 | 14 | 1 | | | | | |
| `SS/jobs/api.py` | 13 | 1 | 8 | | | | 4 | |
| `SS/copilot_api.py` | 10 | | 10 | | | | | |
| `SS/finetune_api.py` | 10 | | 10 | | | | | |
| `SS/code_tool_api.py` | 7 | | 2 | | 1 | 1 | 3 | |
| `SS/eval_builder_api.py` | 7 | | 7 | | | | | |
| `SS/chat/routes.py` | 6 | 2 | 4 | | | | | |
| `SS/openenv_server_api.py` | 6 | | 4 | | 2 | | | |
| `SS/settings_api.py` | 6 | 3 | 3 | | | | | |
| `SS/skill_api.py` | 6 | 1 | 1 | | 2 | 1 | 1 | |
| `SS/run_config_api.py` | 4 | | 4 | | | | | |
| `SS/model_info_api.py` | 3 | | | | | 3 | | |
| `SS/multiturn_sdg_api.py` | 2 | | 2 | | | | | |
| `SS/repair_api.py` | 2 | | 2 | | | | | |
| `SS/agent_api.py` | 1 | | 1 | | | | | |
| `SS/batch_plan_api.py` | 1 | | 1 | | | | | |
| `SS/import_api.py` | 1 | 1 | | | | | | |
| `SS/prompt_api.py` | 1 | | | | 1 | | | |
| **Total** | **272** | **30** | **190** | **8** | **15** | **13** | **11** | **5** |

Phase 2 adds seven operations, and this phase adds one. After both, the app has 280 operations: 31 `NO_MCP` and 249 in `chat`.

| Role | Routes that exist today | Routes of phase 2 | Total | Of which writes |
|---|---|---|---|---|
| `tuner_build` | 47 | 4 | 51 | 11 |
| `tuner_plan` | 36 | 1 | 37 | 2 |
| `tuner_review` | 23 | 1 | 24 | 0 |
| `tuner_val` | 13 | 1 | 14 | 0 |

Of the seven operations of phase 2, five are in a tuner role (rows 24, 25, 26, 48 and W8 of section 3.3). The smell check and the detectability read are `CHAT` only.

### 3.3 The routes of the tuner roles

The lists come from the gateway's lists of today (`ROLE_OPS` of HT's `gateway/ops.py`), with the rules of section 3.1. Each line number was checked against the built app. A cell names the HT roles that need the route: Bu builder, Pr probe, Pl planner, An analyst, Br baseline review, De describe eval, Pm promote, Rw report writer. `–` means the route is not in the role. `R` is a read: a `GET`, or a `POST` that changes nothing. `W` is a write. A file with "phase 2" and no line is a route of phase 2: its path and its file are those of [kiln_apis.md](kiln_apis.md), and it has no line yet. The table has no row 38 and no row 39: the two numbers are not used.

| # | Method and path | Kiln file:line | R/W | build | plan | review | val | Mark |
|---|---|---|---|---|---|---|---|---|
| 1 | `GET /ping` | `LS/server.py:149` | R | all | all | all | all | |
| 2 | `GET BASE` | `LS/task_api.py:224` | R | Bu Pr | Pl An | Br De | Pm Rw | |
| 3 | `GET BASE/run_configs` | `SS/eval_api.py:2100` | R | Bu Pr | Pl An | Br | Pm Rw | |
| 4 | `GET BASE/evals` | `SS/eval_api.py:2213` | R | Bu | Pl An | Br De | Pm Rw | |
| 5 | `GET BASE/evals/{eval_id}` | `SS/eval_api.py:2119` | R | Bu Pr | Pl An | Br De | Pm | |
| 6 | `GET PROJ/memories` | `LS/memory_api.py:104` | R | Bu Pr | Pl An | Br | Pm Rw | `MEMORY` |
| 7 | `GET PROJ/memories/by_ids` | `LS/memory_api.py:168` | R | Bu Pr | Pl An | Br | Pm Rw | `MEMORY` |
| 8 | `GET PROJ/memories/summary` | `LS/memory_api.py:148` | R | Bu Pr | Pl An | Br | Pm Rw | `MEMORY` |
| 9 | `GET BASE/prompts` | `LS/prompt_api.py:258` | R | Bu Pr | Pl An | Br | – | |
| 10 | `GET BASE/gen_prompt/{prompt_id}` | `SS/prompt_api.py:18` | R | Bu Pr | Pl An | Br | – | |
| 11 | `GET BASE/evals/{eval_id}/eval_config/{eval_config_id}` | `SS/eval_api.py:2497` | R | Bu | Pl An | Br De | – | |
| 12 | `GET BASE/specs` | `LS/spec_api.py:198` | R | Bu | Pl An | Br De | – | |
| 13 | `GET BASE/specs/{spec_id}` | `LS/spec_api.py:217` | R | Bu | Pl An | Br De | – | |
| 14 | `GET PROJ/code_tools/{code_tool_id}` | `SS/code_tool_api.py:364` | R | Bu Pr | Pl An | Br | – | |
| 15 | `GET PROJ/skills/{skill_id}` | `SS/skill_api.py:112` | R | Bu Pr | Pl An | Br | – | |
| 16 | `GET PROJ/skills/{skill_id}/content` | `SS/skill_api.py:129` | R | Bu Pr | Pl An | Br | – | |
| 17 | `GET PROJ/available_tools` | `SS/tool_api.py:293` | R | Bu Pr | Pl An | Br | – | |
| 18 | `GET PROJ/openenv_servers` | `SS/openenv_server_api.py:142` | R | Bu Pr | Pl An | Br | – | |
| 19 | `GET PROJ/openenv_servers/{openenv_server_id}/tools` | `SS/openenv_server_api.py:253` | R | Bu Pr | Pl An | Br | – | |
| 20 | `GET BASE/tools/{tool_id}/definition` | `SS/tool_api.py:1041` | R | Bu Pr | Pl An | Br | – | |
| 21 | `GET BASE/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/results` | `SS/eval_api.py:3076` | R | Bu Pr | Pl An | Br | – | `ROWS` |
| 22 | `GET BASE/eval_inputs` | `SS/eval_api.py:2273` | R | Bu Pr | Pl An | Br | – | `ITEMS` |
| 23 | `GET BASE/eval_inputs/{eval_input_id}` | `SS/eval_api.py:2320` | R | Bu Pr | Pl An | Br | – | `ITEM` |
| 24 | `GET PROJ/skills/{skill_id}/files` | `SS/skill_api.py`, phase 2 | R | Bu | – | – | – | |
| 25 | `GET PROJ/skills/{skill_id}/files/{path}` | `SS/skill_api.py`, phase 2 | R | Bu | – | – | – | |
| 26 | `GET BASE/runs/{run_id}/trace_text` | `LS/run_api.py`, phase 2 | R | Bu Pr | Pl An | Br | – | `ITEM` |
| 27 | `GET PROJ/code_tools` | `SS/code_tool_api.py:347` | R | Bu Pr | Pl An | – | – | |
| 28 | `GET PROJ/skills` | `SS/skill_api.py:100` | R | Bu Pr | Pl An | – | – | |
| 29 | `GET PROJ/rag_configs` | `LS/document_api.py:2296` | R | Bu Pr | Pl An | – | – | |
| 30 | `GET PROJ/rag_configs/{rag_config_id}` | `LS/document_api.py:2378` | R | Bu Pr | Pl An | – | – | |
| 31 | `POST PROJ/rag_configs/{rag_config_id}/search` | `LS/document_api.py:2530` | R | Bu Pr | Pl An | – | – | |
| 32 | `GET PROJ/documents` | `LS/document_api.py:1107` | R | Bu Pr | Pl An | – | – | |
| 33 | `GET PROJ/tool_servers/{tool_server_id}/config` | `SS/tool_api.py:677` | R | Bu Pr | Pl An | – | – | |
| 34 | `GET BASE/runs/{run_id}` | `LS/run_api.py:454` | R | Bu Pr | An | – | – | `ITEM` |
| 35 | `GET /api/model_info/models` | `SS/model_info_api.py:35` | R | Bu Pr | Pl | – | – | |
| 36 | `GET /api/model_info/model_details` | `SS/model_info_api.py:165` | R | Bu Pr | Pl | – | – | |
| 37 | `GET /api/model_info/providers` | `SS/model_info_api.py:202` | R | Bu Pr | Pl | – | – | |
| 40 | `POST /api/jobs/wait` | `SS/jobs/api.py:260` | R | Bu Pr | – | – | – | |
| 41 | `GET /api/jobs/{id}` | `SS/jobs/api.py:411` | R | Bu Pr | – | – | – | |
| 42 | `GET /api/jobs/{id}/errors` | `SS/jobs/api.py:476` | R | Bu Pr | – | – | – | |
| 43 | `POST /api/statistics` | `LS/statistics_api.py:471` | R | – | – | – | Pm | |
| 44 | `GET BASE/evals/{eval_id}/eval_config/{eval_config_id}/score_summary` | `SS/eval_api.py:3227` | R | – | – | – | Pm Rw | `NUMBERS` |
| 45 | `GET BASE/eval_results_summary` | `SS/eval_api.py:3262` | R | – | – | – | Pm Rw | `NUMBERS` |
| 46 | `GET BASE/run_configs/{run_config_id}/eval_scores` | `SS/eval_api.py:3507` | R | – | – | – | Pm Rw | `NUMBERS` |
| 47 | `GET BASE/run_configs/eval_scores` | `SS/eval_api.py:3535` | R | – | – | – | Pm Rw | `NUMBERS` |
| 48 | `GET BASE/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison` | `SS/eval_api.py`, phase 2 | R | – | – | – | Pm Rw | `NUMBERS` |
| W1 | `POST BASE/run_configs` | `SS/eval_api.py:2520` | W | Bu Pr | – | – | – | |
| W2 | `PATCH BASE/run_configs/{run_config_id}` (rename) | `SS/eval_api.py:2609` | W | Bu | – | – | – | |
| W3 | `POST BASE/prompts` | `LS/prompt_api.py:221` | W | Bu | – | – | – | |
| W4 | `POST PROJ/code_tools` | `SS/code_tool_api.py:230` | W | Bu Pr | – | – | – | |
| W5 | `POST PROJ/code_tools/{code_tool_id}/archive` | `SS/code_tool_api.py:417` | W | Bu | – | – | – | |
| W6 | `POST PROJ/test_code_tool` (runs code, stores nothing) | `SS/code_tool_api.py:283` | W | Bu Pr | – | – | – | |
| W7 | `PATCH PROJ/skills/{skill_id}` (archive) | `SS/skill_api.py:185` | W | Bu | – | – | – | |
| W8 | `POST PROJ/skills/from_folder` | `SS/skill_api.py`, phase 2 | W | Bu Pr | – | – | – | |
| W9 | `POST PROJ/memories` | `LS/memory_api.py:82` | W | Bu Pr | Pl An | – | – | `MEMORY` |
| W10 | `PATCH PROJ/memories/{memory_id}` | `LS/memory_api.py:181` | W | Bu | Pl An | – | – | `MEMORY` |
| W11 | `POST /api/jobs/evals/run` | `SS/jobs/api.py:284` | W | Bu Pr | – | – | – | none (section 10) |

So the groups are: rows 1 to 8 `TUNER_ALL`; rows 9 to 23 and row 26 `TUNER_TRAIN`; rows 27 to 37, W9 and W10 `TUNER_BUILD, TUNER_PLAN`; rows 24, 25 and 40 to 42, and W1 to W8 and W11, `TUNER_BUILD`; rows 43 to 48 `TUNER_VAL`. Each line also has `CHAT`.

The counts of section 3.2 follow from the table. `tuner_build` has rows 1 to 37, 40 to 42 and W1 to W11: 51 routes. `tuner_plan` has rows 1 to 23, 26 to 37, W9 and W10: 37 routes. `tuner_review` has rows 1 to 23 and 26: 24 routes. `tuner_val` has rows 1 to 8 and 43 to 48: 14 routes.

Notes:

- **Row 1.** HT's start-up check runs one session that only calls `/ping`. The route is in all four roles so that the session can use any role URL.
- **Row 5 and row 21 for the probe.** The probe reads them today only inside the gateway's run tool. In the union it can call them directly.
- **Rows 22 and 23.** The gateway reads train items from disk. These two routes take its place. The list has a filter by tag, not by split (`SS/eval_api.py:2288-2293`), so the agent reads the eval first and passes the filter of its train split.
- **Rows 22 and 23 for the review role (decided).** The two eval-input reads return an item's expected output with its input. HT's baseline review has the item list and not the expected output today. The `tuner_review` role has both reads, and nothing is blocked: the expected output of a train item is train data, so the owner's rule gives no reason for a rule inside the route. A read of a val or test item is refused for this role, as for every tuner role (6.1). The guidance is one sentence in the reviewer's prompt: "Do not use expected outputs. Judge the design, not whether an answer is right." [ht_on_kiln_mcp.md](ht_on_kiln_mcp.md) (4.2) owns that prompt.
- **Rows 24 and 25 are in the build role only.** Only the builder reads a skill's reference files today, and `ht_on_kiln_mcp.md` keeps that (3.4). The planner, the analyst and the baseline review read `SKILL.md` only (row 16). So by rule 3 of section 3.1 the two routes are not in the plan role and not in the review role.
- **Row 34 is not in the review role.** HT's baseline review has no read of one task run, on purpose. It gets the trace as text (row 26).
- **The smell check and the detectability read are in no tuner role.** `GET BASE/run_configs/{run_config_id}/smell_check` (`SS/smell_check_api.py`, phase 2) and `GET BASE/run_configs/{run_config_id}/eval_detectability` (`SS/eval_api.py`, phase 2) are `CHAT` only. HT's loop code puts the smell detections and the detectability rows in the agents' input, today and after phase 4 (`ht_on_kiln_mcp.md`, 3.4 and section 7). No HT agent is told to call the two routes, so rule 3 of section 3.1 keeps them out of the tuner roles.
- **Row 41** is new for HT: the gateway reads the job record from the answer of the wait. An agent needs it after a wait that timed out.
- **Row 43** is in the val role only, as the gateway's statistics tool is today.
- **Rows 44 to 48.** The four summary routes and the paired comparison are in `tuner_val` because the functional spec (5.2 and 6.2) says that the val readers may read val by numbers. HT's role files, which are ported as written, do not name them, because the val tables are in the agents' input.
- **W2 and W7** do a little more than their names say. `PATCH BASE/run_configs/{run_config_id}` also sets `starred` and the prompt's name (`SS/eval_api.py:583-592`). `PATCH PROJ/skills/{skill_id}` also sets the skill's name (`SS/skill_api.py:203-217`). Neither changes what a run config or a skill does.
- **W11 (decided).** The build role has the eval job route with no rule on `judge` and no rule on `split`. Section 10 gives the reason.
- **Routes that the gateway calls today and that are in no tuner role:** `POST BASE/run` (`LS/run_api.py:754`), the plain run route; `POST PROJ/add_code_trust` (`SS/eval_api.py:3563`), which is `NO_MCP`; `GET /api/available_models` (`SS/provider_api.py:420`), which the model info routes replace; and the seven routes of the removed eval-building role (`LS/spec_api.py:138`; `SS/eval_api.py:2030`, `:2158`, `:2654`, `:2981`, `:2811`; `LS/run_api.py:609`).

### 3.4 The routes that are `NO_MCP`

The 30 routes of today's block list, and the new route of section 9. The agent policy of each does not change.

| Route | File:line | Agent policy |
|---|---|---|
| `POST /api/git_sync/test_access` | `GS/git_sync_api.py:449` | deny |
| `POST /api/git_sync/list_branches` | `GS/git_sync_api.py:471` | deny |
| `POST /api/git_sync/clone` | `GS/git_sync_api.py:495` | deny |
| `POST /api/git_sync/test_write_access` | `GS/git_sync_api.py:530` | deny |
| `POST /api/git_sync/scan_projects` | `GS/git_sync_api.py:555` | deny |
| `POST /api/git_sync/rename_clone` | `GS/git_sync_api.py:573` | deny |
| `POST /api/git_sync/save_config` | `GS/git_sync_api.py:617` | deny |
| `GET /api/git_sync/config/{project_id}` | `GS/git_sync_api.py:677` | deny |
| `PATCH /api/git_sync/config/{project_id}` | `GS/git_sync_api.py:708` | deny |
| `DELETE /api/git_sync/config/{project_id}` | `GS/git_sync_api.py:923` | deny |
| `POST /api/git_sync/oauth/start` | `GS/git_sync_api.py:765` | deny |
| `GET /api/git_sync/oauth/callback` | `GS/git_sync_api.py:799` | deny |
| `GET /api/git_sync/oauth/authorize` | `GS/git_sync_api.py:862` | deny |
| `GET /api/git_sync/oauth/status/{state}` | `GS/git_sync_api.py:872` | deny |
| `POST /api/chat` | `SS/chat/routes.py:297` | deny |
| `POST /api/chat/execute-tools` | `SS/chat/routes.py:133` | deny |
| `POST PROJ/add_code_trust` | `SS/eval_api.py:3563` | deny |
| `GET /api/select_kiln_file` | `SS/import_api.py:16` | deny |
| `GET /api/jobs/events` | `SS/jobs/api.py:201` | allow |
| `POST /api/provider/openai_compatible` | `SS/provider_api.py:594` | deny |
| `DELETE /api/provider/openai_compatible` | `SS/provider_api.py:625` | deny |
| `POST /api/provider/connect_api_key` | `SS/provider_api.py:882` | deny |
| `POST /api/provider/disconnect_api_key` | `SS/provider_api.py:979` | deny |
| `POST /api/provider/create_kiln_copilot_api_key` | `SS/provider_api.py:1068` | deny |
| `POST /api/settings` | `SS/settings_api.py:29` | deny |
| `POST /api/open_logs` | `SS/settings_api.py:65` | approval |
| `POST /api/open_project_folder/{project_id}` | `SS/settings_api.py:83` | deny |
| `POST PROJ/skills/{skill_id}/open_enclosing_folder` | `SS/skill_api.py:219` | deny |
| `GET PROJ/documents/{document_id}/download` | `LS/document_api.py:1589` | deny |
| `POST PROJ/documents/{document_id}/open_enclosing_folder` | `LS/document_api.py:1658` | deny |
| `GET /api/mcp/info` | new (section 9) | deny |

A REST request with no role can call each of these, as today. A request that names any role gets a 403 from the guard.

### 3.5 The routes in `chat` that return eval data

These are the routes that need a rule. Each has a mark. Section 6 gives the call that each handler makes.

| Mark | Route | File:line | Also in tuner roles |
|---|---|---|---|
| `ROWS` | `GET BASE/evals/…/run_config/{run_config_id}/results` | `SS/eval_api.py:3076` | build, plan, review |
| `ITEM` | `GET BASE/evals/…/eval_run/{eval_run_id}/judge_trace` | `SS/eval_api.py:3130` | – |
| `ITEM` | `GET BASE/eval_inputs/{eval_input_id}` | `SS/eval_api.py:2320` | build, plan, review |
| `ITEM` | `PATCH BASE/eval_inputs/{eval_input_id}` | `SS/eval_api.py:2390` | – |
| `ITEM` | `GET BASE/runs/{run_id}` | `LS/run_api.py:454` | build, plan |
| `ITEM` | `GET BASE/runs/{run_id}/chain` | `LS/run_api.py:475` | – |
| `ITEM` | `PATCH BASE/runs/{run_id}` | `LS/run_api.py:848` | – |
| `ITEM` | `POST BASE/run` (when it names a parent run) | `LS/run_api.py:754` | – |
| `ITEM` | `GET BASE/runs/{run_id}/feedback` | `LS/feedback_api.py:34` | – |
| `ITEM` | `POST BASE/runs/{run_id}/feedback` | `LS/feedback_api.py:56` | – |
| `ITEM` | `POST BASE/runs/{run_id}/generate_repair` | `SS/repair_api.py:49` | – |
| `ITEM` | `POST BASE/runs/{run_id}/save_repair` | `SS/repair_api.py:160` | – |
| `ITEM` | `GET BASE/runs/{run_id}/trace_text` | `LS/run_api.py`, phase 2 | build, plan, review |
| `ITEMS` | `GET BASE/eval_inputs` | `SS/eval_api.py:2273` | build, plan, review |
| `EXCLUDE` | `GET BASE/runs` | `LS/run_api.py:573` | – |
| `EXCLUDE` | `GET BASE/runs_summaries` | `LS/run_api.py:653` | – |
| `BULK` | `GET /api/download_dataset_jsonl` | `SS/finetune_api.py:697` | – |
| `BULK` | `POST BASE/eval_builder/judge_traces` | `SS/eval_builder_api.py:1404` | – |
| `NUMBERS` | The four summary routes | `SS/eval_api.py:3227`, `:3262`, `:3507`, `:3535` | val |
| `NUMBERS` | `GET BASE/evals/…/eval_config/{eval_config_id}/run_comparison` | `SS/eval_api.py:2901` | – |
| `NUMBERS` | `GET BASE/evals/…/run_config/{run_config_id}/paired_comparison` | `SS/eval_api.py`, phase 2 | val |
| `NUMBERS` | `GET BASE/run_configs/{run_config_id}/eval_detectability` | `SS/eval_api.py`, phase 2 | – |
| `MEMORY` | The six memory routes | `LS/memory_api.py:82`, `:104`, `:148`, `:168`, `:181`, `:207` | section 3.3 |

Routes that read an eval store and get **no rule**, with the reason. The test of section 12 pins this list, so a change to it is seen in review.

| Route | File:line | Reason |
|---|---|---|
| `GET BASE/evals/{eval_id}/run_calibration`, `GET BASE/evals/{eval_id}/eval_configs_score_summary` | `SS/eval_api.py:3031`, `:3352` | They read the golden set (`eval.eval_configs_filter_id`), which is not a split (`SS/eval_api.py:3052-3058`, `:3378-3385`) |
| `GET BASE/evals/{eval_id}/progress` | `SS/eval_api.py:3163` | Sizes and counts. No score and no item |
| `POST /api/jobs/evals/run` | `SS/jobs/api.py:284` | The owner's decision: no rule on `split` and none on `judge`, for any role (section 10). A job on a withheld split is allowed: run, then give the user the link. The docstring says so (section 6.3) |
| The job reads | `SS/jobs/api.py:225`, `:260`, `:411`, `:426`, `:445` | Counts and ids. A task run that a job made is read through `GET BASE/runs/{run_id}` or `GET BASE/runs/{run_id}/trace_text`, which have the rule |
| `GET /api/jobs/{id}/errors` | `SS/jobs/api.py:476` | Not mitigated, by decision (functional spec 5.7) |
| The prompt generators | `SS/prompt_api.py:18`, `LS/prompt_api.py:357`, `SS/eval_api.py:2520` | The owner's decision. The cleanup project fixes the generators |
| `GET BASE/tags`, `GET BASE/agent_overview`, `GET BASE/dataset_splits`, `GET BASE/finetune_dataset_info` | `LS/run_api.py:1007`, `SS/agent_api.py:533`, `SS/finetune_api.py:295`, `:501` | Counts and ids. No content |
| Writes that take the item from the request | `SS/eval_api.py:2341`, `:2811`, `:2858`; `LS/run_api.py:609`, `:939` | The caller already has the data |
| `POST /api/statistics` | `LS/statistics_api.py:471` | The caller sends the scores |

## 4. The guard

`LS/access/guard.py`:

```
ROLE_HEADER = "X-Kiln-Role"

async def role_guard(request: Request) -> None
```

### 4.1 Where it is added

In `kiln_server.server.make_app`, on the `FastAPI(...)` call at `LS/server.py:140-147`: `dependencies=[Depends(role_guard)]`. The desktop app calls the same function (`app/desktop/desktop_server.py:166`) and adds its routers to the returned app, so one line covers the library app (87 operations) and the desktop app. An app-level dependency runs for a route that is added to the app later.

### 4.2 The steps

1. Read the header values with `request.headers.getlist(ROLE_HEADER)`. The guard declares no `Header(...)` parameter, because that would add a parameter to every operation of the published API.
2. No value: set `request.state.role = NO_ROLE` and return. The request then behaves as today.
3. More than one value, or a value that is not a key of `ROLES`: raise `HTTPException(400)`.
4. Read the matched route: `request.scope["route"]`. Read its declared roles with `route_roles(route.openapi_extra)`.
5. The role's name is not in the set, or the route declares nothing: raise `HTTPException(403)`.
6. Set `request.state.role` to the `Role` and return.

The guard **never** sets a context variable. A job that a request starts is made with `asyncio.create_task` (`SS/jobs/registry.py:296`), which copies the context variables of the request. A job that waited in the queue can be started from the context of another request (`SS/jobs/registry.py:449`, `:527`). A role in a context variable would make a job filter its own reads, and sometimes with the wrong role. `request.state` is part of one request's ASGI scope and is not copied.

The guard is `async`, so it does not use a worker thread. It does no input or output.

### 4.3 The error bodies

Both go through the `HTTPException` handler of `LS/custom_errors.py:140-146`, so the body is Kiln's normal `{"message": …}`.

| Case | Status | `message` |
|---|---|---|
| Unknown or repeated header value | 400 | `Unknown role "<value>" in the X-Kiln-Role header.` |
| Route not in the role | 403 | `The endpoint <METHOD> <path template> is not in the role "<name>" of this connection. Do not retry it and do not look for another way to call it. If a user needs this, they can do it in the Kiln app.` |

Neither text says how to get another role.

### 4.4 What the guard does not see

- **An unknown path** (404) and **a wrong method** (405). The router answers before any dependency runs. `call_kiln_api` already answers both itself, before it makes the HTTP call (`MCP/api_tool/pipeline.py:103-110`).
- **Routes that are not API routes:** the MCP routes (Starlette `Route` objects), `/openapi.json`, `/docs`, `/redoc`, and the web host's files (`Mount("")`). An app-level dependency does not run for them.
- **Body and query validation.** The guard's refusal comes before the route's own 422.

### 4.5 Order with the git sync middleware

`GitSyncMiddleware` is a middleware (`app/desktop/git_sync/middleware.py:132-239`). It runs before routing, so before the guard. This means:

- For a write that the guard refuses, on a project with automatic sync, the middleware has taken the write lock (`middleware.py:181`). The handler does not run, so nothing is written and nothing is committed. The lock is free again when the 403 returns.
- For a read that the guard refuses, the middleware has already run `ensure_fresh_for_read()` (`middleware.py:161`).
- A git sync error can answer before the guard does. The caller then sees the sync error, not the 403.

The cost is one lock or one freshness check for a call that is refused. No data is at risk. The guard is not made a middleware: an `HTTPException` raised in a middleware becomes a 500, and a middleware must find the route by a walk of all routes.

## 5. The shared helper

`LS/access/eval_access.py`. A handler gets it with a parameter `access: Annotated[EvalAccess, Depends(eval_access)]`. It is the only way a handler learns anything about the caller.

```
ItemRef = TaskRun | EvalInput | EvalRun | ItemKey

async def eval_access(request: Request) -> EvalAccess    # EvalAccess(getattr(request.state, "role", NO_ROLE))

class EvalAccess:
    def __init__(self, role: Role) -> None
    def require_rows(self, split: str) -> None
    def require_numbers(self, split: str) -> None
    def require_item(self, task: Task, item_key: ItemRef) -> None
    def require_items(self, task: Task, item_keys: Sequence[ItemRef]) -> None
    def require_excluded_splits(self, excluded: Collection[str] | None) -> None
    def require_no_withheld_items(self, what: str) -> None
    def hidden_memory_tags(self) -> frozenset[str]
    def require_visible_tags(self, tags: Iterable[str] | None) -> None
    def require_writable_tags(self, tags: Iterable[str] | None) -> None
```

- `eval_access` takes only the request, so it adds no parameter to any operation.
- `item_key` accepts an `ItemKey` or a loaded record. The helper finds the key of a record itself (section 5.3), so a handler passes what it loaded.
- The methods are those of the architecture (4.4). `require_excluded_splits` is the call for the two run lists: it answers "which splits must this caller exclude?" by a test of the splits that the request excludes (6.1). `require_no_withheld_items` is the call for the two `BULK` routes, which the architecture refuses "for a role that withholds any item data". `require_visible_tags` is the call for a memory list that asks for a hidden tag (section 7.2).
- `EvalAccess` raises `HTTPException(403)`. It is code of the HTTP layer, like `task_from_id`: a route handler calls it, and service code and job workers do not. The test of membership itself is in `withheld.py` and in the shared module that it calls (5.2). Neither knows anything of HTTP.
- An app that was built without the guard (a small test app) has no `request.state.role`. `eval_access` then uses `NO_ROLE`, so existing tests of single routers do not change.

### 5.1 The algorithm of each method

| Method | Algorithm |
|---|---|
| `require_rows(split)` | Raise when `split` is in the role's `withheld_item_splits` |
| `require_numbers(split)` | Raise when `split` is in the role's `withheld_number_splits` |
| `require_item(task, item_key)` | Return at once when the role withholds no item data. Else find the item (5.3) and test it (5.2). Raise when it is withheld. `task` is a loaded `Task`, or a function with no argument that loads it: a handler that has no task of its own passes the function, and the helper calls it only after the early return |
| `require_items(task, item_keys)` | The same test for each entry. Count the withheld ones. Raise once, with the count, when the count is not zero. Nothing is returned in part |
| `require_excluded_splits(excluded)` | Raise when a name of the role's `withheld_item_splits` is not in `excluded`. `None` is the value of a request with no `exclude_eval_sets`, and it names no split. The text names the parameter and the value to pass. The method loads no item and tests none: the handler leaves the runs out (6.1) |
| `require_no_withheld_items(what)` | Raise when the role's `withheld_item_splits` is not empty |
| `hidden_memory_tags()` | Return the role's `hidden_memory_tags` |
| `require_visible_tags(tags)` | Raise when a tag of `tags` is in the role's `hidden_memory_tags`. `None` and an empty list pass |
| `require_writable_tags(tags)` | Raise when a tag of `tags` is in the role's `unwritable_memory_tags`. `None` and an empty list pass. A handler calls it with the tags of the request. Before an update it also calls it with the tags of the stored record (section 7.2) |

For `NO_ROLE` and `open` the four sets are empty, so every method returns at once. No method tests a role's name.

### 5.2 "Is an item withheld?"

An item is withheld when it is in a withheld split of any eval of the task. Archived evals count.

**One copy of the membership test.** The test "is this item in one of these splits of an eval of the task?" is in the shared module `kiln_server/eval_measure/splits.py`. Phase 2 makes that module for the two run lists ([kiln_apis.md](kiln_apis.md), 12.2). `withheld.py` calls its functions and builds no filter of its own.

| Function of `eval_measure/splits.py` | From | What it does |
|---|---|---|
| `run_split_filters(evals, split_names) -> list[DatasetFilter]` | Phase 2 | The filters of the named splits that are splits of task runs. Each different `filter_id` is kept once. A split of eval inputs adds nothing |
| `run_in_splits(run, filters) -> bool` | Phase 2 | True when one of the filters returns true for the run |
| `eval_input_split_filters(evals, split_names) -> list[EvalInputFilter]` | This phase | The same for the named splits that are splits of eval inputs, with `eval_input_filter_from_id` (`libs/core/kiln_ai/datamodel/dataset_filters.py:250`). A split of task runs adds nothing |
| `eval_input_in_splits(eval_input, filters) -> bool` | This phase | True when one of the filters returns true for the eval input |

Phase 2 covers task runs only, because no run is in a split of eval inputs. This phase adds the two functions for eval inputs to the same module, with their tests in `eval_measure/test_splits.py`. The module still imports `kiln_ai.datamodel` only.

1. **The filters of the task, once for each request.** On the first item test, the helper loads `task.evals(readonly=True)`. `withheld.py` calls `run_split_filters` and `eval_input_split_filters` with those evals and the role's `withheld_item_splits`. Evals of one task often share a filter, and each function keeps a filter once.
2. **The test.** A task run is withheld when `run_in_splits` is true for it. An eval input is withheld when `eval_input_in_splits` is true for it. A filter is a test on one item, so no store is walked.
3. **Kept for the request.** The filters are kept on the `EvalAccess` object, by task id. FastAPI makes one `EvalAccess` for each request, so the cache lives for one request and has no other owner. No module holds state.

The split names come from the eval definitions only. The name of a tag is never read.

Two known limits:

- **The results route looks only at the split that the request names** (`require_rows`). An item that is train in one eval and held out in another is returned in the train rows of the first eval. This is accepted (functional spec 5.3). A direct read of that item is still refused.
- **A run in the middle of a multi-turn chain** (decided by the owner, 2026-11-29). `Task.runs()` gives only the last run of a chain to a split (`libs/core/kiln_ai/datamodel/task.py:214-258`). The helper tests a middle run with the filter on the run's own fields. A middle run that does not pass the filter is readable by id, also when the last run of its chain is withheld. To refuse it is a P2 in the [backlog](../backlog.md). No list returns a middle run, and the chain route of a withheld run is refused, so a caller does not learn such an id from the API.

### 5.3 The item key of each kind of record

| Record that the handler holds | Item key | The item that is tested |
|---|---|---|
| `EvalInput` | `("eval_input", id)` | The record itself |
| `TaskRun` with no `eval_source` (a dataset run) | `("task_run", id)` | The record itself |
| `TaskRun` with `eval_source` (a trace that an eval made) | `eval_item_key(run.eval_source)` (`libs/core/kiln_ai/datamodel/task_run.py:52-58`) | The source item, loaded by id |
| `EvalRun` (a score record) | `eval_run_item_key(eval_run)` (`eval_splits.py:187-199`) | The item, loaded by id |
| `Feedback` | That of its run | As for the run |
| An `ItemKey` | Itself | The item, loaded by id |

- A load by id is `TaskRun.from_id_and_parent_path` or `EvalInput.from_id_and_parent_path` on the task's path.
- **An item that cannot be loaded** (decided by the owner, 2026-11-29). The source item of a trace or of a score record can be gone, because a user deleted it. The read is allowed. A deleted item is in no split, as a dataset run that is in no split: every read by split leaves its score record out already, and only its run trace and its judge trace can still be read, by an id that the caller had before.
- **A dataset run that is in no split** is readable.

### 5.4 A legacy `EvalRun` with an inline trace

An old score record has no `scored_run_id`. It carries `input`, `output` and the trace in the record itself (`SS/eval_api.py:1470-1512`). Two routes return such a record:

- **The results route.** Its rule is `require_rows(split)` on the split of the request, so the inline fields of a withheld split never leave.
- **The judge trace route.** Its rule is `require_item` with the `EvalRun`. A legacy record has a `dataset_id`, so its key is `("task_run", dataset_id)`, and the helper loads and tests that dataset run.

No other route returns the inline fields. So a legacy record needs no code of its own.

### 5.5 Cost

| Call | Work for a role that withholds | Work for `NO_ROLE` and `open` |
|---|---|---|
| `require_rows`, `require_numbers`, `require_excluded_splits`, `require_no_withheld_items`, the three memory methods | A set test | A set test |
| `require_item` with a loaded `EvalInput` or dataset run | One load of the task's evals (a few files, cached by modification time), then one filter call for each different filter | None |
| `require_item` with a trace, a score record or a key | The same, and one load by id. A load by id reads the folder's file list and uses the id cache (`libs/core/kiln_ai/datamodel/basemodel.py:780-800`) | None |
| `require_items` with N items | One load of the evals, then N times the filter calls, in memory | None |

**The rule on cost** (decided by the owner, 2026-11-29): the raw API pays nothing. A check that needs extra work (a load of the task, of its evals or of an item, or a walk of a list) runs only for a role whose settings can withhold something on that call. For `NO_ROLE` and `open` no file is read and no list is walked for a check. A test pins this (section 12).

The loads are disk reads. A handler that already works in a thread (`to_thread_retrying_torn_read`) calls the helper inside that function. A handler that loads its record in `async def` today calls the helper beside that load; this follows the local pattern (conventions H24), and the pull request says so.

## 6. The handlers that change

### 6.1 The calls

Each handler gains the `access` parameter and one call. "Request" means the call needs only the request's values. "Loaded" means it needs a record that the handler has loaded; the call is after the load and before any write or return.

| Handler | Route and file:line | Call added | Needs | Text |
|---|---|---|---|---|
| `get_eval_run_results` | results, `SS/eval_api.py:3076` | `require_rows(split)`, before the loads at `:3107` | Request | T1 |
| `get_eval_run_judge_trace` | judge trace, `SS/eval_api.py:3130` | `require_item(load_task, eval_run)` after `:3157`. The handler has no task today, so it passes a function that loads it (5.1) | Loaded | T3 |
| `get_eval_input` | `SS/eval_api.py:2320` | `require_item(task, eval_input)` | Loaded | T3 |
| `update_eval_input` | `SS/eval_api.py:2390` | `require_item(task, eval_input)`, before the edit | Loaded | T3 |
| `get_eval_inputs` | `SS/eval_api.py:2273` | `require_items(task, eval_inputs)`, after the filter at `:2308-2316` | Loaded | T4 |
| `get_run` | `LS/run_api.py:454` | `require_item(task, run)`. The handler uses `task_and_run_from_id` (`:430`) | Loaded | T3 |
| `get_run_chain` | `LS/run_api.py:475` | `require_item(task, run)`, after the load of the named run | Loaded | T3 |
| `update_run` | `LS/run_api.py:848` | `require_item(task, run)`, before `update_run_util` (`:872`) | Loaded | T3 |
| `run_task` | `LS/run_api.py:754` | `require_item(task, parent_task_run)`, after `:802-821`, only when `parent_task_run_id` is set | Loaded | T3 |
| `get_runs` | `LS/run_api.py:573` | `require_excluded_splits(exclude_eval_sets)`, first line. The handler then leaves out the runs of the splits that the request names, with the code of phase 2 | Request | T8 |
| `get_runs_summary` | `LS/run_api.py:653` | The same | Request | T8 |
| `list_feedback`, `create_feedback` | `LS/feedback_api.py:34`, `:56` | `require_item(task, run)`. `_run_from_ids` (`:25-30`) returns the task as well | Loaded | T3 |
| `run_repair`, `post_repair_run` | `SS/repair_api.py:49`, `:160` | `require_item(task, run)`, after `task_and_run_from_id` | Loaded | T3 |
| The trace as text | `GET BASE/runs/{run_id}/trace_text`, `LS/run_api.py` (phase 2) | `require_item(load_task, run)`. The handler has no task, so it passes a function that loads it (5.1) | Loaded | T3 |
| `download_dataset_jsonl` | `SS/finetune_api.py:697` | `require_no_withheld_items("the dataset download")`, first line | Request | T5 |
| `judge_traces` | `SS/eval_builder_api.py:1404` | `require_no_withheld_items("the judge trace stream")`, before the response is built | Request | T5 |
| `get_eval_config_score_summary`, `get_eval_results_summary`, `get_run_config_eval_scores`, `get_all_run_configs_eval_scores` | `SS/eval_api.py:3227`, `:3262`, `:3507`, `:3535` | `require_numbers(split)`. With no `split` the value is `test`, the default of the parameter | Request | T2 |
| `run_eval_config` | run comparison, `SS/eval_api.py:2901` | `require_numbers("test")`, first line | Request | T2 |
| The paired comparison | `GET BASE/evals/…/run_config/{run_config_id}/paired_comparison`, `SS/eval_api.py` (phase 2) | `require_numbers(split)` | Request | T2 |
| The detectability read | `GET BASE/run_configs/{run_config_id}/eval_detectability`, `SS/eval_api.py` (phase 2) | `require_numbers("train")`. No role withholds train numbers; the call keeps the rule true for a role that does | Request | T2 |
| The memory handlers | section 7 | section 7 | | T6, T7 |

- **The two routes that stream** (`run_eval_config`, `judge_traces`) return a streaming response. The call is made before the response object is built, so the refusal is a normal 403 and not an event after a 200.
- **`delete_feedback`** (`LS/feedback_api.py:85`) returns nothing and gets no call.
- **`run_eval_job`** gets no call: no rule on `split` and none on `judge` (section 10).
- **The two run lists (decided).** Phase 2 adds an optional query parameter `exclude_eval_sets` to `GET BASE/runs` and `GET BASE/runs_summaries`; [kiln_apis.md](kiln_apis.md) owns it. With it, the runs that are in one of the named splits of any eval of the task are left out, and no count of them is returned. The rule of this phase is one call:
  - When the caller's role withholds item data, the request must name at least the role's withheld splits in `exclude_eval_sets`. It may name more.
  - If it does, the handler leaves those runs out and answers.
  - If it does not, the request is refused with a 403. The text T8 names the parameter and the value to pass, so that a caller finds it at once.
  - A caller with no role, or with the `open` role, is not affected. For it the parameter stays optional.
  - By the owner's rule, the block is only for an answer that would hold a run of a val or test split. Both lists return dataset runs only: `Task.runs()` leaves out the traces that an eval made (`libs/core/kiln_ai/datamodel/task.py:214-258`). So the runs of the named splits are every withheld record that a list can hold.
  - The functional spec (5.3) and the architecture (4.5) state the same rule.

### 6.2 The error texts

Each text but T8 has three parts: what was refused, why, and what to call in its place. It names the skill file with the rule. It does not say how to get another role. `LS/access/messages.py` builds each from the role's settings, not from its name.

| Id | Text |
|---|---|
| T1 | `Refused: the result rows of the <split> split. This connection does not read the items, rows or traces of a <split> split, so that the split stays a fair measure. In its place: <A>. The rule is in the Kiln skill: references/knowledge/train_val_test.md.` |
| T2 | `Refused: the scores of the <split> split. This connection does not read <split> numbers. In its place: <B>. The rule is in the Kiln skill: references/knowledge/train_val_test.md.` |
| T3 | `Refused: <kind> <id>. It is an item of a split that this connection does not read, or it was made from one. In its place: read an item of the train split, or read this split's result as numbers where your connection can. The rule is in the Kiln skill: references/knowledge/train_val_test.md.` |
| T4 | `Refused: this list. <n> of its <m> items are in a split that this connection does not read, so the list is not returned in part. In its place: <C>. The rule is in the Kiln skill: references/knowledge/train_val_test.md.` |
| T5 | `Refused: <what>. It copies many items at once, and this connection does not read the items of every split. In its place: read the rows of a split you can read with the results endpoint. The rule is in the Kiln skill: references/knowledge/train_val_test.md.` |
| T6 | `Refused: <what>. This connection cannot write the memory tag "<tag>", and cannot change a record that carries it. In its place: <D>. The rule is in the Kiln skill: references/knowledge/memory.md.` |
| T7 | `Refused: memory records with the tag "<tag>". This connection does not read them. In its place: list without this tag. The rule is in the Kiln skill: references/knowledge/memory.md.` |
| T8 | `You do not have access to the eval <sets>. Pass <value> to get the records you can access.` |

- `<A>`: when the role may read the split's numbers, `read this split's result as numbers: a summary endpoint with split=<split>, or the paired comparison`. Else `work on the train split (split=train)`.
- `<B>`: `read the numbers of a split you can read (<names>)`, with the split names that the role does not withhold. For the test split the text adds `Test results are withheld from agents. The user can see them in the Kiln app: give the user the link to the compare view.`
- `<C>`: `pass filter_id with the tag filter of a split you can read, for example the train split; the eval's splits give each filter`. T4 is the text of the eval-input list only.
- T6 is the text of an unwritable memory tag. It has two forms. For a tag in the request, `<what>` is `a memory write with the tag "<tag>"` and `<D>` is `save the record without this tag`. For a tag on the stored record, `<what>` is `the update of memory <id>` and `<D>` is `leave this record as it is`.
- T7 is the text of a hidden memory tag, for a list that asks for the tag.
- T8 is the owner's wording, and it is shorter than the other texts. `<sets>` and `<value>` come from the role's withheld item splits that the request did not name, in the order train, val, test. For one split: `You do not have access to the eval set 'test'. Pass exclude_eval_sets=test to get the records you can access.` For two, `<sets>` is `sets 'val' and 'test'` and `<value>` is the repeated key that the route takes (`kiln_apis.md`, 12.1): `exclude_eval_sets=val&exclude_eval_sets=test`. The text does not name a caller or a tool.
- **A route's description says what the route does** (the owner's rule, 2026-11-29). It does not describe a caller, a role or a client: such text cannot be kept true. So the description of `exclude_eval_sets` says only that it is a filter (`kiln_apis.md`, 12.1). What a caller may not read is said in the error text, and guidance for agents is in the skill.

### 6.3 The docstring of the eval job route

`run_eval_job` (`SS/jobs/api.py:292-323`) gains two sentences: "A caller that cannot read a split's results can still start a job on that split. The job runs, and the user can see the result of a test split in the Kiln app, in the compare view." The docstring is the route's description in the OpenAPI document, so `api_schema.d.ts` and the endpoint doc `post_api_jobs_evals_run.md` are generated again.

### 6.4 Writes that return or reveal an item

| Write | File:line | In a tuner role | For `chat` |
|---|---|---|---|
| `PATCH BASE/runs/{run_id}` | `LS/run_api.py:848` | No | `require_item` before the edit |
| `PATCH BASE/eval_inputs/{eval_input_id}` | `SS/eval_api.py:2390` | No | `require_item` before the edit |
| `POST BASE/runs/{run_id}/generate_repair`, `…/save_repair` | `SS/repair_api.py:49`, `:160` | No | `require_item` before the model call or the edit |
| `POST BASE/runs/{run_id}/feedback` | `LS/feedback_api.py:56` | No | `require_item` before the write |
| `POST BASE/run` with a parent run | `LS/run_api.py:754` | No | `require_item` on the parent, before the model call |
| `DELETE BASE/eval_inputs/{eval_input_id}` | `SS/eval_api.py:2440` | No | No rule. Its 409 text names what refers to the item, not the item's content |

### 6.5 Writes that change which items are held out

| Write | File:line | In a tuner role | For `chat` |
|---|---|---|---|
| `POST BASE/runs/edit_tags` | `LS/run_api.py:874` | No | No rule |
| `PATCH BASE/eval_inputs/{eval_input_id}` (its tags) | `SS/eval_api.py:2390` | No | Only the rule of 6.4 |
| `PATCH BASE/evals/{eval_id}` (its splits) | `SS/eval_api.py:2158` | No | No rule |
| `POST BASE/eval_inputs`, `POST BASE/runs` (a new item with a tag) | `SS/eval_api.py:2341`, `LS/run_api.py:609` | No | No rule |

These routes are simply out of the tuner roles, so a loop agent cannot change membership. The chat role has no limit on what it may write (functional spec 5.7): a chat client works with a user, across the whole API. A chat client that removes a tag or edits an eval's splits can make a held-out item readable. The roles prevent accidents; they are not a defence against a caller that works to get around them.

### 6.6 Routes that leave items out

The two run lists leave runs out, and only because the request asks for it: the caller names the splits in `exclude_eval_sets` (6.1). So nothing is dropped in silence. The answer gives no count of the runs that it leaves out. This is the owner's decision (functional spec 5.3 and 5.4).

No other route that returns eval items, rows or numbers leaves a withheld item out of its answer. Each one succeeds in full or fails.

The memory routes are the other place where a record is left out, and the answer does not count it. That is the rule itself, not an exception to it: a record with a hidden tag is hidden from the role (functional spec 5.3), so the role sees the store as if the record did not exist. Only the role's `hidden_memory_tags` leave a record out. An unwritable tag leaves nothing out: a record tagged `baseline` is in every answer. Section 7 gives the detail.

## 7. Memory

### 7.1 The store

`libs/core/kiln_ai/memory/memory_store.py` is public code of the SDK. Every change is additive: one new keyword with a default that keeps today's behaviour. The built-in memory tools (`libs/core/kiln_ai/tools/memory_tools.py:422`) do not pass it.

| Method | Line | Change |
|---|---|---|
| `list_memories` | `:219-262` | New keyword `exclude_tags: Collection[str] = ()`. A record that carries any of the tags is removed right after `_all()` (`:235`), before the other filters, the sort and the paging. So `matched`, `remaining`, `remaining_tag_counts` and the page are computed without it |
| `memory_summary` | `:294-323` | The same keyword, applied after `_all()` (`:295`). `total`, each scope's `count`, `newest`, `tags` and `untagged` do not count the record |
| `get_memories` | `:175-176` | The same keyword. An excluded record is left out, as an unknown id is |
| `update_memory`, `delete_memory` | `:178-207`, `:209-217` | The same keyword. An excluded record raises `MemoryNotFoundError`, as an unknown id does |

The store knows nothing of roles. It gets a set of tags. A handler passes the role's hidden tags as `exclude_tags`. The store has no change for the unwritable tags: that rule is in the handlers (7.2).

### 7.2 The routes

All in `LS/memory_api.py`. Each handler gains the `access` parameter. `exclude_tags=…` in the table is `exclude_tags=access.hidden_memory_tags()`.

| Handler | Line | Change |
|---|---|---|
| `save_memory` | `:82` | `access.require_writable_tags(body.tags)` before the store call: a create with an unwritable tag is refused (text T6) |
| `list_memories` | `:104` | `access.require_visible_tags(tags)` on the `tags` filter of the query: a request that asks for a hidden tag is refused with the reason (text T7), as the gateway does today. Then `exclude_tags=…` |
| `memory_summary` | `:148` | `exclude_tags=…` |
| `get_memories` | `:168` | `exclude_tags=…` |
| `update_memory` | `:181` | Three checks, before the store's update. (1) `access.require_writable_tags(body.tags)` when `tags` is in the body: an update that adds an unwritable tag is refused (T6). (2) The handler reads the stored record with `get_memories([memory_id], exclude_tags=…)`. An unknown id and a hidden record answer 404. (3) `access.require_writable_tags(record.tags)` with the tags of the stored record: a record that carries an unwritable tag is not updated (T6). Then the store's `update_memory`, with `exclude_tags=…` |
| `delete_memory` | `:207` | `exclude_tags=…`. The route is in `chat` and `open` only, which hide no tag; the keyword keeps the rule true for any role |

- The read of step (2) and the update run in one function, in the thread that the handler uses today.
- For a caller with no role, and for each role whose two memory sets are empty, the answer of each route is today's.
- A record tagged `baseline` is not excluded for any role. The list, the read by ids and the summary return it.

### 7.3 What this keeps and what it changes

- **Kept from the gateway:** a train-side role cannot read the `val` record and cannot ask for it by tag. It cannot write the tags `val` and `baseline`, and it cannot update the `baseline` record. It can read the `baseline` record, as today.
- **Guidance, not a rule:** the prompts of HT's train-side roles tell them not to read the `baseline` record ([ht_on_kiln_mcp.md](ht_on_kiln_mcp.md), 4.2), and the skill says the same (`MCP/skill/references/knowledge/memory.md:180`). Kiln does not check it.
- **Better than the gateway:** the gateway removes hidden rows after Kiln has made the page, so a page can be short and `matched` can count a hidden record. Here the counts and the pages are right.

### 7.4 The tests that pin pages and counts

In `libs/core/kiln_ai/memory/test_memory_store.py`, with a store of records where some carry a tag that the call excludes:

- A list with `limit` smaller than the number of visible records returns a full page of visible records. `matched` is the number of visible records. `remaining` plus the page length equals `matched`.
- `remaining_tag_counts` holds no excluded tag, and does not count a record that also carries an excluded tag.
- A page reached with `offset` holds the same records as the same page of a store that never had the excluded records.
- `memory_summary`: `total`, the scope `count`, `tags`, `untagged` and `newest` equal those of a store without the excluded records. A scope whose records are all excluded is not in the answer.
- `get_memories` leaves an excluded id out. `update_memory` and `delete_memory` raise `MemoryNotFoundError` for it, and the file is not changed.
- With the default (no `exclude_tags`), every existing test passes unchanged.

## 8. The MCP side

The MCP server stays one stateless server. It only names the role. The REST API enforces it.

| File | Change |
|---|---|
| `MCP/server.py` | New constant `MCP_ROLE_PATH = "/mcp/{role}"`, and a function `mcp_routes(server) -> list[Route]` that returns the two routes for one endpoint. `McpEndpoint.__call__` (`:46-51`) reads `scope["path_params"].get("role")`. A name that is not a key of `ROLES` is answered with a 404 and a JSON body, before the MCP library sees the request. This is where the 405 is answered today. `KilnMcpServer.run` (`:60-78`) also makes the folders (section 9) |
| `SS/kiln_mcp_mount.py` | `:24-26` appends the routes of `mcp_routes(server)`: `/mcp` and then `/mcp/{role}`, both with `include_in_schema=False`. It registers the info route first (section 9) |
| `MCP/api_tool/policy.py` | `ConnectionScope` becomes `ConnectionScope(role: str)`. `scope_for_request(request)` returns the role of the request's path: `request.path_params["role"]` when the path names one, else the name of `DEFAULT_MCP_ROLE`. A request of `None` gets the default too. `check` and its types go (section 2.3) |
| `MCP/api_tool/pipeline.py` | `:114` keeps the scope. `:130` becomes `KilnApiCallTool(deps.api_base_url, deps.transport, headers={ROLE_HEADER: scope.role})`. `:161-163` passes `scope.role` to `_shape_result`, which passes it to `tmp_files.save` (`:177`) |
| `MCP/api_tool/route_index.py`, `messages.py` | Section 2.3 |
| `MCP/api_tool/tmp_files.py` | Section 9 |
| `libs/core/kiln_ai/tools/built_in_tools/kiln_api_call_tool.py` | `__init__` (`:122-126`) gains `headers: Mapping[str, str] \| None = None`. `call` merges them at `:200`, and `Content-Type` stays `application/json` whatever they hold. Nothing else changes. The class is public code and the change is additive. The built-in task tool (`libs/core/kiln_ai/tools/tool_registry.py:98-104`) passes no headers, so a task that uses it sends no role |
| `MCP/skill_tool.py`, `MCP/texts.py` | No change. `kiln_skill` does not depend on the role |

Facts that the design rests on:

- One `FastMCP` server can serve both routes. Its tool sees `path_params == {}` for `/mcp` and `{"role": "open"}` for `/mcp/open` (run as an experiment for the fact study).
- `/mcp/chat` is a valid URL: `chat` is a key of `ROLES`. It behaves as `/mcp`.
- `/mcp/open/extra` and `/mcp/` match neither route. The web host answers them, as it answers every unknown path today.
- The tool has no argument for headers (`MCP/api_tool/tool.py:47-73`), so an agent cannot set or remove the role of its own call.
- A refusal by the guard comes back as data: `{"status_code":403,"body":{"message":…}}`. Today a blocked route is a tool error that never reaches the API. After, the call reaches the API and the guard refuses it before the handler runs.
- The Host and Origin checks of the MCP library do not look at the path (`MCP/addresses.py:39-62`), so they cover the new route as they cover `/mcp`.
- `GitSyncMiddleware` finds the same endpoint object for both routes, with its `_git_sync_no_write_lock` mark (`MCP/server.py:41`).

The tests that pin today's route order, and how they change:

| Test | Where | Change |
|---|---|---|
| `test_mcp_route_is_last_before_the_web_host` | `SS/test_kiln_mcp_mount.py:50-56` | The last three routes are `/mcp`, `/mcp/{role}` and the web host. Both MCP routes have the server's endpoint |
| `test_mcp_is_not_in_the_openapi_document` | `:59-60` | No change. It already tests every path that starts with `/mcp` |
| `test_git_sync_middleware_sees_the_no_write_lock_marker` | `:100-114` | Runs for `/mcp` and for `/mcp/open` |
| `test_connect_reads_no_config` | `:155-161` | No change: the last route's endpoint is still the server's |
| `host_app` | `MCP/conftest.py:43-56` | Uses `mcp_routes(server)`, so the test app cannot differ from the mount |
| `test_every_connection_is_open` | `MCP/api_tool/test_policy.py:57` | Replaced: the scope of `/mcp` is the default role; of `/mcp/<name>`, that name; of no request, the default |

## 9. Saved files and `GET /api/mcp/info`

### 9.1 The store

`MCP/api_tool/tmp_files.py`. The root is still `default_tmp_root()` (`:19-20`).

```
def role_tmp_folder(root: Path, role: str) -> Path                      # root / role; no disk access

class TmpFileStore:
    def save(self, text: str, is_json: bool, role: str) -> SavedFile    # writes into root / role
    def ensure_folders(self, roles: Iterable[str]) -> None              # the root and one sub-folder for each role
```

- **`save`** (`:43-56`) writes into the role's sub-folder. The file name, the mode `0o600` and the answer do not change: the tool's answer still gives the full path.
- **Each level is private.** `_ensure_root` (`:64-69`) and `_check_root` (`:71-79`) become one check that runs for the root and for the sub-folder: make with mode `0o700`, refuse a symlink, a file, or a folder of another user.
- **The role is never free text.** `save` gets the name of a `ConnectionScope`, which is a key of `ROLES` or the default. The endpoint has refused every other name before the tool runs.
- **The clean-up** (`_purge`, `:81-103`) removes the regular files directly in the root, as today, and the regular files directly in each sub-folder. The first part removes files that an older Kiln saved in the root. It does not follow a symlink, does not go deeper than one level, and never removes a folder.
- **The folders are made at start.** `KilnMcpServer.run` calls `purge_all` and then `ensure_folders(ROLES)`, in a thread, when the app's lifespan starts. So all six folders exist before any agent session starts. HT builds an agent CLI's file rules from the folders that exist at that moment. When a folder cannot be made, the server logs a warning and starts; a later save fails with the same error that a save gives today.
- **Six folders: one for each role, and none for "no role".** A REST request with no role saves no file: only the MCP tool saves, and every MCP connection has a role (functional spec 5.6).

### 9.2 The info route

New file `SS/mcp_info_api.py`, with `connect_mcp_info_api(app, *, tmp_root: Path)`. `connect_kiln_mcp_server` calls it before it builds the server, with the same `tmp_root` that the server gets. So the route is in the route index, and the two cannot name different folders.

`GET /api/mcp/info`, tag "Settings & Utilities", `openapi_extra=roles(DENY_AGENT, NO_MCP)`.

```
class McpRoleInfo(BaseModel):
    role: str                      # the role's name
    url_path: str                  # "/mcp/<role>"
    saved_files_folder: str        # as call_kiln_api writes it in body_path
    saved_files_folder_real: str   # the same folder with symlinks resolved

class McpInfo(BaseModel):
    default_role: str              # the role of a connection on default_url_path
    default_url_path: str          # "/mcp"
    roles: list[McpRoleInfo]       # one entry for each role of ROLES
```

- The route reads nothing from disk except the resolution of the real path. It works before any file is saved.
- `saved_files_folder` is `str(role_tmp_folder(tmp_root, name))`, the same function that `save` uses.
- `saved_files_folder_real` is there because the temp folder of macOS is behind a symlink (`/var` to `/private/var`), and a sandbox can need the real path.
- The route is in no role. HT's loop code calls it with no header at the start of a run. An agent cannot call it.
- The route adds one operation, so `api_schema.d.ts` and one file under `annotations/` are generated. It gets no endpoint doc, because it is not in `chat`.

### 9.3 Tests

- `MCP/api_tool/test_tmp_files.py`: a save for a role lands in that role's folder; two roles get two folders; the sub-folder and the file are private; a symlink in place of a sub-folder is refused; `purge_all` empties every sub-folder and the root and leaves the folders; `purge_expired` removes only old files in each; `ensure_folders` makes all folders and can run twice. `test_purge_all_removes_files_and_leaves_folders` (`:67`) changes: a file in a sub-folder is now removed.
- `MCP/api_tool/test_pipeline.py:304-335`: a saved result of a call on `/mcp/open` has a `body_path` under the `open` folder.
- `MCP/test_server.py:264`: at start, old files are removed and the six folders exist.
- `SS/test_kiln_mcp_mount.py:81-85`: after the lifespan starts, the test folder holds six empty folders and no file.
- `SS/test_mcp_info_api.py` (new): the answer has one entry for each role of `ROLES`; each folder is under the test's temp root and exists after start; `default_url_path` is `/mcp`; a request with any role header gets a 403.

## 10. The eval job route: no limit

**Decided by the owner.** No role has a limit on eval jobs. The build role has `POST /api/jobs/evals/run` (W11 of 3.3) with no rule on `judge` and no rule on `split`. The `chat` and `open` roles have the route in the same way.

- **The reason.** HT's role file tells the agent to run train items only, without a judge. If an agent does otherwise, the withheld data stays withheld, because it cannot read the traces or the numbers of a val or test job. So by the owner's rule there is nothing to block, and the limit is guidance.
- **What follows in the code.** A role has no setting for eval jobs. The helper has no method for them. `run_eval_job` (`SS/jobs/api.py:284`) gets no call and no refusal text.
- **What keeps the data withheld.** A task run that a job made from a val or test item is refused by `require_item` (5.3). The rows of a val or test split are refused by `require_rows`, and the numbers by `require_numbers` or by the route map: the build role has no summary route (3.3). The job reads return counts and ids (3.5).
- **What an agent can now do.** With the route, a builder or a probe can start a judged eval job, or a job on a val or test split. No HT role that stays can do that today. This is accepted.
- **The test** is in `SS/jobs/test_api.py` (section 12): a job that a request with a role starts runs a withheld split, and the read of its driven run is refused.

## 11. What users and the skill see

### 11.1 What a chat client sees

After this phase a client on `/mcp` has the role `chat`. It can no longer read the items, result rows or traces of a val or test split, or the numbers of a test split. It gets a 403 with the reason and the call to use. It can read val scores as numbers (the routes of phase 2), and it can start an eval job on any split.

- **Test scores (decided).** A chat client cannot read test scores, and that is intended. It can run a test eval and give the user the link to the compare view, but test results are withheld from agents, because agents are often used to optimise.
- **The two run lists** answer for a chat client when the request passes `exclude_eval_sets` with `val` and `test`. Without it, the 403 names the parameter and the value (6.1).
- **The dataset download** is refused. The user downloads the file in the app (11.2).

### 11.2 The skill text

The skill tree is `MCP/skill/`. Every change to it follows `.agents/skills/knowledge-maintenance/SKILL.md`. The text is the same for every role, because `kiln_skill` does not depend on the role. So it says "by default".

**The guidance on test scores (decided).** In the owner's words: a chat client can run a test eval and give the user the link to the compare view, but test results are withheld from agents, because agents are often used to optimise. Each new text below keeps close to this sentence.

**Sign-off.** A skill wording that changes a rule of the method gets the owner's sign-off (functional spec, section 2). The texts below change the rule "Never read test": an agent may start a test eval, and may not read its result. The owner has signed off this change in substance, with the sentence above.

Facts for every row of the table:

- The lines and the present texts are those of the skill tree today.
- Phase 2 changes some of the same lines first (`kiln_apis.md`, section 13.1): it gives the summary calls their `split` parameter and adds the paired comparison. The new texts are written on top of that change.
- No new text holds `split=test` or `"split": "test"`. The skill check `tree-test-split` refuses such a line (`MCP/skill_checks/tree_check.py:235`), so a new text names the test split in words.
- The compare view is `http://localhost:8757/specs/{project_id}/{task_id}/compare`, with the `models=` parameter that `references/knowledge/eval_scores.md:38` gives.
- Each changed file names `references/knowledge/train_val_test.md`, as the checks `tree-split-pointer` and `tree-test-split` ask.

| File | Lines today | Present text | New text |
|---|---|---|---|
| `references/knowledge/train_val_test.md` | `:18-19` | "Kiln does not enforce the rule. Every endpoint answers for the split you ask for, the test split included. You apply the rule." | "Kiln enforces a part of the rule on your connection. By default a connection cannot read the items, the result rows or the traces of a val or test split, and cannot read the results of a test split. Test results are withheld from agents, because agents are often used to optimise. A refused call answers 403, and the message says what to call in its place. You still apply the whole rule: Kiln does not check what you write into a change or a memory." |
| The same file | `:40-43` | "**Never read test.** Do not run the test split, read its results, or compare or keep a candidate on a test number. The test split is the user's own final check, after the work. A number that the tuning never optimized against stays a true measure." | "**Never read test.** Do not read the results of the test split, and do not compare or keep a candidate on a test number. When the user asks for it, you can run a test eval and give the user the link to the compare view. But test results are withheld from agents, because agents are often used to optimise. The test split is the user's own final check, after the work. A number that the tuning never optimized against stays a true measure." The words `**Never read test.**` stay: a test pins them (`MCP/skill_checks/test_shipped_skill.py:180-195`) |
| The same file | The table at `:52-64` | The eval job row (`:54`) gives `"split": "train"` or `"split": "val"`. The results row (`:55`) says "On val, read summary numbers only". The three summary rows (`:57-59`) say "Test, with no `split` argument". The run comparison row (`:60`) says "Runs and scores the test split". The page rows (`:62-64`) say "Test scores" | The rows say what a default connection gets. The eval job row adds: you can run a test eval, you cannot read its results, give the user the link to the compare view. The results call on a val or test split is refused. A summary call with no `split` reads the test split and is refused. The run comparison is refused. The page rows say that the user reads the test scores there, and that you cannot read them. Phase 2 has already put the `split` parameter and the paired comparison in this table |
| `SKILL.md` | `:71`, the one paragraph of the section "The Kiln API" (`:69`) | "If you have the `call_kiln_api` tool, read `references/knowledge/api_docs/calling_the_kiln_api.md` before your first call: the rules for every call. …" | The paragraph stays. One line is added after it: "By default your connection withholds some eval data: the items, rows and traces of val and test splits, and test results. You can run a test eval and give the user the link to the compare view, but test results are withheld from agents, because agents are often used to optimise. `references/knowledge/train_val_test.md` says what is refused and what to call in its place." |
| `references/knowledge/eval_scores.md` | `:10` | "Most score calls of this file read an eval's **test** split, and take no `split` argument. They answer "how did my evals go?": report their numbers to the user as test scores." | "The score calls of this file take a `split` query parameter: read train or val scores with it. With no `split` a call reads the test split, and by default your connection refuses it. For "how did my evals go?" on the test split, you can run a test eval and give the user the link to the compare view, but test results are withheld from agents, because agents are often used to optimise. Do not report a test score." The rest of the paragraph stays |
| The same file | The table at `:12-20` | The rows of `eval_results_summary`, `score_summary` and `eval_scores` say "test". The last row says "The Compare page and the spec pages", "test", "none; read train and val with the results call" | The three rows say: the `split` you give, train or val; the default is the test split, which a default connection refuses. The last row says: test scores, for the user; you cannot read them |
| The same file | `:38`, hard requirement 3 | "The page shows test scores: say so, so that the user does not take them as the result of an experiment." | The sentence stays. One sentence is added: "You cannot read these scores: the link is how the user sees them." |
| The same file | `:39`, hard requirement 4 | "cost comes from `mean_usage` on `GET /run_configs/{rcid}/eval_scores` (test split), or for the split you measure, from each row's `task_run_usage` in the results call" | "cost comes from `mean_usage` on `GET /run_configs/{rcid}/eval_scores` with `split` train or val, or from each row's `task_run_usage` in the results call on train" |
| The same file | `:78`, the three calls at `:88`, `:137` and `:148`, and `:93` | "The three approaches below read the test split (the table at the top)." Each of the three calls has no `split`. Step 3 of Approach 1 (`:93`) says "on its test split" | "The three approaches below read the split you name." Each call carries `query_params={"split": "val"}`, or `"train"`. Step 3 says "on the split you name" |
| `references/knowledge/project_status.md` | `:40`, the call at `:47-52`, and `:75` | "**Runs total** → pull from `runs_summaries` length (see below) when the user asks for a count", and the call `call_kiln_api("GET", "/api/projects/{project_id}/tasks/{task_id}/runs_summaries", jq_filter="length")` | The call passes the parameter: `call_kiln_api("GET", "/api/projects/{project_id}/tasks/{task_id}/runs_summaries", query_params={"exclude_eval_sets": ["val", "test"]}, jq_filter="length")`. One sentence is added: "The count leaves out the runs that are in a val or test split of an eval (`references/knowledge/train_val_test.md`). Say so with the count." The line "**Runs:** {count} total" (`:75`) says the same |
| The same file | `:21` and `:45` | "GET eval results summary (batch scores, test split: report them as test scores; `references/knowledge/train_val_test.md`)", and "call `eval_results_summary`", with no `split` | "GET eval results summary (batch scores of the split you name, train or val; test results are withheld from agents: `references/knowledge/train_val_test.md`)". The call of `:45` is made as `references/knowledge/eval_scores.md` says, with a `split`. For test scores the client gives the user the link to the compare view |
| `references/knowledge/fine_tuning.md` | `:220`, a row of the table "API Docs" | The row "GET download dataset JSONL (self-hosted training)", with the endpoint doc `references/knowledge/api_docs/get_api_download_dataset_jsonl.md` | The row says: by default your connection cannot call it, because it copies many items at once (`references/knowledge/train_val_test.md`). The user downloads the file in the app, at `http://localhost:8757/fine_tune/{project_id}/{task_id}/create_finetune`: a format under "Download Dataset" in the model list, then the step "Download JSONL" |
| The same file | `:97` | "**Self-hosted (Unsloth / Axolotl)** — export the dataset as JSONL and tune locally / on Colab." | The sentence stays. One sentence is added: the user downloads the JSONL in the app, with the same link |
| `references/knowledge/api_docs/calling_the_kiln_api.md` | `:13` | "**A non-2xx answer is data.** A result with a `status_code` of 400 or more is the API's own error. Read the body and act on it; it is not a failure of the tool." | The bullet stays. One bullet is added after it: "A 403 that names your connection's role, or that starts with `Refused:`, is final for the call as you sent it. Do not send it again unchanged, and do not look for another route to the same data. Do what the message says in its place." |
| `references/knowledge/api_docs/post_api_jobs_evals_run.md` | Generated | The docstring of today | Generated again from the new docstring (section 6.3) |

The table gives the texts for the files that the functional spec (5.8) names: `references/knowledge/train_val_test.md`, `SKILL.md`, `eval_scores.md`, `project_status.md` and `fine_tuning.md`. Without these changes a chat client gets a refused call when it follows the skill. The table also gives the new bullet of `calling_the_kiln_api.md` and the endpoint doc that is generated again.

This section also gives the texts for the further lines that a search found. A search of the tree for the calls that a default connection now refuses finds these lines also:

- `references/knowledge/benchmark_eval_inputs.md:71` says "`score_summary` and `eval_results_summary` read the test split, for a report of where the benchmark stands". It gets the new text of `eval_scores.md:10`.
- `references/knowledge/model_work.md:77` labels the score summary "(per run config; test split)". The label becomes "(per run config; the split you name)".
- `references/knowledge/api_docs/calling_the_kiln_api.md:9-10` uses the run list as its two example calls, with no `exclude_eval_sets`. The examples carry the parameter.
- `references/knowledge/create_task.md:39` and `:133`, and `references/knowledge/model_create_configs.md:42`, name the run list or its endpoint doc and show no call. They do not change: the endpoint doc describes the parameter, and the 403 names it.
- The files that send a client to `references/knowledge/eval_scores.md` for the scores do not change (`references/knowledge/specs_and_evals.md:106`, `references/client_guidance/chat/improve_task.md:72-73`).

`references/client_guidance/chat/running_an_experiment_from_chat.md` (`:241-248`, "Confirm on val") reads val by the summary numbers that `references/knowledge/train_val_test.md` lists. Phase 2 changes that list to the summary calls and the paired comparison (`kiln_apis.md`, section 13.1). In this phase the guide is read once against the rules, for the "done when" of the functional spec (5.8): a one-off experiment by the guide has no refused call.

### 11.3 The release note, and the Connect page

- **Release note line:** "Kiln's MCP server now withholds held-out eval data by default. An agent on `/mcp` cannot read the items, result rows or traces of val and test splits, or test scores. It can read val scores as numbers, and it can start eval jobs on every split. It can run a test eval and give the user the link to the compare view, where the user reads the test results. It gets a list of runs only when it passes `exclude_eval_sets` with `val` and `test`."
- **The Connect page does not change** (`app/web_ui/src/routes/(app)/settings/connect_agent/connect_agent.ts:7` keeps `MCP_PATH = "/mcp"`).
- **The opt-out URL** (`/mcp/open`) is not written in the skill or in any error text: an agent must not learn from Kiln how to get another role (functional spec 5.4).
- **Where the opt-out URL is written** (decided by the owner, 2026-11-29). It is written in `app/mcp/README.md` only, and not in `docs/agent_install.md`, because agents read that file.

## 12. Tests

All tests are offline. A REST test builds the real app (`kiln_server.server.make_app()` in `libs/server`, `app.desktop.desktop_server.make_app()` in `app/desktop`), so the guard is always present.

| File | New or changed | Cases |
|---|---|---|
| `LS/access/test_roles.py` | New | The six roles and `NO_ROLE` have the settings of the table in 1.1. `ROLES` cannot be changed. Each group holds only names of `ROLES`. `NO_MCP` is empty |
| `LS/utils/agent_checks/test_roles.py` | New | `roles(...)` keeps the agent policy and does not change its input; sorts the names; leaves `eval_data` out when there is none; raises for no group, for `NO_MCP` with another group, for an unknown name, for a missing agent policy. `route_roles` gives `None` for no declaration and the empty set for `NO_MCP` |
| `LS/access/test_guard.py` | New | With a fake request for each case: no header gives `NO_ROLE`; an unknown value, an empty value and two values give 400; a role in the route passes and is put on `request.state`; a role not in the route gives 403 with the text of 4.3; a route with no declaration gives 403. The guard sets no context variable |
| `LS/access/test_withheld.py`, `test_eval_access.py` | New | Each method for each role of `ROLES` and for `NO_ROLE`, with the expected result computed from the role's settings. Each kind of record of 5.3: an eval input, a dataset run, an eval-made trace, a score record, a legacy score record, a key. A dataset run in no split is readable. A record whose source item is missing is read by every role (5.3). A middle run of a chain is tested on its own fields (5.2). For `NO_ROLE` and for `open`, with the loads of the task, of its evals and of an item patched to raise, every method returns: no check reads a file for them (5.5). An item that is held out in a second eval is refused. The task's evals are loaded once for a list of many items. `require_excluded_splits` passes with the role's withheld splits and with more, and refuses with none and with a part of them; its text names `exclude_eval_sets` and the value to pass. Each text of 6.2 has its three parts and names its skill file |
| `LS/eval_measure/test_splits.py` | Changed | The cases of phase 2 (`kiln_apis.md`, 12.4), for the two functions of eval inputs: two evals with one filter give one filter; a split of task runs adds nothing; for each split name, the eval inputs for which `eval_input_in_splits` is true are the items of `resolve_split(task, eval, name)` |
| `LS/access/test_no_role_names.py` | New | Parses every Python file of `libs/core/kiln_ai`, `libs/server/kiln_server`, `app/desktop` and `app/mcp/kiln_mcp_server`, except test files and `LS/access/roles.py`. Fails for: a string equal to a tuner role's name; a string equal to any role's name as an operand of a comparison or as a `match` case; a comparison that has an attribute `name` of a value whose name holds `role` |
| `SS/test_route_declarations.py` | New. Replaces the CI step | One walk of `make_app().routes`, for each operation under `/api/` and `/ping`: a valid `x-agent-policy`; a roles declaration (not `None`); a description whose first sentence is at most 100 characters, for a route in `chat`; a tag. Then: the annotation files that `dump_annotations` writes from `make_app().openapi()` into a temp folder equal the committed files of the same name. The step "Check agent policy annotations" of `.github/workflows/check_api_bindings.yml:65-97` is removed; the schema check of the same step stays |
| `SS/test_route_roles.py` | New. Replaces `test_mcp_block_list.py` | `EXPECTED_NO_MCP` (31 rows) equals the routes with the empty set. For each tuner role, the routes that declare it equal an expected list in the file (section 3.3). `chat` and `open` have the same routes: every route that is not `NO_MCP`. Every route of a tuner role is also in `chat`. Every route under `/api/git_sync/` is `NO_MCP`. The agent policies of the `NO_MCP` routes are as today |
| The same file, the walk for each role | New | A stub app is built from the real app: for each API route, a route with the same path, methods and `openapi_extra`, a handler that returns 204, and the real guard. For each role of `ROLES`, one test calls every route with the header: a route that is out answers 403 with the guard's text; a route that is in answers 204. With no header every route answers 204. The stub handlers make the walk safe: the real handlers of 249 routes are not run with made-up arguments. One more test checks that the real app has `role_guard` in its dependencies |
| The same file, the marks | New | `EXPECTED_EVAL_DATA` pins the mark of each route of 3.5. For each route with a mark that is in a role that withholds data: the handler depends on `eval_access`, and its source calls the method that the mark names (`ROWS`: `require_rows`; `ITEM`: `require_item`; `ITEMS`: `require_items`; `EXCLUDE`: `require_excluded_splits`; `BULK`: `require_no_withheld_items`; `NUMBERS`: `require_numbers`; `MEMORY`: `hidden_memory_tags` or `require_writable_tags`). A route whose response model holds `TaskRun`, `EvalInput`, `EvalRun`, `RunSummary`, `ScoreSummary`, `Memory` or `MemoryListing`, and that has no mark, fails, unless it is on the pinned list `EVAL_DATA_NO_RULE` with its reason |
| `SS/test_eval_access_rules.py` | New | With a project that has an eval with train, val and test splits on eval inputs, a second eval with task-run splits, results for each split, an eval-made trace for a val item, and a legacy score record. Each rule of 6.1 that is in `app/desktop`, for every role of `ROLES` and for no header. The expected answer comes from the role's settings and from whether the route is in the role. Checked for each refusal: the status, the three parts of the text, and that the body holds no part of the withheld item. Checked for each pass: the body equals the body with no header |
| `LS/test_run_api.py`, `test_feedback_api.py`, `test_memory_api.py` | Changed | The same for the rules in `libs/server`: one run, the chain, the update, a run with a parent, feedback, and the memory rules of 7.2. For memory, for a role with the two settings: a record with a hidden tag is left out of the list, the read by ids and the summary, and its update answers 404; a list that asks for a hidden tag is refused with T7; a create with an unwritable tag and an update that adds one are refused with T6; an update of a record that carries an unwritable tag is refused with T6, and the file is not changed; a record tagged `baseline` is returned by the list, the read by ids and the summary. For a role with empty settings and for no header, each answer equals today's. The two run lists, for a role that withholds item data: without `exclude_eval_sets`, and with a part of the role's splits, the answer is a 403 with the text T8, which holds the parameter and the value; with the role's splits, the answer is a 200 that holds no run of a withheld split and equals the answer to the same request with no header. For no header and for `open`, the answer with and without the parameter is that of phase 2 |
| `SS/jobs/test_api.py` | Changed | **A job started by a request with a role reads a withheld split.** A request with the header of a role that withholds val starts a judge-free job with `split: "val"`. The job ends with `success` equal to the size of the val split. Then, with the same header, the read of one driven run is refused, and with no header it is returned. This test fails if a role ever reaches a job through a context variable. It also pins section 10: the start is not refused for its `split`. One more case: with the header of each role that has the route, a start with `judge` true is accepted as the same start with no header is. No role is refused for `judge` |
| `SS/test_kiln_mcp_mount.py` | Changed | The route order (section 8). `/mcp/open` answers `tools/list`. `/mcp/nope` answers 404 before the MCP library. End to end on the running app (`:197-217`), on `/mcp`: one test for each rule that the `chat` role has (rows, item, items, a run list with no `exclude_eval_sets`, bulk, numbers), each a `call_kiln_api` call whose result is data with status 403 and the rule's text. On `/mcp`, the run list with `exclude_eval_sets=val&exclude_eval_sets=test` answers 200. On `/mcp/open` the same calls answer 200. The memory tag rules have their test on a train-side tuner URL, `/mcp/tuner_plan`, because the `chat` role has no memory setting: a create with the tag `baseline` and a list that asks for the tag `val` each give data with status 403 and the rule's text. On `/mcp` the same two calls are not refused. A blocked route answers the guard's 403 as data |
| `MCP/api_tool/test_policy.py`, `test_pipeline.py`, `test_route_index.py`, `test_tmp_files.py`, `MCP/test_server.py`, `MCP/conftest.py` | Changed | Sections 2.3, 8 and 9.3. In `test_pipeline.py`: the loopback call carries `X-Kiln-Role` with the scope's role, for `/mcp` and for `/mcp/<name>` |
| `libs/core/kiln_ai/tools/built_in_tools/test_kiln_api_call_tool.py` | Changed | Extra headers are sent; `Content-Type` cannot be replaced; with no headers the request equals today's |
| `libs/core/kiln_ai/memory/test_memory_store.py` | Changed | Section 7.4 |
| `SS/test_mcp_info_api.py` | New | Section 9.3 |
| `SS/test_route_descriptions.py`, `SS/test_model_info_api.py`, `app/desktop/test_skill_api_reference.py`, `MCP/skill_checks/test_api_reference.py`, `LS/utils/agent_checks/test_policy.py`, `test_dump_annotations.py` | Changed | Section 2.3 |
| `SS/test_mcp_block_list.py` | Removed | Replaced by `test_route_roles.py` |

The skill's own checks (`uv run python -m kiln_mcp_server.skill_checks check`) and the API reference check run as today.

## 13. Upkeep

### 13.1 `.agents/code_review_guidelines.md`

A new item at the end of "Project specific guide" (after `:48`):

> - **Val and test leaks (roles):** an MCP connection has a role, and most roles may not read the items, result rows, traces or scores of an eval's val and test splits. Read `app/mcp/README.md`. For every route that the change adds, and every route whose response it changes, check: (1) the route line declares its roles with `roles(...)`, and a role beyond `CHAT` is there only because an agent of that role needs the route; (2) if the response can hold an eval input, a dataset run, an eval result row, a trace, a judge trace or a score, the route has an `eval_data=` mark, its handler calls the matching method of `EvalAccess` before it returns or writes anything, and a test covers every role; (3) a new field on a response model does not carry such data out of a route that has no rule. Then look for a new way that this data can leave: a new list, an export, a stream, an error text that quotes an item, a file that the route writes. Handlers never test a role's name: they ask `EvalAccess`. A missing mark on a route that returns eval data is a blocking finding, because the default MCP role can call almost every route.

### 13.2 `.agents/api_code_review.md`

Item 8 (`:14`) is replaced:

> 8. **Agent policy and roles** on the route decorator: set `openapi_extra=roles(<agent policy>, <groups>)` from `kiln_server.utils.agent_checks`. The agent policy is `ALLOW_AGENT`, `DENY_AGENT` or `agent_policy_require_approval("why")`. The groups say which MCP roles may call the route: `CHAT` for a route that any MCP client may call, `NO_MCP` for a route that no agent may call over MCP, and a `TUNER_*` group only when a Harness Tuner agent needs the route. Add `eval_data=EvalData.<RULE>` when the response can hold eval items, their results or their scores, and call the matching `EvalAccess` method in the handler. After adding a route or changing its path, method or policy, run `make annotations` and commit the generated files. See `app/mcp/README.md` and the [agent policy README](../libs/server/kiln_server/utils/agent_checks/README.md).

Two lines are added to "What to flag in code review" (after `:55`):

> - A route with no `roles(...)` declaration, a tuner group that no Harness Tuner agent needs, or a route that deletes, or that edits the task, an eval, a judge, an eval input or a dataset item, in a tuner group
> - A route that returns eval items, result rows, traces or scores with no `eval_data=` mark, no `EvalAccess` call, or no test of the rule for every role

### 13.3 The conventions skill

In `.agents/skills/kiln-conventions/references/server_desktop.md`, the first gotcha (`:7`) is replaced by two:

> - **Every API route declares an agent policy and its roles.** Set `openapi_extra=roles(<agent policy>, <groups>)` from `kiln_server.utils.agent_checks`. The agent policy is `ALLOW_AGENT`, `DENY_AGENT` or `agent_policy_require_approval("why")`. After adding a route or changing its path, method or policy, run `make annotations` against the running dev server on port 8757 and commit the generated files. The test `test_route_declarations.py` rejects a route with no agent policy, no roles, no description, or a missing or outdated annotation. Keep annotations for older endpoints so older clients remain supported. A route change that reaches the OpenAPI document (path, method, parameters, models, summary, description) also changes the Kiln skill's API reference: run `make api_docs` (Python 3.13, no server needed) and commit `app/mcp/kiln_mcp_server/skill/references/knowledge/api_docs/`; `checks.sh` and CI fail when it is stale.
> - **Choosing a new route's roles.** Start with `CHAT`: every MCP client may call the route. Use `NO_MCP` in its place when no agent may call it over MCP: it handles secrets or provider keys, opens a window or a folder on the user's machine, configures git sync, grants code trust, or is a stream for the UI. Add a `TUNER_*` group only when a Harness Tuner agent needs the route for its job, and never for a route that deletes, edits the task, or changes an eval, a judge, an eval input or a dataset item. If the response can hold an eval input, a dataset run, an eval result row, a trace or a score, add `eval_data=EvalData.<RULE>`, take `access: Annotated[EvalAccess, Depends(eval_access)]`, and call the matching method in the handler, after the load and before any write or return. Never put the call in a loader that a job worker shares, never test a role's name, and never keep the role in a context variable: a job copies the context of the request that started it. The roles, their rules and the tests are in `app/mcp/README.md`.

### 13.4 `app/mcp/README.md` (new)

Outline:

1. **What the server is.** The MCP server of the Kiln app, its two tools, and the install guide (`docs/agent_install.md`).
2. **Roles.** What a role is. The table of 1.1: each role, its URL, what it is for, what it withholds, the memory tags that it hides and the memory tags that it cannot write. A request with no role is unchanged.
3. **The opt-out.** `/mcp/open`, for a user who wants an agent to read every split, and what the user gives up. (Whether this is the only place for the URL is the proposal of 11.3.)
4. **The header.** `X-Kiln-Role` on the REST API. The MCP tool sets it; an agent cannot. Any REST caller may send it. The 400 and the 403.
5. **What each rule withholds.** The marks of 2.1 with one line each, and the routes with no rule (3.5). For the `MEMORY` mark: a hidden tag hides the record; an unwritable tag refuses a create with the tag, an update that adds it, and an update of a record that carries it.
6. **How to add a route.** The rule of 13.3, with one example line for each group, and the tests that fail when a step is missed.
7. **How to add a role.** One definition in `kiln_server/access/roles.py`, its routes in the route lines, its expected list in `test_route_roles.py`. No handler changes.
8. **Saved files.** One folder for each role, the clean-up, and `GET /api/mcp/info`.
9. **What the roles do not do.** The list of functional spec 5.7.

The section "MCP policy" of `LS/utils/agent_checks/README.md:13-24` becomes a short section "Roles" that points here.

## 14. Order of work, and what is not verified

### 14.1 Order of work

Each step leaves every check green. After each of steps 1 to 5, an MCP client behaves as today.

1. **The package's data.** `roles.py`, the declaration helpers, `EvalData`, and their tests.
2. **The declarations.** Every route line gets `roles(...)`. The readers of `x-mcp-policy` read the new key; the old key and its helpers go (2.3). The MCP tool's own check stays in this step, on the new key. `test_route_declarations.py` and the expected lists of `test_route_roles.py` come in.
3. **The guard.** `role_guard` in `make_app`, with its tests and the walk for each role.
4. **The helper and the handlers.** `EvalAccess`, then the rules in this order: rows, numbers, one item, the eval-input list, the two run lists, the two bulk routes. Each rule comes with its REST tests and its mark.
5. **Memory.** The store's keyword, the routes, the tests.
6. **The MCP side.** The role route, the scope, the header on the loopback call. The MCP tool's own check goes. From this step a client on `/mcp` has the role `chat`.
7. **Saved files and the info route.**
8. **The skill text, the README, the guidance and the release note.** The same release as step 6.

Phase 2 must be merged before step 4: the `split` parameter, the paired comparison, the detectability read, the trace as text and the `exclude_eval_sets` parameter of the two run lists get their calls there. Step 4 also extends the module `eval_measure/splits.py` of phase 2 to eval inputs (5.2).

### 14.2 Not verified

- How real MCP clients (Claude Code, Codex, OpenCode) show a 404 on the first request to an unknown role URL.
- That a `Header(...)` parameter in an app-level dependency adds a parameter to each operation. The design avoids it and reads `request.headers`.
- What the chat session routes (`SS/chat/routes.py:211-295`) can return. They are in `chat` and have no mark.
- Whether an error text of an eval job (`GET /api/jobs/{id}/errors`) can hold item content. The route is not mitigated, by decision.
- The exact content of the trace that `POST BASE/run` returns for a prompt generator id.
- Whether the tags of a multi-turn chain's last run are also on its middle runs (5.2).
- Which form of the saved-files folder each agent CLI's sandbox needs on macOS: the path as written or the real path (9.2).
- That Kiln and a separate process of the same user resolve the same temp folder on each platform. The info route removes the need to know.
- The line numbers of the phase 2 routes: they have none yet. Their paths and files are those of `kiln_apis.md`. This document gives only their roles and their rules.
- The time of the exclusion on a task with many thousands of runs. It is code of phase 2, and the two run lists load the whole store today.
- The time of `require_items` on a task with many thousands of eval inputs. The work is in memory after the store is loaded, and the eval-input list loads the store today.
