<script lang="ts">
  import { tick } from "svelte"
  import ChartNoData from "$lib/components/chart_no_data.svelte"
  import type { EvalScoresState } from "$lib/stores/run_config_eval_scores"
  import type {
    ComparisonRow,
    PromptResponse,
    ProviderModels,
    TaskRunConfig,
  } from "$lib/types"
  import FancySelect from "$lib/ui/fancy_select.svelte"
  import SettingsHeader from "$lib/ui/settings_header.svelte"
  import {
    chart_metrics,
    default_y_key,
    DEFAULT_X_KEY,
    find_metric,
    has_values,
    metric_options,
    no_points_text,
    unshown_notes,
  } from "$lib/utils/compare/chart_metrics"
  import { chart_series } from "$lib/utils/compare/chart_series"
  import {
    fits_log_scale,
    metrics_chart,
  } from "$lib/utils/compare/pareto_front"
  import CompareMetricsChart from "./compare_metrics_chart.svelte"
  import LoadError from "./load_error.svelte"
  import LogScaleCheckbox from "./log_scale_checkbox.svelte"

  /** The scores of every run config. */
  export let rows: ComparisonRow[]
  export let run_configs: TaskRunConfig[]
  export let model_info: ProviderModels | null
  export let prompts: PromptResponse | null
  export let eval_scores: EvalScoresState
  /** The rows are on their way. */
  export let loading: boolean
  /** Why the chart has none of its data. */
  export let load_error: { title: string; detail: string } | null
  /** The page that compares run configs in detail. */
  export let compare_href: string
  /** Loads again what failed. */
  export let on_retry: () => Promise<void>
  /**
   * The metrics to start with, by key. Null for the default. Once one of them
   * is picked, these are the two on the chart.
   */
  export let x_axis: string | null
  export let y_axis: string | null
  /** Whether each axis has a log scale, with any metric that allows it. */
  export let x_log: boolean
  export let y_log: boolean

  let x_key: string = x_axis ?? DEFAULT_X_KEY
  let y_key: string | null = y_axis
  let default_y: string | null = null
  let y_select: FancySelect | null = null
  let retry_button: HTMLButtonElement | null = null

  $: run_config_ids = run_configs.flatMap((config) => config.id ?? [])
  $: metrics = chart_metrics(rows, run_config_ids, eval_scores.scores)
  $: retrying = run_config_ids.some(
    (id) => eval_scores.errors[id] && eval_scores.loading[id],
  )
  $: has_data = !loading && !load_error && has_values(metrics)
  $: options = metric_options(metrics)

  // The defaults wait for the scores that a retry loads one by one. Then they
  // stay, whatever new scores would lead to. They're only chosen again for a
  // metric that doesn't exist, such as a deleted eval's score in an old link.
  $: if (has_data && !find_metric(metrics, x_key)) x_key = DEFAULT_X_KEY
  $: if (has_data && !retrying && !find_metric(metrics, y_key)) {
    y_key = default_y = default_y_key(metrics)
  }

  $: x = find_metric(metrics, x_key)
  $: y = find_metric(metrics, y_key)

  // Both are set when either is picked: the other one's default can change as
  // evals are run and tagged.
  $: is_picked = x_key !== DEFAULT_X_KEY || y_key !== default_y
  $: if (y && (is_picked || x_axis || y_axis)) {
    x_axis = x_key
    y_axis = y_key
  }
  $: chart =
    x && y && metrics_chart(x, y, run_config_ids, { x: x_log, y: y_log })
  $: series = chart_series(run_config_ids, run_configs, model_info, prompts)
  $: points = chart?.points ?? []
  $: has_points = points.length > 0
  // Without any point, the text in place of the chart covers the other notes.
  $: notes =
    x && y
      ? unshown_notes(
          x,
          y,
          run_config_ids,
          Object.keys(eval_scores.errors),
        ).filter(({ didnt_load }) => didnt_load || has_points)
      : []

  async function retry() {
    const scrolled_to = window.scrollY
    await on_retry()
    await tick()
    // Loading took the focus from the button.
    if (document.activeElement !== document.body) return
    ;(retry_button ?? y_select)?.focus({
      preventScroll: window.scrollY !== scrolled_to,
    })
  }
</script>

<div class="rounded-lg border p-6">
  <!-- The selects go under the title when the card has no room beside it, and
       under each other when they don't fit in one row. -->
  <div class="flex flex-wrap items-start gap-x-8 gap-y-4">
    <div class="grow-[999]">
      <SettingsHeader title="Compare Overview" show_divider={false}>
        <svelte:fragment slot="subtitle">
          Weigh quality against cost and speed.
          <a href={compare_href} class="link">Compare in Detail</a>
        </svelte:fragment>
      </SettingsHeader>
    </div>
    {#if has_data && y}
      <div class="flex min-w-0 grow basis-[33rem] flex-wrap gap-2">
        <div class="min-w-0 grow basis-64">
          <FancySelect
            bind:this={y_select}
            aria_label="Y Axis"
            selected_prefix="Y Axis:"
            {options}
            bind:selected={y_key}
            select_class="select-sm"
          />
          <LogScaleCheckbox
            axis="Y Axis"
            bind:is_on={y_log}
            allowed={fits_log_scale(points, "y")}
          />
        </div>
        <div class="min-w-0 grow basis-64">
          <FancySelect
            aria_label="X Axis"
            selected_prefix="X Axis:"
            {options}
            bind:selected={x_key}
            select_class="select-sm"
          />
          <LogScaleCheckbox
            axis="X Axis"
            bind:is_on={x_log}
            allowed={fits_log_scale(points, "x")}
          />
        </div>
      </div>
    {/if}
  </div>

  {#if loading || (retrying && !y)}
    <div class="flex h-[300px] items-center justify-center">
      <div
        class="loading loading-spinner loading-lg"
        role="status"
        aria-label="Loading"
      ></div>
    </div>
  {:else if load_error}
    <div
      class="flex h-[300px] flex-col items-center justify-center gap-4"
      role="alert"
    >
      <LoadError
        title={load_error.title}
        detail={load_error.detail}
        on_retry={retry}
        bind:retry_button
      />
    </div>
  {:else if !has_data || !x || !y || !chart}
    <ChartNoData />
  {:else}
    {#if has_points}
      <div class="mt-4">
        <CompareMetricsChart {chart} {series} />
      </div>
    {:else}
      <ChartNoData
        title="No run configs to show."
        message={no_points_text(x, y)}
      />
    {/if}
    {#if notes.length > 0}
      <div
        class="mt-6 flex flex-col gap-2 border-t pt-4 text-xs text-gray-500 [overflow-wrap:anywhere]"
      >
        {#each notes as { text, didnt_load }}
          {#if didnt_load}
            <div class="flex items-center gap-4">
              {text}
              <button
                bind:this={retry_button}
                type="button"
                class="btn btn-sm"
                disabled={retrying}
                on:click={retry}
              >
                {#if retrying}
                  <span class="loading loading-spinner loading-xs"></span>
                {/if}
                Retry
              </button>
            </div>
          {:else}
            <div>{text}</div>
          {/if}
        {/each}
      </div>
    {/if}
  {/if}
</div>
