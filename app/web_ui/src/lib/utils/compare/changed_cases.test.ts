import { describe, expect, it } from "vitest"
import {
  case_counts,
  changed_case,
  NEITHER_RAN,
  NO_CASES,
  NONE_SCORED_ON_BOTH,
  NOTHING_CHANGED,
} from "./__tests__/changed_cases_fixtures"
import { comparison_row, run_cell } from "./__tests__/comparison_fixtures"
import type { CaseSetRun } from "./case_set_run"
import {
  case_groups,
  case_result,
  case_set_notice,
  case_set_view,
  not_run_text,
  nothing_to_compare_text,
  result_text,
  score_text,
  set_contents,
  set_note,
  to_run_text,
  unlisted_text,
} from "./changed_cases"

const names = { baseline: "v12", candidate: "v13" }
const train = (overrides = {}) => case_counts("train", overrides)

describe("what a set holds", () => {
  it.each([
    ["cases that changed", {}, "changed", "7 changed"],
    ["no case that changed", NOTHING_CHANGED, "no_changes", "No changes"],
    ["cases that weren't run", NEITHER_RAN, "not_run", "Not run"],
    [
      "cases one of them didn't run",
      { ...NEITHER_RAN, n_baseline: 12, n_baseline_to_run: 0 },
      "not_run",
      "Not run",
    ],
    [
      "no case scored on both",
      NONE_SCORED_ON_BOTH,
      "nothing_to_compare",
      "Nothing to compare",
    ],
    ["no cases", NO_CASES, "no_cases", "No cases"],
    [
      "changes in a set that ran in part",
      { n_candidate: 7, n_candidate_to_run: 5, n_paired: 7 },
      "changed",
      "7 changed",
    ],
  ])("%s", (_, overrides, contents, note) => {
    expect(set_contents(train(overrides))).toBe(contents)
    expect(set_note(train(overrides), "idle")).toBe(note)
  })

  it("says that its run is going, or paused", () => {
    expect(set_note(train(), "running")).toBe("Running")
    expect(set_note(train(), "paused")).toBe("Paused")
  })
})

describe("what to show for a set", () => {
  const run = (status: CaseSetRun["status"]): CaseSetRun => ({
    status,
    n_done: 0,
    n_cases: 24,
    paused_job_ids: [],
    errors: [],
  })

  it("is what it holds, unless it runs", () => {
    expect(case_set_view(train(), run("idle"), false)).toBe("changed")
    expect(case_set_view(train(), run("running"), false)).toBe("running")
    expect(case_set_view(train(), run("paused"), false)).toBe("running")
    expect(case_set_view(train(NO_CASES), run("running"), false)).toBe(
      "no_cases",
    )
  })

  it("is loading until there are counts from after its run", () => {
    expect(case_set_view(null, null, false)).toBe("loading")
    expect(case_set_view(train(NEITHER_RAN), run("idle"), true)).toBe("loading")
  })

  it.each([
    ["no_cases", NO_CASES, `This eval has no "train" cases`, null],
    [
      "nothing_to_compare",
      NONE_SCORED_ON_BOTH,
      `The "train" set has no cases to compare`,
      "All 12 cases were run, but none was scored for both v12 and v13.",
    ],
    [
      "no_changes",
      NOTHING_CHANGED,
      `No cases changed on the "train" set`,
      "12 cases had the same result on both.",
    ],
    [
      "not_run",
      NEITHER_RAN,
      `The "train" set has not been run`,
      "v12 and v13 have no results on its 12 cases.",
    ],
  ] as const)(
    "has a title and a reason for %s",
    (view, overrides, title, description) => {
      expect(case_set_notice(view, train(overrides), names, null)).toEqual({
        title,
        description,
        is_error: false,
      })
    },
  )

  it("says why the set could not be run", () => {
    expect(
      case_set_notice("not_run", train(NEITHER_RAN), names, "No API key."),
    ).toEqual({
      title: `The "train" set could not be run`,
      description: "No API key.",
      is_error: true,
    })
  })

  it.each(["loading", "running", "changed"] as const)(
    "has no notice for %s",
    (view) => {
      expect(case_set_notice(view, train(), names, null)).toBeNull()
    },
  )
})

describe("the result that was clicked", () => {
  it("counts passes", () => {
    const row = comparison_row("tone", {
      cells: { base: run_cell(0.1), a: run_cell(0.7) },
    })
    expect(result_text(row, "base", "a")).toBe(
      "on the test set, from 1 of 10 to 7 of 10",
    )
  })

  it("averages ratings", () => {
    const row = comparison_row("tone", {
      score_type: "five_star",
      cells: { base: run_cell(3.42), a: run_cell(4.2) },
    })
    expect(result_text(row, "base", "a")).toBe(
      "on the test set, from 3.4 to 4.2",
    )
  })
})

describe("sentences", () => {
  it("says how each run config did", () => {
    expect(score_text(train(), "pass_fail", names)).toBe(
      "v12 passed 2 of 12. v13 passed 7 of 12.",
    )
    const rated = train({
      baseline: { value: 3.4, low: null, high: null, n: 12 },
      candidate: { value: 4.2, low: null, high: null, n: 12 },
    })
    expect(score_text(rated, "five_star", names)).toBe(
      "v12 averaged 3.4. v13 averaged 4.2.",
    )
  })

  it("names the run configs without results", () => {
    expect(not_run_text(train(NEITHER_RAN), names)).toBe(
      "v12 and v13 have no results on its 12 cases.",
    )
    expect(
      not_run_text(
        train({ ...NEITHER_RAN, dataset_size: 1, n_baseline: 1 }),
        names,
      ),
    ).toBe("v13 has no results on its 1 case.")
    expect(
      not_run_text(
        train({ ...NEITHER_RAN, n_baseline: 5, n_candidate: 5 }),
        names,
      ),
    ).toBe("v12 and v13 have no results on the same cases.")
  })

  it("says why a set that ran has nothing to compare", () => {
    expect(nothing_to_compare_text(train(NONE_SCORED_ON_BOTH), names)).toBe(
      "All 12 cases were run, but none was scored for both v12 and v13.",
    )
    expect(
      nothing_to_compare_text(
        train({ ...NONE_SCORED_ON_BOTH, dataset_size: 1 }),
        names,
      ),
    ).toBe("Its 1 case was run, but it wasn't scored for both v12 and v13.")
  })

  it("accounts for the cases that aren't listed", () => {
    expect(unlisted_text(train())).toBe("5 cases had the same result on both.")
    expect(unlisted_text(train({ n_paired: 8, n_candidate: 8 }))).toBe(
      "1 case had the same result on both. 4 cases were left out, with no result on one or both.",
    )
    expect(unlisted_text(train({ n_paired: 7, dataset_size: 8 }))).toBe(
      "1 case was left out, with no result on one or both.",
    )
    expect(unlisted_text(train({ n_paired: 7, dataset_size: 7 }))).toBe("")
  })

  it("says what a run would do, for the cases left to run", () => {
    expect(to_run_text(train(NEITHER_RAN), names)).toBe(
      "24 cases will run: 12 on v12 and 12 on v13.",
    )
    expect(
      to_run_text(
        train({ n_baseline_to_run: 0, n_candidate_to_run: 1 }),
        names,
      ),
    ).toBe("1 case will run on v13.")
  })
})

describe("one case", () => {
  it.each([
    ["pass_fail", 1, "Pass"],
    ["pass_fail_critical", -1, "Fail"],
    ["pass_fail", 0.5, "Pass"],
    ["pass_fail", 0.49, "Fail"],
    ["five_star", 3.5, "3.5"],
  ] as const)("shows a %s score of %d as %s", (score_type, score, shown) => {
    expect(case_result(score_type, score)).toBe(shown)
  })
})

describe("case_groups", () => {
  const cases = [
    changed_case("1"),
    changed_case("2"),
    changed_case("3", { direction: "worse" }),
  ]
  const titles = (...args: Parameters<typeof case_groups>) =>
    case_groups(...args).map((group) => group.title)

  it("starts with the cases that went the way of the result", () => {
    expect(titles(cases, "pass_fail", "better")).toEqual([
      "2 cases now pass",
      "1 case now fails",
    ])
    expect(titles(cases, "pass_fail", "worse")).toEqual([
      "1 case now fails",
      "2 cases now pass",
    ])
  })

  it("doesn't say pass or fail for ratings", () => {
    expect(titles(cases, "five_star", "better")).toEqual([
      "2 cases scored higher",
      "1 case scored lower",
    ])
  })

  it("leaves out an empty group", () => {
    expect(titles(cases.slice(0, 1), "pass_fail", "worse")).toEqual([
      "1 case now passes",
    ])
  })
})
