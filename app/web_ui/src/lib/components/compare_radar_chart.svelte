<script lang="ts">
  import * as echarts from "echarts"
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

  let chart: echarts.ECharts | null = null
  let width = 0
  let font_family = "sans-serif"

  $: size = { width, height: radar_height(axes.length, width) }
  $: option =
    chart &&
    radar_option(axes, series, hidden_ids, size, font_family, window_area)
  $: redraw(chart, option, size)
  $: visible_highlight =
    highlighted_id !== null && hidden_ids.includes(highlighted_id)
      ? null
      : highlighted_id
  // Again after each redraw, which clears it.
  $: if (chart && option) highlight(chart, visible_highlight)

  function redraw(
    chart: echarts.ECharts | null,
    option: echarts.EChartsOption | null,
    size: Size,
  ) {
    if (!chart || !option) return
    // Lines that are faded when the option changes would stay faded.
    chart.dispatchAction({ type: "downplay" })
    chart.resize(size)
    chart.setOption(option, true)
  }

  function highlight(chart: echarts.ECharts, id: string | null) {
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

  function init_chart(node: HTMLElement) {
    font_family = getComputedStyle(node).fontFamily
    width = node.clientWidth
    const created = echarts.init(node)
    chart = created

    const resize_observer = new ResizeObserver(() => (width = node.clientWidth))
    resize_observer.observe(node)

    return {
      destroy() {
        resize_observer.disconnect()
        created.dispose()
        chart = null
      },
    }
  }
</script>

<div
  use:init_chart
  class="w-full"
  style="height: {size.height}px"
  role="img"
  aria-label="Radar chart of the scores that changed. The table has the same scores."
></div>
