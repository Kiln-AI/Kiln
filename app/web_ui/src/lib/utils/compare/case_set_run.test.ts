import { describe, expect, it } from "vitest"
import type { JobRecord } from "$lib/stores/jobs_api"
import {
  case_counts,
  eval_job,
  NEITHER_RAN,
} from "./__tests__/changed_cases_fixtures"
import {
  case_set_run,
  failed_run_text,
  open_refusals,
  refusal_texts,
  run_problems,
  type CaseSet,
  type Launch,
  type RunConfigErrors,
} from "./case_set_run"

const set: CaseSet = {
  project_id: "p",
  task_id: "t",
  eval_id: "tone",
  eval_config_id: "judge_tone",
  baseline_id: "base",
  candidate_id: "new",
  split: "train",
}
const for_candidate = { eval_params: { run_config_id: "new" } }
const launch = (overrides: Partial<Launch> = {}): Launch => ({
  started_at: Date.parse("2026-01-01T10:00:00Z"),
  requesting: false,
  run_config_ids: ["base", "new"],
  job_ids: ["1", "2"],
  unlisted_job_ids: [],
  refusals: [],
  ...overrides,
})
const run_of = (
  jobs: JobRecord[],
  launched?: Launch,
  counts = case_counts("train", NEITHER_RAN),
) => case_set_run(set, jobs, launched, counts)

describe("case_set_run while it runs", () => {
  it("adds up the jobs of both run configs, whoever started them", () => {
    const jobs = [
      eval_job("1", { progress: { total: 12, success: 5, error: 1 } }),
      eval_job("2", {
        ...for_candidate,
        status: "pending",
        progress: { total: null, success: 0, error: 0 },
      } as Partial<JobRecord>),
    ]
    expect(run_of(jobs)).toMatchObject({
      status: "running",
      n_done: 6,
      n_cases: 24,
      errors: [{ run_config_id: "base", job_id: "1", n_cases: 1 }],
    })
  })

  it.each([
    ["another eval", { eval_id: "other" }],
    ["another judge", { eval_config_id: "other" }],
    ["another set", { split: "val" }],
    ["another run config", { run_config_id: "other" }],
    ["another project", { project_id: "other" }],
    ["a run without a judge", { judge: false }],
    ["some of the cases", { item_ids: ["case_1"] }],
  ])("leaves out a job for %s", (_, eval_params) => {
    expect(run_of([eval_job("1", { eval_params })]).status).toBe("idle")
  })

  it("leaves out other types of job", () => {
    expect(run_of([eval_job("1", { type: "rag" })]).status).toBe("idle")
  })

  it("has started before its jobs are in the list", () => {
    expect(run_of([], launch({ requesting: true, job_ids: [] }))).toMatchObject(
      { status: "running", n_done: 0, n_cases: 24 },
    )
    expect(
      run_of(
        [eval_job("1", { progress: { total: 12, success: 2, error: 0 } })],
        launch({ unlisted_job_ids: ["2"] }),
      ),
    ).toMatchObject({ status: "running", n_done: 2, n_cases: 24 })
  })

  it("keeps counting a job that finished before the other", () => {
    const finished = eval_job("1", {
      status: "succeeded",
      progress: { total: 12, success: 12, error: 0 },
      ended_at: "2026-01-01T10:02:00Z",
    })
    const going = eval_job("2", {
      ...for_candidate,
      created_at: "2026-01-01T10:00:01Z",
      progress: { total: 12, success: 3, error: 0 },
    })
    expect(run_of([finished, going])).toMatchObject({ n_done: 15, n_cases: 24 })
  })

  it("doesn't count an earlier run", () => {
    const earlier = eval_job("0", {
      status: "failed",
      progress: { total: 12, success: 4, error: 8 },
      created_at: "2026-01-01T08:00:00Z",
      ended_at: "2026-01-01T09:00:00Z",
      // The server changes this when it reads the job again.
      updated_at: "2026-01-01T10:30:00Z",
    })
    const other = eval_job("1", for_candidate)
    expect(run_of([earlier, other])).toMatchObject({
      n_done: 0,
      n_cases: 12,
      errors: [],
    })
  })

  it("counts one job for each run config", () => {
    const [finished, again] = [
      eval_job("1", {
        status: "succeeded",
        progress: { total: 12, success: 9, error: 3 },
        ended_at: "2026-01-01T10:05:00Z",
      }),
      // For a comparison with a third run config.
      eval_job("3", {
        created_at: "2026-01-01T10:06:00Z",
        progress: { total: 12, success: 10, error: 0 },
      }),
    ]
    const other = eval_job("2", {
      ...for_candidate,
      progress: { total: 12, success: 4, error: 0 },
    })
    const jobs = [finished, other, again]
    expect(run_of(jobs, launch())).toMatchObject({
      n_done: 14,
      n_cases: 24,
      errors: [],
    })

    const finished_again = eval_job("3", {
      ...again,
      status: "succeeded",
      progress: { total: 12, success: 11, error: 1 },
      ended_at: "2026-01-01T10:08:00Z",
    })
    expect(run_of([finished, other, finished_again], launch())).toMatchObject({
      n_done: 16,
      n_cases: 24,
      errors: [{ job_id: "3", n_cases: 1 }],
    })
  })

  it("is paused only when everything left is", () => {
    const paused = eval_job("1", { status: "paused" })
    expect(run_of([paused])).toMatchObject({
      status: "paused",
      paused_job_ids: ["1"],
    })
    expect(run_of([paused, eval_job("2", for_candidate)]).status).toBe(
      "running",
    )
    expect(run_of([paused], launch({ unlisted_job_ids: ["2"] })).status).toBe(
      "running",
    )
  })
})

describe("case_set_run after it ran", () => {
  const failed = eval_job("1", {
    status: "failed",
    progress: { total: 12, success: 9, error: 3 },
    error: { error: "The model is gone." } as JobRecord["error"],
  })

  it("says what went wrong in the latest run", () => {
    expect(run_of([failed])).toMatchObject({
      status: "idle",
      errors: [
        {
          run_config_id: "base",
          job_id: "1",
          n_cases: 3,
          failure: "The model is gone.",
        },
      ],
    })
    const later = eval_job("2", {
      status: "succeeded",
      created_at: "2026-01-02T10:00:00Z",
    })
    expect(run_of([failed, later]).errors).toEqual([])
  })

  it("says nothing once no case is left to run", () => {
    expect(run_of([failed], undefined, case_counts("train")).errors).toEqual([])
  })
})

describe("what went wrong, in words", () => {
  const errors = (
    run_config_id: string,
    n_cases: number,
    failure: string | null = null,
  ): RunConfigErrors => ({
    run_config_id,
    job_id: `job_${run_config_id}`,
    n_cases,
    failure,
  })
  const name_of = (id: string) => (id === "base" ? "v12" : "v13")

  it("adds up the cases, and says each reason once", () => {
    expect(
      run_problems([
        errors("base", 2, "The model is gone."),
        errors("new", 1, "The model is gone."),
      ]),
    ).toEqual(["3 cases failed to run.", "The run stopped. The model is gone."])
    expect(run_problems([errors("base", 1)])).toEqual(["1 case failed to run."])
    expect(run_problems([])).toEqual([])
  })

  it("drops the refusal of a run config that has run since", () => {
    const refused = launch({
      refusals: [
        { run_config_id: "base", message: "No judge." },
        { run_config_id: "new", message: "No judge." },
      ],
    })
    const both = ["base", "new"]
    const still_refused = (jobs: JobRecord[], ids_to_run = both) =>
      open_refusals(set, jobs, refused, ids_to_run).map(
        ({ run_config_id }) => run_config_id,
      )
    const created_at = "2026-01-01T10:30:00Z"
    const earlier = eval_job("1", { created_at: "2026-01-01T09:30:00Z" })
    const on_val = eval_job("2", { created_at, eval_params: { split: "val" } })
    expect(still_refused([earlier, on_val])).toEqual(both)
    expect(still_refused([eval_job("3", { created_at })])).toEqual(["new"])
    expect(still_refused([], ["base"])).toEqual(["base"])
    expect(open_refusals(set, [], undefined, both)).toEqual([])
  })

  it("names the run configs that the server refused", () => {
    expect(
      refusal_texts(
        [
          { run_config_id: "base", message: "No judge." },
          { run_config_id: "new", message: "No judge." },
        ],
        name_of,
      ),
    ).toEqual(["Could not run v12 and v13. No judge."])
  })

  it.each([
    [
      "why the job stopped",
      [errors("base", 12), errors("new", 3, "The model is gone.")],
      "A case error.",
      "The model is gone.",
    ],
    [
      "why a case failed",
      [errors("base", 12)],
      "A case error.",
      "A case error.",
    ],
    [
      "that every case failed",
      [errors("base", 12), errors("new", 12)],
      null,
      "All 12 cases failed on v12 and v13.",
    ],
    [
      "how many cases failed",
      [errors("base", 7), errors("new", 5)],
      null,
      "12 cases failed to run.",
    ],
  ])("gives one reason for a set without results: %s", (_, all, why, text) => {
    expect(failed_run_text(all, why, 12, name_of)).toBe(text)
  })
})
