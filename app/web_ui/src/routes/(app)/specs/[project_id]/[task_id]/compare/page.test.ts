// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/svelte"
import { get, writable } from "svelte/store"
import type { ComparisonRow, Task, TaskRunConfig } from "$lib/types"
import {
  case_counts,
  changed_case,
} from "$lib/utils/compare/__tests__/changed_cases_fixtures"
import {
  change,
  comparison_row,
  demo_eval,
  eval_result,
  NOT_RUN,
  run_cell,
  usage_summary,
} from "$lib/utils/compare/__tests__/comparison_fixtures"

const { mock_get, mock_goto, mock_load_task, stores } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  mock_goto: vi.fn(),
  mock_load_task: vi.fn(),
  // Filled in below: a store can't be created before the imports have run.
  stores: {} as { page: unknown; run_configs: unknown },
}))

const page = writable({
  params: { project_id: "proj1", task_id: "task1" },
  url: new URL("http://localhost/specs/proj1/task1/compare"),
})
stores.page = page
const run_configs = writable<Record<string, TaskRunConfig[]>>({})
stores.run_configs = run_configs

// The page loads its data from onMount.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/stores", () => ({
  get page() {
    return stores.page
  },
}))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/api_client", () => ({
  client: { GET: mock_get },
  base_url: "http://localhost",
}))
vi.mock("$lib/stores", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores")>()),
  load_task: mock_load_task,
  load_model_info: vi.fn(),
  load_available_models: vi.fn(),
}))
vi.mock("$lib/stores/prompts_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/prompts_store")>()),
  load_task_prompts: vi.fn(),
}))
vi.mock("$lib/stores/run_configs_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/run_configs_store")>()),
  load_task_run_configs: vi.fn(),
  get run_configs_by_task_composite_id() {
    return stores.run_configs
  },
}))
vi.mock("$lib/components/compare_radar_chart.svelte", async () => ({
  default: (
    await import("$lib/components/compare/__tests__/radar_chart_stub.svelte")
  ).default,
}))
vi.mock("$lib/components/compare/compare_metrics_chart.svelte", async () => ({
  default: (
    await import("$lib/components/compare/__tests__/metrics_chart_stub.svelte")
  ).default,
}))
vi.mock(
  "$lib/ui/run_config_component/create_new_run_config_dialog.svelte",
  async () => ({
    default: (
      await import(
        "$lib/components/compare/__tests__/create_run_config_dialog_stub.svelte"
      )
    ).default,
  }),
)
vi.mock("$lib/components/run_eval.svelte", async () => ({
  default: (
    await import("$lib/components/compare/__tests__/run_eval_stub.svelte")
  ).default,
}))

const Page = (await import("./+page.svelte")).default

const COMPARISON =
  "/api/projects/{project_id}/tasks/{task_id}/run_configs/comparison"
const BATCH_SCORES =
  "/api/projects/{project_id}/tasks/{task_id}/run_configs/eval_scores"
const ONE_CONFIG_SCORES =
  "/api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_scores"
const EVALS = "/api/projects/{project_id}/tasks/{task_id}/evals"
const SPECS = "/api/projects/{project_id}/tasks/{task_id}/specs"

function evals_with_tone_tagged(...tags: string[]) {
  return ["tone", "refunds"].map((id) =>
    demo_eval(
      id,
      [{ name: "Overall", type: "pass_fail", direction: "higher_is_better" }],
      { tags: id === "tone" ? tags : [] },
    ),
  )
}
const evals = evals_with_tone_tagged("core")

const rows: ComparisonRow[] = [
  comparison_row("tone", {
    eval_name: "Eval tone",
    tags: ["core"],
    cells: { rc_1: run_cell(0.2), rc_2: run_cell(0.9), rc_3: run_cell(0.9) },
    changes: { rc_2: change("better"), rc_3: change("better") },
  }),
  comparison_row("refunds", {
    eval_name: "Eval refunds",
    cells: { rc_1: run_cell(0.8), rc_2: run_cell(0.3), rc_3: run_cell(0.3) },
    changes: { rc_2: change("worse"), rc_3: change("worse") },
  }),
]

const scores = Object.fromEntries(
  ["rc_1", "rc_2", "rc_3"].map((id) => [
    id,
    {
      ...usage_summary(0.02, 900),
      eval_results: [
        eval_result("tone", { spec_id: "spec_tone" }),
        eval_result("refunds"),
      ],
    },
  ]),
)

let respond: Record<string, () => unknown>

function requested(path: string) {
  return mock_get.mock.calls.filter(([called]) => called === path)
}
const last_comparison = () => requested(COMPARISON).at(-1)?.[1].params.query

async function open_page(query = "") {
  page.update((value) => ({
    ...value,
    url: new URL(`http://localhost/specs/proj1/task1/compare?${query}`),
  }))
  const page_view = render(Page)
  await waitFor(() => expect(is_inert(baseline())).toBe(false))
  return page_view
}
const baseline = () => screen.getByRole("listbox", { name: "Baseline" })
/** Whether an element, or something around it, takes no clicks and no focus. */
function is_inert(element: HTMLElement | null): boolean {
  return element !== null && (element.inert || is_inert(element.parentElement))
}
const text_of = (element: Element) =>
  element.textContent?.replace(/\s+/g, " ").trim()
const is_loading = () => screen.queryByText("Loading Eval Data") !== null
const loaded = () => waitFor(() => expect(is_loading()).toBe(false))
async function pick(selector: string, run_config: string) {
  await fireEvent.click(screen.getByRole("listbox", { name: selector }))
  const options = await screen.findAllByRole("option")
  await fireEvent.mouseDown(
    options.find((o) => o.textContent?.includes(run_config))!,
  )
}
/** Holds back the responses for `path`, until the function returned is called. */
function hold(path: string) {
  const respond_now = respond[path]
  let release: () => void = () => {}
  const released = new Promise<void>((resolve) => (release = resolve))
  respond[path] = () => released.then(respond_now)
  return () => {
    respond[path] = respond_now
    release()
  }
}
/** One eval, which hasn't run on rc_2. */
function rows_with_not_run() {
  respond[COMPARISON] = () => ({
    data: {
      rows: [
        { ...rows[0], cells: { rc_1: rows[0].cells.rc_1, rc_2: NOT_RUN } },
      ],
    },
  })
}
const url_state = () => Object.fromEntries(get(page).url.searchParams)
const button = (name: string | RegExp) => screen.getByRole("button", { name })
const find_row = (eval_name: string) =>
  screen.findByRole("rowheader", { name: new RegExp(eval_name) })
const select_text = (name: string) =>
  text_of(screen.getByRole("listbox", { name }))
const section_heads = () =>
  [...screen.getByRole("table").querySelectorAll("button[aria-expanded]")].map(
    text_of,
  )
const radar_axes = () => screen.getByTestId("radar-stub").dataset.axes
/** The title of the chart above the table, if there is one. */
const chart_title = () => screen.queryByText("Radar Chart")?.textContent ?? null

beforeEach(() => {
  cleanup()
  mock_get.mockReset()
  mock_load_task.mockReset()
  mock_load_task.mockResolvedValue({
    id: "task1",
    name: "Task",
    default_run_config_id: "rc_1",
  } as Task)
  mock_goto.mockReset()
  mock_goto.mockImplementation((href: string) => {
    page.update((value) => ({ ...value, url: new URL(href, value.url) }))
  })
  run_configs.set({
    "proj1:task1": ["rc_1", "rc_2", "rc_3"].map(
      (id) =>
        ({
          id,
          name: `Config ${id}`,
          run_config_properties: {
            type: "kiln_agent",
            model_name: "gpt_5_4_mini",
            model_provider_name: "openai",
            prompt_id: "simple_prompt_builder",
            structured_output_mode: "default",
          },
        }) as TaskRunConfig,
    ),
  })
  respond = {
    [COMPARISON]: () => ({ data: { baseline_run_config_id: "rc_1", rows } }),
    [BATCH_SCORES]: () => ({ data: scores }),
    [EVALS]: () => ({ data: { evals } }),
    [SPECS]: () => ({ data: [{ id: "spec_tone", tags: [] }] }),
  }
  mock_get.mockImplementation(async (path: string) => respond[path]?.())
  // jsdom has no ResizeObserver, which places the open list.
  vi.stubGlobal(
    "ResizeObserver",
    vi.fn(() => ({ observe() {}, unobserve() {}, disconnect() {} })),
  )
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe("Compare +page.svelte", () => {
  it("opens Experiment Lineage from the header, before anything loads", async () => {
    mock_load_task.mockReturnValue(new Promise(() => {}))
    render(Page)

    await fireEvent.click(button("Experiment Lineage"))
    expect(mock_goto).toHaveBeenCalledWith(
      "/optimize/proj1/task1/experiment_lineage",
    )
  })

  it("starts with the task's default run config as the baseline", async () => {
    await open_page("from=optimize")
    expect(
      screen.getByRole("listbox", { name: "Baseline" }).textContent,
    ).toContain("Config rc_1")
    expect(url_state()).toEqual({
      from: "optimize",
      columns: "2",
      models: "rc_1,",
    })
    expect(mock_goto.mock.calls[0][1]).toMatchObject({ replaceState: true })
    expect(await screen.findByText(/Select a candidate/)).toBeTruthy()
    expect(chart_title()).toBeNull()
  })

  it("doesn't put the default in when the URL names a candidate only", async () => {
    await open_page("columns=2&models=,rc_2")
    expect(url_state().models).toBe(",rc_2")
    expect(await screen.findByText(/Select a baseline/)).toBeTruthy()
    expect(chart_title()).toBeNull()
  })

  it("empties a column whose run config doesn't exist", async () => {
    await open_page("columns=3&models=rc_1,deleted,rc_3")
    expect(url_state().models).toBe("rc_1,,rc_3")
    expect(last_comparison().run_config_ids).toEqual(["rc_1", "rc_3"])
  })

  it("restores everything from the URL", async () => {
    await open_page(
      "columns=2&models=rc_1,rc_2&hidden_evals=refunds&confidence=all&view_tag=core",
    )
    expect(await find_row("Eval tone")).toBeTruthy()
    expect(screen.queryByText("Eval refunds")).toBeNull()
    expect(select_text("Evals")).toBe("Evals: core")
    expect(select_text("Filter Unmeasurable")).toBe("Filter Unmeasurable: Off")
    expect(button("Hidden Evals (1)")).toBeTruthy()
    expect(radar_axes()).toBe("Eval tone,Cost Efficiency,Speed")
  })

  it("falls back to Changed for a tag no eval has", async () => {
    await open_page("columns=2&models=rc_1,rc_2&view_tag=gone")
    await find_row("Eval tone")
    expect(select_text("Evals")).toBe("Evals: Changed")
    expect(await find_row("Eval refunds")).toBeTruthy()
  })

  it("shows the default for a level that the page doesn't offer", async () => {
    await open_page("columns=2&models=rc_1,rc_2&confidence=high")
    await find_row("Eval tone")
    expect(select_text("Evals")).toBe("Evals: Changed")
    expect(url_state()).not.toHaveProperty("confidence")
  })

  it("narrows the chart, the summary and the sections to a tag's evals", async () => {
    const tie = {
      ...rows[0],
      eval_id: "tie",
      eval_name: "Eval tie",
      changes: { rc_2: change("same") },
    }
    respond[COMPARISON] = () => ({ data: { rows: [...rows, tie] } })
    await open_page("columns=2&models=rc_1,rc_2")
    await find_row("Eval refunds")
    await pick("Evals", "core")
    expect(select_text("Evals")).toBe("Evals: core")
    expect(select_text("Filter Unmeasurable")).toBe("Filter Unmeasurable: On")
    expect(url_state()).toMatchObject({ view_tag: "core" })
    expect(url_state()).not.toHaveProperty("confidence")
    expect(radar_axes()).toBe("Eval tone,Cost Efficiency,Speed")
    expect(section_heads()).toEqual([
      "Summary",
      "1 Improved",
      "1 No measurable change",
      "Cost, Latency & Token Usage",
    ])

    await pick("Filter Unmeasurable", "Off")
    expect(select_text("Filter Unmeasurable")).toBe("Filter Unmeasurable: Off")
    expect(url_state()).toMatchObject({ view_tag: "core", confidence: "all" })
    expect(radar_axes()).toBe("Eval tone,Eval tie,Cost Efficiency,Speed")
    expect(section_heads()).toHaveLength(4)
  })

  it("keeps the URL up to date, and doesn't reload for a filter", async () => {
    await open_page("columns=2&models=rc_1,rc_2")
    await find_row("Eval tone")
    await fireEvent.click(button("Hide Eval refunds"))
    await pick("Evals", "Shows all evals")
    expect(url_state()).toMatchObject({
      hidden_evals: "refunds",
      confidence: "all",
    })
    expect(requested(COMPARISON)).toHaveLength(1)

    await fireEvent.click(button("Hidden Evals (1)"))
    await fireEvent.click(button("Eval refunds"))
    expect(url_state()).not.toHaveProperty("hidden_evals")
    expect(await find_row("Eval refunds")).toBeTruthy()
  })

  it("compares again when a candidate is picked, not when one is added", async () => {
    await open_page("columns=2&models=rc_1,rc_2")
    await find_row("Eval tone")
    await fireEvent.click(button("+ Config"))
    expect(url_state().models).toBe("rc_1,rc_2,")
    expect(requested(COMPARISON)).toHaveLength(1)

    const options = await screen.findAllByRole("option")
    await fireEvent.mouseDown(
      options.find((o) => o.textContent?.includes("Config rc_3"))!,
    )
    await waitFor(() => expect(requested(COMPARISON)).toHaveLength(2))
    expect(last_comparison()).toEqual({
      run_config_ids: ["rc_1", "rc_2", "rc_3"],
      baseline_run_config_id: "rc_1",
    })
    expect(requested(BATCH_SCORES)).toHaveLength(1)
    expect(
      await screen.findByRole("columnheader", { name: /rc_3/ }),
    ).toBeTruthy()
  })

  it("shows plain scores when the comparison fails, and recovers on Retry", async () => {
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    await open_page("columns=2&models=rc_1,rc_2")
    expect(await screen.findByText(/Broken file/)).toBeTruthy()
    const row = (await find_row("Eval tone")).closest("tr")!
    expect(within(row).getAllByText("50%")).toHaveLength(2)
    expect(screen.queryByRole("button", { name: /improved/i })).toBeNull()
    expect(chart_title()).toBeNull()
    expect(button("Cost, Latency & Token Usage")).toBeTruthy()

    respond[COMPARISON] = () => ({ data: { rows } })
    await fireEvent.click(button("Retry"))
    expect(
      await screen.findByRole("button", { name: /1 improved/i }),
    ).toBeTruthy()
    expect(screen.queryByText(/Broken file/)).toBeNull()
  })

  it("keeps to a tag when the comparison fails", async () => {
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    const release = hold(SPECS)
    await open_page("columns=2&models=rc_1,rc_2&view_tag=core")
    await waitFor(() => expect(requested(COMPARISON)).toHaveLength(1))
    expect(is_loading()).toBe(true)
    expect(select_text("Evals")).toBe("Evals: core")

    release()
    await find_row("Eval tone")
    expect(select_text("Evals")).toBe("Evals: core")
    expect(screen.queryByText("Eval refunds")).toBeNull()
  })

  it("keeps to a tag when the specs don't load either", async () => {
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    respond[SPECS] = () => ({ error: { message: "No specs" } })
    vi.spyOn(console, "error").mockImplementation(() => {})
    await open_page("columns=2&models=rc_1,rc_2&view_tag=core")
    await find_row("Eval tone")
    expect(select_text("Evals")).toBe("Evals: core")
    expect(screen.queryByText("Eval refunds")).toBeNull()
  })

  it("falls back to Changed when no eval has the tag", async () => {
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    respond[EVALS] = () => ({ data: { evals: evals_with_tone_tagged() } })
    await open_page("columns=2&models=rc_1,rc_2&view_tag=core")
    await find_row("Eval refunds")
    expect(select_text("Evals")).toBe("Evals: Changed")
    expect(await find_row("Eval tone")).toBeTruthy()
  })

  it("moves focus to the first section after a Retry that worked", async () => {
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    await open_page("columns=2&models=rc_1,rc_2")
    const retry = await screen.findByRole("button", { name: "Retry" })
    respond[COMPARISON] = () => ({ data: { rows } })
    retry.focus()
    await fireEvent.click(retry)
    await screen.findByRole("button", { name: /1 improved/i })
    await waitFor(() => expect(document.activeElement).toBe(button(/^Summary/)))
  })

  it("loads the evals and specs again on Retry when they failed too", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    const { [EVALS]: evals_loaded, [SPECS]: specs_loaded } = respond
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    respond[EVALS] = () => ({ error: { message: "No evals" } })
    respond[SPECS] = () => ({ error: { message: "No specs" } })
    await open_page("columns=2&models=rc_1,rc_2&view_tag=core")
    // Compare Metrics has its own, for the evals.
    const [retry] = await screen.findAllByRole("button", { name: "Retry" })
    expect(select_text("Evals")).toBe("Evals: Changed")

    respond[EVALS] = evals_loaded
    respond[SPECS] = specs_loaded
    await fireEvent.click(retry)
    await find_row("Eval tone")
    expect(select_text("Evals")).toBe("Evals: core")
    expect(screen.queryByText("Eval refunds")).toBeNull()
  })

  it("moves focus back to Retry when it failed again", async () => {
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    await open_page("columns=2&models=rc_1,rc_2")
    const retry = await screen.findByRole("button", { name: "Retry" })
    const release = hold(COMPARISON)
    retry.focus()
    await fireEvent.click(retry)
    expect(is_inert(retry)).toBe(true)
    // jsdom doesn't take the focus from what's inert.
    retry.blur()
    release()
    await waitFor(() => expect(document.activeElement).toBe(retry))
  })

  it("reloads the comparison and one run config's scores after a run", async () => {
    rows_with_not_run()
    respond[ONE_CONFIG_SCORES] = () => ({ data: scores.rc_2 })
    await open_page("columns=2&models=rc_1,rc_2")
    await fireEvent.click(await screen.findByRole("button", { name: "Run" }))
    await waitFor(() => expect(requested(COMPARISON)).toHaveLength(2))
    expect(
      requested(ONE_CONFIG_SCORES).map(([, o]) => o.params.path.run_config_id),
    ).toEqual(["rc_2"])
  })

  describe("New Run Configuration", () => {
    async function pick_new_run_config() {
      await open_page("columns=2&models=rc_1,rc_2")
      const candidate = () =>
        screen.getByRole("listbox", { name: "Candidate 1" })
      await fireEvent.click(candidate())
      const options = screen.getAllByRole("option")
      await fireEvent.mouseDown(
        options.find((o) => o.textContent?.includes("New Run Configuration"))!,
      )
      return candidate
    }

    it("puts the new run config in the selector it was made from", async () => {
      const candidate = await pick_new_run_config()
      await fireEvent.click(await screen.findByText("Create rc_3"))
      await waitFor(() =>
        expect(candidate().textContent).toContain("Config rc_3"),
      )
      expect(url_state().models).toBe("rc_1,rc_3")
    })

    it("goes back to the old run config when the dialog is closed", async () => {
      const candidate = await pick_new_run_config()
      await fireEvent.click(await screen.findByText("Close without creating"))
      await waitFor(() =>
        expect(candidate().textContent).toContain("Config rc_2"),
      )
      expect(url_state().models).toBe("rc_1,rc_2")
      expect(requested(COMPARISON)).toHaveLength(1)
    })
  })

  describe("loading", () => {
    it("shows the header from the start, and nothing else but one indicator", async () => {
      let load: () => void = () => {}
      mock_load_task.mockReturnValue(
        new Promise((resolve) => (load = () => resolve({ id: "task1" }))),
      )
      const release = hold(BATCH_SCORES)
      page.update((value) => ({
        ...value,
        url: new URL("http://localhost/compare?columns=3&models=rc_1,rc_2,"),
      }))
      const { container } = render(Page)
      const expect_only_the_loader = () => {
        expect(is_loading()).toBe(true)
        expect(container.querySelectorAll(".loading")).toHaveLength(1)
        expect(screen.queryByRole("table")).toBeNull()
        expect(screen.queryByText("Compare Metrics")).toBeNull()
      }
      expect(screen.getByRole("listbox", { name: "Candidate 2" })).toBeTruthy()
      expect(is_inert(baseline())).toBe(true)
      expect_only_the_loader()

      load()
      await waitFor(() => expect(requested(COMPARISON)).toHaveLength(1))
      expect(is_inert(baseline())).toBe(false)
      expect_only_the_loader()

      release()
      await loaded()
      expect(is_inert(screen.getByRole("table"))).toBe(false)
      expect(screen.getByRole("rowheader", { name: /Eval tone/ })).toBeTruthy()
    })

    it("covers the old results, which can't be used, while a candidate loads", async () => {
      const { container } = await open_page("columns=3&models=rc_1,rc_2,")
      await loaded()
      const release = hold(COMPARISON)
      await pick("Candidate 2", "Config rc_3")
      await waitFor(() => expect(is_loading()).toBe(true))
      const old_table = screen.getByRole("table")
      expect(is_inert(old_table)).toBe(true)
      expect(old_table.closest(".opacity-50")).toBeTruthy()
      expect(container.querySelectorAll(".loading")).toHaveLength(1)

      release()
      await loaded()
      expect(is_inert(screen.getByRole("table"))).toBe(false)
      expect(screen.getByRole("table").closest(".opacity-50")).toBeNull()
      expect(screen.getByRole("columnheader", { name: /rc_3/ })).toBeTruthy()
    })

    it("covers the page for another baseline too", async () => {
      await open_page("columns=2&models=rc_1,rc_2")
      await loaded()
      const release = hold(COMPARISON)
      await pick("Baseline", "Config rc_3")
      await waitFor(() => expect(is_loading()).toBe(true))
      release()
      await loaded()
      expect(last_comparison().baseline_run_config_id).toBe("rc_3")
    })

    it("needs none to remove a candidate or to add an empty one", async () => {
      await open_page("columns=3&models=rc_1,rc_2,rc_3")
      await loaded()
      hold(COMPARISON)
      await fireEvent.click(button("Remove Candidate 1"))
      await waitFor(() =>
        expect(screen.queryByRole("columnheader", { name: /rc_2/ })).toBeNull(),
      )
      await fireEvent.click(button("+ Config"))
      expect(is_loading()).toBe(false)
      expect(requested(COMPARISON)).toHaveLength(1)
    })

    it("doesn't cover the page while a run's new scores load", async () => {
      rows_with_not_run()
      respond[ONE_CONFIG_SCORES] = () => ({ data: scores.rc_2 })
      await open_page("columns=2&models=rc_1,rc_2")
      await loaded()
      const release = hold(COMPARISON)
      await fireEvent.click(screen.getByRole("button", { name: "Run" }))
      await waitFor(() => expect(requested(COMPARISON)).toHaveLength(2))
      expect(is_loading()).toBe(false)
      expect(is_inert(screen.getByRole("table"))).toBe(false)
      release()
    })

    it("covers the plain scores during a Retry", async () => {
      respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
      await open_page("columns=2&models=rc_1,rc_2")
      await screen.findByText(/Broken file/)
      respond[COMPARISON] = () => ({ data: { rows } })
      const release = hold(COMPARISON)
      await fireEvent.click(button("Retry"))
      expect(is_loading()).toBe(true)
      expect(screen.getByText(/Broken file/)).toBeTruthy()
      release()
      await loaded()
      expect(screen.queryByText(/Broken file/)).toBeNull()
    })
  })

  it("shows the new comparison when another run config is picked after an error", async () => {
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    await open_page("columns=2&models=rc_1,rc_2")
    await screen.findByText(/Broken file/)
    respond[COMPARISON] = () => ({ data: { rows } })
    await pick("Candidate 1", "Config rc_3")
    await waitFor(() => expect(screen.queryByText(/Broken file/)).toBeNull())
    expect(screen.getByRole("columnheader", { name: /rc_3/ })).toBeTruthy()
  })

  it("compares without the evals list", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    respond[EVALS] = () => ({ error: { message: "No evals" } })
    await open_page("columns=2&models=rc_1,rc_2")
    expect(await find_row("Eval tone")).toBeTruthy()
  })

  it("charts the rows the table shows, above the table", async () => {
    const billing = {
      ...rows[0],
      eval_id: "billing",
      eval_name: "Eval billing",
    }
    respond[COMPARISON] = () => ({ data: { rows: [...rows, billing] } })
    await open_page("columns=2&models=rc_1,rc_2")
    await find_row("Eval tone")
    const radar = screen.getByTestId("radar-stub")
    expect(radar.dataset).toMatchObject({
      axes: "Eval billing,Eval tone,Eval refunds,Cost Efficiency,Speed",
      series: "rc_1,rc_2",
    })
    expect(
      radar.compareDocumentPosition(screen.getByRole("table")) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()

    await fireEvent.click(button("Hide Eval refunds"))
    expect(radar_axes()).toBe("Eval billing,Eval tone,Cost Efficiency,Speed")
    await fireEvent.click(button("Hide Eval billing"))
    expect(radar_axes()).toBe("Eval tone,Cost Efficiency,Speed")
  })

  describe("the cases behind a changed cell", () => {
    const COUNTS =
      "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases/counts"
    const CASES = COUNTS.replace("/counts", "")
    const changed_cell = (eval_name: string, run_config: string) =>
      button(new RegExp(`^${eval_name}, ${run_config}: .*Show the cases`))

    beforeEach(() => {
      HTMLDialogElement.prototype.showModal = function () {
        this.setAttribute("open", "")
      }
      respond[COUNTS] = () => ({
        data: [case_counts("train"), case_counts("val"), case_counts("test")],
      })
      respond[CASES] = () => ({ data: [changed_case("1")] })
    })

    it("compares the run config clicked with the baseline, and remembers the set", async () => {
      await open_page("columns=3&models=rc_1,rc_2,rc_3")
      await find_row("tone")
      await fireEvent.click(changed_cell("Eval tone", "Config rc_3"))
      expect(await screen.findByText("Input 1")).toBeTruthy()
      expect(requested(CASES)[0][1].params).toMatchObject({
        path: { eval_id: "tone", run_config_id: "rc_3" },
        query: { baseline_run_config_id: "rc_1", split: "train" },
      })

      await pick("Set", "Val")
      await waitFor(() => expect(requested(CASES)).toHaveLength(2))
      await fireEvent.click(changed_cell("Eval refunds", "Config rc_2"))
      await waitFor(() => expect(requested(CASES)).toHaveLength(3))
      expect(requested(CASES)[2][1].params).toMatchObject({
        path: { eval_id: "refunds", run_config_id: "rc_2" },
        query: { split: "val" },
      })
    })
  })

  it("has no chart when the task has no evals", async () => {
    respond[COMPARISON] = () => ({ data: { rows: [] } })
    await open_page("columns=2&models=rc_1,rc_2")
    expect(
      await screen.findByRole("button", {
        name: "Cost, Latency & Token Usage",
      }),
    ).toBeTruthy()
    expect(chart_title()).toBeNull()
  })

  describe("the Compare Metrics chart", () => {
    const metrics = () => ({ ...screen.getByTestId("metrics-stub").dataset })
    async function open_chart(query = "columns=2&models=rc_1,rc_2") {
      await open_page(query)
      await screen.findByText("Compare Metrics")
      await loaded()
    }

    it("has every run config, whatever is picked and filtered above it", async () => {
      await open_chart()
      const at_first = metrics()
      expect(at_first).toMatchObject({
        y: "Avg Score, Evals Tagged core",
        series: "rc_1,rc_2,rc_3",
      })
      await pick("Evals", "Shows all evals")
      await pick("Candidate 1", "Config rc_3")
      await loaded()
      await fireEvent.click(button("Hide Eval refunds"))
      expect(metrics()).toEqual(at_first)
    })

    it("doesn't list the scores of a hidden eval", async () => {
      await open_chart("columns=2&models=rc_1,rc_2&hidden_evals=tone")
      await fireEvent.click(screen.getByRole("listbox", { name: "Y Axis" }))
      const options = (await screen.findAllByRole("option")).map(text_of)
      const scores = options.filter((option) => option?.startsWith("Overall"))
      expect(scores).toEqual([
        "Overall Eval refunds 3 of 3 run configs scored.",
      ])
      expect(metrics().y).toBe("Avg Score, Evals Tagged core")
    })

    const axis = () => screen.findByRole("listbox", { name: "Y Axis" })

    describe("its axes in the URL", () => {
      const axes_in_url = () => {
        const { x_axis, y_axis } = url_state()
        return { x_axis, y_axis }
      }
      /** Opens the page again at the URL it has now. */
      async function reopen() {
        cleanup()
        await open_chart(get(page).url.searchParams.toString())
      }

      it("aren't there for the defaults", async () => {
        await open_chart()
        await axis()
        expect(axes_in_url()).toEqual({ x_axis: undefined, y_axis: undefined })
      })

      it.each([
        {
          axis_name: "X Axis",
          option: "Latency",
          axes: {
            x_axis: "usage:mean_total_llm_latency_ms",
            y_axis: "score:refunds:overall",
          },
          titles: { x: "Avg Latency", y: "Eval refunds" },
        },
        {
          axis_name: "Y Axis",
          option: "All Evals",
          axes: { x_axis: "usage:mean_cost", y_axis: "all_evals" },
          titles: { x: "Avg Cost", y: "Avg Score, All Evals" },
        },
      ])(
        "are both there when only the $axis_name is picked, and come back",
        async ({ axis_name, option, axes, titles }) => {
          const { [EVALS]: with_core_tag } = respond
          respond[EVALS] = () => ({
            data: { evals: evals_with_tone_tagged() },
          })
          await open_chart()
          await axis()
          await pick(axis_name, option)
          expect(axes_in_url()).toEqual(axes)
          expect(metrics()).toMatchObject(titles)

          // The default Y axis is the core tag now.
          respond[EVALS] = with_core_tag
          await reopen()
          expect(metrics()).toMatchObject(titles)
          expect(axes_in_url()).toEqual(axes)
        },
      )

      it("have their log scales with them, once they're changed", async () => {
        const log_scale = (axis_name: string) =>
          screen.getByRole<HTMLInputElement>("checkbox", {
            name: `Log scale, ${axis_name}`,
          })
        await open_chart()
        await axis()
        expect(url_state()).not.toHaveProperty("x_scale")
        expect(url_state()).not.toHaveProperty("y_scale")

        await fireEvent.click(log_scale("X Axis"))
        await fireEvent.click(log_scale("Y Axis"))
        const changed = { x_scale: "linear", y_scale: "log" }
        expect(url_state()).toMatchObject(changed)

        await reopen()
        expect(log_scale("X Axis").checked).toBe(false)
        expect(log_scale("Y Axis").checked).toBe(true)
        expect(url_state()).toMatchObject(changed)
      })

      it("keep the characters of a tag", async () => {
        const tag = "50%&c++#1,2?退款"
        respond[EVALS] = () => ({
          data: { evals: evals_with_tone_tagged(tag) },
        })
        await open_chart()
        await axis()
        await pick("Y Axis", `Evals Tagged ${tag}`)
        await reopen()
        expect(metrics().y).toBe(`Avg Score, Evals Tagged ${tag}`)
      })

      it("go to the defaults for a metric that's gone", async () => {
        await open_chart("x_axis=usage:mean_total_tokens&y_axis=tag:gone")
        expect(metrics()).toMatchObject({
          x: "Avg Total Tokens",
          y: "Avg Score, Evals Tagged core",
        })
        expect(axes_in_url()).toEqual({
          x_axis: "usage:mean_total_tokens",
          y_axis: "tag:core",
        })
      })

      it("follow the chart when the score picked gets hidden", async () => {
        await open_chart(
          "columns=2&models=rc_1,rc_2&y_axis=score:refunds:overall",
        )
        expect(metrics().y).toBe("Eval refunds")
        await fireEvent.click(button("Hide Eval refunds"))
        expect(metrics().y).toBe("Avg Score, Evals Tagged core")
        expect(axes_in_url().y_axis).toBe("tag:core")
      })

      it("stay there when the chart can't load", async () => {
        respond[SPECS] = () => ({ error: { message: "Broken spec" } })
        await open_chart("x_axis=all_evals&y_axis=tag:core")
        await screen.findByText("Could not load the evals.")
        expect(axes_in_url()).toEqual({
          x_axis: "all_evals",
          y_axis: "tag:core",
        })
      })
    })

    it("is the only thing that waits for the specs", async () => {
      const release = hold(SPECS)
      await open_chart()
      expect(await find_row("Eval tone")).toBeTruthy()
      expect(radar_axes()).toContain("Eval tone")
      expect(screen.getByRole("status", { name: "Loading" })).toBeTruthy()

      await pick("Candidate 1", "Config rc_3")
      await loaded()
      expect(requested(COMPARISON)).toHaveLength(2)
      expect(screen.queryByTestId("metrics-stub")).toBeNull()

      release()
      await axis()
      expect(metrics().y).toBe("Avg Score, Evals Tagged core")
      expect(screen.queryByRole("status", { name: "Loading" })).toBeNull()
    })

    it("loads the evals that failed again on its Retry, and nothing above it", async () => {
      const { [SPECS]: specs_loaded } = respond
      respond[SPECS] = () => ({ error: { message: "Broken spec" } })
      await open_chart()
      expect(await find_row("Eval tone")).toBeTruthy()
      expect(screen.getByText("Could not load the evals.")).toBeTruthy()
      expect(screen.getByText("Broken spec")).toBeTruthy()

      respond[SPECS] = specs_loaded
      const release = hold(SPECS)
      await fireEvent.click(button("Retry"))
      expect(is_loading()).toBe(false)
      release()
      await axis()
      expect(metrics().y).toBe("Avg Score, Evals Tagged core")
      expect(requested(EVALS)).toHaveLength(1)
      expect(requested(COMPARISON)).toHaveLength(1)
    })

    it("leaves the plain scores in use while its Retry waits for the specs", async () => {
      const { [SPECS]: specs_loaded } = respond
      respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
      respond[SPECS] = () => ({ error: { message: "Broken spec" } })
      await open_page("columns=2&models=rc_1,rc_2")
      await screen.findByText("Could not load the evals.")
      await loaded()

      respond[SPECS] = specs_loaded
      const release = hold(SPECS)
      await fireEvent.click(
        screen.getAllByRole("button", { name: "Retry" }).at(-1)!,
      )
      await screen.findByRole("status", { name: "Loading" })
      expect(is_loading()).toBe(false)
      expect(is_inert(await find_row("Eval tone"))).toBe(false)
      release()
      await axis()
    })

    it("has its usual defaults after a Retry that loads the scores one by one", async () => {
      vi.spyOn(console, "error").mockImplementation(() => {})
      respond[BATCH_SCORES] = () => ({ error: { message: "Broken results" } })
      respond[ONE_CONFIG_SCORES] = respond[BATCH_SCORES]
      await open_page("columns=2&models=rc_1,rc_2")
      expect(await screen.findByText("Could not load the scores.")).toBeTruthy()

      let delay = 0
      respond[ONE_CONFIG_SCORES] = async () => {
        await new Promise((resolve) => setTimeout(resolve, (delay += 20)))
        return { data: scores.rc_1 }
      }
      await fireEvent.click(button("Retry"))
      await axis()
      expect(metrics()).toMatchObject({
        y: "Avg Score, Evals Tagged core",
        points: "rc_1,rc_2,rc_3",
      })
    })

    it("keeps focus when the table has a Retry too", async () => {
      vi.spyOn(console, "error").mockImplementation(() => {})
      const broken = () => ({ error: { message: "Broken" } })
      respond[COMPARISON] = broken
      respond[BATCH_SCORES] = broken
      respond[ONE_CONFIG_SCORES] = broken
      await open_page("columns=2&models=rc_1,rc_2")
      await screen.findByText("Could not load the scores.")
      const last_retry = () =>
        screen.getAllByRole("button", { name: "Retry" }).at(-1)!
      expect(screen.getAllByRole("button", { name: "Retry" })).toHaveLength(2)

      const used = last_retry()
      used.focus()
      await fireEvent.click(used)
      await waitFor(() => expect(last_retry()).not.toBe(used))
      await waitFor(() => expect(document.activeElement).toBe(last_retry()))
    })
  })

  it("says what's wrong when the task doesn't load", async () => {
    mock_load_task.mockRejectedValue(new Error("Task is broken"))
    render(Page)
    expect(await screen.findByText(/Task is broken/)).toBeTruthy()
    expect(requested(COMPARISON)).toHaveLength(0)
  })
})
