// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte"
import { tick } from "svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import type { ChartSeries } from "$lib/utils/compare/chart_series"
import type { RadarAxis } from "$lib/utils/compare/radar_axes"
import { radar_height } from "$lib/utils/compare/radar_geometry"

// jsdom has no canvas.
const { chart } = vi.hoisted(() => ({
  chart: {
    setOption: vi.fn(),
    dispatchAction: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
  },
}))
vi.mock("echarts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("echarts")>()),
  init: () => chart,
}))

const CompareRadarChart = (await import("./compare_radar_chart.svelte")).default

const axes: RadarAxis[] = Array.from({ length: 5 }, (_, i) => ({
  name: `Axis ${i}`,
  suffix: "",
  values: {
    a: { share: 0.5, text: "50%" },
    b: { share: null, text: "Not run" },
  },
}))
const series: ChartSeries[] = ["a", "b"].map((run_config_id) => ({
  run_config_id,
  name: run_config_id,
  details: [],
  color: "#123456",
  dashed: false,
}))
const render_chart = () =>
  render(CompareRadarChart, {
    props: { axes, series, hidden_ids: [], highlighted_id: null },
  })
/** The run configs in the option that echarts got last. */
const drawn_ids = () =>
  chart.setOption.mock.lastCall?.[0].series.flatMap(
    ({ id }: { id?: string }) => id ?? [],
  )

let on_resize: () => void
function set_width(width: number) {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width)
}

beforeEach(() => {
  cleanup()
  vi.clearAllMocks()
  set_width(780)
  vi.stubGlobal(
    "ResizeObserver",
    vi.fn((callback: () => void) => {
      on_resize = callback
      return { observe() {}, disconnect() {} }
    }),
  )
})

describe("CompareRadarChart", () => {
  it("redraws without a run config that's hidden", async () => {
    const { component } = render_chart()
    expect(screen.getByRole("img", { name: /^Radar chart/ })).toBeTruthy()
    expect(drawn_ids()).toEqual(["a", "b"])
    await component.$set({ hidden_ids: ["a"] })
    expect(drawn_ids()).toEqual(["b"])
  })

  it("brings out one run config, and none again", async () => {
    const { component } = render_chart()
    await component.$set({ highlighted_id: "b" })
    expect(chart.dispatchAction).toHaveBeenLastCalledWith({
      type: "highlight",
      seriesName: "b",
    })
    await component.$set({ highlighted_id: null })
    expect(chart.dispatchAction).toHaveBeenLastCalledWith({ type: "downplay" })
    expect(chart.setOption).toHaveBeenCalledTimes(1)
  })

  it("stops fading the others when the one it brings out gets hidden", async () => {
    const { component } = render_chart()
    await component.$set({ highlighted_id: "b" })
    chart.dispatchAction.mockClear()

    await component.$set({ hidden_ids: ["b"] })
    const [first_downplay] = chart.dispatchAction.mock.invocationCallOrder
    const [redraw] = chart.setOption.mock.invocationCallOrder.slice(-1)
    expect(first_downplay).toBeLessThan(redraw)
    expect(chart.dispatchAction).not.toHaveBeenCalledWith(
      expect.objectContaining({ type: "highlight" }),
    )

    await component.$set({ hidden_ids: [] })
    expect(chart.dispatchAction).toHaveBeenLastCalledWith({
      type: "highlight",
      seriesName: "b",
    })
  })

  it("keeps one brought out when the data changes", async () => {
    const { component } = render_chart()
    await component.$set({ highlighted_id: "b" })
    chart.dispatchAction.mockClear()

    await component.$set({ axes: axes.slice(1) })
    expect(chart.setOption).toHaveBeenCalledTimes(2)
    expect(chart.dispatchAction).toHaveBeenLastCalledWith({
      type: "highlight",
      seriesName: "b",
    })
    const [last_highlight] =
      chart.dispatchAction.mock.invocationCallOrder.slice(-1)
    const [redraw] = chart.setOption.mock.invocationCallOrder.slice(-1)
    expect(last_highlight).toBeGreaterThan(redraw)
  })

  it("draws itself again at a new width, and as high as that needs", async () => {
    render_chart()
    const image = screen.getByRole("img")
    expect(image.style.height).toBe(`${radar_height(5, 780)}px`)

    set_width(400)
    on_resize()
    await tick()
    const size = { width: 400, height: radar_height(5, 400) }
    expect(image.style.height).toBe(`${size.height}px`)
    expect(chart.resize).toHaveBeenLastCalledWith(size)
    expect(chart.setOption.mock.lastCall?.[0].radar.center[0]).toBe(200)
  })

  it("lets go of the chart when it's removed", () => {
    render_chart().unmount()
    expect(chart.dispose).toHaveBeenCalledTimes(1)
  })
})
