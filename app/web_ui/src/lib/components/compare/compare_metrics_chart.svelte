<script lang="ts">
  import type { EChartsOption } from "echarts"
  import ArrowUpIcon from "$lib/ui/icons/arrow_up_icon.svelte"
  import InfoTooltip from "$lib/ui/info_tooltip.svelte"
  import {
    chart_canvas,
    draw_chart,
    type ChartCanvas,
  } from "$lib/utils/compare/chart_canvas"
  import type { ChartSeries } from "$lib/utils/compare/chart_series"
  import {
    metrics_height,
    metrics_layout,
  } from "$lib/utils/compare/metrics_geometry"
  import {
    metrics_option,
    tick_width_in,
  } from "$lib/utils/compare/metrics_option"
  import type { MetricsChart } from "$lib/utils/compare/pareto_front"
  import type { Size } from "$lib/utils/compare/radar_geometry"

  /** Has one point at least. */
  export let chart: MetricsChart
  /** Every run config of the chart's points. */
  export let series: ChartSeries[]

  /** Of the row above the chart. */
  const KEY_HEIGHT = 24

  let canvas: ChartCanvas | null = null

  $: width = canvas?.width ?? 0
  $: size = { width, height: metrics_height(width) }
  $: layout =
    canvas && metrics_layout(chart, size, tick_width_in(canvas.font_family))
  $: option =
    canvas && layout
      ? metrics_option(chart, series, layout, canvas.font_family)
      : null
  $: redraw(canvas, option, size)

  $: ({ x, y, front, has_best_corner, x_reversed, y_reversed } = chart)
  $: plot_edges = layout
    ? `padding-left: ${layout.plot.left}px; padding-right: ${size.width - layout.plot.right}px`
    : ""

  $: beside_plot = layout
    ? `height: ${layout.plot.bottom - layout.plot.top}px; margin-top: ${KEY_HEIGHT + layout.plot.top}px`
    : ""

  function redraw(
    canvas: ChartCanvas | null,
    option: EChartsOption | null,
    size: Size,
  ) {
    if (canvas && option) draw_chart(canvas.chart, option, size)
  }

  function describe({ x, y, front }: MetricsChart, series: ChartSeries[]) {
    const ids = front.flatMap((point) => point.run_config_ids)
    const names = ids.flatMap(
      (id) => series.find((one) => one.run_config_id === id)?.name ?? [],
    )
    const on_front =
      names.length > 0 ? ` On the Pareto front: ${names.join(", ")}.` : ""
    return `Scatter chart of ${y.title} by ${x.title}.${on_front}`
  }
</script>

<div class="flex">
  <!-- Reads from the bottom to the top, next to the axis. -->
  <div
    class="shrink-0 rotate-180 text-center text-sm [writing-mode:vertical-rl]"
    style={beside_plot}
  >
    <div class="flex max-h-full flex-wrap justify-center gap-1">
      <span class="max-h-full truncate font-medium" title={y.title}>
        {y.title}
      </span>
      {#if has_best_corner}
        <span class="inline-flex items-center gap-1.5 whitespace-nowrap">
          <span class="text-gray-500">({y.better} is better)</span>
          <span class="h-4 w-4 rotate-180"><ArrowUpIcon /></span>
        </span>
      {/if}
    </div>
    {#if y_reversed}
      <div class="text-xs text-gray-500">
        Reversed axis: {y.best_values} at the top
      </div>
    {/if}
  </div>

  <div class="min-w-0 grow">
    <div
      class="flex items-center justify-between gap-4 text-xs text-gray-500"
      style="height: {KEY_HEIGHT}px; {plot_edges}"
    >
      {#if has_best_corner}
        <div class="flex items-center gap-1">
          <div class="h-4 w-4 -rotate-45"><ArrowUpIcon /></div>
          Best
        </div>
      {/if}
      {#if front.length > 1}
        <div class="flex items-center gap-1.5">
          <svg
            class="h-3 w-5 text-base-content"
            viewBox="0 0 20 12"
            fill="none"
            aria-hidden="true"
          >
            <path
              d="M1 11H10V1H19"
              stroke="currentColor"
              stroke-width="1.5"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
          Pareto front
          <InfoTooltip
            tooltip_text="The run configs that no other run config beats on both metrics. It compares plain values, so a small difference may not be statistically significant."
            position="left"
            no_pad
          />
        </div>
      {/if}
    </div>

    <div
      use:chart_canvas={(changed) => (canvas = changed)}
      class="w-full"
      style="height: {size.height}px"
      role="img"
      aria-label={describe(chart, series)}
    ></div>

    <div class="mt-2 text-center text-sm" style={plot_edges}>
      <div class="flex flex-wrap items-center justify-center gap-x-1">
        <span class="flex min-w-0 max-w-full items-center gap-0.5">
          {#if has_best_corner}
            <span class="h-4 w-4 shrink-0 -rotate-90"><ArrowUpIcon /></span>
          {/if}
          <span class="truncate font-medium" title={x.title}>{x.title}</span>
        </span>
        {#if has_best_corner}
          <span class="whitespace-nowrap text-gray-500">
            ({x.better} is better)
          </span>
        {/if}
      </div>
      {#if x_reversed}
        <div class="mt-1 text-xs text-gray-500">
          Reversed axis: {x.best_values} on the left
        </div>
      {/if}
    </div>
  </div>
</div>
