# Kiln MCP server

Kiln serves its packaged guidance with `kiln_skill`. The `call_kiln_api` tool calls the local Kiln REST API for the connection. See [Connect an agent](../../docs/agent_install.md) for setup.

## Default connection in the role-aware release

The Connect page continues to use `/mcp`. Its default role withholds validation and test items, result rows and traces, and all test scores. An agent can read aggregate validation scores and start an eval job on any split. For a requested test eval, the agent gives the owner the Compare link. The owner reads the result in Kiln. Both run-list routes require `exclude_eval_sets` with `val` and `test` for this connection.

**Stored-example prompts can reveal held-out items on the default chat connection.** Rendering a few-shot, multi-shot or repairs prompt can include an example selected from a stored validation or test run, even though chat cannot request that run directly. Use the tuner profiles for split-isolated optimization. They verify the source of generated and saved examples before exposing the subject evidence.

## Connections and scope

| MCP path | Purpose | Item data withheld | Scores withheld | Memory restrictions |
|---|---|---|---|---|
| `/mcp` | Default chat | val and test | test | Normal chat routes |
| `/mcp/open` | Owner-selected opt-out | None | None | Normal chat routes |
| `/mcp/tuner_build` | Build and probe capabilities | val and test | val and test | Hide val. Protect val, baseline and owner_question from writes |
| `/mcp/tuner_plan` | Planning and analysis capabilities | val and test | val and test | Same train-side protections |
| `/mcp/tuner_review` | Baseline review and eval description | val and test | val and test | Same train-side protections |
| `/mcp/tuner_val` | Aggregate confirmation and reporting | val and test | test | Read-only route set |

Selecting the opt-out allows the agent to see held-out items, traces and scores. A subsequent tuning decision can then be influenced by data reserved for the owner's final measurement. It does not enable routes excluded from MCP. Configure the connection yourself, outside the agent session.

A connection selects its role at startup. The API tool sets `X-Kiln-Role` on its loopback request. Kiln rejects an unknown role or a request outside its route and split permissions. Trusted tuner dispatch installs the role URL in the client configuration before launching the agent. Jobs sharing a profile have the same API permissions. The job input and its procedure specify the assigned resources, model policy and workflow. The role header is a local data policy; it grants no authentication.

For tuner profiles, `call_kiln_api` runs ordinary jq on the successful JSON the role may read. The evaluator runs in an isolated worker. Use `query_params` for native route arguments and `save_to_tmpfile` for a large response; the client can read the returned file under the role’s saved-response directory. Errors keep their original details.

## Declaring routes

Declare the existing Kiln Assistant policy and the intended role groups on every route. For example, a task read available to chat and all tuner profiles uses `roles(ALLOW_AGENT, CHAT, TUNER_ALL)`. A UI-only operation such as opening a local folder uses `roles(DENY_AGENT, NO_MCP)`. For a permitted score read use the actual groups and `eval_data=EvalData.NUMBERS`. A new route starts with the narrowest groups its clients require. Privileged operations, secret management, code-trust grants and UI streams stay outside MCP.

| EvalData | Check |
|---|---|
| ROWS | Refuse per-item result rows for a withheld split |
| ITEM / ITEMS | Check one or every requested item against held-out membership |
| EXCLUDE | Require run lists to omit every withheld item split, before pagination and counts |
| BULK | Refuse aggregate file downloads or streams that would disclose item data |
| NUMBERS | Check the score split, including the endpoint's default |
| RAG | Check sources for held-out overlap before returning retrieval results |
| MEMORY | Remove hidden-tag records before counting or paging. Refuse creates and updates carrying an unwritable tag, including editing a record already carrying one |

Use the role-access dependency in the handler, after locating the resource and before a write, stream, count, export or response can reveal it. Call the access rule, rather than testing a role name. Keep shared worker loaders independent of request scope. Ordinary catalog and configuration routes can have role declarations without an eval-data mark. Preserve descriptions, update generated policy annotations and API references, and verify both allowed and denied calls through REST and MCP.

To add a role, define its split and memory policies in `kiln_server/access/roles.py`, grant its group at the relevant decorators and update route and end-to-end tests. Each role has an expiring response-file directory. Trusted setup discovers these paths via `GET /api/mcp/info`. A session receives access to its role’s responses and has a separate private working and scratch directory. Jobs sharing a profile share its API permissions and response-file directory.
