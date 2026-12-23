// @vitest-environment jsdom
import { get, writable } from "svelte/store"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { FakeEventSource } from "$lib/test_support/fake_event_source"
import {
  case_set_key,
  case_set_run,
  is_set_running,
  type CaseSet,
} from "$lib/utils/compare/case_set_run"
import {
  case_counts,
  eval_job,
  NEITHER_RAN,
} from "$lib/utils/compare/__tests__/changed_cases_fixtures"
import type { JobRecord } from "./jobs_api"

const { mock_get, mock_post, stores } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  mock_post: vi.fn(),
  // Filled in below: a store can't be created before the imports have run.
  stores: {} as { ui_state: unknown },
}))
const ui_state = writable({ current_project_id: "p" })
stores.ui_state = ui_state
vi.mock("$lib/stores", () => ({
  get ui_state() {
    return stores.ui_state
  },
}))
vi.mock("$lib/api_client", () => ({
  base_url: "http://localhost",
  client: { GET: mock_get, POST: mock_post },
}))
vi.stubGlobal("EventSource", FakeEventSource)

const { create_case_set_runs } = await import("./case_set_runs")
const { jobs_store } = await import("./jobs_store")

const set: CaseSet = {
  project_id: "p",
  task_id: "t",
  eval_id: "tone",
  eval_config_id: "judge_tone",
  baseline_id: "base",
  candidate_id: "new",
  split: "train",
}
/** What the open stream says there is. */
const list_jobs = (...jobs: JobRecord[]) =>
  FakeEventSource.latest().emit("snapshot", { jobs })
const job_for = (run_config_id: string, status: JobRecord["status"]) =>
  eval_job(`job_${run_config_id}`, { status, eval_params: { run_config_id } })

let subscriptions: (() => void)[] = []

function create() {
  const on_finished = vi.fn()
  const runs = create_case_set_runs("p", on_finished)
  subscriptions.push(runs.subscribe(() => {}))
  const is_running = () => {
    const { jobs, launches } = get(runs)
    return is_set_running(set, jobs, launches[case_set_key(set)])
  }
  return { runs, on_finished, is_running }
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0))

beforeEach(() => {
  FakeEventSource.reset()
  ui_state.set({ current_project_id: "p" })
  mock_get.mockReset()
  mock_get.mockResolvedValue({ data: {}, response: { status: 200 } })
  mock_post.mockReset()
  mock_post.mockImplementation(async (_, { body }) => ({
    data: { job_id: `job_${body.run_config_id}`, status: "pending" },
  }))
})

afterEach(() => {
  subscriptions.forEach((unsubscribe) => unsubscribe())
  subscriptions = []
})

it("starts one job for each run config, and none while the set runs", async () => {
  const { runs, is_running } = create()
  const started = runs.start(set, ["base", "new"])
  expect(is_running()).toBe(true)
  runs.start(set, ["base", "new"])
  await started
  await runs.start(set, ["base", "new"])

  expect(mock_post.mock.calls).toEqual(
    ["base", "new"].map((run_config_id) => [
      "/api/jobs/evals/run",
      {
        body: {
          project_id: "p",
          task_id: "t",
          eval_id: "tone",
          eval_config_id: "judge_tone",
          run_config_id,
          split: "train",
          judge: true,
        },
      },
    ]),
  )
})

it("reports a set once, when its last job is done", async () => {
  const { runs, on_finished, is_running } = create()
  await runs.start(set, ["base", "new"])
  // Started, but not in the list yet.
  expect(is_running()).toBe(true)
  list_jobs(job_for("base", "running"), job_for("new", "running"))
  list_jobs(job_for("base", "succeeded"), job_for("new", "running"))
  expect(on_finished).not.toHaveBeenCalled()
  list_jobs(job_for("base", "succeeded"), job_for("new", "failed"))
  list_jobs(job_for("base", "succeeded"))
  expect(on_finished).toHaveBeenCalledOnce()
  expect(on_finished).toHaveBeenCalledWith(set)
  expect(is_running()).toBe(false)
})

it("reports a watched set that something else ran", () => {
  const { runs, on_finished } = create()
  list_jobs(job_for("base", "running"))
  runs.watch([set, { ...set, split: "val" }])
  // Watching other sets doesn't stop watching one that runs.
  runs.watch([])
  list_jobs(job_for("base", "succeeded"))
  expect(on_finished).toHaveBeenCalledOnce()
  expect(on_finished).toHaveBeenCalledWith(set)
})

it("keeps why the server didn't run one, and runs the other", async () => {
  mock_post.mockImplementationOnce(async () => ({
    error: { message: "No API key." },
  }))
  const { runs, is_running } = create()
  await runs.start(set, ["base", "new"])
  expect(is_running()).toBe(true)
  expect(get(runs).launches[case_set_key(set)]).toMatchObject({
    job_ids: ["job_new"],
    refusals: [{ run_config_id: "base", message: "No API key." }],
  })
})

it("doesn't report a set that never started", async () => {
  mock_post.mockResolvedValue({ error: { message: "No API key." } })
  const { runs, on_finished, is_running } = create()
  await runs.start(set, ["base", "new"])
  expect(is_running()).toBe(false)
  expect(on_finished).not.toHaveBeenCalled()

  mock_post.mockResolvedValue({ data: { job_id: "job_base" } })
  await runs.start(set, ["base"])
  expect(get(runs).launches[case_set_key(set)].refusals).toEqual([])
})

it("doesn't add the last run's jobs to the next run's progress", async () => {
  const { runs } = create()
  await runs.start(set, ["base", "new"])
  const finished = {
    status: "succeeded",
    ended_at: "2026-01-01T10:05:00Z",
    progress: { total: 12, success: 9, error: 3 },
  } as const
  const last_run = ["base", "new"].map((run_config_id) =>
    eval_job(`job_${run_config_id}`, {
      ...finished,
      eval_params: { run_config_id },
    }),
  )
  list_jobs(...last_run)

  // Something else runs one of the two again.
  const again = eval_job("again", {
    created_at: "2026-01-01T11:00:00Z",
    progress: { total: 12, success: 1, error: 0 },
  })
  list_jobs(...last_run, again)
  const { jobs, launches } = get(runs)
  expect(
    case_set_run(
      set,
      jobs,
      launches[case_set_key(set)],
      case_counts("train", NEITHER_RAN),
    ),
  ).toMatchObject({ n_done: 1, n_cases: 12, errors: [] })
})

it("starts the whole set while a job runs some of its cases", async () => {
  const { runs, is_running } = create()
  list_jobs(
    eval_job("some", { status: "paused", eval_params: { item_ids: ["c1"] } }),
  )
  expect(is_running()).toBe(false)
  await runs.start(set, ["base", "new"])
  expect(mock_post).toHaveBeenCalledTimes(2)
})

it.each([
  { status: "succeeded", n_reports: 1 },
  { status: "running", n_reports: 0 },
] as const)(
  "reports a job once that was $status when its request failed",
  async ({ status, n_reports }) => {
    const { runs, on_finished } = create()
    const created_at = new Date(Date.now() + 1000).toISOString()
    const accepted = (status: JobRecord["status"]) =>
      eval_job("job_base", { status, created_at })
    mock_post.mockImplementation(async () => {
      list_jobs(accepted("running"))
      list_jobs(accepted(status))
      throw new TypeError("Failed to fetch")
    })
    await runs.start(set, ["base"])
    expect(on_finished).toHaveBeenCalledTimes(n_reports)

    list_jobs(accepted("succeeded"))
    expect(on_finished).toHaveBeenCalledOnce()
  },
)

it("reports a job once that ended before it was listed, after its request failed", async () => {
  mock_post.mockRejectedValue(new TypeError("Failed to fetch"))
  const { runs, on_finished } = create()
  const before = eval_job("before", { status: "succeeded" })
  await runs.start(set, ["base"])
  list_jobs(before)
  expect(on_finished).not.toHaveBeenCalled()

  const accepted = eval_job("job_base", {
    status: "succeeded",
    created_at: new Date(Date.now() + 1000).toISOString(),
  })
  list_jobs(before, accepted)
  list_jobs(before, accepted)
  expect(on_finished).toHaveBeenCalledOnce()
  expect(on_finished).toHaveBeenCalledWith(set)
})

describe("a page whose project isn't the current one", () => {
  beforeEach(() => ui_state.set({ current_project_id: "other" }))

  it("follows the jobs of the page's project, on a stream of its own", async () => {
    const stop_sidebar = jobs_store.subscribe(() => {})
    const sidebar = FakeEventSource.latest()
    sidebar.emit("snapshot", { jobs: [] })
    const { runs, on_finished, is_running } = create()
    const own = FakeEventSource.latest()
    expect(sidebar.url).toContain("project_id=other")
    expect(own.url).toContain("project_id=p")

    await runs.start(set, ["base", "new"])
    list_jobs(job_for("base", "running"), job_for("new", "running"))
    expect(is_running()).toBe(true)
    list_jobs(job_for("base", "succeeded"), job_for("new", "succeeded"))
    expect(is_running()).toBe(false)
    expect(on_finished).toHaveBeenCalledOnce()
    // The sidebar is about the current project only.
    expect(get(jobs_store).size).toBe(0)

    subscriptions.pop()?.()
    expect(own.closed).toBe(true)
    expect(sidebar.closed).toBe(false)
    stop_sidebar()
  })

  it("shows what something else runs there", () => {
    const { runs, on_finished, is_running } = create()
    runs.watch([set])
    list_jobs(job_for("base", "running"))
    expect(is_running()).toBe(true)
    list_jobs(job_for("base", "succeeded"))
    expect(on_finished).toHaveBeenCalledOnce()
  })

  it("keeps its jobs when the current project changes", async () => {
    const { runs, on_finished, is_running } = create()
    await runs.start(set, ["base"])
    list_jobs(job_for("base", "running"))
    const own = FakeEventSource.latest()

    ui_state.set({ current_project_id: "p" })
    expect(own.closed).toBe(true)
    // Not before the other stream has its jobs.
    expect(is_running()).toBe(true)
    list_jobs(job_for("base", "running"))

    ui_state.set({ current_project_id: "other" })
    list_jobs(job_for("base", "running"))
    expect(is_running()).toBe(true)
    expect(on_finished).not.toHaveBeenCalled()
  })
})

describe("a started job that isn't in the job list", () => {
  it("stops counting as running once the server has lost it", async () => {
    const { runs, on_finished, is_running } = create()
    await runs.start(set, ["base", "new"])
    mock_get.mockImplementation(async (_, { params }) =>
      params.path.id === "job_base"
        ? { error: { message: "Not found" }, response: { status: 404 } }
        : { data: {}, response: { status: 200 } },
    )
    list_jobs()
    await settle()
    // The other one is there, and gets into the list later.
    expect(is_running()).toBe(true)
    expect(on_finished).not.toHaveBeenCalled()

    mock_get.mockResolvedValue({
      error: { message: "Not found" },
      response: { status: 404 },
    })
    list_jobs()
    await settle()
    expect(is_running()).toBe(false)
    expect(on_finished).toHaveBeenCalledOnce()
  })

  it("counts as running while the server can't be asked", async () => {
    const { runs, is_running } = create()
    await runs.start(set, ["base"])
    mock_get.mockRejectedValue(new TypeError("Failed to fetch"))
    list_jobs()
    await settle()
    expect(is_running()).toBe(true)
  })
})
