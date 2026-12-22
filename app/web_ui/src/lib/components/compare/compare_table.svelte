<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import type {
    ComparisonRow,
    Eval,
    PromptResponse,
    ProviderModels,
    TaskRunConfig,
  } from "$lib/types"
  import {
    count_evals,
    group_by_section,
    scores_per_eval,
    SECTIONS,
    sort_rows,
    summary_counts,
    type Confidence,
    type Section,
    type SummaryCounts,
  } from "$lib/utils/compare/compare_rows"
  import {
    percent_difference,
    USAGE_METRICS,
    usage_value,
  } from "$lib/utils/compare/eval_scores"
  import type { EvalScoresState } from "$lib/stores/run_config_eval_scores"
  import type { KilnError } from "$lib/utils/error_handlers"
  import { plural } from "$lib/utils/plural"
  import Warning from "$lib/ui/warning.svelte"
  import CompareColumnHead from "./compare_column_head.svelte"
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
  /** The rows to show. Null until the first ones load. */
  export let rows: ComparisonRow[] | null
  /** Whether `rows` say what changed. Without it they're shown in one block. */
  export let has_changes: boolean
  export let confidence: Confidence
  export let view_tag: string | null
  /** Newer rows are on their way. */
  export let reloading: boolean
  /** Why there are no changes to show, when the comparison failed. */
  export let error: KilnError | null
  export let eval_scores: EvalScoresState
  export let on_run_complete: (run_config_id: string) => void

  const dispatch = createEventDispatcher<{ retry: void }>()

  const section_titles: Record<Section, string> = {
    improved: "Improved",
    mixed: "Mixed",
    regressed: "Regressed",
    not_run: "Not run",
    no_change: "No measurable change",
  }

  // The Eval column stays in view when the table scrolls sideways.
  const label_class =
    "sticky left-0 z-10 border-b border-gray-100 bg-gray-50 pl-6 font-normal"

  let open_summary = true
  let open_usage = true
  let open_blocks: Record<Block["id"], boolean> = {
    view: true,
    improved: true,
    mixed: true,
    regressed: true,
    not_run: false,
    no_change: false,
  }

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

  let scrolled_sideways = false

  $: run_config_ids = baseline_id
    ? [baseline_id, ...candidate_ids]
    : candidate_ids
  $: columns = run_configs_by_id(run_configs, run_config_ids)
  $: run_config_names = Object.fromEntries(
    columns.map((config) => [config.id, config.name]),
  )
  $: n_columns = run_config_ids.length + 2

  $: sorted_rows = sort_rows(rows ?? [], candidate_ids)
  $: has_rows = sorted_rows.length > 0
  $: hint = missing_side_hint(baseline_id, candidate_ids)
  $: show_sections = has_changes && view_tag === null
  $: blocks = show_sections
    ? section_blocks(sorted_rows, candidate_ids, confidence)
    : [
        {
          id: "view" as const,
          title: tag_title(view_tag, sorted_rows),
          rows: sorted_rows,
        },
      ]
  $: open_view(view_tag)
  $: counts = summary_counts(sorted_rows, candidate_ids, confidence)
  $: summary_sections = SECTIONS.filter(
    (section) => section !== "mixed" || candidate_ids.length > 1,
  )
  $: n_scores_by_eval = scores_per_eval(rows ?? [])

  // The label columns and one per run config, as shares of the table's width.
  const EVAL_SHARE = 1.35
  const PRIORITY_SHARE = 0.4
  // Fits a score, its bar and its arrow. Below it the table scrolls sideways.
  const MIN_CONFIG_WIDTH_PX = 230
  $: total_share = EVAL_SHARE + PRIORITY_SHARE + run_config_ids.length
  function column_width(share: number, total_share: number): string {
    return `width: ${(share / total_share) * 100}%`
  }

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
    /** "view" is the one block of a view with no sections. */
    id: Section | "view"
    /** Null for a block with no head, which is always open. */
    title: string | null
    rows: ComparisonRow[]
  }

  function section_blocks(
    rows: ComparisonRow[],
    candidate_ids: string[],
    confidence: Confidence,
  ): Block[] {
    const groups = group_by_section(rows, candidate_ids, confidence)
    return SECTIONS.filter((section) => groups[section].length > 0).map(
      (section) => ({
        id: section,
        title: `${groups[section].length} ${section_titles[section]}`,
        rows: groups[section],
      }),
    )
  }

  /** A tag's rows start open, whatever was closed on the last one. */
  function open_view(_: string | null) {
    open_blocks.view = true
  }

  function tag_title(
    view_tag: string | null,
    rows: ComparisonRow[],
  ): string | null {
    if (view_tag === null) return null
    const n_scores = plural(rows.length, "score")
    return `${view_tag} · ${n_scores} from ${plural(count_evals(rows), "eval")}`
  }

  function mixed_breakdown(counts: SummaryCounts): string {
    return [
      counts.mixed_better > 0 ? `${counts.mixed_better} better` : "",
      counts.mixed_worse > 0 ? `${counts.mixed_worse} worse` : "",
    ]
      .filter(Boolean)
      .join(", ")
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
    on:scroll={(event) =>
      (scrolled_sideways = event.currentTarget.scrollLeft > 0)}
  >
    <!-- Once scrolled, a line marks where columns pass under the Eval column. -->
    <table
      bind:this={table}
      class="table table-fixed border-separate border-spacing-0 {scrolled_sideways
        ? '[&_th.sticky]:shadow-[1px_0_0_theme(colors.gray.300)]'
        : ''}"
      style="min-width: {MIN_CONFIG_WIDTH_PX * total_share}px"
      aria-busy={reloading}
    >
      <colgroup>
        <col style={column_width(EVAL_SHARE, total_share)} />
        <col style={column_width(PRIORITY_SHARE, total_share)} />
        {#each run_config_ids as id (id)}
          <col style={column_width(1, total_share)} />
        {/each}
      </colgroup>
      <thead class={reloading ? "opacity-50" : ""}>
        <tr>
          <th
            scope="col"
            class="sticky left-0 z-20 border-b bg-gray-50 pl-6 text-sm font-medium text-base-content"
          >
            Eval
            {#if reloading && rows !== null}
              <span
                class="loading loading-spinner loading-xs ml-1 align-middle"
                role="status"
                aria-label="Loading"
              ></span>
            {/if}
          </th>
          <th
            scope="col"
            class="border-b bg-gray-50 text-center text-sm font-medium text-base-content"
          >
            Priority
          </th>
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
                    type="button"
                    class="btn btn-sm"
                    disabled={reloading}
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

      {#if rows === null}
        <tbody>
          <tr>
            <td colspan={n_columns} class="border-b py-16 text-center">
              <div class="loading loading-spinner loading-lg"></div>
              <div class="mt-2 text-gray-500">Loading evaluation scores...</div>
            </td>
          </tr>
        </tbody>
      {:else if has_rows}
        {#if show_sections}
          <tbody class={reloading ? "opacity-50" : ""}>
            <CompareSectionHead columns={n_columns} bind:open={open_summary}>
              Summary · Compared with {run_config_names[baseline_id ?? ""]}
            </CompareSectionHead>
            {#if open_summary}
              {#each summary_sections as section (section)}
                <tr>
                  <th scope="row" class="{label_class} py-2">
                    {section_titles[section]}
                  </th>
                  <td class="border-b border-gray-100 bg-gray-50"></td>
                  <td
                    class="border-b border-gray-100 py-2 text-center text-gray-500"
                  >
                    –
                  </td>
                  {#each candidate_ids as id (id)}
                    <td class="border-b border-gray-100 py-2 text-center">
                      <span class="font-medium">{counts[id][section]}</span>
                      {#if section === "mixed" && mixed_breakdown(counts[id])}
                        <span class="text-gray-500">
                          · {mixed_breakdown(counts[id])}
                        </span>
                      {/if}
                    </td>
                  {/each}
                </tr>
              {/each}
            {/if}
          </tbody>
        {/if}

        {#each blocks as block (block.id)}
          <tbody class={reloading ? "opacity-50" : ""}>
            {#if block.title !== null}
              <CompareSectionHead
                columns={n_columns}
                bind:open={open_blocks[block.id]}
              >
                {block.title}
              </CompareSectionHead>
            {/if}
            {#if block.title === null || open_blocks[block.id]}
              {#each block.rows as row (`${row.eval_id}::${row.score_key}`)}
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
                  on:hide_eval
                  on:rename_score
                />
              {/each}
            {/if}
          </tbody>
        {/each}
      {/if}

      <tbody class={reloading ? "opacity-50" : ""}>
        <CompareSectionHead columns={n_columns} bind:open={open_usage}>
          Average Usage &amp; Cost
        </CompareSectionHead>
        {#if open_usage}
          {#each USAGE_METRICS as metric (metric.key)}
            <tr>
              <th scope="row" class="{label_class} py-3">{metric.label}</th>
              <td class="border-b border-gray-100 bg-gray-50"></td>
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
                <td class="border-b border-gray-100 py-3 text-center">
                  {#if value !== null}
                    <div class="tabular-nums">{metric.format(value)}</div>
                    {#if difference !== null}
                      <div class="mt-0.5 text-xs text-gray-500">
                        {difference}
                      </div>
                    {/if}
                  {:else if eval_scores.loading[id]}
                    <div class="loading loading-spinner loading-sm"></div>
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
