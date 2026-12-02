# Kiln MCP server

Kiln serves its packaged guidance with `kiln_skill`. The `call_kiln_api` tool calls the local Kiln REST API for the connection. See [Connect an agent](../../docs/agent_install.md) for setup.

## Default connection in the role-aware release

The Connect page continues to use `/mcp`. Its default role withholds validation and test items, result rows and traces, and all test scores. An agent can read aggregate validation scores and start an eval job on any split. For a requested test eval, the agent gives the owner the Compare link. The owner reads the result in Kiln. Both run-list routes require `exclude_eval_sets` with `val` and `test` for this connection.

**Shared chat limitation.** Outside a bound tuner job, the stored-example prompt builder can select repaired or highly rated examples from the project's task runs. Those examples may include held-out data. An authorized generated-prompt read does not prove its examples came from train. Verify that path against the released app before claiming full isolation.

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

A connection selects its role at startup. The API tool sets `X-Kiln-Role` on its loopback REST request; callers cannot supply another role as a tool argument. A direct REST client can send this header. Unknown role values return 400; a known role calling a route outside its declaration or requesting withheld data receives 403. A REST request without a role keeps its normal app behavior. This is a local data policy, not authentication or a sandbox. Job-specific project/task binding, scratch ownership, budgets and restrictions on other tools are additional dispatcher requirements. A broader HTTP profile alone cannot enforce individual tuner jobs.

For a bound tuner job, `call_kiln_api` runs the supplied `jq_filter` on the JSON the job can read. It uses Kiln's jq evaluator in a worker with an empty environment and no access to host files. The service returns errors and continuation pages in their original shape. A continuation can retrieve the rest of a completed write.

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

To add a role, define its split and memory policies in `kiln_server/access/roles.py`, grant its group at the relevant decorators, and update declaration, route-inventory and end-to-end policy tests. Each role gets its own expiring response-file directory. Trusted setup discovers those paths from `GET /api/mcp/info`; a client should receive access only to its own files. Role-level separation still requires run/job isolation when two jobs use the same role.
