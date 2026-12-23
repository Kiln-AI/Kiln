<script lang="ts">
  import type { ECharts, EChartsOption } from "echarts"
  import {
    chart_canvas,
    draw_chart,
    type ChartCanvas,
  } from "$lib/utils/compare/chart_canvas"
  import type { ChartSeries } from "$lib/utils/compare/chart_series"
  import type { RadarAxis } from "$lib/utils/compare/radar_axes"
  import {
    radar_height,
    type Area,
    type Size,
  } from "$lib/utils/compare/radar_geometry"
  import { radar_option } from "$lib/utils/compare/radar_option"

  export let axes: RadarAxis[]
  export let series: ChartSeries[]
  export let hidden_ids: string[]
  /** The run config to bring out, with the others faded. */
  export let highlighted_id: string | null

  let canvas: ChartCanvas | null = null

  $: chart = canvas?.chart ?? null
  $: width = canvas?.width ?? 0
  $: size = { width, height: radar_height(axes.length, width) }
  $: option =
    canvas &&
    radar_option(
      axes,
      series,
      hidden_ids,
      size,
      canvas.font_family,
      window_area,
    )
  $: redraw(chart, option, size)
  $: visible_highlight =
    highlighted_id !== null && hidden_ids.includes(highlighted_id)
      ? null
      : highlighted_id
  // Again after each redraw, which clears it.
  $: if (chart && option) highlight(chart, visible_highlight)

  function redraw(
    chart: ECharts | null,
    option: EChartsOption | null,
    size: Size,
  ) {
    if (chart && option) draw_chart(chart, option, size)
  }

  function highlight(chart: ECharts, id: string | null) {
    chart.dispatchAction({ type: "downplay" })
    if (id !== null) {
      chart.dispatchAction({ type: "highlight", seriesName: id })
    }
  }

  /** The window without its edges, in the chart's coordinates. */
  function window_area(): Area {
    const margin = 8
    const { left = 0, top = 0 } = chart?.getDom().getBoundingClientRect() ?? {}
    return {
      left: margin - left,
      right: window.innerWidth - margin - left,
      top: margin - top,
      bottom: window.innerHeight - margin - top,
    }
  }
</script>

<div
  use:chart_canvas={(changed) => (canvas = changed)}
  class="w-full"
  style="height: {size.height}px"
  role="img"
  aria-label="Radar chart of the scores. The table has the same scores."
></div>
