import * as echarts from "echarts"
import { describe, expect, it } from "vitest"
import { demo_metric, demo_series } from "./__tests__/metric_fixtures"
import type { ChartSeries } from "./chart_series"
import type { Metric } from "./chart_metrics"
import { metrics_layout, point_position } from "./metrics_geometry"
import { metrics_option, tick_width_in } from "./metrics_option"
import { metrics_chart } from "./pareto_front"

const size = { width: 800, height: 400 }
const FRONT = "#161616"
const BEATEN = "#9ca3af"

type Places = Record<string, [x: number, y: number]>

/** Lower is better on x, and higher on y. `d` and `e` are beaten. */
const places: Places = {
  a: [10, 20],
  b: [30, 50],
  c: [60, 90],
  d: [50, 30],
  e: [70, 70],
}

function draw(
  points: Places,
  {
    x = {},
    y = {},
    log = { x: false, y: false },
    series = Object.keys(points).map((id) => demo_series(id)),
  }: {
    x?: Partial<Metric>
    y?: Partial<Metric>
    log?: { x: boolean; y: boolean }
    series?: ChartSeries[]
  } = {},
) {
  const values = (i: 0 | 1) =>
    new Map(Object.entries(points).map(([id, point]) => [id, point[i]]))
  const chart = metrics_chart(
    demo_metric({ title: "Avg Cost", values: values(0), ...x }),
    demo_metric({
      title: "Avg Score",
      better: "higher",
      values: values(1),
      ...y,
    }),
    Object.keys(points),
    log,
  )
  const layout = metrics_layout(chart, size, tick_width_in("Inter"))
  const option = metrics_option(chart, series, layout, "Inter")
  const drawing = echarts.init(null, null, {
    renderer: "svg",
    ssr: true,
    ...size,
  })
  drawing.setOption(option)
  const svg = drawing.renderToSVGString()
  drawing.dispose()
  const count = (pattern: string) =>
    [...svg.matchAll(new RegExp(pattern, "g"))].length
  const { formatter } = option.tooltip as echarts.TooltipComponentOption
  return {
    svg,
    chart,
    layout,
    front_dots: count(`<circle [^>]*fill="${FRONT}"`),
    beaten_dots: count(`<circle [^>]*fill="${BEATEN}"`),
    front_lines: count(`<(path|polyline) [^>]*stroke="${FRONT}"`),
    tooltip: (dataIndex: number) =>
      (formatter as (params: object) => string)({ dataIndex }),
  }
}

/** Where the drawing has a text. */
function position_of(svg: string, text: string) {
  const [, x, y] =
    svg.match(
      new RegExp(`<text[^>]*translate\\(([\\d.]+) ([\\d.]+)\\)[^>]*>${text}<`),
    ) ?? []
  return { x: Number(x), y: Number(y) }
}

describe("metrics_option", () => {
  it("draws every point, and one line through the front", () => {
    expect(draw(places)).toMatchObject({
      front_dots: 3,
      beaten_dots: 2,
      front_lines: 1,
    })
  })

  it("draws no line for a single point on the front, and says what it is", () => {
    const { svg, ...drawn } = draw({ a: [10, 90], b: [30, 50] })
    expect(drawn).toMatchObject({
      front_dots: 1,
      beaten_dots: 1,
      front_lines: 0,
    })
    expect(svg).toContain("Best on both")
    expect(draw(places).svg).not.toContain("Best on both")
  })

  it("draws no front for an informational score", () => {
    const { svg, ...drawn } = draw(places, { y: { better: null } })
    expect(drawn).toMatchObject({
      front_dots: 0,
      beaten_dots: 5,
      front_lines: 0,
    })
    expect(svg).not.toContain("Best on both")
  })

  it("writes the names and the numbers of both axes", () => {
    const { svg } = draw(places, {
      x: { format_tick: (value) => `$${value}` },
      y: { format_tick: (value) => `${value}pt` },
    })
    for (const text of ["Config a", "Config c", "$0", "$80", "0pt", "100pt"]) {
      expect(svg).toContain(text)
    }
  })

  it("draws the axis that's reversed from high to low", () => {
    const x_of = (svg: string, text: string) => position_of(svg, text).x
    const format_tick = (value: number) => `$${value}`
    const normal = draw(places, { x: { format_tick } }).svg
    expect(x_of(normal, "\\$0")).toBeLessThan(x_of(normal, "\\$80"))
    const reversed = draw(places, { x: { format_tick, better: "higher" } }).svg
    expect(x_of(reversed, "\\$0")).toBeGreaterThan(x_of(reversed, "\\$80"))
  })

  it("puts the numbers of a log scale level with the points at them", () => {
    const { svg, chart, layout } = draw(
      { a: [0.001, 2], b: [0.02, 10], c: [0.1, 50] },
      {
        x: { format_tick: (value) => `$${value}` },
        y: { format_tick: (value) => `${value}pt` },
        log: { x: true, y: true },
      },
    )
    for (const point of chart.points) {
      const { x, y } = point_position(point, chart, layout)
      expect(position_of(svg, `\\$${point.x}`).x).toBeCloseTo(x, 0)
      expect(position_of(svg, `${point.y}pt`).y).toBeCloseTo(y, 0)
    }
  })

  describe("tooltip", () => {
    it("has the run config, then its y and its x", () => {
      const html = draw(places).tooltip(1)
      const order = [
        "Config b",
        "Model: Model b",
        "Avg Score: <strong>50 demo</strong>",
        "Avg Cost: <strong>30 demo</strong>",
      ].map((text) => html.indexOf(text))
      expect(order).not.toContain(-1)
      expect(order).toEqual([...order].sort((a, b) => a - b))
    })

    it("describes the point under the pointer when two have the same name", () => {
      const series = Object.keys(places).map((id) =>
        demo_series(id, { name: "v14" }),
      )
      const { tooltip } = draw(places, { series })
      expect(tooltip(0)).toContain("Model a")
      expect(tooltip(3)).toContain("Model d")
      expect(tooltip(3)).toContain("30 demo")
      expect(tooltip(3)).not.toContain("Model a")
    })

    it("has some of the run configs at one place, and always the values", () => {
      const at_one_place = (n: number) =>
        draw(
          Object.fromEntries(
            Array.from({ length: n }, (_, i) => [`${i + 1}`, [10, 20]]),
          ) as Places,
        ).tooltip(0)
      const n_names = (html: string) => html.match(/Config \d+/g)?.length

      const few = at_one_place(3)
      expect(n_names(few)).toBe(3)
      expect(few).toContain("Model 3")

      const many = at_one_place(10)
      expect(n_names(many)).toBe(10)
      expect(many).not.toMatch(/Model|more/)

      const too_many = at_one_place(25)
      expect(n_names(too_many)).toBe(10)
      const end = ["Config 10", "and 15 more", "20 demo", "10 demo"]
      const order = end.map((text) => too_many.lastIndexOf(text))
      expect(order).not.toContain(-1)
      expect(order).toEqual([...order].sort((a, b) => a - b))
    })

    it("escapes everything a person can type", () => {
      const html = draw(places, {
        y: { title: "Evals Tagged <i>core</i>" },
        series: Object.keys(places).map((id) =>
          demo_series(id, {
            name: "<img src=x>",
            details: ["Prompt: <b>v1</b>"],
          }),
        ),
      }).tooltip(0)
      expect(html).not.toMatch(/<(img|b|i)>?/)
      expect(html).toContain("&lt;img src=x&gt;")
      expect(html).toContain("&lt;b&gt;v1&lt;/b&gt;")
      expect(html).toContain("&lt;i&gt;core&lt;/i&gt;")
    })
  })
})
