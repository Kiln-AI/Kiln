import { describe, expect, it } from "vitest"
import type { EvalBatchItem } from "$lib/stores/jobs_api"
import type { Eval } from "$lib/types"
import {
  add_evals_options,
  cannot_run_reason,
  not_started_reason,
  run_evals_label,
} from "./run_evals"

function make_eval(overrides: Partial<Eval> = {}): Eval {
  return {
    id: "e",
    name: "Eval",
    status: "active",
    current_config_id: "judge",
    tags: [],
    ...overrides,
  } as Eval
}

describe("run_evals_label", () => {
  it.each([
    [0, "Run Evals"],
    [1, "Run Eval"],
    [9, "Run 9 Evals"],
  ])("names a run of %s", (n, label) => {
    expect(run_evals_label(n)).toBe(label)
  })
})

describe("cannot_run_reason", () => {
  it.each([
    ["a default judge", {}, undefined, null],
    ["no status", { status: null }, undefined, null],
    ["another status", { status: "archived" }, undefined, "not active"],
    ["one judge", { current_config_id: null }, 1, null],
    ["no judge", { current_config_id: null }, 0, "no default judge"],
    ["two judges", { current_config_id: null }, 2, "no default judge"],
    ["judges it doesn't know", { current_config_id: null }, undefined, null],
  ] as [string, Partial<Eval>, number | undefined, string | null][])(
    "handles an eval with %s",
    (_, overrides, judge_count, reason) => {
      expect(cannot_run_reason(make_eval(overrides), judge_count)).toBe(reason)
    },
  )
})

describe("add_evals_options", () => {
  const evals = [
    make_eval({ id: "tone", name: "tone", tags: ["core", "daily"] }),
    make_eval({ id: "refund", name: "Refund", tags: ["core", "billing"] }),
    make_eval({ id: "old", name: "Old", tags: ["core"], status: "archived" }),
    make_eval({ id: "gone", tags: ["retired"], status: "deprecated" }),
  ]

  it("lists the tags by size, then the evals by name, active ones only", () => {
    expect(add_evals_options(evals, [])).toEqual([
      {
        label: "Add Evals by Tag",
        options: [
          {
            label: "core",
            description: "2 evals",
            value: ["refund", "tone"],
          },
          { label: "billing", description: "1 eval", value: ["refund"] },
          { label: "daily", description: "1 eval", value: ["tone"] },
        ],
      },
      {
        label: "Add Individual Eval",
        options: [
          { label: "Refund", value: ["refund"] },
          { label: "tone", value: ["tone"] },
        ],
      },
    ])
  })

  it("disables what has nothing left to add", () => {
    const added = add_evals_options(evals, ["tone"]).flatMap(({ options }) =>
      options.filter((o) => o.disabled).map((o) => [o.label, o.badge]),
    )
    expect(added).toEqual([
      ["daily", "added"],
      ["tone", "added"],
    ])
  })

  it("leaves out empty groups", () => {
    const groups = (evals: Eval[]) =>
      add_evals_options(evals, []).map(({ label }) => label)
    expect(groups([make_eval()])).toEqual(["Add Individual Eval"])
    expect(groups([])).toEqual([])
  })
})

describe("not_started_reason", () => {
  it.each([
    ["not_active", null, "not active"],
    ["no_default_judge", null, "no default judge"],
    ["no_split", null, "no test set"],
    ["empty_split", null, "test set is empty"],
    ["nothing_to_run", null, "already has results on v13"],
    ["cannot_run", "The file is broken.", "The file is broken."],
    ["cannot_run", null, "unknown error"],
  ] as [EvalBatchItem["not_started"], string | null, string][])(
    "%s with detail %s",
    (not_started, detail, reason) => {
      const item = { not_started, detail } as EvalBatchItem
      expect(not_started_reason(item, "v13")).toBe(reason)
    },
  )
})
