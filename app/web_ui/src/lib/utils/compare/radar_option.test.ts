import * as echarts from "echarts"
import { describe, expect, it } from "vitest"
import type { ChartSeries } from "./chart_series"
import type { RadarAxis } from "./radar_axes"
import { radar_option } from "./radar_option"

const size = { width: 780, height: 500 }
const RED = "#ff0000"
const BLUE = "#0000ff"

const one_series = (
  run_config_id: string,
  color: string,
  overrides: Partial<ChartSeries> = {},
): ChartSeries => ({
  run_config_id,
  name: `Config ${run_config_id}`,
  details: [],
  color,
  dashed: false,
  ...overrides,
})
const series = [one_series("a", RED), one_series("b", BLUE)]

/** Five axes, with no value for `b` on the second. */
const axes: RadarAxis[] = [0, 1, 2, 3, 4].map((i) => ({
  name: `Axis ${i}`,
  suffix: i === 0 ? ": Warmth" : "",
  values: {
    a: { share: 0.9, text: "90%" },
    b:
      i === 1
        ? { share: null, text: "Eval Incomplete" }
        : { share: 0.5, text: "50%" },
  },
}))

/** The points and lines in a color, as echarts draws them. */
function drawn(option: echarts.EChartsOption, color: string) {
  const chart = echarts.init(null, null, {
    renderer: "svg",
    ssr: true,
    ...size,
  })
  chart.setOption(option)
  const svg = chart.renderToSVGString()
  chart.dispose()
  const shapes = [
    ...svg.matchAll(new RegExp(`<(path|circle) [^>]*stroke="${color}"`, "g")),
  ].map(([shape]) => shape)
  return {
    svg,
    points: shapes.filter((shape) => shape.startsWith("<circle")),
    lines: shapes.filter((shape) => shape.startsWith("<path")),
  }
}

const option = (hidden_ids: string[] = [], shown = series, shown_axes = axes) =>
  radar_option(shown_axes, shown, hidden_ids, size, "Inter", () => ({
    left: -100,
    right: 1100,
    top: -100,
    bottom: 800,
  }))

describe("radar_option", () => {
  it("leaves a gap where a run config has no value", () => {
    const whole = drawn(option(), RED)
    expect(whole.points).toHaveLength(5)
    expect(whole.lines).toHaveLength(5)
    const with_gap = drawn(option(), BLUE)
    expect(with_gap.points).toHaveLength(4)
    expect(with_gap.lines).toHaveLength(3)
  })

  it("draws every line under the points", () => {
    // A gap on the first axis, whose item draws the lines.
    const [first, ...others] = axes
    const gap = { share: null, text: "Not run" }
    const shown_axes = [{ ...first, values: { a: gap, b: gap } }, ...others]
    const { svg, points, lines } = drawn(option([], series, shown_axes), RED)
    expect(points).toHaveLength(4)
    expect(lines).toHaveLength(3)
    const last_line = Math.max(...lines.map((line) => svg.indexOf(line)))
    const first_point = Math.min(...points.map((point) => svg.indexOf(point)))
    expect(last_line).toBeLessThan(first_point)
  })

  it("draws nothing for a hidden run config, and moves nothing else", () => {
    const hidden = drawn(option(["b"]), BLUE)
    expect([...hidden.points, ...hidden.lines]).toEqual([])

    const all = drawn(option(), RED)
    const one_hidden = drawn(option(["b"]), RED)
    expect(one_hidden.points).toEqual(all.points)
    expect(one_hidden.lines).toEqual(all.lines)
  })

  it("dashes the lines of a series that repeats a color", () => {
    const dashes = (dashed: boolean) =>
      drawn(option([], [one_series("a", RED, { dashed })]), RED).svg.match(
        /stroke-dasharray/g,
      ) ?? []
    expect(dashes(true)).toHaveLength(5)
    expect(dashes(false)).toHaveLength(0)
  })

  it("writes each axis' name", () => {
    const { svg } = drawn(option(), RED)
    for (const { name } of axes) expect(svg).toContain(name)
  })

  describe("tooltip", () => {
    function tooltip(
      run_config_id: string,
      shown: ChartSeries[],
      hovered_axis = 0,
    ) {
      const { formatter } = option([], shown)
        .tooltip as echarts.TooltipComponentOption
      return (formatter as (params: object) => string)({
        seriesName: run_config_id,
        dataIndex: hovered_axis,
      })
    }

    it("lists the run config's values, and why one is missing", () => {
      const html = tooltip("b", series)
      expect(html).toContain("Config b")
      expect(html).toContain("Axis 0: Warmth: <strong>50%</strong>")
      expect(html).toContain("Axis 1: <strong>Eval Incomplete</strong>")
    })

    it("starts with the axis that the pointer is at", () => {
      const order = [...tooltip("a", series, 3).matchAll(/Axis \d/g)].map(
        ([name]) => name,
      )
      expect(order).toEqual(["Axis 3", "Axis 0", "Axis 1", "Axis 2", "Axis 4"])
    })

    it("escapes names", () => {
      const html = tooltip("a", [
        one_series("a", RED, {
          name: "<img src=x>",
          details: ["Prompt: <b>v1</b>"],
        }),
      ])
      expect(html).not.toContain("<img")
      expect(html).not.toContain("<b>")
      expect(html).toContain("&lt;img src=x&gt;")
    })

    it.each([
      { n_axes: 20, width: "clamp(340px, 50vw - 30px, 340px)" },
      { n_axes: 21, width: "clamp(480px, 50vw - 30px, 680px)" },
    ])("limits its width with $n_axes axes", ({ n_axes, width }) => {
      const shown_axes = Array.from({ length: n_axes }, () => axes[0])
      const { extraCssText } = option([], series, shown_axes)
        .tooltip as echarts.TooltipComponentOption
      expect(extraCssText).toContain(width)
    })
  })
})
