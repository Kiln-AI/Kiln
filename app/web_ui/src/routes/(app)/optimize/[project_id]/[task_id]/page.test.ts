// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/svelte"
import { get, writable } from "svelte/store"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ui_state } from "$lib/stores"
import { run_configs_by_task_composite_id } from "$lib/stores/run_configs_store"
import { demo_eval } from "$lib/utils/compare/__tests__/comparison_fixtures"
import { make_agent_config } from "$lib/utils/lineage/__tests__/lineage_fixtures"

const { mock_get, stores } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  // Filled in below: a store can't be created before the imports have run.
  stores: {} as { page: unknown },
}))

const page_of = (task_id: string) => ({
  params: { project_id: "p1", task_id },
  url: new URL(`http://localhost/optimize/p1/${task_id}`),
})
const page = writable(page_of("t1"))
stores.page = page

vi.mock("$app/stores", () => ({
  get page() {
    return stores.page
  },
}))
vi.mock("$app/navigation", () => ({ goto: vi.fn() }))
vi.mock("$lib/api_client", () => ({
  client: { GET: mock_get },
  base_url: "http://localhost",
}))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))

const Page = (await import("./+page.svelte")).default

const TASK = "/api/projects/{project_id}/tasks/{task_id}"
const RUN_CONFIGS = `${TASK}/run_configs`
const EVALS = `${TASK}/evals`
const SPECS = `${TASK}/specs`

const NEVER = () => new Promise(() => {})
const NOT_FOUND = () => ({ error: { message: "Task not found. ID: t1." } })
const BROKEN = () => ({ error: { message: "Broken file" } })

const v1 = make_agent_config({ id: "rc_1", name: "v1" })
const clone_of = (parent_id: string) =>
  make_agent_config({ id: "rc_2", name: "v2", derived_from: [parent_id] })

let respond: Record<string, (task_id: string) => unknown>

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {})
  page.set(page_of("t1"))
  run_configs_by_task_composite_id.set({})
  respond = {
    [TASK]: (id) => ({ data: { id, default_run_config_id: "rc_1" } }),
    [RUN_CONFIGS]: () => ({ data: [v1] }),
    [EVALS]: () => ({
      data: {
        evals: [demo_eval("tone", [], { current_config_id: "config_1" })],
      },
    }),
    [SPECS]: () => ({ data: [] }),
  }
  mock_get.mockReset()
  mock_get.mockImplementation(async (path: string, options) =>
    respond[path](options.params.path.task_id),
  )
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const heading = (name: string) => screen.queryByRole("heading", { name })
const commands = () => document.querySelector("pre")?.textContent
const evolution_link = () =>
  screen.queryByRole("link", { name: "View Experiment Evolution" })

async function render_page() {
  render(Page)
  await waitFor(() => expect(heading("Manual Tuning")).toBeTruthy())
}

describe("Optimize +page.svelte", () => {
  it("shows the commands for a task with a run config and an eval", async () => {
    await render_page()
    await waitFor(() => expect(heading("Ready to Tune")).toBeTruthy())
    expect(screen.getByText("Starts from v1, your default.")).toBeTruthy()
    expect(commands()).toContain("--project-id p1 --task-id t1")
  })

  it("shows both steps for a new task", async () => {
    respond[RUN_CONFIGS] = () => ({ data: [] })
    respond[EVALS] = () => ({ data: { evals: [] } })
    await render_page()
    await waitFor(() =>
      expect(heading("Two Steps Before You Can Tune")).toBeTruthy(),
    )
  })

  it.each([EVALS, SPECS])(
    "holds back only the tuner's steps while %s loads",
    async (path) => {
      respond[path] = NEVER
      await render_page()
      expect(
        screen.getByRole("status", { name: "Checking what's ready" }),
      ).toBeTruthy()
      expect(heading("Kiln Harness Tuner")).toBeTruthy()
      expect(heading("Ready to Tune")).toBeNull()
    },
  )

  it.each([EVALS, SPECS])(
    "shows the commands when %s can't load",
    async (path) => {
      respond[path] = BROKEN
      await render_page()
      await waitFor(() => expect(heading("Ready to Tune")).toBeTruthy())
      expect(screen.getByText(/couldn't check your evals/)).toBeTruthy()
      expect(commands()).toBeTruthy()
    },
  )

  it("says when the task doesn't exist", async () => {
    respond = Object.fromEntries(
      [TASK, RUN_CONFIGS, EVALS, SPECS].map((path) => [path, NOT_FOUND]),
    )
    render(Page)
    await waitFor(() =>
      expect(screen.getByText(/Task not found\. ID: t1\./)).toBeTruthy(),
    )
    expect(heading("Kiln Harness Tuner")).toBeNull()
    expect(heading("Manual Tuning")).toBeNull()
  })

  it("shows its error when the run configs can't load", async () => {
    respond[RUN_CONFIGS] = BROKEN
    render(Page)
    await waitFor(() => expect(screen.getByText(/Broken file/)).toBeTruthy())
    expect(heading("Kiln Harness Tuner")).toBeNull()
  })

  it("loads the run configs again when the app already has some", async () => {
    await render_page()
    cleanup()
    respond[RUN_CONFIGS] = () => ({ data: [v1, clone_of("rc_1")] })
    await render_page()
    expect(evolution_link()).toBeTruthy()
  })

  it.each([
    ["no run config has a parent", [v1], false],
    ["a run config has a parent", [v1, clone_of("rc_1")], true],
    ["the parent was deleted", [v1, clone_of("rc_deleted")], true],
    ["the only parent is the run config itself", [v1, clone_of("rc_2")], false],
  ])("when %s, the link to the graph is %s", async (_, run_configs, shown) => {
    respond[RUN_CONFIGS] = () => ({ data: run_configs })
    await render_page()
    expect(evolution_link() !== null).toBe(shown)
  })

  it("loads another task when the page changes to it", async () => {
    await render_page()
    await waitFor(() => expect(commands()).toContain("--task-id t1"))

    respond[EVALS] = () => ({ data: { evals: [] } })
    page.set(page_of("t2"))
    await waitFor(() =>
      expect(heading("One Step Before You Can Tune")).toBeTruthy(),
    )
    expect(commands()).toBeUndefined()
  })

  it("ignores a task that loads after the page has moved on", async () => {
    let load_t1: (response: unknown) => void = () => {}
    respond[TASK] = (id) =>
      id === "t1"
        ? new Promise((resolve) => (load_t1 = resolve))
        : { data: { id, default_run_config_id: null } }
    render(Page)
    page.set(page_of("t2"))
    await waitFor(() =>
      expect(screen.getByText("Starts from v1, your newest.")).toBeTruthy(),
    )

    load_t1({ data: { id: "t1", default_run_config_id: "rc_1" } })
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(screen.getByText("Starts from v1, your newest.")).toBeTruthy()
  })

  it("doesn't change which task is selected", async () => {
    const selected = {
      current_project_id: "p2",
      current_task_id: "t9",
      selected_model: null,
    }
    ui_state.set(selected)
    await render_page()
    await waitFor(() => expect(heading("Ready to Tune")).toBeTruthy())
    expect(get(ui_state)).toEqual(selected)
  })

  it("leaves the list of run configs to its own page", async () => {
    await render_page()
    expect(screen.queryByRole("table")).toBeNull()
    expect(
      screen.queryByRole("button", { name: "Create Run Config" }),
    ).toBeNull()
  })
})
