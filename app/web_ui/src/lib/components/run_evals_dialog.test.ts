// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/svelte"
import { get } from "svelte/store"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Eval, Task, TaskRunConfig } from "$lib/types"

const mocks = vi.hoisted(() => ({
  env: {} as Record<string, string>,
  load_task: vi.fn(),
  load_task_run_configs: vi.fn(),
  run_eval_batch: vi.fn(),
  // Judges of the evals that name no default one.
  judge_counts: {} as Record<string, number>,
}))

vi.mock("$env/dynamic/public", () => ({ env: mocks.env }))
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/navigation", () => ({ goto: vi.fn() }))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))
vi.mock("$lib/api_client", () => ({
  client: {
    GET: vi.fn(async (path, options) => {
      if (!path.endsWith("/eval_configs")) return { data: { models: {} } }
      const count = mocks.judge_counts[options.params.path.eval_id]
      return count === undefined
        ? { error: { message: "Can't read the judges." } }
        : { data: Array(count).fill({}) }
    }),
  },
}))
vi.mock("$lib/stores", async (import_original) => ({
  ...(await import_original<Record<string, unknown>>()),
  load_task: mocks.load_task,
}))
vi.mock("$lib/stores/prompts_store", async () => {
  const { writable } = await import("svelte/store")
  return {
    load_task_prompts: vi.fn(),
    prompts_by_task_composite_id: writable({}),
  }
})
vi.mock("$lib/stores/run_configs_store", async (import_original) => ({
  ...(await import_original<Record<string, unknown>>()),
  load_task_run_configs: mocks.load_task_run_configs,
}))
vi.mock("$lib/stores/jobs_api", async (import_original) => ({
  ...(await import_original<Record<string, unknown>>()),
  run_eval_batch: mocks.run_eval_batch,
}))
vi.mock(
  "$lib/ui/run_config_component/create_new_run_config_dialog.svelte",
  async () => ({
    default: (
      await import("./compare/__tests__/create_run_config_dialog_stub.svelte")
    ).default,
  }),
)

// jsdom has no ResizeObserver, which places the open list.
vi.stubGlobal(
  "ResizeObserver",
  vi.fn(() => ({ observe() {}, unobserve() {}, disconnect() {} })),
)

const RunEvalsDialog = (await import("./run_evals_dialog.svelte")).default
const { get_task_composite_id } = await import("$lib/stores")
const { run_configs_by_task_composite_id } = await import(
  "$lib/stores/run_configs_store"
)
const { jobs_dialog } = await import("$lib/stores/jobs_dialog")

function make_eval(id: string, overrides: Partial<Eval> = {}): Eval {
  return {
    id,
    name: `Eval ${id}`,
    status: "active",
    current_config_id: "judge",
    tags: [],
    ...overrides,
  } as Eval
}

const evals = [
  make_eval("a", { tags: ["core"] }),
  make_eval("b", { tags: ["core"] }),
  make_eval("c", { tags: ["core"] }),
  make_eval("old", { status: "archived", tags: ["core"] }),
  make_eval("one_judge", { current_config_id: null }),
  make_eval("two_judges", { current_config_id: null }),
]

function run_config(id: string, prompt_id = "simple_prompt_builder") {
  return {
    id,
    name: `Config ${id}`,
    run_config_properties: {
      type: "kiln_agent",
      model_name: "some_model",
      model_provider_name: "openai",
      prompt_id,
      structured_output_mode: "default",
    },
  } as TaskRunConfig
}

const started = (id: string) => ({
  eval_id: id,
  eval_name: `Eval ${id}`,
  job_id: `job_${id}`,
  job_status: "pending",
  not_started: null,
  detail: null,
})
const not_started = (id: string, reason: string, detail?: string) => ({
  ...started(id),
  job_id: null,
  job_status: null,
  not_started: reason,
  detail: detail ?? null,
})

const on_started = vi.fn()
const dialog = () => document.querySelector<HTMLDialogElement>("dialog[open]")
const in_dialog = () => within(dialog()!)
const title = () => dialog()?.querySelector("h3")?.textContent?.trim()
const primary = () =>
  dialog()!.querySelector<HTMLButtonElement>("button.btn-primary")!
const rows = () =>
  [...dialog()!.querySelectorAll("ul[aria-label] > li")].map((row) =>
    row.textContent?.replace(/\s+/g, " ").trim(),
  )
const picker = () => in_dialog().getByRole("listbox", { name: "Run config" })

async function pick(trigger: HTMLElement, option: RegExp) {
  await fireEvent.click(trigger)
  await fireEvent.mouseDown(await screen.findByRole("option", { name: option }))
}
const add = (option: RegExp) =>
  pick(in_dialog().getByRole("button", { name: "Add Evals" }), option)

async function show(ids: string[]) {
  const { component } = render(RunEvalsDialog, {
    props: { project_id: "p", task_id: "t", evals },
  })
  component.$on("started", on_started)
  component.show(ids)
  await in_dialog().findByText(/^Evals \(|couldn't be loaded/)
  return component
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  mocks.load_task.mockResolvedValue({
    id: "t",
    name: "Task",
    default_run_config_id: "rc_2",
  } as Task)
  mocks.load_task_run_configs.mockResolvedValue(undefined)
  mocks.judge_counts = { one_judge: 1, two_judges: 2 }
  run_configs_by_task_composite_id.set({
    [get_task_composite_id("p", "t")]: ["rc_1", "rc_2", "rc_3"].map((id) =>
      run_config(id),
    ),
  })
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  delete mocks.env.PUBLIC_ENABLE_JOBS
})

describe("Run Evals dialog, before the run", () => {
  it("lists the evals on the task's default run config", async () => {
    await show(["b", "a", "b"])

    expect(title()).toBe("Run 2 Evals")
    expect(primary().textContent?.trim()).toBe("Run 2 Evals")
    expect(rows()).toEqual(["Eval b", "Eval a"])
    expect(picker().textContent).toContain("Config rc_2 (Default)")
    expect(dialog()!.textContent).toContain("some_model")
    expect(dialog()!.textContent).toContain(
      "This may use considerable compute/credits.",
    )
  })

  it("greys what can't run, says why, and leaves it out of the count", async () => {
    await show(["a", "old", "one_judge", "two_judges"])

    expect(rows()).toEqual([
      "Eval a",
      "Eval old not active",
      "Eval one_judge",
      "Eval two_judges no default judge",
    ])
    expect(title()).toBe("Run 2 Evals")
    expect(in_dialog().getByText("Evals (2)")).toBeTruthy()

    mocks.run_eval_batch.mockResolvedValue([started("a")])
    await fireEvent.click(primary())
    expect(mocks.run_eval_batch.mock.calls[0][0].eval_ids).toEqual([
      "a",
      "one_judge",
    ])
  })

  it("lets the run decide about an eval whose judges didn't load", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {})
    mocks.judge_counts = {}
    await show(["two_judges"])
    expect(rows()).toEqual(["Eval two_judges"])
    expect(title()).toBe("Run Eval")
  })

  it("adds a tag's active evals at the end, and removes evals", async () => {
    await show(["c"])
    await add(/^core/)
    expect(rows()).toEqual(["Eval c", "Eval a", "Eval b"])

    await fireEvent.click(
      in_dialog().getByRole("button", { name: "Remove Eval c" }),
    )
    expect(rows()).toEqual(["Eval a", "Eval b"])
    expect(title()).toBe("Run 2 Evals")
  })

  it("checks the judges of an eval that's added", async () => {
    await show(["a"])
    await add(/^Eval two_judges/)
    await waitFor(() =>
      expect(rows()).toEqual(["Eval a", "Eval two_judges no default judge"]),
    )
  })

  it("can't run an empty list", async () => {
    await show(["a"])
    await fireEvent.click(
      in_dialog().getByRole("button", { name: "Remove Eval a" }),
    )
    expect(title()).toBe("Run Evals")
    expect(primary().disabled).toBe(true)
    expect(dialog()!.textContent).toContain(
      "No evals. Use Add Evals to choose some.",
    )
  })

  it.each([null, "deleted"])(
    "waits for a pick when the default run config is %s",
    async (default_run_config_id) => {
      mocks.load_task.mockResolvedValue({ id: "t", default_run_config_id })
      await show(["a"])
      expect(primary().disabled).toBe(true)

      await pick(picker(), /^Config rc_1/)
      await waitFor(() => expect(primary().disabled).toBe(false))
      mocks.run_eval_batch.mockResolvedValue([started("a")])
      await fireEvent.click(primary())
      expect(mocks.run_eval_batch).toHaveBeenCalledWith({
        project_id: "p",
        task_id: "t",
        run_config_id: "rc_1",
        eval_ids: ["a"],
        split: "test",
      })
    },
  )

  it("runs on a run config that's created from the picker", async () => {
    await show(["a"])
    await pick(picker(), /^New Run Configuration/)
    await fireEvent.click(await screen.findByText("Create rc_3"))
    expect(picker().textContent).toContain("Config rc_3")
  })

  it("goes back to the last pick when none is created", async () => {
    await show(["a"])
    await pick(picker(), /^Config rc_1/)
    await pick(picker(), /^New Run Configuration/)
    await fireEvent.click(await screen.findByText("Close without creating"))
    expect(picker().textContent).toContain("Config rc_1")
  })

  it("says why it couldn't load", async () => {
    mocks.load_task_run_configs.mockRejectedValue({ message: "Disk is full." })
    await show(["a"])
    expect(dialog()!.textContent).toContain(
      "The run configurations couldn't be loaded. Disk is full.",
    )
    expect(primary().disabled).toBe(true)
  })
})

describe("Run Evals dialog, after the run", () => {
  it("closes when every eval started", async () => {
    mocks.run_eval_batch.mockResolvedValue([started("a"), started("b")])
    await show(["a", "b"])
    await fireEvent.click(primary())
    await waitFor(() => expect(dialog()).toBeNull())
    expect(on_started).toHaveBeenCalledTimes(1)
  })

  it("shows what didn't start, and opens Jobs", async () => {
    mocks.run_eval_batch.mockResolvedValue([
      started("a"),
      not_started("b", "nothing_to_run"),
      not_started("c", "cannot_run", "A saved file could not be read."),
    ])
    await show(["a", "b", "c"])
    await fireEvent.click(primary())

    await in_dialog().findByText("Not started (1)")
    expect(in_dialog().getByText("Nothing to run (1)")).toBeTruthy()
    expect(title()).toBe("Run 3 Evals")
    expect(dialog()!.textContent).toContain("Started 1 job.")
    expect(rows()).toEqual([
      "Eval c A saved file could not be read.",
      "Eval b already has results on Config rc_2",
    ])
    expect(on_started).toHaveBeenCalledTimes(1)

    const signal = get(jobs_dialog.open_signal)
    await fireEvent.click(in_dialog().getByText("Open Jobs"))
    expect(dialog()).toBeNull()
    expect(get(jobs_dialog.open_signal)).toBe(signal + 1)
  })

  it("has no link to Jobs when the app doesn't show them", async () => {
    mocks.env.PUBLIC_ENABLE_JOBS = "false"
    mocks.run_eval_batch.mockResolvedValue([
      started("a"),
      not_started("b", "no_split"),
    ])
    await show(["a", "b"])
    await fireEvent.click(primary())
    await in_dialog().findByText("Not started (1)")
    expect(in_dialog().queryByText("Open Jobs")).toBeNull()
  })

  it("says so when nothing started", async () => {
    mocks.run_eval_batch.mockResolvedValue([not_started("a", "no_split")])
    await show(["a"])
    await fireEvent.click(primary())
    await in_dialog().findByText("No jobs were started.")
    expect(on_started).not.toHaveBeenCalled()
  })

  it("keeps the list when the run fails, to try again", async () => {
    mocks.run_eval_batch.mockRejectedValueOnce({ message: "Server is down." })
    const component = await show(["a", "b"])
    await fireEvent.click(primary())
    await in_dialog().findByText(/Server is down\./)
    expect(rows()).toEqual(["Eval a", "Eval b"])
    expect(primary().disabled).toBe(false)

    component.show(["c"])
    await waitFor(() => expect(rows()).toEqual(["Eval c"]))
    expect(dialog()!.textContent).not.toContain("Server is down.")
  })

  it.each([
    [
      "some evals didn't start",
      () => Promise.resolve([started("a"), not_started("b", "no_split")]),
      "Not started (1)",
    ],
    [
      "it failed",
      () => Promise.reject({ message: "Server is down." }),
      /Server is down\./,
    ],
  ])(
    "opens again if it was closed during a run where %s",
    async (_, answer, text) => {
      let respond = () => {}
      mocks.run_eval_batch.mockReturnValue(
        new Promise<void>((resolve) => (respond = resolve)).then(answer),
      )
      await show(["a", "b"])
      await fireEvent.click(primary())
      dialog()!.close()
      expect(dialog()).toBeNull()

      respond()
      await waitFor(() => expect(dialog()).not.toBeNull())
      expect(await in_dialog().findByText(text)).toBeTruthy()
    },
  )

  it("stays closed if it was closed during a run where every eval started", async () => {
    let respond: (items: unknown[]) => void = () => {}
    mocks.run_eval_batch.mockReturnValue(
      new Promise((resolve) => (respond = resolve)),
    )
    await show(["a"])
    await fireEvent.click(primary())
    dialog()!.close()
    respond([started("a")])
    await waitFor(() => expect(on_started).toHaveBeenCalledTimes(1))
    await new Promise((resolve) => setTimeout(resolve, 5))
    expect(dialog()).toBeNull()
  })

  it("keeps a running run when it's opened again", async () => {
    let answer: (items: unknown[]) => void = () => {}
    mocks.run_eval_batch.mockReturnValue(
      new Promise((resolve) => (answer = resolve)),
    )
    const component = await show(["a", "b"])
    await fireEvent.click(primary())
    component.show(["c"])
    answer([started("a"), not_started("b", "no_split")])

    await in_dialog().findByText("Not started (1)")
    expect(title()).toBe("Run 2 Evals")
    expect(mocks.run_eval_batch).toHaveBeenCalledTimes(1)
  })
})
