---
name: subagents
description: |
  Sub-agents — Kiln Task as Sub-Agent (Subagents, multi-actor, subtasks). Load when: user says "sub agent", "subagent", "Subagents", "delegate to another task", "orchestrator", "multi-actor", or describes one task calling another. Owns the vocabulary mapping, 5-step setup workflow, and tool name/description guidance.
---
# Knowledge: Sub-Agents

In Kiln, **a "sub-agent" is a Kiln Task wired as a tool** that another Task can call. Same feature, many names users use:

| User says | Maps to |
|---|---|
| "sub agent", "sub-agent", "subagent", "Subagent", "Subagents" | Kiln Task as Sub-Agent |
| "Multi-Actor Interaction", "Kiln Task as Tool" (from the docs) | Kiln Task as Sub-Agent |
| "subtask", "delegate to another task", "orchestrator + worker" | Kiln Task as Sub-Agent |
| "agent that calls another agent" | Kiln Task as Sub-Agent |
| "tool that uses another model" (when user is on the Add Tools page) | Kiln Task as Sub-Agent |

Recognize any of these and load this file. Don't ask the user to clarify which Kiln feature they mean.

## When to use sub-agents

- **Multi-actor pattern:** an orchestrator task delegates specialized work (e.g. a *TV Show Expert* delegates Futurama questions to a *Futurama Transcript QA* sub-agent).
- **Context management:** the sub-agent runs in its own context window; only its summarized result returns to the parent. Single biggest reason to reach for this pattern when the parent's context is bloating.

## Setup Workflow (5 steps)

1. **Sub-agent task** must already exist (the task that will be *called*). If not, create it first via Project Operations.
2. **Saved run config on the sub-agent task.** Sub-agents need a *saved* run config (not a transient one) so the parent gets deterministic behavior. Create via `POST /api/projects/{project_id}/tasks/{task_id}/run_configs`.
3. **Parent task + its own run config.** The task that will *do the calling*. Standard task creation flow.
4. **Wire the sub-agent in.** First list the existing wirings (`GET /api/projects/{project_id}/kiln_task_tools`) so you do not add a second copy. Draft `{name, description, task_id, run_config_id, is_archived: false}` and **show it to the user first** — sub-agent wiring adds a tool server to the project, so the user must agree. The name + description are what the parent model reads to decide when to invoke the sub-agent (see "Tool name & description guidance" below) — get those right with the user before you ask. On "yes / go", load `references/knowledge/api_docs/post_api_projects_project_id_kiln_task_tool.md` and `POST /api/projects/{project_id}/kiln_task_tool` with the approved body. Report the new tool server ID and link to `http://localhost:8757/sub_agents/{project_id}/{ts_id}`.
5. **Attach and iterate.** List the new tool on a new run config of the parent task (`references/knowledge/model_create_configs.md`). **Editing an existing wiring is the same gate:** changing a tool server's name/description/run_config via `PATCH /api/projects/{project_id}/edit_kiln_task_tool/{tool_server_id}` is also a project-structure mutation — draft the edit and ask the user first, never silently.

**MCP servers** are wired through `POST /api/projects/{project_id}/connect_local_mcp` and `POST /api/projects/{project_id}/connect_remote_mcp`; the flow is in `references/knowledge/tools.md`.

## Tool name & description guidance

The model that *calls* the sub-agent reads only the tool name + description to decide whether to invoke it. Quality matters:

- **Poor:** `search` — "Search for information"  *(what does it search?)*
- **Better:** `web_search` — "Search the web for information"  *(returns webpages? summaries?)*
- **Best:** `web_researcher` — "This tool can search and scrape the web for information. Ask it a question and it will research using the web, and reply with a summarized answer."

Aim for the third style: name a role, describe behavior, hint at input/output shape.

## API Docs

| Endpoint | Load |
|---|---|
| GET kiln task tools (list existing) | `references/knowledge/api_docs/get_api_projects_project_id_kiln_task_tools.md` |
| GET tasks compatible with a tool | `references/knowledge/api_docs/get_api_projects_project_id_tasks_compatible_with_tool.md` |
| POST add Kiln task tool *(wires sub-agent — load before step 4)* | `references/knowledge/api_docs/post_api_projects_project_id_kiln_task_tool.md` |
| PATCH edit Kiln task tool | `references/knowledge/api_docs/patch_api_projects_project_id_edit_kiln_task_tool_tool_server_id.md` |

## UI Deep Links

| Action | Link |
|---|---|
| View all sub-agents | `http://localhost:8757/sub_agents/{project_id}` |
| Add a sub-agent | `http://localhost:8757/sub_agents/{project_id}/add` |
| View one sub-agent | `http://localhost:8757/sub_agents/{project_id}/{ts_id}` |

## Further reading

- `references/docs/agents.md` — Multi-Actor Interaction section has the visual walkthrough.
- `references/knowledge/tools.md` — broader tool-server catalog (MCP local/remote, RAG, demo tools).

## See also

When and why, in the knowledge: `references/levers/tool_config.md`, `references/levers/new_tool.md`, `references/improving_agents/playbooks/fit-the-tool-layer-to-the-agent.md`, `references/improving_agents/playbooks/wrong-tool-chosen.md`, `references/improving_agents/playbooks/failure-at-a-tool-call.md`, `references/improving_agents/playbooks/malformed-tool-calls.md`, `references/improving_agents/playbooks/missing-context-the-agent-could-be-given.md`, `references/improving_agents/techniques/cap-and-preview-wrapper.md`, `references/improving_agents/techniques/cheap-reader-for-a-large-source.md`, `references/improving_agents/techniques/consolidate-tools.md`, `references/improving_agents/techniques/directive-in-the-tool-response.md`, `references/improving_agents/techniques/errors-the-agent-can-act-on.md`, `references/improving_agents/techniques/guard-tool-calls-at-the-boundary.md`, `references/improving_agents/techniques/new-tool-description.md`, `references/improving_agents/techniques/normalize-inputs-wrapper.md`, `references/improving_agents/techniques/remove-or-scope-tools.md`, `references/improving_agents/techniques/roll-up-tool.md`, `references/improving_agents/techniques/specialist-sub-agent-with-its-own-tools.md`, `references/improving_agents/techniques/thin-tool-definitions.md`, `references/improving_agents/smells/fixed-call-chain.md`, `references/improving_agents/smells/general-query-tool-without-a-guide.md`, `references/improving_agents/smells/repeated-identical-calls.md`, `references/improving_agents/smells/too-many-tools.md`, `references/improving_agents/smells/tool-definitions-crowd-the-context.md`, `references/improving_agents/smells/tool-results-flood-the-context.md`, `references/improving_agents/smells/tool-search.md`, `references/improving_agents/smells/tools-on-a-live-server.md`, `references/improving_agents/smells/unnecessary-tools.md`, `references/improving_agents/smells/very-long-tool-description.md`, `references/levers/sub_agent.md`, `references/improving_agents/techniques/fixed-return-form-for-a-sub-agent.md`, `references/improving_agents/techniques/deep-work-in-a-stronger-sub-agent.md`.
