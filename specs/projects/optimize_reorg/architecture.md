---
status: complete
---

# Architecture: Optimize Reorganization

How to build `functional_spec.md` and `ui_design.md`. Facts about the code were read in December 2026, so check them before relying on them. One document is enough: there's no new backend, and no part is complex on its own.

## Overview

It's nearly all web UI: files move, links change, and two sidebars get one source. The only new logic is small and pure: which state Optimize and Run Configs are in, and how to quote a command.

- **No API or data model change**, except one group name that people see.
- **Move, don't rewrite.** Use `git mv`, then edit. A reviewer should see a moved file as a move with a few changed lines.
- **Names in the code stay** (`lineage_*`, `kiln_task_tools`, `CompareMetricsCard`), even where the name on screen changes.

`(app)` below is `app/web_ui/src/routes/(app)`, and `lib` is `app/web_ui/src/lib`.

## Routes

| Move | To |
|---|---|
| `(app)/optimize/[project_id]/[task_id]/+page.svelte` and its list tests | `(app)/run_configs/[project_id]/[task_id]/` |
| `…/run_config/create/` | `(app)/run_configs/[project_id]/[task_id]/create/` |
| `…/run_config/[run_config_id]/` | `(app)/run_configs/[project_id]/[task_id]/[run_config_id]/` |
| `…/experiment_lineage/` | `(app)/optimize/[project_id]/[task_id]/experiment_evolution/` |
| `(app)/tools/[project_id]/kiln_task_tools/` | `(app)/sub_agents/[project_id]/` |
| `(app)/tools/[project_id]/add_tools/kiln_task/` | `(app)/sub_agents/[project_id]/add/` |
| `(app)/tools/[project_id]/kiln_task/[tool_server_id]/` | `(app)/sub_agents/[project_id]/[tool_server_id]/` |

Optimize gets a new `+page.svelte`. SvelteKit picks `create` and `add` over the `[id]` next to them.

### Redirects

Each old folder keeps one file, `+page.ts`, with no page next to it:

```ts
export const prerender = false

export const load: PageLoad = ({ params, url }) =>
  redirect_moved_page(sub_agents_link(params.project_id), url)
```

`lib/utils/moved_page.ts`:

```ts
/** Sends a link to a page's old path to its new one, with its query string. */
export function redirect_moved_page(new_path: string, url: URL): never {
  redirect(308, new_path + url.search)
}
```

This was tried in a copy of the app, in the dev server and in a production build. The new path opens with its query string, the browser's Back skips the old one, and nothing shows in between. It needs nothing from the desktop server: it already answers an unknown path with `404.html`, which starts the app.

### Links

All paths of moved pages come from `lib/utils/link_builder.ts`. No page writes them by hand.

```ts
run_configs_link(project_id, task_id): string
create_run_config_link(project_id, task_id, params?: { model?, prompt_id?, skill_id? }): string
run_config_link(project_id, task_id, run_config_id): string
sub_agents_link(project_id): string
add_sub_agent_link(project_id, params?: { name?, description?, task_id?, run_config_id? }): string
sub_agent_link(project_id, tool_server_id): string
```

- IDs are encoded with `encodeURIComponent`. The route's `params` are already decoded.
- `experiment_lineage_link` returns the new path. `tool_link` uses `sub_agent_link` for `kiln_task::` IDs.
- `compare_run_configs_link` writes `from=run_configs`, and the list uses it instead of building its own URL. With no run configs it leaves out `models` and `columns`, for the link on the chart.
- Compare's breadcrumb accepts `run_configs` and `optimize`.
- `from=optimize` on Prompts and Skills isn't a link to Optimize. `prompt_form.svelte` and `skill_form.svelte` test for that exact value. Don't change it.

Breadcrumbs: `run_configs_breadcrumb(project_id, task_id)` in the same file returns `{ label: "Run Configs", href }`, and replaces the written-out "Optimize" entry on every page under Run Configs. Pages without a task in their path keep passing `$ui_state.current_task_id`.

Callers that need a new link, besides breadcrumbs: `run_config_summary.svelte`, `tools_selector.svelte`, `trace/tool_call.svelte`, `skill_form.svelte`, `prompt_form.svelte`, the Prompts list, Models, the graph page's empty state, the clone actions on both detail pages, the Tools list, and Add Tools.

## Sidebar

Today the wide and the narrow sidebar each write out the same items. That's how one gets forgotten. Both now draw from one list.

`lib/ui/sidebar_nav.ts`:

```ts
export type SidebarItem = {
  label: string
  icon: ComponentType
  icon_props?: Record<string, unknown>
  /** The item is highlighted on the pages of these sections. */
  sections: Section[]
  href: (project_id: string | null, task_id: string | null) => string
  children?: SidebarItem[]
}

export const SIDEBAR_ITEMS: SidebarItem[]   // Run, Run Configs, Evals, Optimize, Dataset
export const ASSISTANT_ITEM: SidebarItem

/** Which section a page is in, by the start of its path. */
export function section_of(pathname: string): Section

/** Whether the item's children show: on its own pages and theirs. */
export function is_open(item: SidebarItem, section: Section): boolean
```

- `Section` gets `RunConfigs` and `SubAgents`. `section_of` replaces the `if` chain in `+layout.svelte`. Dataset lists both `Dataset` and `Generate`.
- **Wide:** a new `sidebar_item.svelte` in `(app)` draws one item and its children. `+layout.svelte` loops over the list. The bottom part stays in the layout, with Assistant between Jobs and Settings.
- **Narrow:** `sidebar_rail.svelte` loops over the same list with today's `SidebarRailItem`. `sidebar_rail_optimize_group.svelte` is deleted.
- Icons that are written into the layout today (Run, Prompts, Models) become files in `lib/ui/icons/`, like the others. New: `sub_agents_icon.svelte`.

## Run Configs

`+page.svelte` is the moved page. It loses the strategies, and gains `RunConfigsOverview` above the list. Its Create Run Config button moves to `AppPage`'s `action_buttons`, and opens the same dialog. `MAX_SELECTIONS` becomes `MAX_COLUMNS` from `compare_url.ts`.

**`run_configs_overview.svelte`**, in the same folder, owns the chart's data. All of it moves over from the Compare page: the eval scores store, the evals and specs store, `metrics_rows`, `metrics_loading`, `metrics_error` and `load_error_of`.

- Props: `project_id`, `task_id`, `run_configs`, `model_info`, `prompts`, and the four axis settings, bound.
- The stores are made once for a task. So the page wraps the component in `{#key}` on the project and task.
- `hidden_eval_ids` on `CompareMetricsCard` and `chart_metrics` goes away. Nothing hides evals here.
- It shows, in this order:

```
some of the evals, specs or scores haven't loaded for the first time  → card, loading
the evals or specs failed, or any run config's scores failed          → card (its own errors and Retry)
scored_run_config_count(metrics) < 2                                   → Banner
otherwise                                                              → card
```

After the first load, a retry or a new run config doesn't bring the first line back, as on Compare today.

`scored_run_config_count` is a new pure function in `chart_metrics.ts`: how many run configs have a value on any of the individual eval scores. Those values already need a complete eval, so a half-run eval doesn't count, and neither do cost and latency.

**URL.** The four chart fields move out of `compare_url.ts` into `lib/utils/compare/chart_url.ts`, with `read_chart_url` and `write_chart_url`. Same parameter names, defaults and tests. The page writes them with `goto(…, { replaceState: true, noScroll: true, keepFocus: true })`, as Compare does.

**Height.** `metrics_height` returns 330 at every width.

`retry_scores` moves from Compare's folder to `lib/stores/retry_scores.ts`, because both pages use it.

## Evals

The banner's `href` becomes `run_configs_link(project_id, task_id)`. Its chart drawing moves from the page into `lib/ui/icons/compare_chart_icon.svelte`, because the banner on Run Configs uses the same one.

## Compare

Remove the card and its data. Everything else stays, including two things that look removable:

- It still loads the specs. The table needs them when the comparison fails.
- It still loads the scores of every run config, and waits for them. Waiting only for the ones on the page would be faster, but it's not part of this project.

## Optimize

In `(app)/optimize/[project_id]/[task_id]/`:

| File | Holds |
|---|---|
| `+page.svelte` | Loads the task, run configs, evals and specs. Lays out the two parts |
| `harness_tuner_card.svelte` | The two columns, steps, commands and buttons |
| `experiment_graphic.svelte` | The picture |
| `manual_tuning.svelte` | The grid of cards |
| `optimizers.ts` | Today's list, in the new order, with one new name and two new links |
| `tuner_readiness.ts` | Which steps are done. Pure |
| `tuner_commands.ts` | The two lines. Pure |

```ts
export type EvalStep = "ready" | "no_active_eval" | "no_judge" | "unknown"

export type TunerReadiness = {
  /** The run config the tuner starts from: the default, else the newest. */
  start_from: { name: string; is_default: boolean } | null
  evals: EvalStep
}

/** `evals` and `specs` are null when they didn't load. */
export function tuner_readiness(
  task: Task, run_configs: TaskRunConfig[], evals: Eval[] | null, specs: Spec[] | null,
): TunerReadiness
```

- An eval is active when its spec's status is `active`, or when no spec points to it. It has a default judge when `current_config_id` is set. This is `measurable_evals` in Harness Tuner's `setup.py`. A comment in each names the other.
- A default run config that no longer exists counts as no default.
- Links to Experiment Evolution show when `has_experiment_evolution(run_configs)`, in `lineage_graph.ts`: the graph has at least one line to draw. That's the graph page's own test for its empty state. Run Configs and Compare use it too.
- The commands: an ID that matches `/^[\w.-]+$/` is written as it is. Any other goes in single quotes, with `'` inside written as `'\''`.
- The page's run configs are loaded fresh (`load_task_run_configs(…, true)`), as today: background jobs create some of them.

**The graphic** uses the graph page's own parts, so it can't drift from it: `LineageGlyph` draws the squares, `join_edge_paths` the curves, and `CHANGE_KIND_COLORS` the colors. `lineage_glyph.svelte` moves to `lib/components/lineage/`, because two pages use it. The positions are a fixed list in the file. It's an inline SVG with `role="img"` and one label.

**The docs link** is a constant with the README's URL (`https://github.com/Kiln-AI/Kiln/tree/main/app/harness-tuner#readme`) and a `TODO` comment to change it once there's a docs page. The Debug Detector check fails on a `TODO`, so it has to be settled before the merge: put in the docs page's URL, or take the comment out.

## Sub-Agents, Add Tools, Dataset, Assistant

- **Sub-Agents:** new texts, an `Intro` for the empty list, breadcrumbs and links in the moved files, and the Task column from `task_name`, which `KilnTaskToolDescription` already has.
- **The tool picker's group** is named by the API: `set_name` in `app/desktop/studio_server/tool_api.py`. `empty_group_label` in `tools_selector.svelte` must be the same text. Both change to "Kiln Tasks as Sub-Agents" in one commit.
- **Add Tools:** two `OptionList`s and the example bar replace `FeatureCarousel` and `KilnSection`. The example data and handlers stay in the page. `FeatureCarousel` stays, because Add Search Tool uses it.
- **Dataset:** one more entry in `action_buttons`, hidden while the dataset loads and when it's empty. The main Synthetic Data page gets a breadcrumb.
- **Assistant:** `connect_agent_hint.svelte` in `lib/ui/kiln_copilot/` is the one line on the welcome screen, which `chat_welcome.svelte` shows. The login screen, `assistant_pro_required.svelte`, is two `Intro`s. `Intro` gets an option for an outlined primary button, which is off for its other users. That's a change to a shared control, so it needs its own commit. Only the evals builder still uses `CopilotRequiredCard`.

## Harness Tuner

- `onboarding/kiln_urls.py`: `run_configs` returns `/run_configs/{p}/{t}`. `tui/model/links.py`: `lineage_url` returns the new path, and `compare_url` uses `from=run_configs`.
- `tui/model/words.py` and `cards.py`: "Experiment Graph" becomes "Experiment Evolution". Check the width of each line in the run screen's tests.
- `README.md` and `docs/your-own-task.md`. Then run `launcher/sync_readme.py`, which copies the README.
- The tuner ships with Kiln, so new tuner code never meets an older app.

## The Kiln skill

Follow the `knowledge-maintenance` skill. 14 files under `references/knowledge/` and `references/client_guidance/` have old links or names. `levers/index.md` and `levers/sub_agent.md` have old names.

- "Optimize (run configs)" in `using_kiln_from_chat.md` becomes two pages: Run Configs and Optimize.
- **Test scores:** add the Run Configs page to the table in `train_val_test.md`, and to `TEST_SPLIT_READERS` in `skill_checks/tree_check.py`. Leaving this out would let an agent open a page with test scores without knowing.
- `references/docs/` holds copies of the articles on docs.kiln.app. Don't edit them here.

## Errors

- A redirect can't fail on its own. When the project or the ID doesn't exist, the new page shows its own error, as the old one did.
- On Optimize, evals that don't load never hide the commands. Run configs that don't load show the page's error, as today.
- On Run Configs, a failed chart never hides the list.

## Tests

**Unit and component (vitest)**

| What | Cases |
|---|---|
| `link_builder` | Each new function, IDs with `/`, `%` and `::`, optional parameters, Compare without run configs |
| Each redirect | Its `load` throws a 308 to the new path with the query string. One table for all seven |
| `section_of` | The start of every path, `/run` against `/run_configs`, Synthetic Data, unknown paths |
| Both sidebars | The same labels in the same order. Folded and unfolded. The highlight on a nested page. Run Configs isn't highlighted with its child |
| `scored_run_config_count` | None, one, two on different evals, a half-run eval, only cost |
| Run Configs overview | The four states, a failed run config, Retry, a new run config, a task switch |
| Chart URL | Moved from Compare's tests, with the page's reload test |
| The list | Moved tests. 10 can be selected, not 11. Compare shows from two. Never two blue buttons |
| Links to Experiment Evolution | On Run Configs and Compare, with and without a parent |
| Sub-Agents | The empty list, and one with sub-agents. The form's button before and after a task is picked |
| `tuner_readiness` | Default, deleted default, newest, none. Active, inactive and spec-less evals. No judge. Not loaded |
| `tuner_commands` | Plain ID, space, `;`, `'` |
| Tuner card | Each state's title, steps and buttons. Copy works, and copy refused |
| Evals | The banner opens Run Configs |
| Optimize | "View Experiment Evolution" with and without a parent. Where each of the seven cards goes |
| Add Tools | Every choice once, and where each goes |
| Assistant | The two choices on the login screen and the "Also in" line on the welcome screen, on the page, in the side panel and in the dialog. No Beta badge |

**Python:** the group name in `test_tool_api.py`, the tuner's link and text tests, and the skill checks.

**End to end (Playwright):** update the specs that name old pages (`optimize-run-configs`, `tools-kiln-task-servers`, `tools-management`, `rag-configuration`, `fine-tuning`, `docs-library`, `compare_page`). Three new tests:

1. Every old path lands on its new page with its query string, and Back works.
2. From Run, each sidebar item can be clicked, in the wide and the narrow sidebar.
3. Run Configs goes from "Create Eval" to the chart once two run configs have scores.

**Before the last review,** this must find nothing except the redirects, the copied docs articles and old specs:

```bash
git grep -nE "experiment_lineage|kiln_task_tools/?[\"\`'?]|add_tools/kiln_task|/run_config/|Experiment (Lineage|Graph)|experiment history|Tasks? as Tools?|Compare Metrics"
```

Names in code and API paths will show up too. Go through those by eye.

## Risks

| Risk | What we do |
|---|---|
| Other branches edit files that move | Merge `main` before each phase. Phase 1 moves everything at once, so it only hurts once |
| A link is missed | The redirects catch it, and the search above finds it |
| An agent reads "moved" as "redesign" | The policy, the tags, and `git mv` first so extra changes stand out |
| The Compare chart ships from Compare first | It isn't in a release yet. If a release comes first, its links open Compare without the axes |

## Outside this repository

For the owner. None of it blocks the build.

- **docs.kiln.app:** articles that name the old menus or show the old screens. The new Harness Tuner page for "Docs & Demo".
- **The hosted Assistant** has its own instructions, with links into the app. The redirects cover them until they're updated.
- **The screenshot of the graph** in the Harness Tuner README shows the old title.
