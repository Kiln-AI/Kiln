import { describe, expect, it } from "vitest"
import {
  change,
  comparison_row,
  MEDIUM_ONLY,
  NOT_RUN,
  run_cell,
} from "./__tests__/comparison_fixtures"
import { share_percent_axis, slope_lines } from "./slope_lines"

describe("slope_lines", () => {
  it("places both scores on the score's own range", () => {
    const row = comparison_row("stars", {
      score_type: "five_star",
      cells: { base: run_cell(3), a: run_cell(5) },
      changes: { a: change("better") },
    })
    expect(slope_lines([row], {}, "base", "a", "medium")).toEqual([
      {
        key: "stars::overall",
        name: "stars",
        change: "better",
        baseline: { position: 0.5, text: "3.0" },
        candidate: { position: 1, text: "5.0" },
      },
    ])
  })

  it("names the score only when the eval has several", () => {
    const row = comparison_row("tone", { score_name: "Warmth" })
    const name = (n: number) =>
      slope_lines([row], { tone: n }, "base", "a", "all")[0].name
    expect(name(1)).toBe("tone")
    expect(name(2)).toBe("tone: Warmth")
  })

  it("uses the change at the confidence it's given", () => {
    const row = comparison_row("tone", {
      cells: { base: run_cell(0.5), a: run_cell(0.7) },
      changes: { a: change("better", { significant: MEDIUM_ONLY }) },
    })
    const at = (confidence: "high" | "medium") =>
      slope_lines([row], {}, "base", "a", confidence)[0].change
    expect(at("high")).toBe("none")
    expect(at("medium")).toBe("better")
  })

  it("has no point where there's no complete score, and says why", () => {
    const row = comparison_row("tone", {
      cells: {
        base: run_cell(0.5),
        a: NOT_RUN,
        b: run_cell(0.5, { percent_complete: 0.4 }),
        c: { ...run_cell(0), level: null },
      },
    })
    const candidate = (id: string) =>
      slope_lines([row], {}, "base", id, "medium")[0].candidate
    expect(candidate("a")).toEqual({ position: null, text: "Not run" })
    expect(candidate("b")).toEqual({ position: null, text: "Eval Incomplete" })
    expect(candidate("c")).toEqual({ position: null, text: "–" })
    expect(candidate("not_loaded")).toEqual({ position: null, text: "Error" })
  })
})

describe("share_percent_axis", () => {
  it.each([
    { types: ["pass_fail", "pass_fail_critical"], expected: true },
    { types: ["pass_fail", "five_star"], expected: false },
    { types: ["five_star"], expected: false },
  ] as const)("is $expected for $types", ({ types, expected }) => {
    const rows = types.map((score_type) => comparison_row("e", { score_type }))
    expect(share_percent_axis(rows)).toBe(expected)
  })
})
