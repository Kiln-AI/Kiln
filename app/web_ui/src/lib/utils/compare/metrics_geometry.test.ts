import { describe, expect, it } from "vitest"
import { demo_metric } from "./__tests__/metric_fixtures"
import type { Metric } from "./chart_metrics"
import {
  area_under,
  axis_scale,
  front_line,
  metrics_height,
  metrics_layout,
  place_names,
  point_position,
  type NamedDot,
} from "./metrics_geometry"
import { metrics_chart } from "./pareto_front"
import type { Area } from "./radar_geometry"

const CHARACTER_WIDTH = 7
const text_width = (text: string) => text.length * CHARACTER_WIDTH
const round = (value: number) => Number(value.toPrecision(10))
const PASS_RATE = { lowest: 0, highest: 1, min_span: 0.1 }
const FIVE_STAR = { lowest: 1, highest: 5, min_span: 0.5 }

const overlap = (a: Area, b: Area) =>
  a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom

describe("axis_scale", () => {
  /** The ends of an axis, and how far apart its numbers are. */
  function linear(
    limits: Metric["limits"],
    values: number[],
    max_steps: number,
  ) {
    const metric = demo_metric({ limits })
    const scale = axis_scale(metric, values, max_steps, false)
    const { min, max, ticks } = scale
    expect(ticks[0].value).toBe(min)
    expect(ticks[ticks.length - 1].value).toBe(max)
    return { min, max, step: round(ticks[1].value - ticks[0].value) }
  }

  it.each([
    { values: [0.0058, 0.031], min: 0, max: 0.035, step: 0.005 },
    { values: [900], min: 0, max: 1000, step: 200 },
    { values: [0, 0], min: 0, max: 1, step: 0.2 },
  ])("starts usage of $values at 0", ({ values, ...expected }) => {
    expect(linear(null, values, 8)).toEqual(expected)
  })

  it.each([
    {
      name: "fits the data",
      values: [0.52, 0.85],
      limits: PASS_RATE,
      expected: { min: 0.5, max: 0.9, step: 0.05 },
    },
    {
      name: "stops at the best possible score",
      values: [0.6, 1],
      limits: PASS_RATE,
      expected: { min: 0.55, max: 1, step: 0.05 },
    },
    {
      name: "stops at the worst possible score",
      values: [0, 0.3],
      limits: PASS_RATE,
      expected: { min: 0, max: 0.35, step: 0.05 },
    },
    {
      name: "has room around a single value",
      values: [0.72],
      limits: PASS_RATE,
      expected: { min: 0.66, max: 0.78, step: 0.02 },
    },
    {
      name: "stays inside the stars",
      values: [1, 4.9],
      limits: FIVE_STAR,
      expected: { min: 1, max: 5, step: 0.5 },
    },
  ])("$name", ({ values, limits, expected }) => {
    expect(linear(limits, values, 10)).toEqual(expected)
  })

  it("keeps a score's limits on a step when there's room for few", () => {
    const { min, max, step } = linear(FIVE_STAR, [1, 5], 2)
    expect((max - min) % step).toBe(0)
  })

  describe("on a log scale", () => {
    const log = (limits: Metric["limits"], values: number[], max_steps = 11) =>
      axis_scale(demo_metric({ limits }), values, max_steps, true)

    it.each([
      {
        name: "over many powers of 10",
        values: [2e-5, 3],
        max_steps: 5,
        expected: [0.0001, 0.01, 1],
      },
      {
        name: "over a few powers of 10",
        values: [0.004, 5],
        max_steps: 8,
        expected: [0.01, 0.03, 0.1, 0.3, 1, 3],
      },
      {
        name: "over two powers of 10",
        values: [1240, 48000],
        expected: [2000, 5000, 10000, 20000, 50000],
      },
      {
        name: "over less than a power of 10",
        values: [0.0058, 0.031],
        expected: [0.007, 0.01, 0.015, 0.02, 0.03],
      },
      {
        name: "between two powers of 10",
        values: [0.012, 0.019],
        max_steps: 5,
        expected: [0.012, 0.014, 0.016, 0.018],
      },
      {
        name: "around a single value",
        values: [0.02],
        max_steps: 5,
        expected: [0.019, 0.02, 0.021, 0.022],
      },
    ])("has round numbers $name", ({ values, max_steps, expected }) => {
      const { ticks } = log(null, values, max_steps)
      expect(ticks.map(({ value }) => value)).toEqual(expected)
    })

    it.each([
      { values: [0.0058, 0.031], limits: null },
      { values: [0.52, 0.85], limits: PASS_RATE },
    ])("fits $values, with some room", ({ values: [low, high], limits }) => {
      const { min, max } = log(limits, [low, high])
      expect(min).toBeLessThan(low)
      expect(min).toBeGreaterThan(low * 0.9)
      expect(max).toBeGreaterThan(high)
      expect(max).toBeLessThan(high * 1.1)
    })

    it("stays inside the limits of a score", () => {
      expect(log(PASS_RATE, [0.4, 1]).max).toBe(1)
      expect(log(FIVE_STAR, [1, 5])).toMatchObject({ min: 1, max: 5 })
    })

    it("gives each number the decimals that it needs", () => {
      const format_tick = (value: number, step: number) => `${value} by ${step}`
      const { ticks } = axis_scale(
        demo_metric({ format_tick }),
        [0.0058, 0.031],
        11,
        true,
      )
      expect(ticks.map(({ text }) => text)).toEqual([
        "0.007 by 0.001",
        "0.01 by 0.01",
        "0.015 by 0.001",
        "0.02 by 0.01",
        "0.03 by 0.01",
      ])
    })
  })
})

describe("metrics_height", () => {
  it("follows the width, within limits", () => {
    expect(metrics_height(300)).toBe(340)
    expect(metrics_height(1000)).toBe(440)
    expect(metrics_height(3000)).toBe(560)
  })
})

function layout_of(
  x: Partial<Metric>,
  y: Partial<Metric>,
  log = { x: false, y: false },
) {
  const size = { width: 800, height: 400 }
  const run_config_ids = [
    ...new Set([...x.values!.keys(), ...y.values!.keys()]),
  ]
  const chart = metrics_chart(
    demo_metric(x),
    demo_metric(y),
    run_config_ids,
    log,
  )
  return { chart, layout: metrics_layout(chart, size, text_width) }
}

describe("point_position", () => {
  const values = new Map([
    ["cheap_and_bad", 10],
    ["costly_and_good", 90],
  ])
  const positions = (x: Metric["better"], y: Metric["better"]) => {
    const { chart, layout } = layout_of(
      { better: x, values },
      { better: y, values },
    )
    return chart.points.map((point) => point_position(point, chart, layout))
  }

  it.each([
    { x: "lower", y: "higher", low_is_left: true, low_is_top: false },
    { x: "higher", y: "higher", low_is_left: false, low_is_top: false },
    { x: "lower", y: "lower", low_is_left: true, low_is_top: true },
    { x: "higher", y: "lower", low_is_left: false, low_is_top: true },
    { x: null, y: "lower", low_is_left: true, low_is_top: false },
  ] as const)(
    "puts better at the top left when $x x and $y y are better",
    ({ x, y, low_is_left, low_is_top }) => {
      const [low, high] = positions(x, y)
      expect(low.x < high.x).toBe(low_is_left)
      expect(low.y < high.y).toBe(low_is_top)
    },
  )

  it("puts the ends of the scales on the sides of the plot", () => {
    const { chart, layout } = layout_of({ values }, { values })
    const { plot, x_scale, y_scale } = layout
    // Lower is better on both, so the y axis is reversed.
    const best = point_position(
      { x: x_scale.min, y: y_scale.min },
      chart,
      layout,
    )
    expect(best.x).toBeCloseTo(plot.left)
    expect(best.y).toBeCloseTo(plot.top)
    const worst = point_position(
      { x: x_scale.max, y: y_scale.max },
      chart,
      layout,
    )
    expect(worst.x).toBeCloseTo(plot.right)
    expect(worst.y).toBeCloseTo(plot.bottom)
  })
})

describe("point_position on a log scale", () => {
  const values = new Map([
    ["a", 1],
    ["b", 10],
    ["c", 100],
  ])
  const positions = (better: Metric["better"]) => {
    const { chart, layout } = layout_of(
      { better, values },
      { better: "higher", values },
      { x: true, y: true },
    )
    return chart.points.map((point) => point_position(point, chart, layout))
  }

  it("has the same distance for the same factor", () => {
    const [a, b, c] = positions("lower")
    expect(b.x - a.x).toBeGreaterThan(100)
    expect(c.x - b.x).toBeCloseTo(b.x - a.x)
    expect(a.y - b.y).toBeGreaterThan(100)
    expect(b.y - c.y).toBeCloseTo(a.y - b.y)
  })

  it("runs the other way when the axis is reversed", () => {
    const normal = positions("lower")
    const reversed = positions("higher")
    expect(reversed[0].x).toBeCloseTo(normal[2].x)
    expect(reversed[1].x).toBeCloseTo(normal[1].x)
    expect(reversed[2].x).toBeCloseTo(normal[0].x)
  })
})

describe("metrics_layout", () => {
  const values = new Map([["a", 0.5]])

  it("leaves room for the numbers of the axes", () => {
    const short = layout_of({ values }, { values }).layout.plot
    const long = layout_of(
      { values },
      { values, format_tick: (value) => `${value} long texts` },
    ).layout.plot
    expect(long.left).toBeGreaterThan(short.left + 10 * CHARACTER_WIDTH)
  })

  it.each([1, 0.99, 0.97, 0.5])(
    "leaves room for a name and its note above a point at %s",
    (score) => {
      const { chart, layout } = layout_of(
        { values },
        {
          better: "higher",
          limits: PASS_RATE,
          values: new Map([["a", score]]),
        },
      )
      const [place] = place_names(
        [
          {
            ...point_position(chart.points[0], chart, layout),
            names: ["v14 draft with a longer refund policy"],
            is_front: true,
            note: "Best on both",
          },
        ],
        [],
        layout,
        text_width,
      )
      expect(place?.lines).toHaveLength(3)
      expect(place?.box.top).toBeGreaterThanOrEqual(0)
      if (score === 0.5) expect(layout.plot.top).toBe(8)
    },
  )
})

describe("front_line", () => {
  it("goes across, then up, through every point", () => {
    const front = [
      { x: 10, y: 90 },
      { x: 40, y: 50 },
      { x: 80, y: 20 },
    ]
    expect(front_line(front)).toEqual([
      { x: 10, y: 90 },
      { x: 40, y: 90 },
      { x: 40, y: 50 },
      { x: 80, y: 50 },
      { x: 80, y: 20 },
    ])
  })

  it("has the area down to the axis and across to the right under it", () => {
    const plot = { left: 0, right: 100, top: 0, bottom: 100 }
    const line = front_line([
      { x: 10, y: 90 },
      { x: 40, y: 50 },
    ])
    expect(area_under(line, plot)).toEqual([
      { x: 10, y: 100 },
      ...line,
      { x: 100, y: 50 },
      { x: 100, y: 100 },
    ])
  })
})

describe("place_names", () => {
  const layout = {
    size: { width: 600, height: 400 },
    plot: { left: 50, right: 580, top: 10, bottom: 370 },
    x_scale: { min: 0, max: 1, is_log: false, ticks: [] },
    y_scale: { min: 0, max: 1, is_log: false, ticks: [] },
  }
  const dot = (
    x: number,
    y: number,
    overrides: Partial<NamedDot> = {},
  ): NamedDot => ({
    x,
    y,
    names: ["Config"],
    is_front: false,
    note: null,
    ...overrides,
  })
  const place = (dots: NamedDot[]) => {
    const front = dots
      .filter(({ is_front }) => is_front)
      .sort((a, b) => a.x - b.x)
    const line = front.length > 1 ? front_line(front) : []
    return place_names(dots, line, layout, text_width)
  }

  /** From a point to the nearest part of a name. */
  const distance = (box: Area, { x, y }: NamedDot) =>
    Math.hypot(
      Math.max(box.left - x, 0, x - box.right),
      Math.max(box.top - y, 0, y - box.bottom),
    )

  it("puts a front name up and to the left, and another to the right", () => {
    const [front, beaten] = place([
      dot(200, 200, { is_front: true }),
      dot(400, 300),
    ])
    expect(front!.align).toBe("right")
    expect(front!.box.right).toBeLessThan(200)
    expect(front!.box.bottom).toBeLessThan(200)
    expect(beaten!.align).toBe("left")
    expect(beaten!.box.left).toBeGreaterThan(400)
    expect((beaten!.box.top + beaten!.box.bottom) / 2).toBe(300)
  })

  it("keeps a front name next to the axis inside the plot, above its point", () => {
    const [front] = place([dot(60, 200, { is_front: true })])
    expect(front!.box.left).toBeGreaterThan(layout.plot.left)
    expect(front!.box.bottom).toBeLessThan(200)
  })

  it("finds a front name another place near its point when the usual one is taken", () => {
    const front = [
      dot(300, 200, { is_front: true, names: ["Run config 1"] }),
      dot(320, 194, { is_front: true, names: ["Run config 2"] }),
    ]
    const boxes = place(front).map((name) => name!.box)
    expect(overlap(boxes[0], boxes[1])).toBe(false)
    expect(distance(boxes[1], front[1])).toBeLessThan(35)
  })

  it.each([
    { name: "on the front", is_front: true },
    { name: "beaten", is_front: false },
  ])("leaves out the names with no room when points are $name", (all) => {
    const crowd = Array.from({ length: 6 }, (_, i) =>
      dot(300 + 9 * i, 200 - 2 * i, { is_front: all.is_front }),
    )
    const n_places = place(crowd).filter((name) => name !== null).length
    expect(n_places).toBeGreaterThan(0)
    expect(n_places).toBeLessThan(6)
  })

  it("cuts a front name shorter when the whole name has no room", () => {
    const names = ["v14 draft with shorter refund policy text"]
    const [cheapest] = place([
      dot(60, 200, { is_front: true, names }),
      // The line goes up to it, across where the whole name would be.
      dot(170, 150, { is_front: true }),
      // Where the whole name would go under its point.
      dot(120, 232),
    ])
    expect(cheapest!.lines).toEqual(["v14 draft with", "shorter refun…"])
    expect(cheapest!.box.right).toBeLessThan(170)
    expect(cheapest!.box.bottom).toBeLessThan(200)
  })

  it("keeps front names on the same line apart", () => {
    const front = [
      dot(200, 200, { is_front: true, names: ["First"] }),
      // The usual place of its name starts 6px after the first one ends.
      dot(248, 190, { is_front: true, names: ["Second"] }),
    ]
    const [first, second] = place_names(front, [], layout, text_width).map(
      (name) => name!.box,
    )
    const on_same_line = first.top < second.bottom && second.top < first.bottom
    expect(!on_same_line || second.left - first.right >= 12).toBe(true)
  })

  it("gives a front name its place before a beaten one that would take it", () => {
    const [beaten, front] = place([
      dot(236, 183),
      dot(300, 200, { is_front: true }),
    ])
    expect(beaten).toBeNull()
    expect(front!.box.right).toBeLessThan(300)
    expect(front!.box.bottom).toBeLessThan(200)
  })

  it("lets a front name be nearer to a beaten point, but not to a front one", () => {
    const next_to = (is_front: boolean) =>
      place_names(
        [dot(300, 200, { is_front: true }), dot(240, 197, { is_front })],
        [],
        layout,
        text_width,
      )[0]!.box
    expect(distance(next_to(false), dot(240, 197))).toBeLessThan(
      distance(next_to(false), dot(300, 200)),
    )
    expect(distance(next_to(true), dot(240, 197))).toBeGreaterThan(
      distance(next_to(true), dot(300, 200)),
    )
  })

  it("only has names that are clear, inside the chart, and nearest to their point", () => {
    const front = Array.from({ length: 14 }, (_, i) =>
      dot(80 + 34 * i - 1.4 * i * i, 330 - 21 * i, {
        is_front: true,
        names: [`Run config ${"x".repeat(i % 5)}`],
      }),
    )
    const beaten = Array.from({ length: 20 }, (_, i) =>
      dot(110 + 23 * i, 350 - ((i * 37) % 90)),
    )
    const dots = [...front, ...beaten]
    const named = place(dots).flatMap((name, i) =>
      name ? [{ box: name.box, own: dots[i] }] : [],
    )
    expect(named.length).toBeGreaterThan(10)
    named.forEach(({ box, own }, i) => {
      expect(box.left).toBeGreaterThanOrEqual(layout.plot.left)
      expect(box.right).toBeLessThanOrEqual(layout.size.width)
      expect(box.top).toBeGreaterThanOrEqual(0)
      expect(box.bottom).toBeLessThanOrEqual(layout.plot.bottom)
      for (const other of named.slice(i + 1)) {
        expect(overlap(box, other.box)).toBe(false)
      }
      const rivals = own.is_front ? front : dots
      for (const rival of rivals.filter((one) => one !== own)) {
        expect(distance(box, own)).toBeLessThan(distance(box, rival))
      }
    })
  })

  it("wraps a long name on the front, and cuts it elsewhere", () => {
    const names = ["v14 draft with shorter refund policy text"]
    const [front, beaten] = place([
      dot(300, 100, { is_front: true, names }),
      dot(300, 300, { names }),
    ])
    expect(front!.lines).toHaveLength(2)
    expect(beaten!.lines).toHaveLength(1)
    expect(beaten!.lines[0]).toMatch(/…$/)
  })

  it.each([
    { names: ["A", "B", "C"], lines: ["A", "B", "C"] },
    { names: ["A", "B", "C", "D"], lines: ["A", "B", "and 2 more"] },
  ])("shows $lines for $names at one place", ({ names, lines }) => {
    const [front] = place([dot(300, 200, { is_front: true, names })])
    expect(front!.lines).toEqual(lines)
  })

  it("has the note under the name", () => {
    const [front] = place([
      dot(300, 200, { is_front: true, note: "Best on both" }),
    ])
    expect(front!.lines).toEqual(["Config", "Best on both"])
  })
})
