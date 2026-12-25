import { describe, expect, it } from "vitest"
import type { Eval, Spec } from "$lib/types"
import {
  demo_eval,
  eval_result,
  eval_scores_summary,
  usage_summary,
} from "./__tests__/comparison_fixtures"
import {
  percent_difference,
  rows_from_eval_scores,
  usage_change,
  USAGE_METRICS,
  usage_value,
  with_score_name,
} from "./eval_scores"

const scores = {
  a: eval_scores_summary(
    [
      eval_result("e1", { score_display_names: { overall: "Is polite" } }),
      eval_result("e2", {
        eval_config_result: null,
        missing_default_eval_config: true,
      }),
    ],
    9412,
  ),
  b: eval_scores_summary([eval_result("e1"), eval_result("e2")]),
}

describe("percent_difference", () => {
  it.each([
    [100, 107.7, "+7.7%"],
    [100, 36, "-64%"],
    [100, 100.5, "+0.50%"],
    [100, 100.001, "even"],
    [0, 0, "even"],
    [0, 5, "N/A"],
    [null, 5, null],
    [5, null, null],
  ])("from %s to %s is %s", (base, compare, expected) => {
    expect(percent_difference(base, compare)).toBe(expected)
  })
})

describe("usage", () => {
  it("formats each metric", () => {
    const shown = Object.fromEntries(
      USAGE_METRICS.map(({ key, format }) => [key, format(12345.678)]),
    )
    expect(shown.mean_total_tokens).toBe("12,345.7")
    expect(shown.mean_cost).toBe("$12345.6780000")
    expect(shown.mean_total_llm_latency_ms).toBe("12.3s")
  })

  it("is null without scores or without usage", () => {
    expect(usage_value(scores.a, "mean_total_tokens")).toBe(9412)
    expect(usage_value(scores.a, "mean_cost")).toBeNull()
    expect(usage_value(scores.b, "mean_total_tokens")).toBeNull()
    expect(usage_value(undefined, "mean_total_tokens")).toBeNull()
  })
})

describe("usage_change", () => {
  it.each([
    [2, 1, { text: "-50%", change: "better" }],
    [2, 3, { text: "+50%", change: "worse" }],
    [2, 2.0001, { text: "even", change: "none" }],
    [0, 0, { text: "even", change: "none" }],
    [0, 1, null],
    [null, 1, null],
    [1, null, null],
  ])("from %s to %s is %o", (base, compare, expected) => {
    expect(
      usage_change(
        usage_summary(base, null),
        usage_summary(compare, null),
        "mean_cost",
      ),
    ).toEqual(expected)
  })

  it("is null for a run config whose scores didn't load", () => {
    expect(usage_change(usage_summary(1, 1), undefined, "mean_cost")).toBeNull()
  })
})

describe("with_score_name", () => {
  it("renames one score of one eval for every run config", () => {
    const renamed = with_score_name(scores, {
      eval_id: "e1",
      score_key: "overall",
      display_name: "Is kind",
    })
    expect(
      Object.values(renamed).map((s) =>
        s.eval_results.map((r) => r.score_display_names.overall),
      ),
    ).toEqual([
      ["Is kind", undefined],
      ["Is kind", undefined],
    ])
    expect(scores.a.eval_results[0].score_display_names.overall).toBe(
      "Is polite",
    )
  })
})

describe("rows_from_eval_scores", () => {
  const evals = [
    demo_eval("e1", [
      {
        name: "Overall",
        type: "pass_fail",
        direction: "higher_is_better",
        target: { type: "min_pass_rate", value: 0.9 },
      },
      {
        name: "Safe",
        type: "pass_fail_critical",
        direction: "higher_is_better",
      },
    ]),
    demo_eval(
      "e2",
      [{ name: "Overall", type: "five_star", direction: "informational" }],
      { priority: 3 },
    ),
  ]

  it("has a row per score, with no changes, ranges or targets", () => {
    const rows = rows_from_eval_scores(["a", "b"], scores, evals, [])
    expect(rows.map((r) => [r.eval_id, r.score_key])).toEqual([
      ["e1", "overall"],
      ["e1", "safe"],
      ["e2", "overall"],
    ])
    expect(rows[0]).toMatchObject({
      score_name: "Is polite",
      eval_config_id: "judge_e1",
      priority: 1,
      target: null,
      changes: {},
    })
    expect(rows[0].cells.b).toEqual({
      level: { value: 0.5, low: null, high: null, n: 10 },
      percent_complete: 1,
      n_excluded: 0,
      under_target: null,
    })
    expect(rows[2]).toMatchObject({ eval_config_id: null, priority: 3 })
    expect(rows[2].cells.a).toEqual({
      level: null,
      percent_complete: 0,
      n_excluded: 0,
      under_target: null,
    })
  })

  it("has the tags of each eval's spec", () => {
    const with_spec = {
      a: eval_scores_summary([
        eval_result("e1", { spec_id: "spec1" }),
        eval_result("e2"),
      ]),
    }
    const specs = [{ id: "spec1", tags: ["core", "tone"] }] as Spec[]
    const rows = rows_from_eval_scores(["a"], with_spec, evals, specs)
    expect(rows.map((r) => [r.eval_id, r.tags])).toEqual([
      ["e1", ["core", "tone"]],
      ["e1", ["core", "tone"]],
      ["e2", []],
    ])
  })

  it("has the pass rate of a critical score, not its mean", () => {
    const with_critical = {
      a: eval_scores_summary([
        eval_result("e1", {
          eval_config_result: {
            eval_config_id: "judge_e1",
            results: {
              safe: {
                mean_score: -0.2,
                pass_rate: 0.4,
                n_used: 10,
                n_excluded: 2,
              },
            },
            percent_complete: 1,
            n_excluded: 2,
          },
        }),
      ]),
    }
    const [, safe] = rows_from_eval_scores(["a"], with_critical, evals, [])
    expect(safe.cells.a).toEqual({
      level: { value: 0.4, low: null, high: null, n: 10 },
      percent_complete: 1,
      n_excluded: 2,
      under_target: null,
    })
  })

  it("has the mean of a five star score", () => {
    const with_stars = {
      a: eval_scores_summary([
        eval_result("e2", {
          eval_config_result: {
            eval_config_id: "judge_e2",
            results: {
              overall: {
                mean_score: 3.7,
                pass_rate: null,
                n_used: 10,
                n_excluded: 0,
              },
            },
            percent_complete: 1,
            n_excluded: 0,
          },
        }),
      ]),
    }
    const [row] = rows_from_eval_scores(["a"], with_stars, evals, [])
    expect(row.cells.a.level?.value).toBe(3.7)
  })

  it.each([
    { on_eval: 2, on_spec: 0, expected: 2 },
    { on_eval: null, on_spec: 0, expected: 0 },
    { on_eval: null, on_spec: undefined, expected: 1 },
  ])(
    "has priority $expected for $on_eval on the eval and $on_spec on its spec",
    ({ on_eval, on_spec, expected }) => {
      const [evaluator] = evals
      const [row] = rows_from_eval_scores(
        ["a"],
        scores,
        [{ ...evaluator, priority: on_eval as Eval["priority"] }],
        [{ id: "spec_e1", tags: [], priority: on_spec } as unknown as Spec],
      )
      expect(row.priority).toBe(expected)
    },
  )

  it("has no cell for a run config whose scores didn't load", () => {
    const [row] = rows_from_eval_scores(["not_loaded", "a"], scores, evals, [])
    expect(Object.keys(row.cells)).toEqual(["a"])
    expect(rows_from_eval_scores(["not_loaded"], scores, evals, [])).toEqual([])
  })
})
