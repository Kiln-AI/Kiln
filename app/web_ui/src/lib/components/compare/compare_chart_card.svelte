<script lang="ts">
  import ChartNoData from "$lib/components/chart_no_data.svelte"
  import CompareRadarChart from "$lib/components/compare_radar_chart.svelte"
  import type { EvalScoresState } from "$lib/stores/run_config_eval_scores"
  import type {
    ComparisonRow,
    PromptResponse,
    ProviderModels,
    TaskRunConfig,
  } from "$lib/types"
  import { chart_series } from "$lib/utils/compare/chart_series"
  import {
    chart_rows,
    group_by_section,
    scores_per_eval,
    SECTIONS,
    sort_rows,
    type Confidence,
  } from "$lib/utils/compare/compare_rows"
  import { radar_axes } from "$lib/utils/compare/radar_axes"
  import ChartLegend from "./chart_legend.svelte"
  import SlopeChart from "./slope_chart.svelte"

  export let rows: ComparisonRow[]
  export let baseline_id: string
  export let candidate_ids: string[]
  export let confidence: Confidence
  export let view_tag: string | null
  export let run_configs: TaskRunConfig[]
  export let model_info: ProviderModels | null
  export let prompts: PromptResponse | null
  export let eval_scores: EvalScoresState
  /** Newer rows are on their way. */
  export let reloading: boolean

  const MIN_RADAR_ROWS = 3

  $: run_config_ids = [baseline_id, ...candidate_ids]
  $: series = chart_series(run_config_ids, run_configs, model_info, prompts)
  $: baseline_series = series[0]
  $: candidate_series = series.slice(1)

  let hidden_ids: string[] = []
  let highlighted_id: string | null = null
  // A run config that's removed and picked again starts out shown.
  $: hidden_ids = hidden_ids.filter((id) => run_config_ids.includes(id))

  $: sorted_rows = sort_rows(rows, candidate_ids)
  $: groups = group_by_section(sorted_rows, candidate_ids, confidence)
  // The table's order: by section, except in a tag's view, which has none.
  $: table_order =
    view_tag === null
      ? SECTIONS.flatMap((section) => groups[section])
      : sorted_rows
  $: changed_rows = chart_rows(table_order, candidate_ids, confidence)
  $: n_unchanged = groups.no_change.length
  $: n_scores_by_eval = scores_per_eval(rows)

  $: chart = chart_for(changed_rows.length)
  let n_panel_rows = 1
  // A legend in the middle of several rows of panels would be out of sight.
  $: is_tall = chart === "slope" && n_panel_rows > 1

  function chart_for(n_changed: number): "radar" | "slope" | "empty" {
    if (n_changed === 0) return "empty"
    return n_changed < MIN_RADAR_ROWS ? "slope" : "radar"
  }

  function toggle(run_config_id: string) {
    hidden_ids = hidden_ids.includes(run_config_id)
      ? hidden_ids.filter((id) => id !== run_config_id)
      : [...hidden_ids, run_config_id]
  }
</script>

<div class="rounded-lg border p-6">
  <div class="text-xl font-bold">
    {chart === "slope" ? "Slope Chart" : "Radar Chart"}
  </div>
  <div class="text-sm text-gray-500">
    Compare the evaluation scores of the run configurations selected above.
  </div>

  <div class={reloading ? "opacity-50" : ""}>
    {#if chart === "empty"}
      {#if confidence === "all"}
        <ChartNoData title="No change." message={null} />
      {:else}
        <ChartNoData
          title={`No measurable change at ${confidence === "high" ? "High" : "Medium"} confidence.`}
          message="Select All to see less significant changes."
        />
      {/if}
    {:else}
      <!-- The legend goes under the chart when the card has no room beside it.
           The chart takes the rest of its row, and the legend all of its own. -->
      <div
        class="mt-4 flex flex-wrap gap-8 {is_tall
          ? 'items-start'
          : 'items-center'}"
      >
        <div class="min-w-0 grow-[999] basis-[34rem] self-start">
          {#if chart === "radar"}
            <CompareRadarChart
              axes={radar_axes(
                changed_rows,
                n_scores_by_eval,
                run_config_ids,
                eval_scores,
              )}
              {series}
              {hidden_ids}
              {highlighted_id}
            />
          {:else}
            <SlopeChart
              rows={changed_rows}
              {n_scores_by_eval}
              baseline={baseline_series}
              candidates={candidate_series}
              {confidence}
              {hidden_ids}
              bind:n_panel_rows
            />
          {/if}
        </div>
        <div class="min-w-0 grow basis-64">
          <ChartLegend
            {series}
            {hidden_ids}
            on:toggle={(event) => toggle(event.detail.run_config_id)}
            on:highlight={(event) =>
              (highlighted_id = event.detail.run_config_id)}
          />
          {#if n_unchanged > 0}
            <div class="mt-4 border-t pt-4 text-xs text-gray-500">
              {n_unchanged} did not change{confidence === "all"
                ? ""
                : " in a statistically significant manner"}
            </div>
          {/if}
        </div>
      </div>
    {/if}
  </div>
</div>
