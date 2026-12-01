---
status: draft
---

# Functional Spec: Harness Tuner in Kiln

Read the [project overview](project_overview.md) first. This document says what each of the seven phases delivers. One more phase, 1b, is the type check that follows the move (section 3).

## 1. What changes

Harness Tuner (HT) moves into Kiln. Release A keeps its typed gateway. In release B each tool-using loop agent connects to Kiln’s role-specific MCP endpoint, reads the path in its prompt with `kiln_skill`, and calls permitted API operations with `call_kiln_api`. Trusted Python keeps orchestrating experiments. Use HT `d410c12b` and Kiln `350342a88` as the comparison pair.

An HT job describes what one agent may do on one run. An API role in section 5 groups routes and withheld data. When dispatch connects a job to a role, Kiln must also enforce the narrower run, artifact and job limits that the gateway enforces today. The [migration design](components/gateway_and_shared_skills.md) gives the mapping and proof.

## 2. Rules for every phase

- **Release boundaries.** Phases 1–3 can ship with the gateway. Phases 4–6 form one production cutover after the owner accepts the comparison.
- **HT's method does not change.** Its numbers, its rules for keeping a candidate and its loop are moved, not redesigned. Where a rule must change, a person signs it off first, in so many words. This document names the changes it knows of.
- **Loop code has minimal rewrites.** HT's own Python keeps its structure and its call sites. Where Kiln and HT must share one calculation, the function moves to a place both import; its callers in HT are not rewritten.
- **One copy.** When a phase gives Kiln a calculation or a rule, the same phase or phase 4 removes HT's copy. No phase ends with a new duplicate that has no planned removal.
- **Every new route** is a standard REST route, reached through `call_kiln_api`. No new MCP tools. Each new or changed route updates the generated web client schema and the skill's API reference in the same phase, because CI checks both.
- **Kiln's conventions apply** to all new code in the Kiln packages.

## 3. Phase 1: Move

HT's code, tests, docs and demo project come into the Kiln repository. HT works as it does today.

- **Same behaviour.** The gateway, HT's own skills, its copies of the knowledge and its REST client stay as they are. A run of HT from the Kiln repository gives what a run from its own repository gives.
- **Commands.** Preserve all five entry points: `harness-tuner`, `harness-tuner-gateway-mcp`, `harness-tuner-skill-installer-mcp`, `harness-tuner-install-agents` and `kiln_api_mcp`. Preserve the per-role gateway, hooks and skill installer for runs, and the separate manual installation workflow.

- **Kiln's checks.** HT's tests run in Kiln's CI. HT's code passes Kiln's lint and format checks. The moved code is not rewritten to Kiln's conventions; new code in later phases follows them.
- **The type check is a phase of its own**, directly after the move: one clear commit that fixes every finding of Kiln's type checker in HT's code, with no change of behaviour. The move itself leaves HT's code out of the type check. Keep the exception for byte-identical wrapper templates scoped to their location when centralizing skills.
- **One commit.** The move is one commit, from one named commit of HT's repository. HT's git history is not brought along.
- **The licence.** HT's code is in `app/`, under the licence of that folder. HT's own licence file and its licence test are not brought along. (Decided by the owner.)
- **Not built.** Nothing of the two-repository design: no version route, no minimum-version field, no contract test, no reader of Kiln's skill over MCP.
- **The version.** From its first release out of the Kiln repository, HT has Kiln's version number. (Approved as proposed.)
- **The old repository** keeps working for its users until phase 7. It is made private as the last step of this project (section 9).
- **Packaging.** This phase needs only that a developer can run HT from the repository. Today's PyPI package keeps working, unchanged, until phase 7 replaces it.

Done when: HT's full test suite passes in Kiln's CI, and one run on the demo project from the Kiln repository completes.

## 4. Phase 2: Kiln APIs

The bar for this phase: each route gives the same result that HT's own code gives today. Every number and definition is HT's, unchanged, except where this section says so. Where HT has a test that pins a value, Kiln has a test with the same value. Measurement and configuration inspection use stored data. An explicitly requested run of a training item can incur the normal inference cost.

The original API proposals date from 2026-11-27. The evidence counts and detector coverage below incorporate the current tuner baseline.

### 4.1 Significance floor

A new operation, `significance_floor`, on the existing `POST /api/statistics`. Pure arithmetic.

- **In:** `test` (`mcnemar_paired` for pass/fail scores, `compare_paired` for rating scores), `confidence` (default 0.95, as the other operations), and optionally `n` (paired items) and `room` (items not at the best value).
- **Out:** `floor` (the fewest changed items, all one way, that the test can call significant; 6 for pass/fail at 0.95), `fewest_wins`, `best_case_change`, `interval_wins`, `interval_best_case`, and a one-sentence `interpretation`. A value that cannot be computed from what was given is null.

### 4.2 Detectability of a run config

`GET …/tasks/{task_id}/run_configs/{run_config_id}/eval_detectability`

Answers: can this task's evals show an improvement of this run config at all?

- **In:** an optional `eval_ids` list. The default is every eval that is not archived and has a default judge config.
- **Out:** one row for each comparable score: `eval_id`, `eval_name`, `eval_config_id`, `score_key`, `score_type`, `direction`, `n`, `room`, `unscored`, `floor`, `fewest_wins`, `best_case_change`, `interval_wins`, and a `val` object: the size of the val split, an estimate of its room, its best-case change and `interval_best_case`.
- **Reads:** the run config's stored train rows on each eval's default judge config, and the sizes of the train and val splits. It uses no val or test result. "Train" is the eval's train split, as the results route resolves it.
- Several stored rows of one item are folded into one, by the mean, as HT does.
- An eval with no stored train row gives rows with `n = 0`. Neither that nor an eval with no default judge config is an error.
- The route returns facts only. Whether a result is too weak to act on is the caller's decision.
- The confidence is fixed at 0.95.

### 4.3 Smell check

`GET …/tasks/{task_id}/run_configs/{run_config_id}/smell_check`

Checks the seven registered detectors that take configuration inputs. The five trace detectors continue to run on training traces in HT. Pure code, no model call.

| Smell id | Limit |
|---|---|
| `very-long-prompt` | 200,000 characters |
| `very-long-tool-description` | 4,096 characters |
| `very-long-skill-description` | 1,024 characters |
| `too-many-tools` | 40 tools (a skill is not counted) |
| `old-model` | 8 months since release |
| `too-many-skills` | More than 20 distinct attached skills |
| `skill-too-small-to-earn-its-place` | Standalone skill body under 400 characters, as read by the tuner |

- **Out:** `detections`, each with `smell`, `detector`, `scope`, `fact`, `value`, `reference` (the limit) and `reference_source`. Also `checked` (the seven configuration smell ids, each with its limit), `unread_tools` and `unread_skills`.
- A skill that cannot be read is named in `unread_skills`. The other skills are still checked.
- The model's release date comes from Kiln's model info. A model with no known release date gives no `old-model` detection and is named in the response.
- The limits are fixed in Kiln. No parameter changes one.
- The route takes no date. It uses today's date.

### 4.4 Scores by split

Four summary routes are fixed to the test split today: the judge config's `score_summary`, the task's `eval_results_summary`, and the two `eval_scores` routes of run configs.

- Each gets an optional `split`: `train`, `val` or `test`. The default stays `test`, so existing callers see no change.
- The judge config's `score_summary` is about one eval: it returns a 422 when the eval has no such split. The other three cover every eval of the task; an eval that has no such split is left out, as happens today for an eval with no test split.
- The owner wants the compare view of the UI to show val and test results. These routes are the source for it. The UI change itself is not in this spec.

### 4.5 Paired comparison of two run configs

`GET …/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison?baseline_run_config_id=…&split=…`

Compares a candidate with a baseline on one eval, from stored results, without returning any row.

- **Out:** for each score that is not informational: `score_key`, `score_type`, `direction`, `n_items`, `baseline_score`, `candidate_score`, `delta`, `p_value`, `significant`, `ci_low`, `ci_high`, `headroom`, `fail_to_pass`, `pass_to_fail`, `n_differing`, `n_room`. The last two count paired changes and baseline items with room to improve, including rating scores. Also how many items each side has a result for.
- No item id and no per-item value is in the response.
- `significant` reads the unrounded p value. HT compared a rounded value until now, so a p between 0.04995 and 0.05 changes side. For a rating score with no p value, `significant` reads the ends of the interval before they are rounded; HT rounded them to four places first. The owner signed off both changes.
- One eval for each call. It returns no headline number across evals.
- The confidence is fixed at 0.95.
- `split` is required and may be `train`, `val` or `test`. The route itself does not refuse `test`: a caller with no role, such as the UI, may compare on it. A role that withholds test numbers is refused (section 5).
- The name is `paired_comparison`, because the existing `run_comparison` beside it runs evals on the test split and spends money.

### 4.6 Skill bundles

Kiln's API can create a skill today, but only its `SKILL.md`. It cannot add or read a reference file.

**Create from a folder:** `POST /api/projects/{project_id}/skills/from_folder`

- Every MCP client can call it. Creating a skill with reference files over MCP is wanted, not only for HT.

- **In:** `folder_path` (an absolute path on the machine that runs Kiln) and `provenance`.
- The caller writes a skill folder in a place of its own and names the path. Kiln checks that it is a valid skill and copies it into the project. The caller never writes into the project, and never writes a `.kiln` file.
- The folder holds exactly: `SKILL.md`, and optionally `references/` and `assets/`. Nothing else at its root.
- `SKILL.md` has front matter with exactly `name` and `description`, and a body that is not blank. The name follows Kiln's existing skill name rules. The description is 1 to 1,024 characters.
- Every file is UTF-8 text. A binary file is refused. (Binary assets are a P2, outside this spec.)
- No symlinks. Each file is at most 4 MB, and the whole folder at most 25 MB. Inside those limits, a reasonable design is the caller's job.
- A name that another skill of the project has is allowed, as on the existing create route. A new version of a skill may keep its name.
- Kiln writes the skill with its own datamodel. The skill is listed only when it is whole. A failure leaves nothing behind.
- **Errors:** every problem with the folder is reported in one answer. Nothing is written on a refusal.
- **Out:** the skill, and its tool id (`kiln_tool::skill::<id>`).

**Read back:**

- `GET /api/projects/{project_id}/skills/{skill_id}/files` lists the files of a skill with the path and size of each: `SKILL.md` and the files under `references/` and `assets/`. It does not list `skill.kiln` or a symlink.
- `GET /api/projects/{project_id}/skills/{skill_id}/files/{path}` returns one file as text.

### 4.6b A filter on the two run lists

`GET …/tasks/{task_id}/runs` and `GET …/tasks/{task_id}/runs_summaries` gain an optional parameter, `exclude_eval_sets`: one or more of `train`, `val`, `test`, as a repeated key. Runs that are in a named split of any eval of the task are left out of the answer. The answer does not say how many. With no parameter the routes behave as today. Section 5.3 says who must pass it.

### 4.7 The exact test

`mcnemar_exact_p` fails above about 1,030 changed pairs today. The arithmetic is fixed, with a test. No new route works around it.

### 4.8 What loop agents need that has no endpoint today

Two operations are also useful to Kiln API clients. Their REST forms coexist with the gateway workflows and trace files.

- **A trace as text.** The gateway writes each train trace as a readable file that an agent can search. Kiln returns a trace as JSON. A new route returns one task run's trace as readable text, in the form HT's trace files have today, with two differences: the system prompt is in the text, not in a shared file, and the text has no tool definitions, because Kiln stores a trace without them. With `save_to_tmpfile` an agent gets a file to search.
- **Run a run config on a train item, by the item's id.** The gateway takes an item id and reads the input itself, so the agent does not supply the input text. Kiln has this for an eval with a V2 judge: an eval job with `judge: false`, `split: "train"` and `item_ids`. That job is the way for every eval, and the gap for an eval with a legacy judge is closed here.

### 4.9 Skill text for the new routes

- **Creating a skill with reference files.** Kiln's skill tells a chat client today that this needs Kiln Harness Tuner, because no API could do it. After this phase any MCP client can do it with the skill bundle routes. So that text is removed, and the routes are named in its place. The three places:
  - `references/levers/skill.md`: "install with the `install_skill_bundle` tool of Kiln Harness Tuner's skill installer. The skill installer is not a Kiln endpoint".
  - `references/knowledge/adding_skills.md`: "`references/*` files have NO API."
  - The chat guide: the skill installer is listed as a tool that Kiln does not have.
- **A new version of a skill.** The lever says "install it under a new name" and "Each name can be installed once". Both go. The new text: a new version may keep the name, and this is common. A new run config attaches the new version in place of the old one, so no prompt that names the skill needs a change.
- `references/knowledge/train_val_test.md`, the table of which call reads which split, names the `split` parameter and the paired comparison. It stops telling the reader to use the results call with a `jq_filter` for val numbers.
- The chat guide's section on reading the shared documents names the detectability read and the smell check, where it says today that a chat client does not have them.
- `references/knowledge/eval_scores.md` names the `split` parameter of the summary routes.
- The knowledge trees themselves are not reworded for these routes. Spec one's rule holds: they keep HT's text, and the chat guide explains them.

Done when: each route has tests with HT's pinned values, and the skill's checks pass.

## 5. Phase 3: Roles

### 5.1 What a role is

- **A role says two things about a caller: which routes it may call, and which eval data it may see.**
- **Which routes: a map.** Every route of the API is in or out of each role. A role can call a route only when the route is in. There is no third state.
- **Which data: two settings of the role.** The splits whose per-item data is withheld, and the splits whose numbers are withheld (5.3).
- **A request to Kiln's REST API names its role in one header.** The API enforces it. A request with no header behaves exactly as today. The header can only take away.
- Any REST caller may send the header. The caller that always does is Kiln's MCP server.
- **An MCP connection has one role for all its calls.** The URL path of the connection names it. The `call_kiln_api` tool puts it in the header of each call it makes. The server keeps no memory of a connection.
- A role adds no tool and hides no tool. Every connection has the same two tools, and gets a clear error when a call is outside its role.
- The roles are a short, fixed list, defined in one place in Kiln. A URL cannot make a new one or change one.

**How the code is shared.** This is a rule for the design, because it decides how well the roles keep over time:

- **A role is data.** One definition for each role, in one file: its name, the splits whose per-item data it withholds, and the splits whose numbers it withholds.
- **No handler names a role.** No code says "if the role is one of these". A handler that returns eval data asks one shared helper a question about the data, such as "may this caller read rows of this split?" or "may it read this item?". The helper answers from the role's settings.
- **One guard for the route map.** One piece of code, not each handler, reads the header, finds the role, and refuses a route that is not in it.
- **A caller with no role is the same code with a role that withholds nothing.** Its results are exactly today's.
- **So a new role is one new definition** plus its place in the route map. No handler changes. Each test of a withholding rule runs for every role from the same list.

### 5.2 The roles

| Role | URL | Routes that are in | Data withheld | Numbers withheld |
|---|---|---|---|---|
| Chat (the default) | `/mcp` | Every route, except the 30 that are blocked for MCP today | val, test | test |
| Open | `/mcp/open` | The same routes as chat | none | none |
| Tuner: build (`tuner_build`) | `/mcp/tuner_build` | Reads of the task's definition and of train data. Creates of run configs, prompts, code tools and skills. Eval jobs, which is how it runs a train item. Memory reads and writes | val, test | val, test |
| Tuner: plan (`tuner_plan`) | `/mcp/tuner_plan` | The same reads. Memory reads and writes. No create, no run, no eval job | val, test | val, test |
| Tuner: review (`tuner_review`) | `/mcp/tuner_review` | The same reads. Nothing that writes | val, test | val, test |
| Tuner: val (`tuner_val`) | `/mcp/tuner_val` | A few reads of the task and its run configs, the summary routes and the paired comparison, memory reads. Nothing that writes | val, test | test |

- The four scoped API profiles serve clients of Kiln’s MCP server. Release A keeps the tuner's gateway allowlists. For release B, enforce each bound job's narrower permissions on the Kiln MCP path, including the optional eval builder's separate grants. The public role table alone is insufficient to dispatch a loop job.

- Each of the 30 routes that today's block list refuses for every MCP connection is in no role. Only a request with no header can call it.
- No phase 3 tuner API profile has a route that deletes, a route that edits the task, an eval, a judge or an eval input, a route that changes a dataset item, or the plain run route that takes free input text. The build role has three writes that change a record that exists: rename a run config, archive a skill, archive a code tool.
- **The owner's rule for rules inside a route:** the route map is what limits which routes a role may call, and it is safe by default. Beyond the map, a rule on what a call may ask for or return exists only where it protects the withholding of val and test data. Everything else is guidance, in the role files. So the build role, which has the eval job route, has no rule on the jobs it starts: an agent that runs a val or test job against its instructions still cannot read the job's traces or numbers.
- A URL that names an unknown role is refused when the client connects.

### 5.3 Withheld data

These rules are the same for every role that withholds a split. They are the part of this phase that is code in the handlers.

**Per-item data of a withheld split:**

- An item is withheld when it is in a withheld split of any eval of the task. Whether an item is in a split comes from the eval definitions only, not from the name of a tag.
- Withheld: the item itself (an eval input, or a dataset run), its result rows, its traces and its judge traces.
- The results route looks only at the split that the request names: a request for a withheld split is refused. An item that is train in one eval and held out in another is still returned in the train rows of the first. This is a known limit, accepted.
- A direct read of a withheld item or of a run made from it is refused.
- The eval-input list has a filter by tag. It fails in full if the answer would hold a withheld item, and the error says to filter by a tag of a split the caller can read.
- **The two run lists have a parameter, `exclude_eval_sets`** (a new API of phase 2: the runs of the named splits of any eval are left out; no count is returned). A caller whose role withholds item data must pass it, with at least the withheld splits. Without it the request is refused, and the error names the parameter and the value to pass, so that a caller finds it at once.
- A dataset run that is in no split is readable.
- Routes that copy many items out at once, such as the dataset download, are refused.

**Numbers of a withheld split:**

- The four summary routes of 4.4 and the paired comparison of 4.5 are refused for a withheld split. A call to a summary route with no `split` means `test`, so it is refused when `test` is withheld.
- The existing route that runs a comparison over the test split is refused when `test` is withheld. The calibration routes read the golden set, which is not a split; they have no rule.
- **An eval job on a withheld split is allowed** for a role that has the eval job route. The caller cannot read what the job produces, but it can run the job and give the user the link to the page of the UI that shows the result. This is a common case, for example the test result at the end of the work. The docstring of the eval job route names this case as allowed: run, then link. The skill's text on the test split is updated for it, with the owner's guidance (5.8).
- **The `val` memory record is hidden from HT's train-side roles,** and they cannot write the `val` tag. HT's code stores the val numbers of each promotion in a record with that tag. This is the gateway's rule of today, kept with the same logic. It is a setting of the three train-side tuner roles, not of the chat role: a chat client may read that record. They also cannot write `baseline` or `owner_question`, or update a record carrying any of the three tags. Owner answers remain readable as planner guidance.

### 5.4 Refusals

- **First: withheld data is never returned.** This rule has no exception.
- **Second, as the goal: a request succeeds in full or fails,** and nothing is dropped in silence. No route leaves withheld items out on its own. The two run lists leave them out only when the caller asks, with `exclude_eval_sets` (5.3).
- The error says what was refused, why, and what the caller can do in its place. For example: read the val result by numbers with the paired comparison. It names the skill file that has the rule.
- A call to a route that is out of the role gets an error that names the role and says the route is not in it.
- The error does not tell the reader how to get another role.

### 5.5 Every route decides, and a test checks it

- **The map is complete.** Each route says, where the route is defined, which roles it is in. A route that says nothing fails the build. So every pull request that adds a route must decide, and a new route is never given to a role by accident or kept from one by forgetting.
- **Eval data is marked.** A route that returns eval items, their results or their numbers says so, and names the rule of 5.3 that it applies. A test fails the build for a route that is in a role and returns eval data with no rule.
- **Each role is tested as a whole.** For each role, one test walks every route: a route that is out is refused, a route that is in is not refused for its role. Each rule of 5.3 has tests on the REST API with the header, and one test through the MCP URL.
- **Kept over time.** Kiln's code review guidance gains a check for val and test leaks: a new or changed route that returns eval items, their results or their numbers has its mark and a test, and a reviewer looks for a new way that such data can leave. The guidance for coding agents that write API code says the same, and says how to choose the roles of a new route.
- **Documented.** A README in `app/mcp` describes the roles: what each one is for, its URL, what it withholds, the header, and how to add a route.

### 5.6 Files that `call_kiln_api` saves

`call_kiln_api` can save a large answer to a file (`save_to_tmpfile`). Today every connection saves into one folder, so an agent that may read that folder can read a file that a connection with another role saved there.

- **A folder for each role.** A connection saves into a sub-folder of Kiln's temp folder, named from its role. There are six folders, one for each role. A request with no role saves no file.
- Phase 3 scopes saves by API profile. When a tuner job is bound to its run and task, its readable saved files must also be scoped to that job’s permitted data. Test two sessions sharing a profile that may read different items.
- The clean-up of old files covers every sub-folder, as it covers the one folder today.
- The tool's answer gives the full path of the saved file, as today.
- `GET /api/mcp/info` tells a caller the URL path and the saved-files folder of each role, as the running app resolves them. The folders are made when the server starts, so that a sandbox can be set up before any file is saved.

### 5.7 What the roles do not do

Stated so that nobody assumes more:

- They prevent accidental disclosure and accidental damage. They are not a defence against a caller that works to get around them.
- They do not control file access. An agent that can read the project folder can read every item.
- Not mitigated, by decision: a task that uses Kiln's own API tool or memory tool, a tool server at Kiln's own address, code that a code tool or a code judge runs, and the job error log read by run id.
- Before the first role-enabled release, check whether stored-example prompt builders exclude all held-out examples and whether a test covers a generated prompt read by chat. If the separate cleanup is outstanding, disclose this indirect exposure to the owner and in that release's user-facing guidance. Repeat the check before release B. Direct route protections alone do not establish prompt isolation.
- For role-limited retrieval, apply the document-overlap rule in the roles component before returning search results. On a project-wide search, withhold the result if safe scope cannot be established. Transfer the tuner's existing checks on attach, search, create and drive to the Kiln MCP path before the switch.

- The chat role has no limit on what it may write or delete. A chat client works with a user, across the whole API.

### 5.8 What users see

- **The MCP server is live.** After this phase a chat client on `/mcp` can no longer read val or test rows, or test numbers. The release notes say so.
- **Test scores, in the owner's words:** a chat client can run a test eval and give the user the link to the compare view, but test results are withheld from agents, because agents are often used to optimise. Three more skill files say otherwise today and are changed: `eval_scores.md` (it tells a chat client to read and report test scores), `project_status.md` (it counts runs with a run list, and now passes `exclude_eval_sets`), and `fine_tuning.md` (the dataset download is refused for the chat role; the user downloads the file in the app).
- **The skill** explains the default and its reason: the rule in `references/knowledge/train_val_test.md`, and one line in the root `SKILL.md`. The val numbers come from the routes of 4.4 and 4.5, which is why phase 2 comes first.
- **The Connect page does not change.** The opt-out URL is in the docs.

Done when: the tests of 5.5 pass, and a chat client on `/mcp` can do a one-off experiment by the skill's guide with no refused call.

## 6. Phase 4. Canonical skills and loop dispatch

Merge the lever, technique, playbook and smell trees and retain the full job procedures, conditional eval building and structured input/output fields. Put interactive chat guidance and tuner role guidance in their own sections of the canonical skill. For each CLI, test a loop session with only the assigned Kiln MCP connection. Its first role-file read uses `kiln_skill(path=...)`. A session with an absent file or incompatible server must fail preflight before model spend. The running loop no longer requires the per-CLI skill installation on this path. Trusted Python reads technique metadata from the matching packaged resources.

Keep the original gateway and local files available for baseline runs during implementation and proof. The [component design](components/gateway_and_shared_skills.md) specifies the operation inventory, session restrictions and the checks before removal.

## 7. Phase 5. Coherence

Compare the two source trees by kind, ID and section, including the source paragraphs reconciled into an existing Kiln file. Verify every role path and reference via the MCP tool and test the trusted loader from an installed distribution. Compare all 62 gateway operations, ten job allowlists, the skill installer, twelve detectors and technique stances with the new path. Keep the existing assertions for supported behavior and for refusals.

## 8. Phase 6. Proof and cutover

A person runs both the pinned gateway demo and the integrated tuner on Kiln MCP on Claude Code, Codex and OpenCode. For each run record failed calls and token usage per role. Record the actual `kiln_skill` read on the candidate, a permitted action and scope refusals. Missing evidence on any required CLI holds cutover. Cover the loop's traces, owner questions, conditional eval building, repeated measurements, thin evidence and promotion on ties. The owner reviews the recorded differences. After acceptance, switch dispatch, retire the gateway and local loop skill installation, and run the same suite and a clean installation against the final code. Release A remains available if the proof fails.

## 9. Phase 7. Launcher and release

The PyPI launcher locates or installs the matching Kiln release and starts its tuner. A clean installation can read the canonical role files through Kiln MCP and complete a demo. Select the packaging mechanism after trials on supported platforms, then verify clean and upgrade installs. The [packaging component](components/move_and_packaging.md) gives the trials and the owner's publication steps.

## 10. Scope

Keep the tuning method, protected data, model policy and optional workflows while moving the agent connection. Native Windows, a tuner GUI and a public API for the tuner's five trace-based smell findings remain outside these stages.
