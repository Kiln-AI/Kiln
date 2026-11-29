---
status: complete
---

# Functional Spec: Harness Tuner in Kiln

Read the [project overview](project_overview.md) first. This document says what each of the seven phases delivers. One more phase, 1b, is the type check that follows the move (section 3).

Words used here:

- **HT** is Kiln Harness Tuner. The studies behind this spec read its code at commit `d6a9534` of its own repository. The move takes the newest commit of its main branch at that time, and names it.
- **Spec one** is the Kiln MCP server project, [kiln_mcp_server](../kiln_mcp_server/project_overview.md), which is on main.
- **The train-side roles** of HT are the ones that do not read val: planner, builder, probe, analyst, baseline review and describe eval. **The val readers** are promote and report.
- **The gateway** is HT's own MCP server for its agents. It has 54 tools. It is deleted in phase 4.
- **Loop agents** are the agent sessions HT starts (planner, builder, analyst and the others). **Loop code** is HT's own Python.
- **A chat client** is an agent that works with a user over Kiln's MCP server.
- **A role** (section 5) says which routes a caller of Kiln's API may call and which eval data it may see. "HT's roles" are something else: the jobs of its agents, such as planner and builder.

The owner approved this document on 2026-11-27. A line marked **Approved as proposed** was a proposal in the draft that the owner did not change. Section 11 lists the questions the owner answered. Later decisions are written into the sections they belong to.

Sources that this document draws on, and replaces where they differ:

- [review_fixes.md](../harness_tuner_switchover/review_fixes.md): the decisions of the switchover review.
- [scope_decisions.md](../harness_tuner_port/scope_decisions.md): the rulings on withheld data. Its four scopes are replaced here by roles (section 5).
- The switchover's [functional spec](../harness_tuner_switchover/functional_spec.md), sections 3 and 7: the first form of the Kiln APIs and of the proof.

## 1. What changes, in short

| Area | Today | After |
|---|---|---|
| Where HT lives | Its own repository, its own releases | The Kiln repository, Kiln's releases. The PyPI package `harness-tuner` stays, as a thin launcher of Kiln's copy (phase 7) |
| How a loop agent reaches Kiln | HT's gateway, 54 typed tools | Kiln's MCP server, on the URL of its role: `call_kiln_api` and `kiln_skill` |
| What keeps val and test from an agent, and limits what it may call | The gateway's rules, for HT's agents only | Roles in Kiln's API, for every MCP connection. And HT's code, which does not pass those values to its agents |
| Role procedures | Skill files that HT copies into each agent CLI's folder | Files of Kiln's skill, under `references/client_guidance/harness_tuner/` |
| Knowledge, API reference, model information | HT ships copies | Kiln's own. The copies are removed |
| Measurement calculations (floor, detectability, paired comparison, smells) | HT code | Kiln code, one copy, behind standard APIs |
| The REST API for a caller that names no role | — | Unchanged |

## 2. Rules for every phase

- **Each phase is complete on its own.** It can be merged and released without the next one.
- **HT's method does not change.** Its numbers, its rules for keeping a candidate and its loop are moved, not redesigned. Where a rule must change, a person signs it off first, in so many words. This document names the changes it knows of.
- **Loop code has minimal rewrites.** HT's own Python keeps its structure and its call sites. Where Kiln and HT must share one calculation, the function moves to a place both import; its callers in HT are not rewritten.
- **One copy.** When a phase gives Kiln a calculation or a rule, the same phase or phase 4 removes HT's copy. No phase ends with a new duplicate that has no planned removal.
- **Every new route** is a standard REST route, reached through `call_kiln_api`. No new MCP tools. Each new or changed route updates the generated web client schema and the skill's API reference in the same phase, because CI checks both.
- **Kiln's conventions apply** to all new code in the Kiln packages.

## 3. Phase 1: Move

HT's code, tests, docs and demo project come into the Kiln repository. HT works as it does today.

- **Same behaviour.** The gateway, HT's own skills, its copies of the knowledge and its REST client stay as they are. A run of HT from the Kiln repository gives what a run from its own repository gives.
- **Same commands.** The command `harness-tuner` and its options do not change. HT's package installs four more commands today, and all four stay in this phase, because nothing changes yet:

  | Command | What it is | Goes in |
  |---|---|---|
  | `harness-tuner-gateway-mcp` | Starts the gateway. HT runs it for each agent session; a person does not | Phase 4, with the gateway |
  | `harness-tuner-skill-installer-mcp` | Starts the skill installer's server. HT runs it for two of its roles | Phase 4: the skill bundle routes replace it |
  | `harness-tuner-install-agents` | Copies HT's skills into a person's own project, for work by hand with an agent | Phase 4: Kiln's MCP server and skill replace it |
  | `kiln_api_mcp` | HT's own `call_kiln_api` server, for the same work by hand | Phase 4: Kiln's MCP server replaces it |
- **Kiln's checks.** HT's tests run in Kiln's CI. HT's code passes Kiln's lint and format checks. The moved code is not rewritten to Kiln's conventions; new code in later phases follows them.
- **The type check is a phase of its own**, directly after the move: one clear commit that fixes every finding of Kiln's type checker in HT's code, with no change of behaviour. The move itself leaves HT's code out of the type check. One narrow exception stays until phase 4: seven template files that agents copy exactly as they are, which leave HT in that phase.
- **One commit.** The move is one commit, from one named commit of HT's repository. HT's git history is not brought along.
- **The licence.** HT's code is in `app/`, under the licence of that folder. HT's own licence file and its licence test are not brought along. (Decided by the owner.)
- **Not built.** Nothing of the two-repository design: no version route, no minimum-version field, no contract test, no reader of Kiln's skill over MCP.
- **The version.** From its first release out of the Kiln repository, HT has Kiln's version number. (Approved as proposed.)
- **The old repository** keeps working for its users until phase 7. It is made private as the last step of this project (section 9).
- **Packaging.** This phase needs only that a developer can run HT from the repository. Today's PyPI package keeps working, unchanged, until phase 7 replaces it.

Done when: HT's full test suite passes in Kiln's CI, and one run on the demo project from the Kiln repository completes.

## 4. Phase 2: Kiln APIs

The bar for this phase: each route gives the same result that HT's own code gives today. Every number and definition is HT's, unchanged, except where this section says so. Where HT has a test that pins a value, Kiln has a test with the same value. None of these routes spends money.

The owner approved the proposals of this section on 2026-11-27, on that bar.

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

Checks a run config for the five smells that code can detect. Pure code, no model call.

| Smell id | Limit |
|---|---|
| `very-long-prompt` | 200,000 characters |
| `very-long-tool-description` | 4,096 characters |
| `very-long-skill-description` | 1,024 characters |
| `too-many-tools` | 40 tools (a skill is not counted) |
| `old-model` | 8 months since release |

- **Out:** `detections`, each with `smell`, `detector`, `scope`, `fact`, `value`, `reference` (the limit) and `reference_source`. Also `checked` (the five smell ids, each with its limit), `unread_tools` and `unread_skills`.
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

- **Out:** for each score that is not informational: `score_key`, `score_type`, `direction`, `n_items`, `baseline_score`, `candidate_score`, `delta`, `p_value`, `significant`, `ci_low`, `ci_high`, `headroom`, `fail_to_pass`, `pass_to_fail`. Also how many items each side has a result for.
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

Two gateway tools do work that no single API call does. Phase 4 needs an answer for each, and a chat client has the same need.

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

- The four tuner roles are named by the job, not by HT's own role names. There are four lists, not one for each of HT's roles; 6.2 says which of HT's roles uses which. The component doc for roles gives the exact routes of each, starting from the gateway's lists of today.
- Each of the 30 routes that today's block list refuses for every MCP connection is in no role. Only a request with no header can call it.
- No tuner role has a route that deletes, a route that edits the task, an eval, a judge or an eval input, a route that changes a dataset item, or the plain run route that takes free input text. The build role has three writes that change a record that exists: rename a run config, archive a skill, archive a code tool.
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
- **The `val` memory record is hidden from HT's train-side roles,** and they cannot write the `val` tag. HT's code stores the val numbers of each promotion in a record with that tag. This is the gateway's rule of today, kept with the same logic. It is a setting of the three train-side tuner roles, not of the chat role: a chat client may read that record. The same three roles cannot write the `baseline` tag, which the gateway also refuses today; they can read that record, as today.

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
- Connections with the same role share a sub-folder. They may read the same data, so nothing is disclosed.
- The clean-up of old files covers every sub-folder, as it covers the one folder today.
- The tool's answer gives the full path of the saved file, as today.
- `GET /api/mcp/info` tells a caller the URL path and the saved-files folder of each role, as the running app resolves them. The folders are made when the server starts, so that a sandbox can be set up before any file is saved.

### 5.7 What the roles do not do

Stated so that nobody assumes more:

- They prevent accidental disclosure and accidental damage. They are not a defence against a caller that works to get around them.
- They do not control file access. An agent that can read the project folder can read every item.
- Not mitigated, by decision: a task that uses Kiln's own API tool or memory tool, a tool server at Kiln's own address, code that a code tool or a code judge runs, and the job error log read by run id.
- The prompt generators that copy stored runs into a prompt can copy a held-out item. The cleanup and robustness project fixes the generators. This project does not work around it. When this project is done, a check says whether that fix is on main; if it is not, the owner is warned (section 8).
- The chat role has no limit on what it may write or delete. A chat client works with a user, across the whole API.

### 5.8 What users see

- **The MCP server is live.** After this phase a chat client on `/mcp` can no longer read val or test rows, or test numbers. The release notes say so.
- **Test scores, in the owner's words:** a chat client can run a test eval and give the user the link to the compare view, but test results are withheld from agents, because agents are often used to optimise. Three more skill files say otherwise today and are changed: `eval_scores.md` (it tells a chat client to read and report test scores), `project_status.md` (it counts runs with a run list, and now passes `exclude_eval_sets`), and `fine_tuning.md` (the dataset download is refused for the chat role; the user downloads the file in the app).
- **The skill** explains the default and its reason: the rule in `references/knowledge/train_val_test.md`, and one line in the root `SKILL.md`. The val numbers come from the routes of 4.4 and 4.5, which is why phase 2 comes first.
- **The Connect page does not change.** The opt-out URL is in the docs.

Done when: the tests of 5.5 pass, and a chat client on `/mcp` can do a one-off experiment by the skill's guide with no refused call.

## 6. Phase 4: Harness-tuner on Kiln's MCP server and skill

### 6.1 The role files

- HT's seven role skills, the reference files of the build skill, and the hand-written parts of its role entry files move into Kiln's skill, under `references/client_guidance/harness_tuner/`. One part of the planner's entry text is not moved, because Kiln's index already holds it; the planner's file points to that section.
- They are ported as written. The changes are: a gateway tool becomes the endpoint doc of the call it made; a link to HT's knowledge copy becomes the path in Kiln's skill; a removed skill (`memory`, `kiln-api`, the code tool skill, `experiment-costing`, `kiln-task-setup`) becomes the Kiln file that replaced it.
- In prose, the words follow the renames that Kiln's knowledge already uses ("candidate", "quick check", "confirmation on val"). The names of HT's input and output fields do not change. (Approved as proposed.)
- **A rule of the method changes its words, signed off by the owner.** The builder's and the probe's text says never to start an eval job. Running a train item is now an eval job without a judge. The new text: the only eval job you start is a run of train items without a judge; never start a judged eval job.
- One file holds what every one of HT's roles shares: you are not interactive; your role file wins over any other file; never read the chat guidance; which calls your connection will refuse and why. It takes the place of the gateway skill.
- Where the gateway did several calls for one tool, the role file teaches the sequence. Examples: the list of available tools (three calls), a sub-task's prompt (four calls).
- Every table in an entry file is generated. Each becomes a pointer to the same table in Kiln's index.
- A file over Kiln's limit of 30,000 characters is split. The planner's file has about 77,000.
- A role's prompt names its role file by path. The agent reads it with `kiln_skill`.
- HT's code that copies skills into each agent CLI's folder is removed, with the skill files.

### 6.2 The connections

Each agent session connects to Kiln's MCP server on the URL of its role. It has no other route to Kiln: as today, its shell has no network and it cannot read the project folder.

| HT's roles | Kiln role (5.2) |
|---|---|
| Builder, probe | Tuner: build |
| Planner, analyst | Tuner: plan |
| Baseline review, describe eval | Tuner: review |
| Promote, report (the val readers) | Tuner: val |
| Integrity review, generality review | No connection, as today |

- **The val readers** read val by numbers: the summary routes with `split=val` and the paired comparison. They cannot read a val row. They write nothing.
- **A Kiln role's list starts from the gateway's lists for the HT roles that use it.** Where HT's roles that share a Kiln role differ today (the probe has fewer tools than the builder), the Kiln role has the larger list, and the role file says what the role does.
- **Each agent can read the saved files of its own role, and no others.** HT gives the agent's sandbox read access to the folder of the agent's role (5.6), for each agent CLI it supports: Claude Code, Codex and OpenCode. It gives no access to Kiln's temp folder as a whole. Without this an agent cannot open a trace or a long answer that it saved.
  - HT learns the folder from the running app (`GET /api/mcp/info`, 5.6), so it does not guess where the app's temp folder is.
  - The proof of phase 6 tests both sides: an agent opens a file it saved, and it cannot open a file in another role's folder.
- **The experimental eval-building role is removed.** It creates evals, and no tuner role has a route that does. The option `--experimental-eval-building` goes, with the role, its prompt, and the instructions in role files and docs that exist only for it. The loop then never builds an eval, which is what it does today when the option is off. Kiln's knowledge keeps its text on building an eval, because a chat client can build one with its user. Only the mentions of HT's own eval-building input go.
- **When Kiln gains a route that a loop agent should use,** the route's author puts it in the tuner roles that need it (5.5). Until then the loop agents cannot call it.

### 6.3 What replaces each group of gateway tools

| Gateway tools | After |
|---|---|
| Reads of the task, run configs, prompts, evals, specs, tools, skills, documents | The same reads through `call_kiln_api` |
| Train results | The results route with `split=train`. The agent names the split; its role refuses any other |
| One task run, with its trace | The run route, and the trace as text (4.8) |
| Train items and their expected outputs | The eval-input routes, asked for the train split |
| Run a run config on a train item | The eval job of 4.8 |
| The trace's tool definitions | Not in the trace text. Kiln stores a trace without them. The agent reads the run config's tools with the tool routes |
| Create a run config, a prompt, a code tool; archive | The same writes through `call_kiln_api` |
| Install and export a skill bundle | The skill bundle routes (4.6) |
| Model information | Kiln's model info routes |
| Memory | Kiln's memory routes, by the rules of `references/knowledge/memory.md` |
| Statistics | `POST /api/statistics`, for the val role, whose promoter has this tool today |
| The val summary | Loop code puts it in the val readers' input. No call |
| Paging of a long answer | `body_limit`, `jq_filter` and `save_to_tmpfile` of `call_kiln_api` |

A file that `call_kiln_api` saves must be readable inside the agent's sandbox. Sections 5.6 and 6.2 say how: a folder for each role, and read access to that folder only.

### 6.4 What the gateway does today, and what does it after

Reviewed by the owner on 2026-11-27. The roles of 5.2 keep most of what the gateway's own tool lists did. This list is what is left.

**Kept, by a role's list of routes:**

1. **No deletes, and no edits of the task, the evals or the data.** No tuner role has a route that deletes a record, edits the task, or changes an eval or a dataset item. The build role has three writes that change a record that exists, as the gateway has today: rename a run config, archive a skill, archive a code tool. "New objects only, and the parent is never changed" stays true because no other route is in the lists.
2. **The input of a run comes from the item.** The plain run route, which takes free text, is in no tuner role. An agent runs a train item by its id, with the eval job of 4.8.
3. **Who may start what.** Only the build role can create a run config or start an eval job. The val and review roles write nothing.

**Kept, in another place:**

4. **Code trust.** The route that grants it is blocked for every MCP connection, on purpose: only the user grants trust. Loop code grants it, from code, at the point where an agent does it today.
5. **The `val` and `baseline` memory records.** The `val` record stays hidden from the train-side roles, and they can write neither tag (5.3).
6. **The memory write feed.** The gateway wrote one line for each memory write, and HT showed it in its log and on its screen. Loop code reads the memory list after each session and reports the new records. An update of an old record is not reported, and a session that is cancelled may not have its records reported. When two sessions are open at once, the report does not say which one wrote a record. The owner accepted these limits.
7. **Val readers write nothing, on disk too.** The val role has no route that writes. The file rule is HT's own, unchanged.

**Lost, and accepted by the owner:**

(Items 15 to 17 were added after the architecture's study of the code.)

8. **The model policy.** The builder and the probe get the allowed models in their input, and their role file says to use no other. Loop code checks each run config that an agent made, before anything else uses it. An agent with the build role can still create a run config with another model and run it itself, in a quick check, before loop code sees it.
9. **An answer holds only named fields.** The gateway copies a fixed list of fields from each of Kiln's answers and drops the rest, so a field that Kiln adds later cannot reach an agent. After, the agent gets Kiln's whole answer. The code review check of 5.5 is the guard for a new field that carries eval data.
10. **Tags that are named like a held-out split.** The gateway keeps an item tagged `val`, `test` or `holdout…` from agents, also when no eval uses the tag. After, held-out status comes from eval definitions only. HT's start-up check still finds such tags and warns the user before a run.
11. **An item that is train in one eval and held out in another.** The gateway keeps it from agents in every read. After, it is returned in the train rows of the first eval; a direct read of the item is still refused. HT's start-up check still reports each overlap.
12. **One project and one task.** After, the agent names both ids on each call and can read another task. This is wanted: a sub-agent is another task.
13. **How much at once.** The gateway limits the runs an agent starts to four at once. After, the build role chooses the concurrency of an eval job, up to Kiln's limit. The user's `--max-concurrent-evals` applies to the eval jobs that loop code starts. It does not apply to a job that an agent starts. The owner accepted this: an agent is told to start only a run of train items without a judge. HT does not track the cost of what agents start.
14. **Small things.** The gateway repairs a name that Kiln would refuse, checks a request before it reaches Kiln, and limits an answer to 40,000 characters. After, Kiln answers with its own error, and `call_kiln_api` limits a body with `body_limit`.

15. **A new run config against its parent.** The gateway fills in the parent's properties that the agent did not name, and sets or refuses the output mode. After, the agent builds the whole body, the role file says how, and loop code checks the result against the parent: a frozen property that changed is refused. A property that the agent left out is not refused. Code cannot know whether the agent meant to drop it (decided by the owner).
16. **The tool lock** (`--lock-tool`). Loop code's check before a run config is measured or promoted stays. The gateway's refusal to archive a locked skill or code tool is lost: an agent can undo an archive. New: the builder and the probe are told of the locked tools in their input and prompt; today only the planner is told.
17. **The baseline reviewer and expected outputs.** The gateway gave the reviewer the input of a train item, not its expected output. Kiln's route returns both. Nothing is blocked, because it is train data; the reviewer's prompt says not to use expected outputs.

### 6.5 Loop code

Loop code is trusted. It calls Kiln with no role, and it keeps val and test data away from its agents itself, as today.

- **Minimal rewrites.** Loop code keeps its structure and its call sites. Where Kiln and HT share a calculation (the floor, detectability, the numbers of a paired comparison, the smells), the function moves into Kiln's code, and both Kiln's route and HT's loop code import it. HT's callers are not rewritten to make HTTP calls.
- It uses Kiln's routes where it used a copy of data: model information and the skill bundle routes.
- Kept in HT: the refusal of an underpowered run and its options, the stop rules, the promotion rules, the screening and measurement engine, the latency comparison, the integrity, judge-copy and reference checks, the generality review, the model policy, and the noise check behind its option.
- The noise check is not changed in what it does. It uses Kiln's floor functions where it used HT's copy.
- It still reads the rows itself for cost, latency and missing items.

### 6.6 Removed from HT in this phase

- Its copy of the knowledge, with the code that loads, checks and indexes it, and its maintenance skill for coding agents.
- Its API reference docs, and its `call_kiln_api` server.
- Its model catalogue, and the option `--no-model-catalog`.
- Its skill installer.
- Its five smell detectors, and its own floor, detectability and comparison arithmetic.
- The skills `memory`, `kiln-harness-tuner-code-tool-authoring`, `experiment-costing` and `kiln-task-setup`. Kiln's skill has each.
- Three console scripts: `harness-tuner-install-agents`, the skill installer's server, and `kiln_api_mcp` (section 3 has the table).
- Its start-up probes of Kiln's API list, and its start-up check of the shapes of Kiln's answers. One release has both, so there is no version check.
- The gateway: its package, its console script and its tests. Each of its fence tests gets a test of the same intent on a connection with a tuner role, or a line in the record that says why there is none (6.4).
- The option `--experimental-eval-building` and the eval-building role (6.2).

**One branch, and no commit with both paths** (decided by the owner, 2026-11-29). Phases 4, 5 and 6 are done on one branch. It merges to main only after the proof of phase 6 passes. The change that moves the agents to Kiln's MCP server also deletes the gateway, so no commit holds the gateway and the new path side by side. Nothing is kept for an unused gateway.

Done when: HT's tests pass, and a run on the demo project completes with every agent on the connection of its role.

## 7. Phase 5: Coherence check

Phase 4 changes many things at once. This phase builds nothing. It checks that every needed update was made, and fixes what it finds.

- **No name of a removed thing is left.** A search of both the code and every text for: each gateway tool name, each removed skill, each removed command and option, the paths of HT's old knowledge copy, and the words "gateway" and "skill installer" where they describe how things work now.
- **Every pointer resolves.** Each path that a role file, a role prompt or HT's code names in Kiln's skill is a file that exists. Each endpoint doc that a role file names exists, and the route is one the role's connection may call.
- **Each of HT's roles, end to end.** For each: its prompt names its role file; the role file names only routes that are in its Kiln role; the calls it needs for its job are all named; and its sandbox can read the folder of its Kiln role's saved files.
- **Kiln's skill reads right for both readers.** The files that changed for this project are read once as a chat client and once as a loop agent.
- **The docs match.** HT's docs (install, command line, architecture, agents, limitations, the contributor guide), the README of `app/mcp`, Kiln's help articles on the MCP server, and the command line's own help text.
- **The tests match.** No test is skipped or deleted without a reason written beside it. No fake of a route differs from the real route.
- **The decisions of this spec.** Each decision of this document and of [review_fixes.md](../harness_tuner_switchover/review_fixes.md) that still applies is found in the result.

Done when: the list is worked through, each finding is fixed or recorded with a reason, and the owner has seen the record.

## 8. Phase 6: Proof, before the merge

1. **Role tests.** They are written in phase 4, in the change that deletes the gateway's tests. This phase checks that the list is complete. Each of the gateway's fence tests has a test of the same intent on a connection with a tuner role: a held-out row cannot be read, a val number cannot be read by a train-side role, an eval cannot be changed, a val reader cannot write. Also: an agent opens a file that it saved, and it cannot open a file in the folder of another role (6.2). A gateway test with no role test is listed, with the reason (6.4).
2. **The audit.** A read of the moved HT against the checklist of its core concepts. Each item is checked in the place that now carries it: a Kiln role, a role file, Kiln's skill or HT's code. The checklist is the switchover's (its functional spec, section 7): tune on train, confirm on val, never read test; val by numbers only; the promotion rule; one change for each experiment; new objects only; provenance; no train item value or judge text in a prompt, skill or tool; hard limits; only allowed models; cost from recorded usage; the memory conventions; val readers write nothing; one attempt for each idea; the task's default run config is never changed; the verdict words; the loop never asks a person.
3. **Runs on the demo project.** Full runs with default options. A run passes when it finishes without an error from a missing file, a refused call that the role needed, or a wrong call that the agent could not correct, and its report is written. The owner reads the runs and decides whether agent sessions on the generic API work well enough, by the number of failed calls and the cost of each session against a run on the gateway (the run of phase 1, or a run on main). (Approved as proposed.) The owner also decides how many runs, at that time.
4. **Then:** the branch merges.
5. **A warning, if it applies.** The prompt generators that copy stored runs into a prompt are fixed by the cleanup and robustness project, not by this one. Before the merge, check main. If the fix is not there, tell the owner in plain words: a held-out item can still reach an agent through such a generator. The same check is made once more as the last step of the project.

If the proof fails and cannot be fixed, the branch does not merge. HT stays on its gateway. Phases 1 to 3 stand.

## 9. Phase 7: The launcher package, and the old repository

- **`harness-tuner` stays on PyPI.** A person who runs `harness-tuner` today, for example with `uvx`, still can.
- **The package becomes a thin launcher.** It holds no tuner code. It gets Kiln's release, installs it, and starts the copy of HT that the release holds. The real code ships with Kiln only.
- The launcher lives in the Kiln repository, in a folder of its own. Its README for PyPI is in that folder. The text is the README HT has today, or very close.
- The launcher takes the same options as `harness-tuner` and passes them on unchanged. It says which Kiln version it started. (Approved as proposed.)
- How Kiln's release runs HT, and how the launcher finds, downloads and installs the release, is left open by the owner until this phase. It starts with a trial build and an investigation.
- **Last, by hand:** when the launcher is published and works, the owner makes the old repository private. This is the final step of the project.

Done when: `harness-tuner` from PyPI starts HT from a Kiln release on each platform HT supports (Apple silicon macOS, and Linux with WSL), and the old repository is private. Native Windows is a P2, in the [backlog](backlog.md).

## 10. Out of scope, and risks

Out of scope:

- Withholding on the raw API by default.
- A port of the noise check into Kiln.
- A UI for HT, and the compare view's display of val and test results.
- Binary assets in a skill (P2, in the backlog).
- HT on native Windows (P2, in the backlog).
- A guide that tells a chat client how to start HT. It stays in Kiln's knowledge backlog.
- Moving any other HT tool into Kiln's API: the screening and measurement engine, the model preflight, the integrity, judge-copy and reference checks, the generality review, probes and the latency comparison.

Risks:

- **Loop agents on the generic API.** A typed tool is hard to call wrongly. On `call_kiln_api` an agent reads a doc, then builds a path and a body. More tokens and more wrong calls are likely. Phase 6 measures it before the merge, and main runs on the gateway until then.
- **A weaker fence in known places** (6.4, items 8 to 17). Each is accepted under "accidental, not adversarial". HT's public promise says the test set is never read; its docs must say what enforces that after the move.
- **A route that is marked wrongly.** A new route is out of the tuner roles until someone puts it in, so a mistake there costs a feature, not a leak. The chat role is the other way: it has every route. A route that returns eval data and is not marked as such leaks to a chat client, in silence. The marks and the review check of 5.5 are the guard.
- **A role that leaks into background work.** An eval job that a request with a role starts must run with no role, or it filters its own reads. The architecture keeps the role on the request.
- **A live default changes** (5.8).
- **A new Kiln route is not open to loop agents until someone puts it in a tuner role.** The build fails until each new route decides (5.5), so the decision cannot be forgotten. It can still be made wrongly, by an author who does not know HT.
- **Size of the move.** About 57,000 lines and 4,000 tests come under Kiln's checks and CI.

## 11. Questions, answered

The owner answered these on 2026-11-27. Each answer is written into the section it belongs to.

1. **The model policy without the gateway.** The agent is told the allowed models, in its input. Loop code checks each run config that an agent made, before anything else uses it. An agent's own quick runs are not checked by code (6.4, item 8).
2. **The `val` memory record** is hidden from a role that withholds val numbers, as the gateway hides it today (5.3).
3. **The experimental eval-building option** is removed, with its role and its instructions (6.2).
4. **The paired comparison** allows the test split for a caller with no role (4.5).
5. **The prompt generators.** This project does not work around them. It warns the owner at the end if the cleanup project's fix is not on main (section 8).
