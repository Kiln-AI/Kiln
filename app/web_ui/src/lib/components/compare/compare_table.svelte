<script lang="ts">
  import { createEventDispatcher, tick } from "svelte"
  import type {
    ComparisonRow,
    Eval,
    PromptResponse,
    ProviderModels,
    TaskRunConfig,
  } from "$lib/types"
  import {
    group_by_section,
    scores_per_eval,
    SECTIONS,
    sort_rows,
    under_target_groups,
    type Change,
    type Confidence,
    type Section,
  } from "$lib/utils/compare/compare_rows"
  import {
    percent_difference,
    USAGE_METRICS,
    usage_value,
  } from "$lib/utils/compare/eval_scores"
  import { summary_rows } from "$lib/utils/compare/summary_rows"
  import type { EvalScoresState } from "$lib/stores/run_config_eval_scores"
  import type { KilnError } from "$lib/utils/error_handlers"
  import Warning from "$lib/ui/warning.svelte"
  import ChangeArrow from "./change_arrow.svelte"
  import CompareColumnHead, {
    baseline_column_class,
  } from "./compare_column_head.svelte"
  import CompareRow from "./compare_row.svelte"
  import CompareRuns, { type RunStates } from "./compare_runs.svelte"
  import CompareSectionHead from "./compare_section_head.svelte"

  export let project_id: string
  export let task_id: string
  export let run_configs: TaskRunConfig[]
  export let model_info: ProviderModels | null
  export let prompts: PromptResponse | null
  export let evals: Eval[]
  export let baseline_id: string | null
  export let candidate_ids: string[]
  export let rows: ComparisonRow[]
  /** Whether `rows` say what changed. Without it they're shown in one block. */
  export let has_changes: boolean
  export let confidence: Confidence
  /** Why there are no changes to show, when the comparison failed. */
  export let error: KilnError | null
  export let eval_scores: EvalScoresState
  export let on_run_complete: (run_config_id: string) => void

  const dispatch = createEventDispatcher<{
    retry: void
    hide_eval: { eval_id: string }
  }>()

  const section_titles: Record<Section, string> = {
    improved: "Improved",
    mixed: "Mixed",
    regressed: "Regressed",
    no_change_under_target: "No Measurable Change, Under Target",
    no_change: "No measurable change",
    not_run: "Not run",
  }
  const section_info: Partial<Record<Section, string>> = {
    no_change_under_target:
      "Evals with no statistically significant change from the baseline, where a candidate is under the eval's target.",
  }

  const change_class: Record<Change, string> = {
    better: "font-medium text-compare-better-dark",
    worse: "font-medium text-compare-worse-dark",
    none: "",
  }

  // The Eval column stays in view when the table scrolls sideways.
  const label_class =
    "sticky left-0 z-10 border-b border-gray-100 bg-gray-50 pl-6 font-normal"
  const eval_head_class =
    "sticky left-0 z-20 border-b bg-gray-50 pl-6 text-sm font-medium text-base-content"
  const group_head_class =
    "bg-gray-50 px-3 pb-0 pt-4 text-xs font-medium text-gray-500"

  let open_summary = true
  let open_usage = false
  let open_sections: Record<Section, boolean> = {
    improved: true,
    mixed: true,
    regressed: true,
    no_change_under_target: true,
    no_change: false,
    not_run: false,
  }
  /** The priority groups that were opened or closed. The first starts open. */
  let toggled_groups: Record<number, boolean> = {}

  let table: HTMLTableElement | null = null
  let compare_runs: CompareRuns | null = null
  let run_states: RunStates = {}

  /** The cell whose Run button was used last. */
  let run_cell_id: string | null = null

  // The browser can't do this itself: a cell's button is replaced when its run
  // starts, and the dialogs aren't in the table.
  function focus_run_cell() {
    const cells = table?.querySelectorAll<HTMLElement>("td[data-cell]") ?? []
    const cell = [...cells].find((td) => td.dataset.cell === run_cell_id)
    // The cell's last button. One of its tooltip would come first.
    ;[...(cell?.querySelectorAll("button") ?? [])].pop()?.focus()
  }

  const focus_first_section_head = (options?: FocusOptions) =>
    table?.querySelector<HTMLElement>("button[aria-expanded]")?.focus(options)

  /** The button used goes away, so focus moves to the next row's. */
  async function hide_eval(eval_id: string) {
    const buttons = [
      ...(table?.querySelectorAll<HTMLElement>("[data-hide-eval]") ?? []),
    ]
    // Safari doesn't focus a button that's clicked, so there's none to move.
    const index = buttons.findIndex((b) => b === document.activeElement)
    const next = [
      ...buttons.slice(index + 1),
      ...buttons.slice(0, index).reverse(),
    ].find((b) => b.dataset.hideEval !== eval_id)
    dispatch("hide_eval", { eval_id })
    if (index === -1) return
    await tick()
    if (next) next.focus()
    else focus_first_section_head()
  }

  let retry_button: HTMLButtonElement | null = null

  /** Call it when a retry ends. Loading took the focus from the button. */
  export async function focus_after_retry() {
    await tick()
    if (document.activeElement !== document.body) return
    if (retry_button) retry_button.focus()
    // A chart appears above the table. Scrolling to the focus would skip it.
    else focus_first_section_head({ preventScroll: true })
  }

  let scrolled_sideways = false

  $: run_config_ids = baseline_id
    ? [baseline_id, ...candidate_ids]
    : candidate_ids
  $: columns = run_configs_by_id(run_configs, run_config_ids)
  $: run_config_names = Object.fromEntries(
    columns.map((config) => [config.id, config.name]),
  )
  $: n_columns = run_config_ids.length + 1

  $: sorted_rows = sort_rows(rows, candidate_ids)
  $: has_rows = sorted_rows.length > 0
  $: hint = missing_side_hint(baseline_id, candidate_ids)
  $: blocks = has_changes
    ? section_blocks(sorted_rows, candidate_ids, confidence)
    : [one_group(null, sorted_rows)]
  $: summary = summary_rows(
    sorted_rows,
    baseline_id,
    candidate_ids,
    confidence,
    eval_scores.scores,
  )
  $: n_scores_by_eval = scores_per_eval(rows)

  const MIN_EVAL_WIDTH_PX = 310
  // Fits a score, its bar and its arrow. Below it the table scrolls sideways.
  const MIN_CONFIG_WIDTH_PX = 230
  let table_width = 0
  // The Eval column gets 36% of the table next to two run configs, and less
  // next to more. On a smaller screen the table's classes give it 80% of this.
  $: eval_width_px = Math.max(
    MIN_EVAL_WIDTH_PX,
    (table_width * 1.35) / (1.75 + run_config_ids.length),
  )
  $: min_configs_width_px = MIN_CONFIG_WIDTH_PX * run_config_ids.length

  function run_configs_by_id(
    run_configs: TaskRunConfig[],
    ids: string[],
  ): TaskRunConfig[] {
    return ids.flatMap((id) => run_configs.find((c) => c.id === id) ?? [])
  }

  function missing_side_hint(
    baseline_id: string | null,
    candidate_ids: string[],
  ): string | null {
    if (!baseline_id) return "Select a baseline to see what changed."
    if (candidate_ids.length === 0) {
      return "Select a candidate to see what changed."
    }
    return null
  }

  type Block = {
    /** Null for the one block of a table that can't tell what changed. */
    section: Section | null
    n_rows: number
    groups: RowGroup[]
  }
  type RowGroup = {
    /** Null when the block's rows aren't in groups. */
    head: { priority: number; title: string } | null
    rows: ComparisonRow[]
  }

  function one_group(section: Section | null, rows: ComparisonRow[]): Block {
    return { section, n_rows: rows.length, groups: [{ head: null, rows }] }
  }

  function section_blocks(
    rows: ComparisonRow[],
    candidate_ids: string[],
    confidence: Confidence,
  ): Block[] {
    const by_section = group_by_section(rows, candidate_ids, confidence)
    return SECTIONS.map((section): Block => {
      const section_rows = by_section[section]
      if (section !== "no_change_under_target") {
        return one_group(section, section_rows)
      }
      return {
        section,
        n_rows: section_rows.length,
        groups: under_target_groups(section_rows, candidate_ids).map(
          ({ rows, ...head }) => ({ head, rows }),
        ),
      }
    }).filter(({ n_rows }) => n_rows > 0)
  }

  function is_group_open(
    { head }: RowGroup,
    index: number,
    toggled_groups: Record<number, boolean>,
  ): boolean {
    return head === null || (toggled_groups[head.priority] ?? index === 0)
  }
</script>

{#if run_config_ids.length === 0}
  <div class="rounded-lg border px-6 py-12 text-center text-gray-500">
    <svg
      class="mx-auto mb-4 h-12 w-24"
      viewBox="0 0 1730 800"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <path
        d="M140 400C140 283.438 140 225.159 158.148 180.638C174.11 141.477 199.582 109.638 230.911 89.6844C266.527 67 313.151 67 406.4 67H539.6C632.85 67 679.473 67 715.091 89.6844C746.42 109.638 771.891 141.477 787.852 180.638C806 225.159 806 283.438 806 400C806 516.562 806 574.842 787.852 619.364C771.891 658.525 746.42 690.364 715.091 710.314C679.473 733 632.85 733 539.6 733H406.4C313.151 733 266.527 733 230.911 710.314C199.582 690.364 174.11 658.525 158.148 619.364C140 574.842 140 516.562 140 400Z"
        stroke="currentColor"
        stroke-width="50"
      />
      <path
        d="M924 400C924 283.438 924 225.159 942.148 180.638C958.11 141.477 983.582 109.638 1014.91 89.6844C1050.53 67 1097.15 67 1190.4 67H1323.6C1416.85 67 1463.47 67 1499.09 89.6844C1530.42 109.638 1555.89 141.477 1571.85 180.638C1590 225.159 1590 283.438 1590 400C1590 516.562 1590 574.842 1571.85 619.364C1555.89 658.525 1530.42 690.364 1499.09 710.314C1463.47 733 1416.85 733 1323.6 733H1190.4C1097.15 733 1050.53 733 1014.91 710.314C983.582 690.364 958.11 658.525 942.148 619.364C924 574.842 924 516.562 924 400Z"
        stroke="currentColor"
        stroke-width="50"
        stroke-dasharray="100 100"
      />
    </svg>
    <div class="mb-2 text-lg font-medium text-base-content">
      Select run configurations to compare
    </div>
    <div>
      Choose run configurations from the dropdowns above to see a detailed
      comparison
    </div>
  </div>
{:else}
  <div
    class="overflow-x-auto rounded-lg border"
    bind:clientWidth={table_width}
    on:scroll={(event) =>
      (scrolled_sideways = event.currentTarget.scrollLeft > 0)}
  >
    <!-- Once scrolled, a line marks where columns pass under the Eval column. -->
    <table
      bind:this={table}
      class="table table-fixed border-separate border-spacing-0 [--eval-width:calc(var(--full-eval-width)*0.8)] 2xl:[--eval-width:var(--full-eval-width)] {scrolled_sideways
        ? '[&_th.sticky]:shadow-[1px_0_0_theme(colors.gray.300)]'
        : ''}"
      style="--full-eval-width: {eval_width_px}px; min-width: calc(var(--eval-width) + {min_configs_width_px}px)"
    >
      <colgroup>
        <col style="width: var(--eval-width)" />
      </colgroup>
      <thead>
        {#if baseline_id}
          <tr>
            <th scope="col" rowspan="2" class="{eval_head_class} align-bottom">
              Eval
            </th>
            <th scope="col" class="{group_head_class} {baseline_column_class}">
              <div class="border-b border-gray-300 pb-2 text-center">
                Baseline
              </div>
            </th>
            {#if candidate_ids.length > 0}
              <th
                scope="col"
                colspan={candidate_ids.length}
                class={group_head_class}
              >
                <div class="flex justify-center border-b border-gray-300 pb-2">
                  <!-- Stays in view when the table scrolls sideways. -->
                  <span
                    class="sticky left-[calc(var(--eval-width)+1.5rem)] right-6"
                  >
                    Compared to Baseline
                  </span>
                </div>
              </th>
            {/if}
          </tr>
        {/if}
        <tr>
          {#if !baseline_id}
            <th scope="col" class={eval_head_class}>Eval</th>
          {/if}
          {#each columns as run_config (run_config.id)}
            <CompareColumnHead
              {project_id}
              {task_id}
              {run_config}
              {model_info}
              {prompts}
              is_baseline={run_config.id === baseline_id}
            />
          {/each}
        </tr>
      </thead>

      {#if error || hint}
        <tbody>
          <tr>
            <td colspan={n_columns} class="border-b px-6 py-4">
              <div class="sticky left-6 flex w-fit items-center gap-6">
                {#if error}
                  <Warning
                    warning_message={`Could not compare these run configurations, so changes aren't shown. ${error.getMessage()}`}
                  />
                  <button
                    bind:this={retry_button}
                    type="button"
                    class="btn btn-sm"
                    on:click={() => dispatch("retry")}
                  >
                    Retry
                  </button>
                {:else}
                  <Warning
                    warning_message={hint}
                    warning_color="gray"
                    warning_icon="info"
                  />
                {/if}
              </div>
            </td>
          </tr>
        </tbody>
      {/if}

      {#if has_rows}
        {#if has_changes}
          <tbody>
            <CompareSectionHead columns={n_columns} bind:open={open_summary}>
              Summary
            </CompareSectionHead>
            {#if open_summary}
              {#each summary as row (row.title)}
                <tr>
                  <th scope="row" class="{label_class} py-2">{row.title}</th>
                  <td
                    class="border-b border-gray-100 py-2 text-center {baseline_column_class} {!row.baseline_cell ||
                    row.baseline_cell.is_empty
                      ? 'text-gray-500'
                      : ''}"
                  >
                    {row.baseline_cell?.text ?? "–"}
                  </td>
                  {#each row.cells as { text, change, arrow, is_empty }, i (candidate_ids[i])}
                    <td class="border-b border-gray-100 py-2">
                      <div class="flex items-center justify-center gap-2">
                        {#if change !== "none"}
                          <ChangeArrow {change} direction={arrow} />
                        {/if}
                        <span
                          class={is_empty
                            ? "text-gray-500"
                            : change_class[change]}
                        >
                          {text}
                          {#if row.is_neutral_title && change !== "none"}
                            <span class="sr-only">{change}</span>
                          {/if}
                        </span>
                      </div>
                    </td>
                  {/each}
                </tr>
              {/each}
            {/if}
          </tbody>
        {/if}

        {#each blocks as block (block.section)}
          {@const is_open =
            block.section === null || open_sections[block.section]}
          {#each block.groups as group, i (group.head?.priority ?? null)}
            <tbody>
              {#if block.section !== null && i === 0}
                <CompareSectionHead
                  columns={n_columns}
                  info={section_info[block.section] ?? null}
                  bind:open={open_sections[block.section]}
                >
                  {block.n_rows}
                  {section_titles[block.section]}
                </CompareSectionHead>
              {/if}
              {#if is_open && group.head}
                {@const { priority, title } = group.head}
                <CompareSectionHead
                  columns={n_columns}
                  nested
                  open={is_group_open(group, i, toggled_groups)}
                  on:toggle={(event) =>
                    (toggled_groups[priority] = event.detail.open)}
                >
                  {title}
                </CompareSectionHead>
              {/if}
              {#if is_open && is_group_open(group, i, toggled_groups)}
                {#each group.rows as row (`${row.eval_id}::${row.score_key}`)}
                  <CompareRow
                    {project_id}
                    {task_id}
                    {row}
                    {run_config_ids}
                    {run_config_names}
                    {baseline_id}
                    {confidence}
                    evaluator={evals.find((e) => e.id === row.eval_id) ?? null}
                    show_score_name={n_scores_by_eval[row.eval_id] > 1}
                    {run_states}
                    on:run={(event) => {
                      run_cell_id = event.detail.cell_id
                      compare_runs?.open(event.detail.run)
                    }}
                    on:show_cases
                    on:hide_eval={(event) => hide_eval(event.detail.eval_id)}
                    on:rename_score
                  />
                {/each}
              {/if}
            </tbody>
          {/each}
        {/each}
      {/if}

      <tbody>
        <CompareSectionHead columns={n_columns} bind:open={open_usage}>
          Cost, Latency &amp; Token Usage
        </CompareSectionHead>
        {#if open_usage}
          {#each USAGE_METRICS as metric (metric.key)}
            <tr>
              <th scope="row" class="{label_class} py-3">
                Avg {metric.label}{metric.unit ? ` (${metric.unit})` : ""}
              </th>
              {#each run_config_ids as id (id)}
                {@const value = usage_value(eval_scores.scores[id], metric.key)}
                {@const difference =
                  baseline_id && id !== baseline_id
                    ? percent_difference(
                        usage_value(
                          eval_scores.scores[baseline_id],
                          metric.key,
                        ),
                        value,
                      )
                    : null}
                <td
                  class="border-b border-gray-100 py-3 text-center {id ===
                  baseline_id
                    ? baseline_column_class
                    : ''}"
                >
                  {#if value !== null}
                    <div class="tabular-nums">{metric.format(value)}</div>
                    {#if difference !== null}
                      <div class="mt-0.5 text-xs text-gray-500">
                        {difference}
                      </div>
                    {/if}
                  {:else if eval_scores.errors[id]}
                    <span class="text-error">Error</span>
                  {:else}
                    –
                  {/if}
                </td>
              {/each}
            </tr>
          {/each}
        {/if}
      </tbody>
    </table>
  </div>
{/if}

<CompareRuns
  bind:this={compare_runs}
  bind:states={run_states}
  {project_id}
  {task_id}
  {on_run_complete}
  on:close={focus_run_cell}
/>
