import * as echarts from "echarts"
import type { Size } from "./radar_geometry"

export type ChartCanvas = {
  chart: echarts.ECharts
  width: number
  font_family: string
}

/**
 * A Svelte action that puts an echarts chart in an element. `on_change` gets it
 * at the start and each time the width changes, and null when it's gone.
 */
export function chart_canvas(
  node: HTMLElement,
  on_change: (canvas: ChartCanvas | null) => void,
) {
  const font_family = getComputedStyle(node).fontFamily
  const chart = echarts.init(node)
  let width = node.clientWidth
  on_change({ chart, width, font_family })

  const resize_observer = new ResizeObserver(() => {
    // It's also called for the height, which the chart sets itself.
    if (node.clientWidth === width) return
    width = node.clientWidth
    on_change({ chart, width, font_family })
  })
  resize_observer.observe(node)
  return {
    destroy() {
      resize_observer.disconnect()
      chart.dispose()
      on_change(null)
    },
  }
}

export function draw_chart(
  chart: echarts.ECharts,
  option: echarts.EChartsOption,
  size: Size,
) {
  // What's faded when the option changes would stay faded.
  chart.dispatchAction({ type: "downplay" })
  chart.resize(size)
  chart.setOption(option, true)
}
