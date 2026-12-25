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
    sort_rows,
    type Confidence,
  } from "$lib/utils/compare/compare_rows"
  import { radar_axes } from "$lib/utils/compare/radar_axes"
  import ChartLegend from "./chart_legend.svelte"

  export let rows: ComparisonRow[]
  export let baseline_id: string
  export let candidate_ids: string[]
  export let confidence: Confidence
  export let view_tag: string | null
  export let run_configs: TaskRunConfig[]
  export let model_info: ProviderModels | null
  export let prompts: PromptResponse | null
  export let eval_scores: EvalScoresState

  $: run_config_ids = [baseline_id, ...candidate_ids]
  $: series = chart_series(run_config_ids, run_configs, model_info, prompts)

  let hidden_ids: string[] = []
  let highlighted_id: string | null = null
  // A run config that's removed and picked again starts out shown.
  $: hidden_ids = hidden_ids.filter((id) => run_config_ids.includes(id))

  $: groups = group_by_section(
    sort_rows(rows, candidate_ids),
    candidate_ids,
    confidence,
  )
  $: axis_rows = chart_rows(groups, confidence)
  $: n_unchanged =
    groups.no_change_under_target.length + groups.no_change.length
  $: n_scores_by_eval = scores_per_eval(rows)

  function toggle(run_config_id: string) {
    hidden_ids = hidden_ids.includes(run_config_id)
      ? hidden_ids.filter((id) => id !== run_config_id)
      : [...hidden_ids, run_config_id]
  }
</script>

<div class="rounded-lg border p-6">
  <div class="text-xl font-bold">Radar Chart</div>
  <div class="text-sm text-gray-500">
    Compare the evaluation scores of the run configurations selected above.
  </div>

  {#if axis_rows.length > 0}
    <!-- The legend goes under the chart when the card has no room beside it.
         The chart takes the rest of its row, and the legend all of its own. -->
    <div class="mt-4 flex flex-wrap items-center gap-8">
      <div class="min-w-0 grow-[999] basis-[34rem] self-start">
        <CompareRadarChart
          axes={radar_axes(
            axis_rows,
            n_scores_by_eval,
            run_config_ids,
            eval_scores,
          )}
          {series}
          {hidden_ids}
          {highlighted_id}
        />
      </div>
      <div class="min-w-0 grow basis-64">
        <ChartLegend
          {series}
          {hidden_ids}
          on:toggle={(event) => toggle(event.detail.run_config_id)}
          on:highlight={(event) =>
            (highlighted_id = event.detail.run_config_id)}
        />
        {#if confidence !== "all" && n_unchanged > 0}
          <div class="mt-4 border-t pt-4 text-xs text-gray-500">
            {n_unchanged} did not change in a statistically significant manner
          </div>
        {/if}
      </div>
    </div>
  {:else if n_unchanged > 0}
    <ChartNoData
      title="No measurable change."
      message={`Select "${view_tag === null ? "Evals: All" : "Filter Unmeasurable: Off"}" to see scores without a statistically significant change.`}
    />
  {:else if rows.length === 0}
    <ChartNoData
      title={view_tag === null
        ? "All evals are hidden."
        : "All evals with this tag are hidden."}
      message={'Select "Hidden Evals" to show them again.'}
    />
  {:else}
    <ChartNoData
      title="No scores to compare."
      message="No candidate has a complete result for the evals shown."
    />
  {/if}
</div>
