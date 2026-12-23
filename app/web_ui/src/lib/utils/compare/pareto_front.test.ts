import { describe, expect, it } from "vitest"
import { demo_metric } from "./__tests__/metric_fixtures"
import { metric_points, metrics_chart, pareto_front } from "./pareto_front"

const LINEAR = { x: false, y: false }

const at = (x: number, y: number) => ({ run_config_ids: [`${x},${y}`], x, y })
const names = (points: { run_config_ids: string[] }[]) =>
  points.map(({ run_config_ids }) => run_config_ids.join("+"))

describe("metric_points", () => {
  const x = { values: new Map([["a", 1], ["b", 1], ["c", 2]]) } // prettier-ignore
  const y = { values: new Map([["a", 5], ["b", 5], ["d", 3]]) } // prettier-ignore

  it("has a point for each place, only for run configs with both values", () => {
    expect(metric_points(["a", "b", "c", "d"], x, y)).toEqual([
      { run_config_ids: ["a", "b"], x: 1, y: 5 },
    ])
  })

  it("takes averages that differ by a rounding error as the same", () => {
    const averages = new Map([
      ["a", (0.1 + 0.2 + 0.3) / 3],
      ["b", (0.3 + 0.2 + 0.1) / 3],
    ])
    expect(averages.get("a")).not.toBe(averages.get("b"))
    const [point, ...others] = metric_points(["a", "b"], x, {
      values: averages,
    })
    expect(point.run_config_ids).toEqual(["a", "b"])
    expect(others).toEqual([])
  })
})

describe("pareto_front", () => {
  const corners = [at(1, 1), at(1, 9), at(9, 1), at(9, 9), at(5, 5)]

  it.each([
    { x: "lower", y: "higher", expected: ["1,9"] },
    { x: "lower", y: "lower", expected: ["1,1"] },
    { x: "higher", y: "higher", expected: ["9,9"] },
    { x: "higher", y: "lower", expected: ["9,1"] },
  ] as const)(
    "is the best corner when $x x and $y y are better",
    ({ x, y, expected }) => {
      expect(names(pareto_front(corners, x, y))).toEqual(expected)
    },
  )

  it.each([
    { x: "lower", expected: ["1,2", "3,5", "8,9"] },
    { x: "higher", expected: ["8,9"] },
  ] as const)(
    "goes from the best x to the best y when $x x is better",
    ({ x, expected }) => {
      const points = [at(8, 9), at(4, 4), at(1, 2), at(3, 5), at(8, 3)]
      expect(names(pareto_front(points, x, "higher"))).toEqual(expected)
    },
  )

  it("leaves out a point that ties on one metric and loses on the other", () => {
    const points = [at(1, 5), at(2, 5), at(1, 4)]
    expect(names(pareto_front(points, "lower", "higher"))).toEqual(["1,5"])
  })

  it.each([
    [null, "higher"],
    ["lower", null],
  ] as const)("is empty for the directions %s and %s", (x, y) => {
    expect(pareto_front(corners, x, y)).toEqual([])
  })

  it("is empty without points, and one point is a front", () => {
    expect(pareto_front([], "lower", "higher")).toEqual([])
    expect(pareto_front([at(1, 1)], "lower", "higher")).toHaveLength(1)
  })
})

describe("metrics_chart", () => {
  const values = new Map([
    ["a", 1],
    ["b", 2],
  ])
  const chart = (x: "higher" | "lower" | null, y: "higher" | "lower" | null) =>
    metrics_chart(
      demo_metric({ better: x, values }),
      demo_metric({ better: y, values }),
      ["a", "b"],
      LINEAR,
    )

  it.each([
    { x: "lower", y: "higher", x_reversed: false, y_reversed: false },
    { x: "higher", y: "higher", x_reversed: true, y_reversed: false },
    { x: "lower", y: "lower", x_reversed: false, y_reversed: true },
    { x: "higher", y: "lower", x_reversed: true, y_reversed: true },
  ] as const)(
    "reverses what it needs for $x x and $y y",
    ({ x, y, ...reversed }) => {
      expect(chart(x, y)).toMatchObject({ has_best_corner: true, ...reversed })
    },
  )

  it("reverses nothing without a direction for both", () => {
    expect(chart(null, "lower")).toMatchObject({
      has_best_corner: false,
      x_reversed: false,
      y_reversed: false,
      front: [],
    })
    expect(chart("higher", null).x_reversed).toBe(false)
  })

  it("has both run configs with the same values on the front", () => {
    const same = new Map([
      ["a", 1],
      ["b", 1],
      ["c", 3],
    ])
    const x = demo_metric({ values: same })
    const { front } = metrics_chart(x, x, ["a", "b", "c"], LINEAR)
    expect(names(front)).toEqual(["a+b"])
  })

  describe("with a log scale", () => {
    const costs = (a: number) => new Map([["a", a], ["b", 2], ["c", 3]]) // prettier-ignore
    const scores = new Map([["a", 1], ["b", 9]]) // prettier-ignore
    const log_chart = (a: number, setting: { x: boolean; y: boolean }) =>
      metrics_chart(
        demo_metric({ values: costs(a) }),
        demo_metric({ better: "higher", values: scores }),
        ["a", "b", "c"],
        setting,
      )

    it.each([
      { x: true, y: false },
      { x: false, y: true },
    ])("has it on the axis that's set to it: %j", ({ x, y }) => {
      const { x_log, y_log } = log_chart(1, { x, y })
      expect({ x_log, y_log }).toEqual({ x_log: x, y_log: y })
    })

    it("is linear with a point at 0, which stays on the chart and its front", () => {
      const chart = log_chart(0, { x: true, y: true })
      expect(chart).toMatchObject({ x_log: false, y_log: true })
      expect(names(chart.points)).toEqual(["a", "b"])
      expect(names(chart.front)).toEqual(["a", "b"])
    })

    it("doesn't count a 0 that has no point", () => {
      const x = demo_metric({ values: new Map([["a", 1], ["free", 0]]) }) // prettier-ignore
      const y = demo_metric({ values: new Map([["a", 1]]) })
      const chart = metrics_chart(x, y, ["a", "free"], { x: true, y: true })
      expect(chart.x_log).toBe(true)
    })

    it("has the same points and front as without", () => {
      const { points, front } = log_chart(1, LINEAR)
      expect(log_chart(1, { x: true, y: true })).toMatchObject({
        points,
        front,
      })
    })
  })
})
