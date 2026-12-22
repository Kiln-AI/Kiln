// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/svelte"
import { tick } from "svelte"
import { writable } from "svelte/store"
import { beforeEach, describe, expect, it, vi } from "vitest"
import type { JobRecord } from "$lib/stores/jobs_api"
import type { ChangedCase, ChangedCaseCounts, TaskRunConfig } from "$lib/types"
import {
  case_counts,
  changed_case,
  eval_job,
  eval_run_result,
  NEITHER_RAN,
  NO_CASES,
  NONE_SCORED_ON_BOTH,
  NOTHING_CHANGED,
} from "$lib/utils/compare/__tests__/changed_cases_fixtures"
import {
  comparison_row,
  run_cell,
} from "$lib/utils/compare/__tests__/comparison_fixtures"
import type { ChangedResult } from "$lib/utils/compare/changed_cases"

const { mock_get, mock_post, stores } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  mock_post: vi.fn(),
  // Filled in below: a store can't be created before the imports have run.
  stores: {} as { jobs: unknown },
}))
const jobs = writable<Map<string, JobRecord>>(new Map())
stores.jobs = jobs

// The Set list only opens on a mounted control.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/navigation", () => ({ goto: vi.fn() }))
vi.mock("$lib/api_client", () => ({
  client: { GET: mock_get, POST: mock_post },
  base_url: "http://localhost",
}))
vi.mock("$lib/stores/jobs_store", () => ({
  project_jobs: () => stores.jobs,
}))
vi.stubGlobal(
  "ResizeObserver",
  vi.fn(() => ({ observe() {}, unobserve() {}, disconnect() {} })),
)

const ChangedCasesDialog = (await import("./changed_cases_dialog.svelte"))
  .default

const result: ChangedResult = {
  row: comparison_row("tone", {
    eval_name: "Tone",
    cells: { base: run_cell(0.2), new: run_cell(0.8) },
  }),
  title: "Tone",
  candidate_id: "new",
  change: "better",
}
const run_configs = [
  { id: "base", name: "v12" },
  { id: "new", name: "v13" },
] as TaskRunConfig[]

type Split = ChangedCaseCounts["split"]
let counts: Record<Split, ChangedCaseCounts>
let cases: Record<Split, ChangedCase[]>
let respond_to_result: (eval_run_id: string) => unknown
let job_errors: { error_message: string }[]

const calls = (end: string) =>
  mock_get.mock.calls.filter(([path]) => path.endsWith(end))
const requested_sets = () =>
  calls("/changed_cases").map(([, init]) => init.params.query.split)

/** Renders the dialog and opens it on `shown`. */
async function open(shown: ChangedResult = result, props = {}) {
  const on_test_set_run = vi.fn()
  const { component } = render(ChangedCasesDialog, {
    props: {
      project_id: "p",
      task_id: "t",
      run_configs,
      split: "train",
      test_set_accepted: false,
      on_test_set_run,
      ...props,
    },
  })
  component.show(shown, "base")
  await settle()
  return { component, on_test_set_run }
}

const settle = async () => {
  await new Promise((resolve) => setTimeout(resolve, 0))
  await tick()
}
const text = (element: Element | null | undefined) =>
  element?.textContent?.replace(/\s+/g, " ").trim() ?? ""
/** The dialog on top. Each closed one has its content too. */
const top_dialog = () =>
  [
    ...document.querySelectorAll<HTMLElement>("dialog[open]"),
  ].pop() as HTMLElement
const list_dialog = () => document.querySelector("dialog") as HTMLElement
const title = () => text(top_dialog().querySelector("h3"))
async function press(name: string | RegExp) {
  await fireEvent.click(within(top_dialog()).getByRole("button", { name }))
  await settle()
}
const has_button = (name: string | RegExp) =>
  within(list_dialog()).queryByRole("button", { name }) !== null
// `hidden` skips the check that it's visible, which is slow and runs often.
const set_select = () =>
  within(list_dialog()).getByRole("listbox", { name: "Set", hidden: true })
const set_options = () =>
  within(list_dialog()).queryAllByRole("option", { hidden: true })
async function open_sets() {
  await fireEvent.click(set_select())
  await settle()
}
async function set_notes() {
  await open_sets()
  const notes = set_options().map((option) => text(option))
  await fireEvent.click(set_select())
  return notes
}
async function choose_set(label: string) {
  await open_sets()
  const option = set_options().find((option) => text(option).startsWith(label))
  await fireEvent.mouseDown(option as HTMLElement)
  // The list closes and gives focus back in two steps.
  await settle()
  await settle()
}

const list_jobs = async (...records: JobRecord[]) => {
  jobs.set(new Map(records.map((job) => [job.id, job])))
  await settle()
}
const job_for = (run_config_id: string, overrides: Partial<JobRecord> = {}) =>
  eval_job(`job_${run_config_id}`, {
    eval_params: { run_config_id },
    ...overrides,
  })

beforeEach(() => {
  cleanup()
  jobs.set(new Map())
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "")
  }
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open")
    this.dispatchEvent(new Event("close"))
  }
  counts = {
    train: case_counts("train"),
    val: case_counts("val", { n_better: 4, n_worse: 0 }),
    test: case_counts("test", { n_better: 5, n_worse: 0 }),
  }
  cases = {
    train: [
      changed_case("1"),
      changed_case("2", {
        direction: "worse",
        baseline_score: 1,
        candidate_score: 0,
      }),
      changed_case("3"),
    ],
    val: [changed_case("v1")],
    test: [changed_case("t1")],
  }
  respond_to_result = () => ({ data: eval_run_result() })
  job_errors = []
  mock_get.mockReset()
  mock_get.mockImplementation(async (path: string, { params }) => {
    if (path.endsWith("/counts")) return { data: Object.values(counts) }
    if (path.endsWith("/changed_cases")) {
      return { data: cases[params.query.split as Split] }
    }
    if (path === "/api/jobs/{id}/errors") return { data: job_errors }
    if (path === "/api/jobs/{id}") {
      return { data: {}, response: { status: 200 } }
    }
    return respond_to_result(params.path.eval_run_id)
  })
  mock_post.mockReset()
  mock_post.mockImplementation(async (_, { body }) => ({
    data: { job_id: `job_${body.run_config_id}`, status: "pending" },
  }))
})

describe("the list", () => {
  it("says what happened on the test set, and lists the train cases", async () => {
    await open()
    expect(title()).toBe("Tone")
    const shown = text(list_dialog())
    expect(shown).toContain("Improved on the test set, from 2 of 10 to 8 of 10")
    expect(shown).toContain("v12 passed 2 of 12. v13 passed 7 of 12.")
    expect(shown).toContain("5 cases had the same result on both.")
    expect(
      within(list_dialog())
        .getAllByRole("table")
        .map((table) => text(table.closest("section")?.querySelector("h4"))),
    ).toEqual(["2 cases now pass", "1 case now fails"])
    expect(text(within(list_dialog()).getAllByRole("row")[1])).toBe(
      "Input 1 Fail better Pass Reasoning 1",
    )
    expect(requested_sets()).toEqual(["train"])
  })

  it("lists the cases that got worse first for a regression", async () => {
    await open({ ...result, change: "worse" })
    expect(text(list_dialog())).toContain("Regressed on the test set")
    expect(
      within(list_dialog())
        .getAllByRole("heading", { level: 4 })
        .map(text)
        .filter((heading) => heading.includes("now")),
    ).toEqual(["1 case now fails", "2 cases now pass"])
  })

  it("names what the last column has", async () => {
    await open()
    expect(screen.getAllByText("Judge's reasoning for v13")).not.toHaveLength(0)
    cleanup()
    cases.train = [changed_case("1", { snippet_source: "output" })]
    await open()
    expect(screen.getAllByText("Output from v13")).not.toHaveLength(0)
  })

  it("tells two run configs with the same name apart", async () => {
    await open(result, {
      run_configs: run_configs.map((config) => ({ ...config, name: "Same" })),
    })
    expect(text(list_dialog())).toContain(
      "Same (baseline) passed 2 of 12. Same passed 7 of 12.",
    )
  })

  it("offers Retry when the counts or the cases don't load", async () => {
    mock_get.mockResolvedValueOnce({ error: { message: "No counts." } })
    mock_get.mockImplementationOnce(mock_get.getMockImplementation()!)
    mock_get.mockResolvedValueOnce({ error: { message: "No cases." } })
    await open()
    expect(text(list_dialog())).toContain(
      "Could not load the cases. No counts.",
    )
    await press("Retry")
    expect(text(list_dialog())).toContain("Could not load the cases. No cases.")
    await press("Retry")
    expect(text(list_dialog())).toContain("2 cases now pass")
    expect(calls("/counts")).toHaveLength(2)
  })

  it("cancels what's loading when it closes", async () => {
    const signals: AbortSignal[] = []
    const wait = (signal: AbortSignal) => {
      signals.push(signal)
      return new Promise(() => {})
    }
    mock_get.mockImplementationOnce((_, { signal }) => wait(signal))
    const { component } = await open()
    list_dialog().dispatchEvent(new Event("close"))

    mock_get.mockResolvedValueOnce({ data: Object.values(counts) })
    mock_get.mockImplementationOnce((_, { signal }) => wait(signal))
    component.show(result, "base")
    await settle()
    list_dialog().dispatchEvent(new Event("close"))
    expect(signals.map((signal) => signal.aborted)).toEqual([true, true])
  })
})

describe("the sets", () => {
  it("says what each one has", async () => {
    counts.val = case_counts("val", NEITHER_RAN)
    counts.test = case_counts("test", NONE_SCORED_ON_BOTH)
    await open()
    expect(await set_notes()).toEqual([
      "Train 7 changed",
      "Val Not run",
      "Test Nothing to compare",
    ])
  })

  it("doesn't load a test case before the warning is accepted", async () => {
    await open()
    await choose_set("Test")
    expect(title()).toBe("Are you sure you want to view the test set?")
    expect(text(top_dialog())).toContain("We suggest viewing the train set")
    await press("Cancel")
    expect(text(set_select())).toBe("Set: Train")
    expect(requested_sets()).toEqual(["train"])

    await choose_set("Test")
    // As ✕, Escape and a click outside do.
    ;(top_dialog() as HTMLDialogElement).close()
    await settle()
    expect(text(set_select())).toBe("Set: Train")
    expect(requested_sets()).toEqual(["train"])
  })

  it("asks once, then shows the test set", async () => {
    await open()
    await choose_set("Test")
    await press("Look Anyways")
    expect(text(set_select())).toBe("Set: Test")
    expect(requested_sets()).toEqual(["train", "test"])
    // The subtitle already has the result on the test set.
    expect(text(list_dialog())).not.toContain("v12 passed")

    await choose_set("Val")
    await choose_set("Test")
    expect(title()).toBe("Tone")
    expect(text(set_select())).toBe("Set: Test")
  })

  it.each([
    [
      "an eval without the set",
      NO_CASES,
      `This eval has no "train" cases`,
      false,
    ],
    [
      "no case scored on both",
      NONE_SCORED_ON_BOTH,
      `The "train" set has no cases to compare`,
      false,
    ],
    [
      "no case that changed",
      NOTHING_CHANGED,
      `No cases changed on the "train" set`,
      false,
    ],
    [
      "cases that weren't run",
      NEITHER_RAN,
      `The "train" set has not been run`,
      true,
    ],
  ])(
    "offers what else there is for %s",
    async (_, overrides, heading, can_run) => {
      counts.train = case_counts("train", overrides)
      await open()
      expect(text(list_dialog())).toContain(heading)
      expect(has_button("Run Train Cases")).toBe(can_run)
      expect(requested_sets()).toEqual([])

      await press("Show Val Cases - 4")
      expect(text(set_select())).toBe("Set: Val")
      expect(requested_sets()).toEqual(["val"])
    },
  )

  it("keeps focus on the dropdown after a choice", async () => {
    await open()
    await choose_set("Val")
    expect(document.activeElement).toBe(set_select())
  })

  it("leaves focus in the list's search field, whose change isn't a choice", async () => {
    await open()
    set_select().focus()
    await fireEvent.keyDown(set_select(), { key: "v" })
    await settle()
    const search = within(list_dialog()).getByPlaceholderText("Search...")
    expect(document.activeElement).toBe(search)
    await fireEvent.change(search)
    expect(document.activeElement).toBe(search)
    expect(requested_sets()).toEqual(["train"])
  })

  it("moves focus to the dropdown when a button shows another set", async () => {
    counts.train = case_counts("train", NEITHER_RAN)
    await open()
    await press("Show Val Cases - 4")
    expect(text(set_select())).toBe("Set: Val")
    expect(document.activeElement).toBe(set_select())
  })

  it("closes only the list on Escape", async () => {
    await open()
    await open_sets()
    // False when the default action, closing the dialog, was prevented.
    const press_escape = () =>
      fireEvent.keyDown(set_select(), { key: "Escape" })
    expect(await press_escape()).toBe(false)
    expect(set_options()).toEqual([])
    expect(await press_escape()).toBe(true)
  })

  it("asks before it shows test cases from a button too", async () => {
    counts.train = case_counts("train", NEITHER_RAN)
    await open()
    await press("Show Test Cases - 5")
    expect(title()).toBe("Are you sure you want to view the test set?")
  })
})

describe("running a set", () => {
  beforeEach(() => {
    counts.train = case_counts("train", NEITHER_RAN)
  })

  async function start_run() {
    await press("Run Train Cases")
    expect(title()).toBe("Run Eval")
    await press("Run Eval")
  }

  it("runs what's left after a confirmation, then lists the cases", async () => {
    counts.train = case_counts("train", {
      ...NEITHER_RAN,
      n_candidate_to_run: 5,
    })
    const { on_test_set_run } = await open()
    await press("Run Train Cases")
    expect(text(top_dialog())).toContain(
      "17 cases will run: 12 on v12 and 5 on v13.",
    )
    expect(mock_post).not.toHaveBeenCalled()
    await press("Run Eval")
    expect(
      mock_post.mock.calls.map(([, { body }]) => [
        body.run_config_id,
        body.split,
      ]),
    ).toEqual([
      ["base", "train"],
      ["new", "train"],
    ])
    expect(text(list_dialog())).toContain(`Running the "train" set`)
    expect((await set_notes())[0]).toBe("Train Running")

    await list_jobs(
      job_for("base", { progress: { total: 12, success: 9, error: 0 } }),
      job_for("new"),
    )
    expect(text(list_dialog())).toContain("9 of 24 cases done.")

    counts.train = case_counts("train")
    await list_jobs(
      job_for("base", { status: "succeeded" }),
      job_for("new", { status: "succeeded" }),
    )
    await settle()
    expect(text(list_dialog())).toContain("2 cases now pass")
    expect(on_test_set_run).not.toHaveBeenCalled()
  })

  it("runs nothing on Cancel", async () => {
    await open()
    await press("Run Train Cases")
    await press("Cancel")
    expect(mock_post).not.toHaveBeenCalled()
    expect(text(list_dialog())).toContain("has not been run")
  })

  it("finds the run again after it was closed", async () => {
    const { component } = await open()
    await start_run()
    await list_jobs(job_for("base"), job_for("new"))
    list_dialog().dispatchEvent(new Event("close"))
    component.show(result, "base")
    await settle()
    expect(text(list_dialog())).toContain(`Running the "train" set`)
  })

  it("reloads the page's scores after a test set ran, also when closed", async () => {
    counts.test = case_counts("test", NEITHER_RAN)
    const { on_test_set_run } = await open(result, {
      split: "test",
      test_set_accepted: true,
    })
    await press("Run Test Cases")
    await press("Run Eval")
    const eval_params = { run_config_id: "base", split: "test" }
    await list_jobs(eval_job("job_base", { eval_params }), job_for("new"))
    list_dialog().dispatchEvent(new Event("close"))
    await list_jobs(
      eval_job("job_base", { eval_params, status: "succeeded" }),
      job_for("new", { status: "succeeded" }),
    )
    expect(on_test_set_run).toHaveBeenCalledWith(["base", "new"])
  })

  it("lists what there is with a warning when cases failed", async () => {
    await open()
    await start_run()
    await list_jobs(job_for("base"), job_for("new"))
    counts.train = case_counts("train", {
      n_candidate: 9,
      n_paired: 9,
      n_candidate_to_run: 3,
    })
    await list_jobs(
      job_for("base", { status: "succeeded" }),
      job_for("new", {
        status: "succeeded",
        progress: { total: 12, success: 9, error: 3 },
      }),
    )
    await settle()
    expect(text(list_dialog())).toContain("3 cases failed to run.")
    expect(text(list_dialog())).toContain("2 cases now pass")
    await press("Run Again")
    expect(text(top_dialog())).toContain("3 cases will run on v13.")
  })

  it("says why the server refused, until the set has run", async () => {
    mock_post.mockResolvedValue({ error: { message: "No such judge." } })
    await open()
    await start_run()
    expect(text(list_dialog())).toContain(`The "train" set has not been run`)
    expect(text(list_dialog())).toContain(
      "Could not run v12 and v13. No such judge.",
    )
    // Nothing ran, so there's nothing to run again.
    expect(has_button("Run Again")).toBe(false)
    expect(has_button("Run Train Cases")).toBe(true)
    expect(has_button("Show Val Cases - 4")).toBe(true)

    // Something else runs it on v12.
    await list_jobs(job_for("base"))
    counts.train = case_counts("train", {
      ...NEITHER_RAN,
      n_baseline: 12,
      n_baseline_to_run: 0,
    })
    await list_jobs(job_for("base", { status: "succeeded" }))
    await settle()
    expect(text(list_dialog())).toContain("Could not run v13. No such judge.")
  })

  it("drops a refusal once that run config has run, also with failed cases", async () => {
    mock_post.mockResolvedValue({ error: { message: "No such judge." } })
    await open()
    await start_run()
    counts.train = case_counts("train", {
      n_baseline: 11,
      n_baseline_to_run: 1,
      n_candidate_to_run: 1,
    })
    const later = {
      created_at: new Date(Date.now() + 60_000).toISOString(),
      progress: { total: 12, success: 11, error: 1 },
    }
    await list_jobs(job_for("base", later))
    await list_jobs(job_for("base", { ...later, status: "succeeded" }))
    await settle()
    const shown = text(list_dialog())
    expect(shown).toContain("1 case failed to run.")
    expect(shown).toContain("Could not run v13. No such judge.")
    expect(shown).not.toContain("Could not run v12")
  })

  const all_failed = {
    status: "succeeded",
    progress: { total: 12, success: 0, error: 12 },
  } as const

  it("gives one reason when every case failed", async () => {
    job_errors = [{ error_message: "The API key was rejected." }]
    await open()
    await list_jobs(job_for("base", all_failed), job_for("new", all_failed))
    const shown = text(list_dialog())
    expect(shown).toContain(
      `The "train" set could not be run The API key was rejected.`,
    )
    expect(shown).not.toContain("failed to run")
    expect(has_button("Run Again")).toBe(true)

    // Once for the job, however often the job list changes.
    await list_jobs(job_for("base", all_failed), job_for("new", all_failed))
    expect(calls("/errors")).toHaveLength(1)
  })

  it("counts the cases that failed when there's no reason", async () => {
    await open()
    await list_jobs(job_for("base", all_failed), job_for("new", all_failed))
    expect(text(list_dialog())).toContain("All 12 cases failed on v12 and v13.")
  })

  it("never says it wasn't run while the counts reload after the run", async () => {
    await open()
    await start_run()
    await list_jobs(job_for("base"), job_for("new"))
    let answer: (value: unknown) => void = () => {}
    const slow_counts = () => new Promise((resolve) => (answer = resolve))
    mock_get.mockImplementationOnce(slow_counts)
    const succeeded = { status: "succeeded" } as const
    await list_jobs(job_for("base", succeeded), job_for("new", succeeded))
    expect(text(list_dialog())).not.toContain("has not been run")
    expect(has_button("Run Train Cases")).toBe(false)

    // Another set's run ends too, which starts the reload again.
    mock_get.mockImplementationOnce(slow_counts)
    const val_job = { run_config_id: "base", split: "val" }
    const rest = [job_for("base", succeeded), job_for("new", succeeded)]
    await list_jobs(...rest, eval_job("val", { eval_params: val_job }))
    await list_jobs(
      ...rest,
      eval_job("val", { eval_params: val_job, ...succeeded }),
    )
    expect(text(list_dialog())).not.toContain("has not been run")

    counts.train = case_counts("train")
    answer({ data: Object.values(counts) })
    await settle()
    expect(text(list_dialog())).toContain("2 cases now pass")
  })

  it("moves focus to the dropdown when a run starts", async () => {
    await open()
    await start_run()
    expect(document.activeElement).toBe(set_select())
  })

  it("resumes a paused run, and keeps its error to that set", async () => {
    await open()
    const val_job = { run_config_id: "base", split: "val" }
    await list_jobs(
      job_for("base", { status: "paused" }),
      eval_job("val", { eval_params: val_job }),
    )
    expect(text(list_dialog())).toContain(`The "train" set is paused`)
    expect((await set_notes()).slice(0, 2)).toEqual([
      "Train Paused",
      "Val Running",
    ])
    mock_post.mockResolvedValueOnce({ error: { message: "It's gone." } })
    await press("Resume")
    expect(mock_post.mock.calls[0][1].params.path).toEqual({ id: "job_base" })
    expect(text(list_dialog())).toContain("It's gone.")

    await choose_set("Val")
    expect(text(list_dialog())).toContain(`Running the "val" set`)
    expect(text(list_dialog())).not.toContain("It's gone.")
  })
})

describe("one case", () => {
  const open_case = async (name: string) => {
    await open()
    await press(name)
  }
  const sides = () =>
    [...top_dialog().querySelectorAll("section")].map((side) => ({
      name: side.getAttribute("aria-label"),
      text: text(side),
    }))
  const position = () => text(top_dialog()).match(/Case \d+ of \d+/)?.[0]

  it("shows both runs, and steps through the cases in the list's order", async () => {
    await open_case("Input 1")
    expect(title()).toBe("Input 1")
    expect(text(top_dialog())).toContain("Tone · Train · Case 1 of 3")
    expect(sides().map((side) => side.name)).toEqual(["v12", "v13"])
    expect(sides()[0].text).toContain("v12 (baseline) Fail")
    expect(sides()[1].text).toContain("v13 Pass")
    expect(sides()[1].text).toContain("Judge's Reasoning It gives no date.")
    expect(sides()[1].text).toContain("Where is my parcel?")

    const step = (name: string) =>
      within(top_dialog()).getByRole<HTMLButtonElement>("button", { name })
    expect(step("Previous").disabled).toBe(true)
    await press("Next")
    expect(title()).toBe("Input 3")
    await press("Next")
    expect(title()).toBe("Input 2")
    expect(position()).toBe("Case 3 of 3")
    expect(step("Next").disabled).toBe(true)
    await press("Previous")
    expect(position()).toBe("Case 2 of 3")
  })

  it("has all of a long input on hover", async () => {
    const input = "Where is my parcel? ".repeat(20).trim()
    cases.train = [changed_case("1", { input })]
    await open_case(input)
    expect(top_dialog().querySelector("h3")?.title).toBe(input)
  })

  it("falls back to a number and to the plain output", async () => {
    cases.train = [changed_case("1", { input: null })]
    respond_to_result = () => ({
      data: eval_run_result({
        input: "The input",
        output: "The output",
        task_run_trace: null,
        eval_run: { intermediate_outputs: null },
      }),
    })
    await open_case("No input saved")
    expect(title()).toBe("Case 1")
    expect(sides()[0].text).not.toContain("Judge's Reasoning")
    expect(sides()[0].text).toMatch(/Input The input.*Output The output/)
  })

  it("keeps the reasoning when the run was deleted", async () => {
    respond_to_result = () => ({
      data: eval_run_result({ output: null, task_run_trace: null }),
    })
    await open_case("Input 1")
    expect(sides()[0].text).toContain("It gives no date.")
    expect(sides()[0].text).toContain("Trace unavailable.")
  })

  it("shows an error on the side that has it, with Retry", async () => {
    let failing = true
    respond_to_result = (id) =>
      failing && id === "1_base"
        ? { error: { message: "It broke." } }
        : { data: eval_run_result() }
    await open_case("Input 1")
    expect(sides()[0].text).toContain(
      "Could not load this conversation. It broke.",
    )
    expect(sides()[1].text).toContain("It gives no date.")

    failing = false
    await press("Retry")
    await waitFor(() => expect(sides()[0].text).toContain("It gives no date."))
  })

  it("cancels what's loading when it closes", async () => {
    const signals: AbortSignal[] = []
    await open()
    mock_get.mockImplementation((_, { signal }) => {
      signals.push(signal)
      return new Promise(() => {})
    })
    await press("Input 1")
    ;(top_dialog() as HTMLDialogElement).close()
    await settle()
    expect(signals.map((signal) => signal.aborted)).toEqual([true, true])
  })

  it("focuses the row's button, wherever on the row the click was", async () => {
    await open()
    // The case dialog takes focus next, and gives it back when it closes.
    const on_focus = vi.fn()
    within(list_dialog())
      .getByRole("button", { name: "Input 3" })
      .addEventListener("focus", on_focus)
    await fireEvent.click(within(list_dialog()).getByText("Reasoning 3"))
    expect(on_focus).toHaveBeenCalledOnce()
    expect(title()).toBe("Input 3")
  })
})
