---
status: complete
---

# Phase 4: Optimize

## Overview

Optimize gets its two parts: the Harness Tuner section with all its states and the experiment graphic, and Manual Tuning with seven cards. The page loads the task again, so a task ID that doesn't exist shows its error, as before the project. These are known feature changes 1 to 5.

`(app)` is `app/web_ui/src/routes/(app)`, `lib` is `app/web_ui/src/lib`. New files without a path are in `(app)/optimize/[project_id]/[task_id]/`.

## Steps

### 1. Parts that the graph page and the graphic share

- `git mv` `experiment_evolution/lineage_glyph.svelte` to `lib/components/lineage/lineage_glyph.svelte`. The canvas and the swatch import it from there.
- `lib/components/lineage/lineage_edges.svelte` (new) draws the edges at rest and the highlighted ones, with the canvas's own three `<path>`s, moved. The canvas uses it, and keeps its hovered path.

```ts
export let paths: ReturnType<typeof edge_path_groups>
```

- `lib/utils/lineage/lineage_layout.ts` exports `layout_edge_between`, and `lib/utils/lineage/lineage_glyph.ts` gets `DIMMED_OPACITY` from the canvas.

### 2. Pure logic

`tuner_readiness.ts`:

```ts
export type EvalStep = "ready" | "no_active_eval" | "no_judge" | "unknown"
export type TunerReadiness = {
  start_from: { name: string; is_default: boolean } | null
  evals: EvalStep
}
export function tuner_readiness(
  task: Task, run_configs: TaskRunConfig[], evals: Eval[] | null, specs: Spec[] | null,
): TunerReadiness
```

- The rules are `choose_baseline_rc` and `measurable_evals` in Harness Tuner's `setup.py`. A comment on each side names the other.
- The newest run config is compared by time, not by text: `created_at` has its writer's UTC offset. IDs break a tie, as in Harness Tuner.

`tuner_commands.ts`: `tuner_commands(project_id, task_id): string`, the two lines. An ID that doesn't match `/^[\w.-]+$/` goes in single quotes, with `'` written as `'\''`.

`optimizers.ts`: the order of the items under Configs. Add Tools opens `/tools/{p}`, Add Sub-Agents opens `sub_agents_link(p)`. Today's texts stay.

### 3. `experiment_graphic.svelte`

An SVG with a fixed list of 10 to 14 squares: their row and column on the graph page's grid, their parents (primary first), what changed, and whether they're a dead end.

- The page's graph runs top to bottom, and the graphic left to right. The edges are laid out with `layout_edge_between` in the page's direction, and a transform swaps x and y. The squares are placed with x and y swapped, not transformed, so a square with two changes keeps its left and right half.
- Scaled by 1.5. `LineageEdges` has `non-scaling-stroke`, so the lines are as thick as on the page.
- Edges to a dead end are at rest, all others are highlighted. The dead ends' squares have `DIMMED_OPACITY`.
- Labels "Today", "Best quality" and "Cheapest" in `text-xs fill-gray-500`, the class of the page's own label.
- `role="img"` with one label. Full width up to its natural width.

The positions are tuned by eye, next to a screenshot of the real page.

### 4. `harness_tuner_card.svelte`

```ts
export let project_id: string
export let task_id: string
/** Null while the evals load. */
export let readiness: TunerReadiness | null
export let has_evolution: boolean
```

- Two columns, 5fr and 4fr, with a line between them. They stack when the page is under 1024px wide. That's a container query, because the Assistant panel narrows the page and not the window. The white page has 96px of padding, so the query is on 926px of content.
- Left: title, text, graphic, "Docs & Demo" (a constant with the README's URL and a `TODO`) and "View Experiment Evolution".
- Right: the spinner, or the title, the two steps and what's below them, as in the functional spec's tables. An eval step that couldn't be checked has its number and no button, and doesn't count as missing.
- "Copy Commands" says "Copied" for two seconds. When the browser refuses, a `Warning` above the button says to copy by hand.

`lib/ui/output.svelte` gets `hide_copy`, off by default. The comp has no small copy button inside the block, because the blue button is right under it.

### 5. `manual_tuning.svelte`

`SettingsHeader` ("Manual Tuning", "Change one part of your agent yourself.") and a grid of cards: four in a row on a wide page, then two, then one. The markup of the card and its score bars moves here from `FeatureCarousel`, with the comp's sizes. No other page passes `metrics` to `FeatureCarousel`, so its score bars go away there.

### 6. `+page.svelte`

- Loads the task and, fresh, its run configs. The page's spinner shows until both are in, and its error when one fails.
- Loads the evals and specs with `create_task_evals`, at the same time. They only hold up the right side of the tuner's card.
- `has_evolution` is `build_lineage_graph(run_configs).edges.length > 0`.
- Subtitle "Make your agent better, cheaper or faster."
- The Assistant's context names Harness Tuner.

### 7. Docs

`visual_review.md`: a line for Optimize in a narrow page, where the tuner's columns stack.

## Component plan

Siblings: Compare's cards for the tuner's card, today's Optimize for the cards, Experiment Evolution for the graphic. The page's column owns the space between its two parts, 48px. Inside a column of the tuner's card it's 24px.

| Element | House control | Sibling | Custom |
|---|---|---|---|
| Page title, subtitle, docs link | `AppPage` | Run Configs | |
| Tuner's card, two columns | `rounded-lg border`, as on `compare_chart_card` | Compare | No control draws a card with two columns. The comp shows it |
| "Kiln Harness Tuner", "Ready to Tune" and other headings | | | `SettingsHeader` has one size, and the comp has three |
| Graphic | `LineageGlyph`, `LineageEdges` | Experiment Evolution | The SVG around them |
| Steps | | | No control draws a step with a mark, a text and a button |
| Step buttons, grey buttons, blue button | `btn btn-sm`, `btn btn-mid`, `btn-primary` once | Run Configs | |
| Commands | `Output` with `hide_copy` | Run page | |
| Copy refused | `Warning` | | |
| Spinner | `loading loading-spinner` | Run Configs | |
| "Manual Tuning" heading | `SettingsHeader` without its rule | Run Configs' list | |
| Cards | The documented card string | Today's Optimize | Score bars, moved from `FeatureCarousel` |

## Tests

- `tuner_readiness.test.ts`: the default, a default that no longer exists, the newest across UTC offsets and with a tie, no run config. Evals: active with a judge, inactive, without a spec, no judge, one of two with a judge, none, not loaded, specs not loaded.
- `tuner_commands.test.ts`: plain IDs, a space, `;`, `$`, `'`, a line break.
- `experiment_graphic.test.ts`: one image with its label, 10 to 14 squares, one starting point, all three labels, the page's colors, dead ends dimmed, and everything inside the view box.
- `harness_tuner_card.test.ts`: each state's title, steps, buttons and links. Loading. Evals not checked, with and without a run config. Only the first missing step is blue. Copy: the text, "Copied" for two seconds, refused, and no clipboard. "View Experiment Evolution" with and without a parent. The docs link opens a new window.
- `manual_tuning.test.ts`: seven cards in order, where each goes, their score bars.
- Optimize `page.test.ts`: ready, a new task, evals that fail, evals that are slow while the rest shows, a task that doesn't exist, run configs that fail, a run config with a parent, a deleted parent, another task.
- `lineage_canvas.test.ts` stays as it is, except for its import.
- `output.test.ts`: `hide_copy`.
- Playwright, `optimize-run-configs.spec.ts`: Optimize for a new task shows both steps, and with a run config and an eval it shows the commands.
