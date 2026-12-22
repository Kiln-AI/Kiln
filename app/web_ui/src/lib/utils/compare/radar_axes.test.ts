import { describe, expect, it } from "vitest"
import type { EvalScoresState } from "$lib/stores/run_config_eval_scores"
import type { RunConfigEvalScoresSummary } from "$lib/types"
import {
  comparison_row,
  eval_scores_summary,
  NOT_RUN,
  run_cell,
} from "./__tests__/comparison_fixtures"
import { efficiency_score, radar_axes } from "./radar_axes"

function usage(
  mean_cost: number | null,
  mean_total_llm_latency_ms: number | null,
): RunConfigEvalScoresSummary {
  const summary = eval_scores_summary([], 1)
  return {
    ...summary,
    mean_usage: {
      ...summary.mean_usage!,
      mean_cost,
      mean_total_llm_latency_ms,
    },
  }
}

const NO_SCORES: EvalScoresState = { scores: {}, errors: {}, loading: {} }

describe("radar_axes", () => {
  it("has an axis for each row, then Cost Efficiency and Speed", () => {
    const rows = [
      comparison_row("tone", { score_key: "warmth", score_name: "Warmth" }),
      comparison_row("refunds"),
    ]
    const axes = radar_axes(rows, { tone: 2, refunds: 1 }, [], NO_SCORES)
    expect(axes.map(({ name, suffix }) => name + suffix)).toEqual([
      "tone: Warmth",
      "refunds",
      "Cost Efficiency",
      "Speed",
    ])
  })

  it("scales each axis to the highest value, with room above it", () => {
    const row = comparison_row("stars", {
      score_type: "five_star",
      cells: { a: run_cell(4.4), b: run_cell(2.2) },
    })
    const [{ values }] = radar_axes([row], {}, ["a", "b"], NO_SCORES)
    expect(values.a).toEqual({ share: expect.closeTo(1 / 1.1), text: "4.4" })
    expect(values.b).toEqual({ share: expect.closeTo(0.5 / 1.1), text: "2.2" })
  })

  it("puts a critical score's pass rate on its axis", () => {
    const row = comparison_row("refund_limit", {
      score_type: "pass_fail_critical",
      cells: { a: run_cell(0.75) },
    })
    const [{ values }] = radar_axes([row], {}, ["a"], NO_SCORES)
    expect(values.a.text).toBe("75%")
  })

  it("keeps a score of 0 apart from each kind of missing score", () => {
    const row = comparison_row("refunds", {
      cells: {
        zero: run_cell(0),
        not_run: NOT_RUN,
        incomplete: run_cell(0.9, { percent_complete: 0.5 }),
        no_score: { ...run_cell(0), level: null },
      },
    })
    const ids = ["zero", "not_run", "incomplete", "no_score", "not_loaded"]
    const [{ values }] = radar_axes([row], {}, ids, NO_SCORES)
    expect(values).toEqual({
      zero: { share: 0, text: "0%" },
      not_run: { share: null, text: "Not run" },
      incomplete: { share: null, text: "Eval Incomplete" },
      no_score: { share: null, text: "–" },
      not_loaded: { share: null, text: "Error" },
    })
  })

  it("scores the lowest cost and latency best, and leaves out unknown ones", () => {
    const [cost, speed] = radar_axes([], {}, ["a", "b", "c"], {
      ...NO_SCORES,
      scores: {
        a: usage(0.01, 900),
        b: usage(0.05, 3000),
        c: usage(null, null),
      },
    })
    expect(cost.values).toEqual({
      a: { share: 0.9, text: "90.0 (Mean Cost: $0.0100000)" },
      b: { share: 0.1, text: "10.0 (Mean Cost: $0.0500000)" },
      c: { share: null, text: "–" },
    })
    expect(speed.values.a.text).toContain("Mean Latency: 900ms")
    expect(speed.values.c).toEqual({ share: null, text: "–" })
  })

  it("says when costs and latencies are loading, or failed to load", () => {
    const axes = radar_axes([], {}, ["loading", "retrying", "failed"], {
      scores: {},
      errors: { retrying: "Server error", failed: "Server error" },
      loading: { loading: true, retrying: true, failed: false },
    })
    for (const { values } of axes) {
      expect(values).toEqual({
        loading: { share: null, text: "Loading…" },
        retrying: { share: null, text: "Loading…" },
        failed: { share: null, text: "Error" },
      })
    }
  })
})

describe("efficiency_score", () => {
  it.each([
    { name: "one value", value: 3, all: [3], expected: 50 },
    { name: "equal values", value: 3, all: [3, 3], expected: 50 },
    { name: "values that are all 0", value: 0, all: [0, 0], expected: 50 },
    {
      name: "the lowest of a wide range",
      value: 1,
      all: [1, 10],
      expected: 90,
    },
    { name: "the highest of one", value: 10, all: [1, 10], expected: 10 },
    // 7% apart is a tenth of the difference that uses the full range.
    { name: "a narrow range", value: 93, all: [93, 100], expected: 54 },
  ])("scores $name", ({ value, all, expected }) => {
    expect(efficiency_score(value, all)).toBeCloseTo(expected)
  })
})
