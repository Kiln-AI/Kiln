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
  eval_scores_summary,
  NOT_RUN,
  run_cell,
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
vi.mock("$lib/components/compare_chart.svelte", async () => ({
  default: (await import("$lib/components/compare/__tests__/chart_stub.svelte"))
    .default,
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

const evals = ["tone", "refunds"].map((id) =>
  demo_eval(id, [
    { name: "Overall", type: "pass_fail", direction: "higher_is_better" },
  ]),
)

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
    eval_scores_summary([eval_result("tone"), eval_result("refunds")], 100),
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
  render(Page)
  await screen.findByRole("listbox", { name: "Baseline" })
}
const url_state = () => Object.fromEntries(get(page).url.searchParams)
const button = (name: string | RegExp) => screen.getByRole("button", { name })
const find_row = (eval_name: string) =>
  screen.findByRole("rowheader", { name: new RegExp(eval_name) })
/** The title of the chart above the table, if there is one. */
const chart_title = () =>
  screen.queryByText(/^(Radar|Slope) Chart$/)?.textContent ?? null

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
      "columns=2&models=rc_1,rc_2&hidden_evals=refunds&confidence=high&view_tag=core",
    )
    expect(await find_row("Eval tone")).toBeTruthy()
    expect(screen.queryByText("Eval refunds")).toBeNull()
    expect(button("High").getAttribute("aria-pressed")).toBe("true")
    expect(button(/^View Tag: core/)).toBeTruthy()
    expect(button("Hidden Evals (1)")).toBeTruthy()
    const chart = screen.getByRole("group", {
      name: "Config rc_1 compared with Config rc_2",
    })
    expect(within(chart).getByText("Eval tone")).toBeTruthy()
  })

  it("falls back to Changes for a tag no eval has", async () => {
    await open_page("columns=2&models=rc_1,rc_2&view_tag=gone")
    await find_row("Eval tone")
    expect(button(/^View Changes/)).toBeTruthy()
    expect(button(/^1 improved$/i)).toBeTruthy()
  })

  it("keeps the URL up to date, and doesn't reload for a filter", async () => {
    await open_page("columns=2&models=rc_1,rc_2")
    await find_row("Eval tone")
    await fireEvent.click(button("Hide Eval refunds"))
    await fireEvent.click(button("All"))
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
    expect(screen.getByRole("rowheader", { name: "Total Tokens" })).toBeTruthy()

    respond[COMPARISON] = () => ({ data: { rows } })
    await fireEvent.click(button("Retry"))
    expect(
      await screen.findByRole("button", { name: /1 improved/i }),
    ).toBeTruthy()
    expect(screen.queryByText(/Broken file/)).toBeNull()
  })

  it("reloads the comparison and one run config's scores after a run", async () => {
    respond[COMPARISON] = () => ({
      data: {
        rows: [
          { ...rows[0], cells: { rc_1: rows[0].cells.rc_1, rc_2: NOT_RUN } },
        ],
      },
    })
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

  it("drops the old error when another run config is picked", async () => {
    respond[COMPARISON] = () => ({ error: { message: "Broken file" } })
    await open_page("columns=2&models=rc_1,rc_2")
    await screen.findByText(/Broken file/)

    respond[COMPARISON] = () => new Promise(() => {})
    await fireEvent.click(screen.getByRole("listbox", { name: "Candidate 1" }))
    await fireEvent.mouseDown(
      screen
        .getAllByRole("option")
        .find((o) => o.textContent?.includes("Config rc_3"))!,
    )
    expect(await screen.findByText("Loading evaluation scores...")).toBeTruthy()
    expect(screen.queryByText(/Broken file/)).toBeNull()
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
    expect(chart_title()).toBe("Slope Chart")
    const chart = () =>
      screen.getByRole("group", {
        name: "Config rc_1 compared with Config rc_2",
      })
    expect(within(chart()).queryByText("Eval refunds")).toBeNull()
    expect(within(chart()).getByText("Eval billing")).toBeTruthy()

    await fireEvent.click(button("Hide Eval billing"))
    expect(within(chart()).queryByText("Eval billing")).toBeNull()
    expect(within(chart()).getByText("Eval tone")).toBeTruthy()
  })

  describe("the cases behind a changed cell", () => {
    const COUNTS =
      "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases/counts"
    const CASES = COUNTS.replace("/counts", "")
    const changed_cell = (eval_name: string, run_config: string) =>
      button(new RegExp(`^${eval_name}, ${run_config}: .*Show the cases`))
    const set_button = () => button(/^Set /)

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

      await fireEvent.click(set_button())
      await fireEvent.click(button(/^Val /))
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
      await screen.findByRole("rowheader", { name: "Total Tokens" }),
    ).toBeTruthy()
    expect(chart_title()).toBeNull()
  })

  it("gives the scatter chart every run config's evals but the hidden ones", async () => {
    await open_page(
      "columns=2&models=rc_1,rc_2&hidden_evals=tone&view_tag=core",
    )
    await waitFor(() =>
      expect(screen.getByTestId("scatter-stub").dataset.evals).toBe(
        "refunds,kiln_cost_section",
      ),
    )
  })

  it("says what's wrong when the task doesn't load", async () => {
    mock_load_task.mockRejectedValue(new Error("Task is broken"))
    render(Page)
    expect(await screen.findByText(/Task is broken/)).toBeTruthy()
    expect(requested(COMPARISON)).toHaveLength(0)
  })
})
