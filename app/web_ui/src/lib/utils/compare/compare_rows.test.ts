import { describe, expect, it } from "vitest"
import {
  change,
  comparison_row,
  MEDIUM_ONLY,
  met_cell,
  NOT_RUN,
  NOT_SIGNIFICANT,
  run_cell,
  under_cell,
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
  under_target_groups,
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
      cell: run_cell(0, { level: null, n_excluded: 10 }),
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

describe("rows under target", () => {
  const same = change("same")
  const target = { type: "min_pass_rate", value: 0.8 } as const
  const slipped = comparison_row("slipped", {
    target,
    cells: { base: met_cell(0.8), a: under_cell(0.7), b: met_cell(0.9) },
    changes: { a: same, b: same },
  })
  const section_at_medium = (
    overrides: Parameters<typeof comparison_row>[1],
    candidate_ids = ["a", "b"],
  ) =>
    section_of(
      comparison_row("e", { ...slipped, ...overrides }),
      candidate_ids,
      "medium",
    )

  it("have a section when unchanged, also if the baseline met the target", () => {
    expect(section_at_medium({})).toBe("no_change_under_target")
  })

  it.each([
    [change("better"), same, "improved"],
    [change("worse"), same, "regressed"],
    [change("worse"), change("better"), "mixed"],
  ])("stay with the changed rows", (a, b, expected) => {
    expect(section_at_medium({ changes: { a, b } })).toBe(expected)
  })

  it.each([
    {
      name: "only the baseline is under",
      cells: { base: under_cell(0.7), a: met_cell(0.8), b: met_cell(0.8) },
      expected: "no_change",
    },
    {
      name: "the only result under target is incomplete",
      cells: {
        base: met_cell(0.8),
        a: run_cell(0.7, { percent_complete: 0.5 }),
        b: met_cell(0.8),
      },
      expected: "no_change",
    },
    {
      name: "no candidate has run",
      cells: { base: under_cell(0.7), a: NOT_RUN, b: NOT_RUN },
      expected: "not_run",
    },
    {
      name: "one candidate is under and the other hasn't run",
      cells: { base: met_cell(0.8), a: NOT_RUN, b: under_cell(0.7) },
      expected: "no_change_under_target",
    },
  ])("are in $expected when $name", ({ cells, expected }) => {
    expect(section_at_medium({ cells })).toBe(expected)
  })

  it("only look at the candidates they're given", () => {
    expect(section_at_medium({}, ["b"])).toBe("no_change")
  })

  it("count as no change", () => {
    expect(count_results([slipped], "a", "medium")).toEqual({
      improved: 0,
      regressed: 0,
      not_run: 0,
      no_change: 1,
    })
  })

  it("are on the chart only at All", () => {
    const shown = (confidence: Confidence) =>
      chart_rows(
        group_by_section([slipped], ["a", "b"], confidence),
        confidence,
      )
    expect(shown("medium")).toEqual([])
    expect(shown("all")).toEqual([slipped])
  })
})

describe("under_target_groups", () => {
  const stars = { type: "min_mean_score", value: 4.5 } as const
  const percent = { type: "min_pass_rate", value: 0.9 } as const
  const row = (
    eval_name: string,
    priority: number,
    a: ReturnType<typeof run_cell>,
    overrides: Parameters<typeof comparison_row>[1] = {},
  ) =>
    comparison_row(eval_name, {
      priority,
      target: percent,
      cells: { base: under_cell(0), a, b: met_cell(0.9) },
      ...overrides,
    })
  const rows = [
    row("p2", 2, under_cell(0.1)),
    row("p0 b near", 0, under_cell(0.8)),
    row("p0 a near", 0, under_cell(0.8)),
    row("p0 stars", 0, under_cell(3.5), {
      score_type: "five_star",
      target: stars,
    }),
    row("p0 far on b", 0, met_cell(0.9), {
      cells: { base: met_cell(1), a: met_cell(0.9), b: under_cell(0.4) },
    }),
  ]

  it("groups by priority, furthest below target first, then by name", () => {
    expect(
      under_target_groups(rows, ["a", "b"]).map(({ rows, ...head }) => ({
        ...head,
        names: rows.map((r) => r.eval_name),
      })),
    ).toEqual([
      {
        priority: 0,
        title: "P0 · 4",
        names: ["p0 far on b", "p0 stars", "p0 a near", "p0 b near"],
      },
      { priority: 2, title: "P2 · 1", names: ["p2"] },
    ])
  })

  it("has no groups without rows", () => {
    expect(under_target_groups([], ["a"])).toEqual([])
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
