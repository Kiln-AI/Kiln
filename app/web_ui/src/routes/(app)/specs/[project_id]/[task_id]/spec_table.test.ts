import { describe, it, expect } from "vitest"
import type { Eval, Spec } from "$lib/types"
import {
  compute_table,
  count_row_tags,
  eval_ids_to_run,
  resolved_priority,
  row_tags,
} from "./spec_table"
import { resolved_status } from "$lib/utils/spec_status"

function make_spec(overrides: Partial<Spec> = {}): Spec {
  return {
    id: "spec1",
    name: "Spec One",
    definition: "definition",
    properties: { spec_type: "toxicity" },
    priority: 1,
    status: "active",
    tags: [],
    eval_id: "eval1",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  } as Spec
}

function make_eval(overrides: Partial<Eval> = {}): Eval {
  return {
    id: "eval1",
    name: "Eval One",
    eval_set_filter_id: "tag::eval_set",
    eval_configs_filter_id: "tag::golden",
    output_scores: [{ name: "score", type: "pass_fail" }],
    priority: 1,
    status: "active",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  } as Eval
}

function by_id(...evals: Eval[]): Map<string, Eval> {
  return new Map(evals.map((e) => [e.id ?? "", e]))
}

describe("resolved priority/status", () => {
  it("prefers the eval's values over the spec's", () => {
    const spec = make_spec({ priority: 1, status: "active" })
    const evaluator = make_eval({ priority: 3, status: "archived" })
    expect(resolved_priority(spec, by_id(evaluator))).toBe(3)
    expect(resolved_status(spec, by_id(evaluator))).toBe("archived")
  })

  it("falls back to the spec when the eval is missing or unset", () => {
    const spec = make_spec({ priority: 2, status: "deprecated" })
    expect(resolved_priority(spec, by_id())).toBe(2)
    expect(resolved_status(spec, by_id())).toBe("deprecated")

    const unset_eval = make_eval({ priority: null, status: null })
    expect(resolved_priority(spec, by_id(unset_eval))).toBe(2)
    expect(resolved_status(spec, by_id(unset_eval))).toBe("deprecated")
  })
})

describe("compute_table archive partitioning", () => {
  // Regression guard for the archive-from-the-list flow: archiving updates
  // the EVAL's status, so the row must leave the active section based on the
  // eval, not the spec's stale copy.
  it("a spec whose eval is archived leaves the active rows", () => {
    const spec = make_spec({ status: "active" })
    const archived_eval = make_eval({ status: "archived" })

    const hidden = compute_table(
      [spec],
      [archived_eval],
      by_id(archived_eval),
      new Map(),
      false,
      [],
      "created_at",
      "desc",
    )
    expect(hidden.rows).toEqual([])
    expect(hidden.filtered).toEqual([])

    const shown = compute_table(
      [spec],
      [archived_eval],
      by_id(archived_eval),
      new Map(),
      true,
      [],
      "created_at",
      "desc",
    )
    expect(shown.rows?.length).toBe(1)
  })

  it("archived spec-less evals are hidden unless show_archived", () => {
    const legacy = make_eval({ id: "legacy1", status: "archived" })

    const hidden = compute_table(
      [],
      [legacy],
      by_id(legacy),
      new Map(),
      false,
      [],
      "created_at",
      "desc",
    )
    expect(hidden.rows).toEqual([])

    const shown = compute_table(
      [],
      [legacy],
      by_id(legacy),
      new Map(),
      true,
      [],
      "created_at",
      "desc",
    )
    expect(shown.rows?.map((r) => r.type)).toEqual(["legacy_eval"])
  })

  it("sorts by the eval's priority for spec rows", () => {
    const eval_a = make_eval({ id: "eval_a", priority: 3 })
    const eval_b = make_eval({ id: "eval_b", priority: 0 })
    const spec_a = make_spec({ id: "spec_a", eval_id: "eval_a", priority: 0 })
    const spec_b = make_spec({ id: "spec_b", eval_id: "eval_b", priority: 3 })

    const { rows } = compute_table(
      [spec_a, spec_b],
      [eval_a, eval_b],
      by_id(eval_a, eval_b),
      new Map(),
      false,
      [],
      "priority",
      "desc",
    )
    // Highest priority (P0) first, taken from the EVAL (spec values inverted)
    expect(rows?.map((r) => r.data.id)).toEqual(["spec_b", "spec_a"])
  })
})

describe("row_tags", () => {
  const spec = make_spec({ tags: ["from_spec"] })

  it.each([
    { tags: ["core"], expected: ["core"] },
    { tags: [], expected: [] },
    { tags: null, expected: [] },
  ])("is $expected when a spec's eval has $tags", ({ tags, expected }) => {
    const row = { type: "spec" as const, data: spec }
    expect(row_tags(row, by_id(make_eval({ tags })))).toEqual(expected)
  })

  it("falls back to the spec only when its eval didn't load", () => {
    expect(row_tags({ type: "spec", data: spec }, by_id())).toEqual([
      "from_spec",
    ])
  })

  it("is the eval's own tags for an eval without a spec", () => {
    const tagged = make_eval({ tags: ["core"] })
    const untagged = make_eval({ tags: undefined })
    expect(row_tags({ type: "legacy_eval", data: tagged }, by_id())).toEqual([
      "core",
    ])
    expect(row_tags({ type: "legacy_eval", data: untagged }, by_id())).toEqual(
      [],
    )
  })
})

describe("filtering by tag", () => {
  const evals = [
    make_eval({ id: "with_spec", tags: ["core", "refunds"] }),
    make_eval({ id: "stale_spec", tags: [] }),
    make_eval({ id: "archived", tags: ["core"], status: "archived" }),
    make_eval({ id: "no_spec", tags: ["core"] }),
    make_eval({ id: "no_spec_untagged", tags: [] }),
    make_eval({ id: "no_spec_archived", tags: ["core"], status: "archived" }),
  ]
  const specs = ["with_spec", "stale_spec", "archived"].map((eval_id) =>
    make_spec({ id: `spec_of_${eval_id}`, eval_id, tags: ["core"] }),
  )

  function filter(filter_tags: string[], show_archived = false) {
    const { rows, filtered } = compute_table(
      specs,
      evals,
      by_id(...evals),
      new Map(),
      show_archived,
      filter_tags,
      "created_at",
      "desc",
    )
    return {
      rows: rows?.map((row) => row.data.id),
      filtered: filtered?.map((spec) => spec.id),
    }
  }

  it("shows every row without a filter", () => {
    expect(filter([]).rows).toEqual([
      "spec_of_with_spec",
      "spec_of_stale_spec",
      "no_spec",
      "no_spec_untagged",
    ])
  })

  it("filters by the eval's tags, with or without a spec", () => {
    expect(filter(["core"]).rows).toEqual(["spec_of_with_spec", "no_spec"])
  })

  it("needs every chosen tag on the eval", () => {
    expect(filter(["core", "refunds"]).rows).toEqual(["spec_of_with_spec"])
    expect(filter(["core", "missing"]).rows).toEqual([])
  })

  it("filters archived rows too", () => {
    expect(filter(["core"], true).rows).toEqual([
      "spec_of_with_spec",
      "spec_of_archived",
      "no_spec",
      "no_spec_archived",
    ])
    expect(filter(["refunds"], true).rows).toEqual(["spec_of_with_spec"])
  })

  // The page selects from `filtered`.
  it("leaves evals without a spec out of the selectable specs", () => {
    expect(filter([]).filtered).toEqual([
      "spec_of_with_spec",
      "spec_of_stale_spec",
    ])
    expect(filter(["core"]).filtered).toEqual(["spec_of_with_spec"])
  })
})

describe("count_row_tags", () => {
  it("counts the tags of both kinds of row, leaving out the excluded ones", () => {
    const with_spec = make_eval({ id: "e1", tags: ["core", "refunds"] })
    const no_spec = make_eval({ id: "e2", tags: ["core", "refunds", "tools"] })
    const rows = [
      { type: "spec" as const, data: make_spec({ eval_id: "e1" }) },
      { type: "legacy_eval" as const, data: no_spec },
    ]

    expect(count_row_tags(rows, by_id(with_spec, no_spec), ["core"])).toEqual({
      refunds: 2,
      tools: 1,
    })
  })
})

describe("eval_ids_to_run", () => {
  const rows = [
    { type: "spec" as const, data: make_spec({ id: "s2", eval_id: "e2" }) },
    { type: "legacy_eval" as const, data: make_eval({ id: "no_spec" }) },
    { type: "spec" as const, data: make_spec({ id: "s1", eval_id: "e1" }) },
    { type: "spec" as const, data: make_spec({ id: "s0", eval_id: null }) },
  ]

  it("takes every row's eval when none is selected", () => {
    expect(eval_ids_to_run(rows, new Set())).toEqual(["e2", "no_spec", "e1"])
  })

  it("takes the selected rows' evals only, in table order", () => {
    expect(eval_ids_to_run(rows, new Set(["s1", "s2"]))).toEqual(["e2", "e1"])
    // A spec without an eval has nothing to run.
    expect(eval_ids_to_run(rows, new Set(["s0"]))).toEqual([])
  })
})
