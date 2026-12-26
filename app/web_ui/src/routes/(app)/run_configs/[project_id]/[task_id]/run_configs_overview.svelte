<script lang="ts">
  import { onMount } from "svelte"
  import CompareMetricsCard from "$lib/components/compare/compare_metrics_card.svelte"
  import { retry_scores } from "$lib/stores/retry_scores"
  import { create_run_config_eval_scores } from "$lib/stores/run_config_eval_scores"
  import { create_task_evals } from "$lib/stores/task_evals"
  import type {
    PromptResponse,
    ProviderModels,
    TaskRunConfig,
  } from "$lib/types"
  import Banner from "$lib/ui/banner.svelte"
  import CompareChartIcon from "$lib/ui/icons/compare_chart_icon.svelte"
  import {
    chart_metrics,
    has_values,
    scored_run_config_count,
    type ChartMetrics,
  } from "$lib/utils/compare/chart_metrics"
  import type { ChartUrlState } from "$lib/utils/compare/chart_url"
  import { rows_from_eval_scores } from "$lib/utils/compare/eval_scores"
  import { compare_run_configs_link } from "$lib/utils/link_builder"

  /** The stores are for one task, so another task needs a new component. */
  export let project_id: string
  export let task_id: string
  export let run_configs: TaskRunConfig[]
  export let model_info: ProviderModels | null
  export let prompts: PromptResponse | null
  export let axes: ChartUrlState

  const MIN_SCORED_RUN_CONFIGS = 2

  const eval_scores = create_run_config_eval_scores(project_id, task_id)
  const task_evals = create_task_evals(project_id, task_id)
  const { evals: eval_list, specs: spec_list } = task_evals

  onMount(() => {
    task_evals.load_evals()
    task_evals.load_specs()
  })

  $: run_config_ids = run_configs.flatMap((config) => config.id ?? [])
  $: eval_scores.load(run_config_ids)

  $: evals = $eval_list.data ?? []
  $: rows = rows_from_eval_scores(
    run_config_ids,
    $eval_scores.scores,
    evals,
    $spec_list.data ?? [],
  )
  $: metrics = chart_metrics(rows, run_config_ids, $eval_scores.scores)

  $: loading_evals = [$eval_list, $spec_list].some(
    ({ data, error }) => !data && !error,
  )
  $: loading_scores = run_config_ids.some(
    (id) => !$eval_scores.scores[id] && !$eval_scores.errors[id],
  )
  let has_loaded = false
  $: if (!loading_evals && !loading_scores) has_loaded = true
  // The scores of a new run config are added in place.
  $: loading = loading_evals || !has_loaded

  $: evals_error = $eval_list.error ?? $spec_list.error
  $: failed_run_config_id = run_config_ids.find((id) => $eval_scores.errors[id])
  $: scores_error = failed_run_config_id
    ? $eval_scores.errors[failed_run_config_id]
    : null

  $: needs_scores =
    !loading &&
    !evals_error &&
    !scores_error &&
    scored_run_config_count(metrics) < MIN_SCORED_RUN_CONFIGS

  /** What leaves the chart with none of its data. */
  function load_error_of(
    evals_error: string | null,
    scores_error: string | null,
    metrics: ChartMetrics,
  ): { title: string; detail: string } | null {
    if (evals_error) {
      return { title: "Could not load the evals.", detail: evals_error }
    }
    return scores_error && !has_values(metrics)
      ? { title: "Could not load the scores.", detail: scores_error }
      : null
  }

  $: evals_href = `/specs/${project_id}/${task_id}`
  $: next_step =
    evals.length === 0
      ? {
          description:
            "Create an eval, and score at least two run configs with it to start comparing.",
          button_label: "Create an Eval",
          href: `${evals_href}/select_template`,
        }
      : {
          description:
            "Score at least two run configs with an eval to start comparing.",
          button_label: "Open Evals",
          href: evals_href,
        }
</script>

{#if needs_scores}
  <Banner title="Compare Your Run Configs" {...next_step}>
    <div slot="icon" class="h-20 rounded-lg bg-blue-50 p-4">
      <CompareChartIcon />
    </div>
  </Banner>
{:else}
  <CompareMetricsCard
    {rows}
    {run_configs}
    {model_info}
    {prompts}
    eval_scores={$eval_scores}
    {loading}
    load_error={load_error_of(evals_error, scores_error, metrics)}
    compare_href={compare_run_configs_link(project_id, task_id, [])}
    on_retry={() => retry_scores(eval_scores, task_evals)}
    bind:x_axis={axes.x_axis}
    bind:y_axis={axes.y_axis}
    bind:x_log={axes.x_log}
    bind:y_log={axes.y_log}
  />
{/if}
