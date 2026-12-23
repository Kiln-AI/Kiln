// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte"
import { tick } from "svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import {
  demo_metric,
  demo_series,
} from "$lib/utils/compare/__tests__/metric_fixtures"
import type { Metric } from "$lib/utils/compare/chart_metrics"
import { metrics_height } from "$lib/utils/compare/metrics_geometry"
import { metrics_chart } from "$lib/utils/compare/pareto_front"

// jsdom has no canvas.
const { drawing } = vi.hoisted(() => ({
  drawing: {
    setOption: vi.fn(),
    dispatchAction: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
  },
}))
vi.mock("echarts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("echarts")>()),
  init: () => drawing,
}))

const CompareMetricsChart = (await import("./compare_metrics_chart.svelte"))
  .default

/** `a` and `b` are on the front, and `c` is beaten. */
const costs = new Map([["a", 1], ["b", 2], ["c", 3]]) // prettier-ignore
const qualities = new Map([["a", 1], ["b", 9], ["c", 5]]) // prettier-ignore
const cost: Partial<Metric> = {
  title: "Avg Cost",
  best_values: "lowest cost",
  values: costs,
}
const quality: Partial<Metric> = {
  title: "Avg Score",
  better: "higher",
  best_values: "highest scores",
  values: qualities,
}

function render_chart(x: Partial<Metric>, y: Partial<Metric>, ids = "abc") {
  const run_config_ids = [...ids]
  const { container, ...view } = render(CompareMetricsChart, {
    props: {
      chart: metrics_chart(demo_metric(x), demo_metric(y), run_config_ids, {
        x: true,
        y: false,
      }),
      series: run_config_ids.map((id) => demo_series(id)),
    },
  })
  return {
    ...view,
    text: container.textContent?.replace(/\s+/g, " ") ?? "",
  }
}

let on_resize: () => void
function set_width(width: number) {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width)
}

beforeEach(() => {
  cleanup()
  vi.clearAllMocks()
  set_width(900)
  vi.stubGlobal(
    "ResizeObserver",
    vi.fn((callback: () => void) => {
      on_resize = callback
      return { observe() {}, disconnect() {} }
    }),
  )
})

describe("CompareMetricsChart", () => {
  it("titles the axes with their metrics, and has a key for the front", () => {
    const { text } = render_chart(cost, quality)
    expect(screen.getByTitle("Avg Score").textContent).toBe("Avg Score")
    expect(screen.getByTitle("Avg Cost").textContent).toBe("Avg Cost")
    expect(text).not.toContain("is better")
    expect(text).toContain("Best")
    expect(text).toContain("Pareto front")
    expect(text).not.toContain("Reversed axis")
    expect(
      screen.getByRole("img", {
        name: "Scatter chart of Avg Score by Avg Cost. On the Pareto front: Config a, Config b.",
      }),
    ).toBeTruthy()
  })

  it("says so for an axis that's reversed", () => {
    expect(render_chart(quality, quality).text).toContain(
      "Reversed axis: highest scores on the left",
    )
    cleanup()
    expect(render_chart(cost, cost).text).toContain(
      "Reversed axis: lowest cost at the top",
    )
  })

  it("has no key when the front has no line", () => {
    const { text } = render_chart(cost, quality, "a")
    expect(text).toContain("Best")
    expect(text).not.toContain("Pareto front")
  })

  it("says nothing about better with an informational score", () => {
    const { text } = render_chart(cost, { ...quality, better: null })
    expect(text).not.toMatch(/Best|Pareto front|Reversed axis/)
    expect(
      screen.getByRole("img", {
        name: "Scatter chart of Avg Score by Avg Cost.",
      }),
    ).toBeTruthy()
  })

  it("draws itself again at a new width, and only then", async () => {
    render_chart(cost, quality)
    expect(drawing.resize).toHaveBeenLastCalledWith({
      width: 900,
      height: metrics_height(900),
    })
    on_resize()
    await tick()
    expect(drawing.setOption).toHaveBeenCalledTimes(1)

    set_width(400)
    on_resize()
    await tick()
    expect(drawing.setOption).toHaveBeenCalledTimes(2)
    expect(drawing.resize).toHaveBeenLastCalledWith({
      width: 400,
      height: metrics_height(400),
    })
  })

  it("lets go of the drawing when it's removed", () => {
    render_chart(cost, quality).unmount()
    expect(drawing.dispose).toHaveBeenCalledTimes(1)
  })
})
