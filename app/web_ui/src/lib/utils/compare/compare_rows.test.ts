import { describe, expect, it } from "vitest"
import {
  change,
  comparison_row,
  MEDIUM_ONLY,
  NOT_RUN,
  NOT_SIGNIFICANT,
  run_cell,
} from "./__tests__/comparison_fixtures"
import {
  change_at,
  change_text,
  chart_rows,
  complete_score,
  count_evals,
  count_results,
  group_by_section,
  scores_per_eval,
  section_of,
  SECTIONS,
  sort_rows,
  tag_counts,
  visible_rows,
  type Confidence,
} from "./compare_rows"

const CONFIDENCES: Confidence[] = ["high", "medium", "all"]

const ran = { base: run_cell(0.5), a: run_cell(0.5), b: run_cell(0.5) }

const improved_on_a = comparison_row("improved_on_a", {
  cells: ran,
  changes: { a: change("better"), b: change("same") },
})
const worse_on_b_at_medium = comparison_row("worse_on_b_at_medium", {
  cells: ran,
  changes: {
    a: change("same"),
    b: change("worse", { significant: MEDIUM_ONLY }),
  },
})
const better_on_a_worse_on_b = comparison_row("better_on_a_worse_on_b", {
  cells: ran,
  changes: {
    a: change("better"),
    b: change("worse", { significant: MEDIUM_ONLY }),
  },
})
const chance_on_both = comparison_row("chance_on_both", {
  cells: ran,
  changes: {
    a: change("better", { significant: NOT_SIGNIFICANT }),
    b: change("worse", { significant: NOT_SIGNIFICANT }),
  },
})
const run_on_a_only = comparison_row("run_on_a_only", {
  cells: { ...ran, b: NOT_RUN },
  changes: { a: change("same") },
})
const not_run = comparison_row("not_run", {
  cells: { base: run_cell(0.5), a: NOT_RUN, b: NOT_RUN },
})
const all_rows = [
  improved_on_a,
  worse_on_b_at_medium,
  better_on_a_worse_on_b,
  chance_on_both,
  run_on_a_only,
  not_run,
]

describe("complete_score", () => {
  it.each([
    { name: "a complete result", cell: run_cell(0.5), expected: 0.5 },
    { name: "a complete zero", cell: run_cell(0), expected: 0 },
    {
      name: "a result that stopped part of the way through",
      cell: run_cell(0.5, { percent_complete: 0.9 }),
      expected: null,
    },
    { name: "an eval that wasn't run", cell: NOT_RUN, expected: null },
    {
      name: "cases that all have no score",
      cell: { level: null, percent_complete: 1, n_excluded: 10 },
      expected: null,
    },
    { name: "scores that didn't load", cell: undefined, expected: null },
  ])("is $expected for $name", ({ cell, expected }) => {
    const row = comparison_row("e", { cells: cell ? { a: cell } : {} })
    expect(complete_score(row, "a")).toBe(expected)
  })
})

describe("change_at", () => {
  it.each([
    ["high", "none"],
    ["medium", "worse"],
    ["all", "worse"],
  ] as const)("at %s, a medium-only change is %s", (confidence, expected) => {
    expect(change_at(worse_on_b_at_medium, "b", confidence)).toBe(expected)
  })

  it("counts any difference at All, but not an equal score", () => {
    expect(change_at(chance_on_both, "a", "all")).toBe("better")
    expect(change_at(chance_on_both, "a", "medium")).toBe("none")
    expect(change_at(improved_on_a, "b", "all")).toBe("none")
  })

  it("is none when the run config has no change", () => {
    expect(change_at(not_run, "a", "all")).toBe("none")
  })
})

describe("section_of", () => {
  it.each([
    [improved_on_a, "improved", "improved", "improved"],
    [worse_on_b_at_medium, "no_change", "regressed", "regressed"],
    [better_on_a_worse_on_b, "improved", "mixed", "mixed"],
    [chance_on_both, "no_change", "no_change", "mixed"],
    [run_on_a_only, "no_change", "no_change", "no_change"],
    [not_run, "not_run", "not_run", "not_run"],
  ])("puts $eval_id in %s, %s, %s", (row, high, medium, all) => {
    expect(CONFIDENCES.map((c) => section_of(row, ["a", "b"], c))).toEqual([
      high,
      medium,
      all,
    ])
  })

  it("only looks at the candidates it's given", () => {
    expect(section_of(better_on_a_worse_on_b, ["a"], "medium")).toBe("improved")
    expect(section_of(better_on_a_worse_on_b, ["b"], "medium")).toBe(
      "regressed",
    )
    expect(section_of(run_on_a_only, ["b"], "medium")).toBe("not_run")
  })

  it("is no change when the candidate ran and the baseline didn't", () => {
    const row = comparison_row("e", {
      cells: { base: NOT_RUN, a: run_cell(1) },
    })
    expect(section_of(row, ["a"], "all")).toBe("no_change")
  })

  it("counts an incomplete run as not run", () => {
    const row = comparison_row("e", {
      cells: { base: run_cell(1), a: run_cell(1, { percent_complete: 0.5 }) },
    })
    expect(section_of(row, ["a"], "medium")).toBe("not_run")
  })
})

describe("group_by_section", () => {
  it("puts every row in one section, in the order given", () => {
    const groups = group_by_section(all_rows, ["a", "b"], "medium")
    expect(groups.no_change).toEqual([chance_on_both, run_on_a_only])
    expect(SECTIONS.flatMap((s) => groups[s])).toHaveLength(all_rows.length)
  })
})

describe("count_results", () => {
  it("counts a candidate's own results, also in a mixed row", () => {
    expect(count_results(all_rows, "a", "medium")).toEqual({
      improved: 2,
      regressed: 0,
      not_run: 1,
      no_change: 3,
    })
    expect(count_results(all_rows, "b", "medium")).toEqual({
      improved: 0,
      regressed: 2,
      not_run: 2,
      no_change: 2,
    })
  })

  it.each(CONFIDENCES)("adds up to the rows at %s", (confidence) => {
    for (const id of ["a", "b"]) {
      const counts = Object.values(count_results(all_rows, id, confidence))
      expect(counts.reduce((sum, n) => sum + n)).toBe(all_rows.length)
    }
  })
})

describe("sort_rows", () => {
  it("sorts by priority, then the largest change, then name", () => {
    const row = (
      eval_id: string,
      priority: number,
      sizes: { a?: number; b?: number } = {},
    ) =>
      comparison_row(eval_id, {
        priority,
        changes: Object.fromEntries(
          Object.entries(sizes).map(([id, size]) => [
            id,
            change("worse", { size }),
          ]),
        ),
      })
    const rows = [
      row("p1 small", 1, { a: 0.1, b: 0.2 }),
      row("p1 b none", 1),
      row("p1 large on b", 1, { a: 0, b: 0.9 }),
      row("p1 a none", 1),
      row("p0", 0),
    ]
    const names = (candidate_ids: string[]) =>
      sort_rows(rows, candidate_ids).map((r) => r.eval_name)

    expect(names(["a", "b"])).toEqual([
      "p0",
      "p1 large on b",
      "p1 small",
      "p1 a none",
      "p1 b none",
    ])
    expect(names(["a"])[1]).toBe("p1 small")
    expect(rows[0].eval_name).toBe("p1 small")
  })
})

describe("tags and hidden evals", () => {
  const rows = [
    comparison_row("e1", { tags: ["core", "tone"], score_key: "warmth" }),
    comparison_row("e1", { tags: ["core", "tone"], score_key: "grammar" }),
    comparison_row("e2", { tags: ["core"] }),
    comparison_row("e3", { tags: ["billing"] }),
    comparison_row("e4"),
  ]

  it("keeps the rows that have the tag and aren't hidden", () => {
    const ids = (hidden_eval_ids: string[], view_tag: string | null) =>
      visible_rows(rows, { hidden_eval_ids, view_tag }).map((r) => r.eval_id)

    expect(ids([], null)).toHaveLength(5)
    expect(ids([], "core")).toEqual(["e1", "e1", "e2"])
    expect(ids(["e1"], "core")).toEqual(["e2"])
    expect(ids(["e1"], null)).toEqual(["e2", "e3", "e4"])
  })

  it("counts evals, not scores", () => {
    expect(count_evals(rows)).toBe(4)
    expect(tag_counts(rows, [])).toEqual([
      { tag: "core", n_evals: 2 },
      { tag: "billing", n_evals: 1 },
      { tag: "tone", n_evals: 1 },
    ])
  })

  it("keeps a tag whose evals are all hidden, so its view can stay open", () => {
    expect(tag_counts(rows, ["e3"])).toContainEqual({
      tag: "billing",
      n_evals: 0,
    })
  })
})

describe("chart_rows", () => {
  const ids = (confidence: Confidence) =>
    chart_rows(
      group_by_section(all_rows, ["a", "b"], confidence),
      confidence,
    ).map((row) => row.eval_id)

  it("only has the rows that changed at a level, by section", () => {
    expect(ids("high")).toEqual(["improved_on_a", "better_on_a_worse_on_b"])
    expect(ids("medium")).toEqual([
      "improved_on_a",
      "better_on_a_worse_on_b",
      "worse_on_b_at_medium",
    ])
  })

  it("has every row that a candidate ran at All, also with no change", () => {
    expect(ids("all")).toEqual([
      "improved_on_a",
      "better_on_a_worse_on_b",
      "chance_on_both",
      "worse_on_b_at_medium",
      "run_on_a_only",
    ])
  })
})

describe("change_text", () => {
  it.each([
    {
      change: "better",
      confidence: "medium",
      expected: "significantly better",
    },
    { change: "worse", confidence: "high", expected: "significantly worse" },
    { change: "worse", confidence: "all", expected: "worse" },
    { change: "none", confidence: "medium", expected: "" },
  ] as const)(
    "says $expected for $change at $confidence",
    ({ change, confidence, expected }) => {
      expect(change_text(change, confidence)).toBe(expected)
    },
  )
})

describe("scores_per_eval", () => {
  it("counts the rows of each eval", () => {
    const rows = ["tone", "refunds", "tone"].map((id) => comparison_row(id))
    expect(scores_per_eval(rows)).toEqual({ tone: 2, refunds: 1 })
  })
})
