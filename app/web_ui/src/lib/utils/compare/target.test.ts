import { describe, expect, it } from "vitest"
import type { EvalOutputScore, EvalScoreTarget } from "$lib/types"
import required_passes_cases from "../../../../../../libs/server/kiln_server/eval_measure/required_passes_cases.json"
import score_target_cases from "../../../../../../libs/core/kiln_ai/datamodel/score_target_cases.json"
import {
  comparison_row,
  NOT_RUN,
  run_cell,
} from "./__tests__/comparison_fixtures"
import {
  candidate_under_target,
  known_target,
  required_passes,
  target_cell_text,
  target_gap,
  target_helper_text,
  target_label,
  target_state,
  target_type_for,
  under_target_text,
} from "./target"

const pass_rate = (value: number): EvalScoreTarget => ({
  type: "min_pass_rate",
  value,
})
const mean = (value: number): EvalScoreTarget => ({
  type: "min_mean_score",
  value,
})

describe("reading a stored target", () => {
  // The server's tests read the same cases.
  it.each(score_target_cases.map((c) => [JSON.stringify(c), c] as const))(
    "%s",
    (_, { score_type, direction, target, readable }) => {
      const score = {
        type: score_type,
        direction,
        target,
      } as unknown as EvalOutputScore
      expect(known_target(score)).toEqual(readable ? target : null)
      expect(target_state(score)).toBe(readable ? "known" : "unreadable")
    },
  )

  it.each([null, undefined])("has none for %s", (target) => {
    const score = {
      type: "pass_fail",
      direction: "higher_is_better",
      target,
    } as const
    expect(known_target(score)).toBeNull()
    expect(target_state(score)).toBe("none")
  })

  it("has no target type for a custom score", () => {
    expect(
      target_type_for({ type: "custom", direction: "higher_is_better" }),
    ).toBeNull()
  })
})

describe("required_passes", () => {
  // The server's tests read the same cases.
  it.each(required_passes_cases)(
    "$target of $n is $expected",
    ({ target, n, expected }) => {
      expect(required_passes(target, n)).toBe(expected)
    },
  )
})

describe("target texts", () => {
  it.each([
    [pass_rate(0.9), "Minimum pass rate 90%", "Under 90% target"],
    [pass_rate(0.55), "Minimum pass rate 55%", "Under 55% target"],
    [pass_rate(1), "Minimum pass rate 100%", "Under 100% target"],
    [mean(4), "Minimum mean score 4.0", "Under 4.0 target"],
    [mean(3.96), "Minimum mean score 4.0", "Under 4.0 target"],
  ])("names %o", (target, label, under) => {
    expect(target_label(target)).toBe(label)
    expect(under_target_text(target)).toBe(under)
  })

  it.each([
    [pass_rate(0.72), 8, "At least 6 of the 8 test-set cases must pass."],
    [pass_rate(0.88), 8, "All 8 test-set cases must pass."],
    [pass_rate(0.5), 1, "The 1 test-set case must pass."],
    [mean(4), 8, "The mean of the 8 test-set cases must be at least 4.0."],
    [null, 8, "No target. Drag the slider or pick a value to set one."],
    [null, null, "No target. Drag the slider or pick a value to set one."],
    [pass_rate(0.72), null, ""],
    [pass_rate(0.72), 0, ""],
  ])("explains %o on %s cases", (target, n_test_cases, text) => {
    expect(target_helper_text(target, n_test_cases)).toBe(text)
  })
})

describe("target_cell_text", () => {
  const level = (value: number, n: number) => ({
    value,
    low: null,
    high: null,
    n,
  })

  it("counts the cases that passed and are needed", () => {
    const row = comparison_row("e", { target: pass_rate(0.9) })
    const cell = run_cell(0.75, { level: level(0.75, 8), under_target: true })
    expect(target_cell_text(row, cell)).toBe(
      "Minimum pass rate 90%. 6 of 8 test-set cases passed; 8 are needed.",
    )
  })

  it("says how many are needed when the target is met", () => {
    const row = comparison_row("e", { target: pass_rate(0.1) })
    const cell = run_cell(0.875, {
      level: level(0.875, 8),
      under_target: false,
    })
    expect(target_cell_text(row, cell)).toBe(
      "Minimum pass rate 10%. 7 of 8 test-set cases passed; 1 is needed.",
    )
  })

  it("gives the mean of a rating", () => {
    const row = comparison_row("e", {
      score_type: "five_star",
      target: mean(4.5),
    })
    const cell = run_cell(4.1, { level: level(4.1, 60), under_target: true })
    expect(target_cell_text(row, cell)).toBe(
      "Minimum mean score 4.5. The mean of the 60 test-set cases is 4.1.",
    )
  })

  it("is empty without a target or a verdict", () => {
    const with_target = comparison_row("e", { target: pass_rate(0.9) })
    expect(target_cell_text(with_target, NOT_RUN)).toBe("")
    expect(
      target_cell_text(with_target, run_cell(0.5, { percent_complete: 0.4 })),
    ).toBe("")
    expect(target_cell_text(comparison_row("e"), run_cell(0.5))).toBe("")
  })
})

describe("candidates against the target", () => {
  const under = (value: number) => run_cell(value, { under_target: true })
  const met = (value: number) => run_cell(value, { under_target: false })

  it("looks at the candidates only", () => {
    const row = comparison_row("e", {
      target: pass_rate(0.9),
      cells: { base: under(0.2), a: met(0.95), b: NOT_RUN, c: under(0.8) },
    })
    expect(candidate_under_target(row, ["a", "b", "missing"])).toBe(false)
    expect(target_gap(row, ["a", "b", "missing"])).toBe(0)
    expect(candidate_under_target(row, ["a", "c"])).toBe(true)
    expect(target_gap(row, ["a", "c"])).toBeCloseTo(0.1)
  })

  it("measures the furthest candidate as a share of the scale", () => {
    const row = comparison_row("e", {
      score_type: "five_star",
      target: mean(4),
      cells: { a: under(3.6), b: under(2) },
    })
    expect(target_gap(row, ["a", "b"])).toBeCloseTo(0.5)
  })

  it("has no gap without a target", () => {
    expect(
      target_gap(comparison_row("e", { cells: { a: met(1) } }), ["a"]),
    ).toBe(0)
  })
})
