---
status: complete
---

# Phase 1: Move the Pages

## Overview

Every page whose place changes gets its new path, every old path redirects, and every new name is in: in the web app, the API's one group name, Harness Tuner and the Kiln skill. It's a move with renames. No known feature change is part of this phase.

What later phases do, and this one leaves alone: the sidebar's order and its Configs item (2), the chart's place, subtitle and the selection limit (3), the order and links of the cards on Optimize and its subtitle (4), the Task column, the layout of Add Tools and the Beta badge (5).

`(app)` is `app/web_ui/src/routes/(app)`, `lib` is `app/web_ui/src/lib`.

## Steps

### 1. Move the files

`git mv` first, then edit:

| From | To |
|---|---|
| `(app)/optimize/[project_id]/[task_id]/+page.svelte`, `page.test.ts` | `(app)/run_configs/[project_id]/[task_id]/` |
| `…/run_config/create/+page.svelte` | `(app)/run_configs/[project_id]/[task_id]/create/` |
| `…/run_config/[run_config_id]/+page.svelte` | `(app)/run_configs/[project_id]/[task_id]/[run_config_id]/` |
| `…/experiment_lineage/*` | `(app)/optimize/[project_id]/[task_id]/experiment_evolution/` |
| `(app)/tools/[project_id]/kiln_task_tools/+page.svelte` | `(app)/sub_agents/[project_id]/` |
| `(app)/tools/[project_id]/add_tools/kiln_task/` | `(app)/sub_agents/[project_id]/add/` |
| `(app)/tools/[project_id]/kiln_task/[tool_server_id]/+page.svelte` | `(app)/sub_agents/[project_id]/[tool_server_id]/` |

Each new folder has a `+page.ts` with `prerender = false`.

### 2. Links: `lib/utils/link_builder.ts`

```ts
run_configs_link(project_id: string, task_id: string): string
create_run_config_link(project_id, task_id, params?: { model?, prompt_id?, skill_id? }): string
run_config_link(project_id, task_id, run_config_id): string
run_configs_breadcrumb(project_id: string, task_id: string | null): { label: string; href: string }
sub_agents_link(project_id): string
add_sub_agent_link(project_id, params?: { name?, description?, task_id?, run_config_id? }): string
sub_agent_link(project_id, tool_server_id): string
```

- IDs go through `encodeURIComponent`. Optional parameters that are missing or empty are left out.
- `experiment_lineage_link` returns the new path. `tool_link` uses `sub_agent_link` for `kiln_task::` IDs.
- `compare_run_configs_link` writes `from=run_configs`, and leaves out `models` and `columns` when there are no run configs.

### 3. Redirects

`lib/utils/moved_page.ts` has `redirect_moved_page(new_path: string, url: URL): never`, a 308 that keeps `url.search`. Each old folder keeps one `+page.ts` that calls it with a link from step 2. There are six: `run_config/create`, `run_config/[run_config_id]`, `experiment_lineage`, `kiln_task_tools`, `add_tools/kiln_task` and `kiln_task/[tool_server_id]`. (`/optimize/{p}/{t}` still opens Optimize, so it has none.)

### 4. Pages

- **Run Configs:** today's page without the strategies. New title and subtitle, "All Run Configs" with its text, and Create Run Config in `AppPage`'s `action_buttons`, as the main button. Compare uses `compare_run_configs_link`.
- **Optimize:** a new `+page.svelte` with today's title and cards, under "Manual Tuning". It loads nothing. "Compare Models" becomes "Try Other Models".
- **Experiment Evolution:** title, empty state, Assistant context.
- **Sub-Agents, Add Sub-Agent, one sub-agent:** the names in `functional_spec.md`, and the form's texts from `comps/new/add_sub_agent.webp`.
- **Compare:** "Experiment Evolution" button. The breadcrumb accepts `run_configs` and `optimize`. The chart's title is "Compare Overview". Its new subtitle links to Compare, so it waits for the chart's move.
- **Tools list, Add Tools, tool picker:** new names and links.

### 5. Breadcrumbs and callers

- Each page with a written-out "Optimize" breadcrumb uses `run_configs_breadcrumb`, except Experiment Evolution. Pages without a task in their path keep passing `$ui_state.current_task_id`.
- `run_config_summary.svelte`, `tools_selector.svelte`, `trace/tool_call.svelte`, `skill_form.svelte`, `prompt_form.svelte`, the Prompts list, Models, the graph's empty state, and both clone actions use the link builders.

### 6. Sidebar, only what the moves break

- `/run_configs` highlights Optimize and `/sub_agents` highlights Tools, as the same pages do today, until Phase 2 gives them items.
- "Fine Tune" becomes "Fine Tunes" in both sidebars.

### 7. API

`tool_api.py`: `set_name="Kiln Tasks as Sub-Agents"`, the same text as `empty_group_label` in `tools_selector.svelte`.

### 8. Harness Tuner

- `onboarding/kiln_urls.py`: `run_configs` returns `/run_configs/{p}/{t}`.
- `tui/model/links.py`: the new path in `lineage_url`, `from=run_configs` in `compare_url`.
- `tui/model/words.py`, `cards.py`: "Experiment Evolution".
- `README.md`, `docs/your-own-task.md`, then `launcher/sync_readme.py`.

### 9. The Kiln skill

- The new paths and names in `references/knowledge/` and `references/client_guidance/`. "Optimize (run configs)" in `using_kiln_from_chat.md` becomes Run Configs and Optimize, and Sub-Agents joins the list. `references/docs/` stays: it's a copy of the published articles.
- Run Configs joins the table of pages with test scores in `train_val_test.md`, and `TEST_SPLIT_READERS` in `skill_checks/tree_check.py`. The pages under it, for one run config, have no scores, so linking to them doesn't need the split rule.
- `_APP_PATH` in `tree_check.py` learns the two new top-level paths.

### 10. Other docs

`.agents/frontend_design_guide.md` and `app/mcp/backlog.md` name the graph.

## Component plan

Moved pages keep their controls. Elements that change:

| Element | House control | Sibling | Custom |
|---|---|---|---|
| Header of Run Configs, with Create Run Config | `AppPage`, `action_buttons` | Prompts list | |
| Header of the list, with Compare | Today's markup, moved | Optimize today | Kept as it is |
| Manual Tuning on Optimize | Today's heading and `FeatureCarousel` | Optimize today | Kept as it is. Phase 4 replaces it |
| Fields of Add Sub-Agent | `FormContainer`, `FormElement` | Edit Task | |

## Tests

- `link_builder.test.ts`: each new function, IDs with `/`, `%` and `::`, optional parameters left out, Compare without run configs, `from=run_configs`, sub-agent IDs in `tool_link`, the breadcrumb.
- `lib/utils/moved_page.test.ts`: one table, each old route's `load` throws a 308 to the new path, with the query string and decoded parameters encoded again.
- Run Configs `page.test.ts` (moved): the header's button and dialog, the link to Experiment Evolution, the row menu, a row opens its page, Compare's URL, 6 selected at most.
- Optimize `page.test.ts` (new): the heading, all seven cards, no list.
- Sub-Agents tests (new): the list's names, empty state, error and links; the form's labels, errors, prefilled values and where it goes after adding; the detail page's title, breadcrumb, clone and "Back to Sub-Agents".
- Compare `page.test.ts`: the breadcrumb for `run_configs`, `optimize` and nothing.
- Tool picker: "Create New" opens Add Sub-Agent, with the API's group name.
- Python: the group name in `test_tool_api.py`, Harness Tuner's link and text tests, the skill checks with a link to one run config and to the list.
- Playwright: `optimize-run-configs`, `tools-kiln-task-servers`, `tools-management`, `rag-configuration`, `fine-tuning`, `docs-library`, `compare_page`.
