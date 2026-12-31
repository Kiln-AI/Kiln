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
import { tick } from "svelte"
import { get, writable } from "svelte/store"
import { get_task_composite_id } from "$lib/stores"
import { run_configs_by_task_composite_id } from "$lib/stores/run_configs_store"
import { create_run_config_dialog_link } from "$lib/utils/link_builder"
import { make_agent_config } from "$lib/utils/lineage/__tests__/lineage_fixtures"
import {
  all_scores,
  BATCH_SCORES,
  demo_evals,
  demo_specs,
  EVALS,
  SPECS,
} from "./__tests__/overview_fixtures"

const {
  mockAgentInfo,
  mockGet,
  mockGoto,
  mockLoadRunConfigs,
  mockLoadTask,
  mockPatch,
  mockShowErrorAlert,
  stores,
} = vi.hoisted(() => ({
  mockAgentInfo: vi.fn(),
  mockGet: vi.fn(),
  mockGoto: vi.fn(),
  mockLoadRunConfigs: vi.fn(),
  mockLoadTask: vi.fn(),
  mockPatch: vi.fn(),
  mockShowErrorAlert: vi.fn(),
  // Filled in below: a store can't be created before the imports have run.
  stores: {} as { page: unknown },
}))

const page = writable({
  params: { project_id: "proj1", task_id: "task1" },
  url: new URL("http://localhost/run_configs/proj1/task1"),
})
stores.page = page

// The chart's evals load in onMount.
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
vi.mock("$app/navigation", () => ({ goto: mockGoto }))
vi.mock("$lib/api_client", () => ({
  client: { GET: mockGet, PATCH: mockPatch },
  base_url: "http://localhost",
}))
vi.mock("$lib/stores/alert_dialog_store", () => ({
  show_error_alert: mockShowErrorAlert,
}))
vi.mock("$lib/components/compare/compare_metrics_chart.svelte", async () => ({
  default: (
    await import("$lib/components/compare/__tests__/metrics_chart_stub.svelte")
  ).default,
}))
vi.mock("$lib/agent", () => ({ agentInfo: { set: mockAgentInfo } }))
vi.mock("$lib/stores", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores")>()),
  load_task: mockLoadTask,
  load_model_info: vi.fn().mockResolvedValue(undefined),
  load_available_tools: vi.fn(),
}))
vi.mock("$lib/stores/prompts_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/prompts_store")>()),
  load_task_prompts: vi.fn().mockResolvedValue(undefined),
}))
vi.mock("$lib/stores/run_configs_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/run_configs_store")>()),
  load_task_run_configs: mockLoadRunConfigs,
}))
vi.mock(
  "$lib/ui/run_config_component/create_new_run_config_dialog.svelte",
  async () => ({
    default: (
      await import(
        "$lib/ui/run_config_component/__tests__/create_new_run_config_dialog_stub.svelte"
      )
    ).default,
  }),
)

const Page = (await import("./+page.svelte")).default

const LINEAGE_PATH = "/optimize/proj1/task1/experiment_evolution"
const LIST_PATH = "/run_configs/proj1/task1"

function open_url(href: string) {
  const url = new URL(href, "http://localhost")
  const [, , project_id, task_id] = url.pathname.split("/")
  page.set({ params: { project_id, task_id }, url })
}
const path_shown = () => get(page).url.href.replace("http://localhost", "")

const button = (name: string) =>
  screen.getByRole<HTMLButtonElement>("button", { name })
const list_heading = () =>
  screen.queryByRole("heading", { name: "All Run Configs" })
const dialog_shown = () =>
  screen.getByTestId("create-new-run-config-dialog-stub").dataset.shown

/** `parents` has the ID of a run config's parent, by the run config's ID. */
function set_run_configs(ids: string[], parents: Record<string, string> = {}) {
  run_configs_by_task_composite_id.set({
    [get_task_composite_id("proj1", "task1")]: ids.map((id) =>
      make_agent_config({
        id,
        name: `Config ${id}`,
        derived_from: parents[id] ? [parents[id]] : [],
      }),
    ),
  })
}

let respond: Record<string, () => unknown>

beforeEach(() => {
  respond = {
    [EVALS]: () => ({ data: { evals: demo_evals } }),
    [SPECS]: () => ({ data: demo_specs }),
    [BATCH_SCORES]: () => ({
      data: Object.fromEntries(
        ["rc_1", "rc_2", "rc_3"].map((id) => [id, all_scores()]),
      ),
    }),
  }
  mockGet.mockReset()
  mockGet.mockImplementation(async (path: string) => respond[path]?.())
  mockLoadRunConfigs.mockReset()
  mockLoadRunConfigs.mockResolvedValue(undefined)
})

async function render_page() {
  const result = render(Page)
  await tick()
  await new Promise((resolve) => setTimeout(resolve, 0))
  await tick()
  return result
}

async function open_row_menu(container: HTMLElement): Promise<string[]> {
  const trigger = container.querySelector('[aria-label="More options"]')
  if (!trigger) {
    throw new Error("row menu trigger not found")
  }
  await fireEvent.click(trigger)
  return [...document.querySelectorAll("ul.menu button")].map(
    (button) => button.textContent?.trim() ?? "",
  )
}

describe("Run Configs +page.svelte entry points to Experiment Evolution", () => {
  beforeEach(() => {
    mockGoto.mockReset()
    mockLoadTask.mockReset()
    mockLoadTask.mockResolvedValue({ id: "task1", name: "Support Bot" })
    set_run_configs(["rc_1", "rc_2"], { rc_2: "rc_1" })
  })

  afterEach(() => {
    cleanup()
    run_configs_by_task_composite_id.set({})
  })

  const link_to_page = () =>
    screen.queryByRole("link", { name: "See Experiment Evolution" })

  it("links to the page under the list's title, in select mode too", async () => {
    await render_page()
    expect(link_to_page()?.getAttribute("href")).toBe(LINEAGE_PATH)

    await fireEvent.click(screen.getByRole("button", { name: "Compare" }))
    expect(link_to_page()).toBeTruthy()
  })

  it("has no way to the page when no run config has a parent", async () => {
    set_run_configs(["rc_1", "rc_2"])
    const { container } = await render_page()
    expect(list_heading()).toBeTruthy()
    expect(link_to_page()).toBeNull()
    expect(await open_row_menu(container)).toEqual([
      "Clone",
      "Set as Task Default",
    ])
  })

  it("opens the page with the row's run config selected from its menu", async () => {
    const { container } = await render_page()

    const labels = await open_row_menu(container)
    expect(labels).toEqual([
      "Clone",
      "Set as Task Default",
      "Show in Experiment Evolution",
    ])
    await fireEvent.click(
      screen.getByRole("button", { name: "Show in Experiment Evolution" }),
    )
    expect(mockGoto).toHaveBeenCalledOnce()
    expect(mockGoto).toHaveBeenCalledWith(`${LINEAGE_PATH}?selected=rc_1`)
  })
})

describe("Run Configs +page.svelte", () => {
  const RUN_CONFIG_IDS = Array.from({ length: 11 }, (_, i) => `rc_${i + 1}`)

  beforeEach(() => {
    mockGoto.mockReset()
    mockLoadTask.mockReset()
    mockLoadTask.mockResolvedValue({ id: "task1", name: "Support Bot" })
    set_run_configs(RUN_CONFIG_IDS)
  })

  afterEach(() => {
    cleanup()
    run_configs_by_task_composite_id.set({})
  })

  const click_row = (id: string) =>
    fireEvent.click(screen.getByText(`Config ${id}`))

  it("shows the list, without the ways to optimize", async () => {
    await render_page()
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      "Run Configs",
    )
    expect(
      screen.getByRole("heading", { name: "All Run Configs" }),
    ).toBeTruthy()
    expect(screen.queryByText("Refine Prompt")).toBeNull()
  })

  it("creates a run config from the header, once the task has loaded", async () => {
    let task_loaded: (task: unknown) => void = () => {}
    mockLoadTask.mockReturnValue(
      new Promise((resolve) => (task_loaded = resolve)),
    )
    await render_page()
    expect(button("Create Run Config").disabled).toBe(true)

    task_loaded({ id: "task1", name: "Support Bot" })
    await vi.waitFor(() =>
      expect(button("Create Run Config").disabled).toBe(false),
    )
    expect(dialog_shown()).toBe("false")
    await fireEvent.click(button("Create Run Config"))
    expect(dialog_shown()).toBe("true")
  })

  it("opens the page of the run config of a row", async () => {
    await render_page()
    await click_row("rc_2")
    expect(mockGoto.mock.calls).toEqual([["/run_configs/proj1/task1/rc_2"]])
  })

  /** The page's blue buttons, from top to bottom. */
  const primary_buttons = () =>
    [...document.querySelectorAll(".btn-primary")].map((primary) =>
      primary.textContent?.trim(),
    )

  it("compares only once two are selected, and has one blue button at most", async () => {
    await render_page()
    expect(primary_buttons()).toEqual(["Create Run Config"])

    await fireEvent.click(button("Compare"))
    expect(primary_buttons()).toEqual([])
    await click_row("rc_1")
    expect(primary_buttons()).toEqual([])
    expect(screen.queryByRole("button", { name: "Compare" })).toBeNull()
    await click_row("rc_2")
    expect(primary_buttons()).toEqual(["Compare"])
    await click_row("rc_2")
    expect(primary_buttons()).toEqual([])

    await fireEvent.click(button("Cancel Selection"))
    expect(primary_buttons()).toEqual(["Create Run Config"])
  })

  it("names each checkbox after its run config", async () => {
    set_run_configs(["rc_1", "rc_2"])
    await render_page()
    await fireEvent.click(button("Compare"))
    const checkbox = (name: string) =>
      screen.getByRole<HTMLInputElement>("checkbox", { name })
    expect(checkbox("Select Config rc_1").checked).toBe(false)

    await fireEvent.click(checkbox("Select Config rc_2"))
    expect(checkbox("Select Config rc_1").checked).toBe(false)
    expect(checkbox("Select Config rc_2").checked).toBe(true)
  })

  it("compares the selected run configs, 10 at most", async () => {
    await render_page()
    await fireEvent.click(button("Compare"))
    for (const id of RUN_CONFIG_IDS) {
      expect(screen.queryByText("(max)") !== null).toBe(id === "rc_11")
      await click_row(id)
    }
    expect(screen.getByText(/10 selected/).textContent).toContain("(max)")
    const checkboxes = screen
      .getByRole("table")
      .querySelectorAll<HTMLInputElement>("input[type=checkbox]")
    expect([...checkboxes].filter(({ disabled }) => disabled)).toHaveLength(1)

    await fireEvent.click(button("Compare"))
    const url = new URL(mockGoto.mock.calls[0][0], "http://localhost")
    expect(url.pathname).toBe("/specs/proj1/task1/compare")
    expect(Object.fromEntries(url.searchParams)).toEqual({
      from: "run_configs",
      columns: "10",
      models: RUN_CONFIG_IDS.slice(0, 10).join(","),
    })
  })
})

describe("the star of a run config", () => {
  beforeEach(() => {
    mockLoadTask.mockReset()
    mockLoadTask.mockResolvedValue({ id: "task1", name: "Support Bot" })
    mockGoto.mockReset()
    mockPatch.mockReset()
    mockShowErrorAlert.mockReset()
    set_run_configs(["rc_1", "rc_2"])
  })

  afterEach(() => {
    cleanup()
    run_configs_by_task_composite_id.set({})
  })

  const star_in = (row_name: string) =>
    within(screen.getByRole("row", { name: new RegExp(row_name) })).getByRole(
      "button",
      { name: /^(Star|Unstar)$/ },
    )
  const stars = () =>
    ["Config rc_1", "Config rc_2"].map((name) =>
      star_in(name).getAttribute("aria-label"),
    )

  it("stars and unstars its own run config, and says which it does", async () => {
    mockPatch.mockResolvedValue({ data: {} })
    await render_page()
    expect(stars()).toEqual(["Star", "Star"])

    await fireEvent.click(star_in("Config rc_2"))
    await waitFor(() => expect(stars()).toEqual(["Star", "Unstar"]))
    await fireEvent.click(star_in("Config rc_2"))
    await waitFor(() => expect(stars()).toEqual(["Star", "Star"]))

    expect(
      mockPatch.mock.calls.map(([, { params, body }]) => [
        params.path.run_config_id,
        body,
      ]),
    ).toEqual([
      ["rc_2", { starred: true }],
      ["rc_2", { starred: false }],
    ])
    expect(mockShowErrorAlert).not.toHaveBeenCalled()
    expect(mockGoto).not.toHaveBeenCalled()
  })

  const error = { message: "Disk full" }
  it.each([
    {
      failure: "the server refuses",
      fail_once: () => mockPatch.mockResolvedValueOnce({ error }),
    },
    {
      failure: "the server can't be reached",
      fail_once: () => mockPatch.mockRejectedValueOnce(error),
    },
  ])(
    "says so and stays as it was when $failure, and can try again",
    async ({ fail_once }) => {
      fail_once()
      await render_page()
      await fireEvent.click(star_in("Config rc_1"))
      await waitFor(() =>
        expect(mockShowErrorAlert.mock.calls).toEqual([
          ["Failed to Star Run Config", error],
        ]),
      )
      expect(stars()).toEqual(["Star", "Star"])

      mockPatch.mockResolvedValueOnce({ data: {} })
      await fireEvent.click(star_in("Config rc_1"))
      await waitFor(() => expect(stars()).toEqual(["Unstar", "Star"]))

      fail_once()
      await fireEvent.click(star_in("Config rc_1"))
      await waitFor(() =>
        expect(mockShowErrorAlert).toHaveBeenLastCalledWith(
          "Failed to Unstar Run Config",
          error,
        ),
      )
      expect(stars()).toEqual(["Unstar", "Star"])
    },
  )
})

describe("what Run Configs shows, by how many the task has", () => {
  beforeEach(() => {
    mockGoto.mockReset()
    mockAgentInfo.mockReset()
    mockLoadTask.mockReset()
    mockLoadTask.mockResolvedValue({ id: "task1", name: "Support Bot" })
    respond[BATCH_SCORES] = () => ({ data: {} })
  })

  afterEach(() => {
    cleanup()
    run_configs_by_task_composite_id.set({})
  })

  const EMPTY_STATE = "No Run Configs Yet"
  /** Each part of the page that depends on the number, and whether it's shown. */
  const parts = () => ({
    empty_state: screen.queryByText(EMPTY_STATE) !== null,
    list: list_heading() !== null,
    compare: screen.queryByRole("button", { name: "Compare" }) !== null,
    overview:
      screen.queryByText(/^Compare (Your Run Configs|Overview)$/) !== null,
  })
  const NOTHING = {
    empty_state: false,
    list: false,
    compare: false,
    overview: false,
  }
  const assistant_context = (): string =>
    mockAgentInfo.mock.lastCall![0].description

  it("explains run configs when there are none, with one button", async () => {
    set_run_configs([])
    await render_page()
    expect(parts()).toEqual({ ...NOTHING, empty_state: true })
    expect(assistant_context()).not.toMatch(/list|chart|compare/i)

    expect(
      screen.getAllByRole("button").map((shown) => shown.textContent?.trim()),
    ).toEqual(["Create Run Config"])
    await fireEvent.click(button("Create Run Config"))
    expect(dialog_shown()).toBe("true")
  })

  it("shows only the list when there's one", async () => {
    set_run_configs(["rc_1"])
    await render_page()
    expect(parts()).toEqual({ ...NOTHING, list: true })
    expect(button("Create Run Config")).toBeTruthy()
    expect(assistant_context()).toMatch(/list/i)
    expect(assistant_context()).not.toMatch(/chart|compare/i)
    expect(mockGet).not.toHaveBeenCalled()
  })

  it("compares them once there are two, with or without scores", async () => {
    set_run_configs(["rc_1", "rc_2"])
    await render_page()
    expect(parts()).toEqual({
      empty_state: false,
      list: true,
      compare: true,
      overview: true,
    })
    expect(assistant_context()).toMatch(/list.*chart.*compare/i)
  })

  it.each([[[]], [["rc_1"]], [["rc_1", "rc_2"]]])(
    "tells the Assistant about them by the name on the page (%j)",
    async (ids) => {
      set_run_configs(ids)
      await render_page()
      expect(assistant_context()).toMatch(/^Run configs for project ID proj1/)
      expect(assistant_context()).not.toMatch(/run configuration/i)
    },
  )

  it("shows the list as soon as the first one is created", async () => {
    set_run_configs([])
    await render_page()
    await fireEvent.click(button("Create Run Config"))
    set_run_configs(["rc_1"])
    await tick()
    expect(parts()).toEqual({ ...NOTHING, list: true })
    expect(screen.getByText("Config rc_1")).toBeTruthy()
  })

  it.each([
    ["none", []],
    ["one", ["rc_1"]],
  ])("shows nothing until they load, when there's %s", async (_, ids) => {
    let run_configs_loaded: () => void = () => {}
    mockLoadRunConfigs.mockReturnValue(
      new Promise<void>((resolve) => (run_configs_loaded = resolve)),
    )
    await render_page()
    expect(parts()).toEqual(NOTHING)
    expect(assistant_context()).not.toMatch(/none|list/i)

    set_run_configs(ids)
    await tick()
    expect(parts()).toEqual(NOTHING)
    run_configs_loaded()
    await waitFor(() => expect(parts()).not.toEqual(NOTHING))
  })

  it("shows only the error when they can't load", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    mockLoadRunConfigs.mockRejectedValue(new Error("Broken file"))
    await render_page()
    expect(screen.getByText(/Broken file/)).toBeTruthy()
    expect(parts()).toEqual(NOTHING)
    vi.restoreAllMocks()
  })
})

describe("the link that opens the dialog on Run Configs", () => {
  beforeEach(() => {
    mockLoadTask.mockReset()
    mockLoadTask.mockResolvedValue({ id: "task1", name: "Support Bot" })
    mockGoto.mockReset()
    mockGoto.mockImplementation((href: string) => open_url(href))
    set_run_configs([])
  })

  afterEach(() => {
    cleanup()
    run_configs_by_task_composite_id.set({})
    open_url(LIST_PATH)
  })

  const LINK = create_run_config_dialog_link("proj1", "task1")

  it.each([
    ["none", []],
    ["one", ["rc_1"]],
  ])("opens it when the task has %s", async (_, ids) => {
    set_run_configs(ids)
    open_url(LINK)
    await render_page()
    expect(dialog_shown()).toBe("true")
  })

  it("waits for the task to load", async () => {
    let task_loaded: (task: unknown) => void = () => {}
    mockLoadTask.mockReturnValue(
      new Promise((resolve) => (task_loaded = resolve)),
    )
    open_url(LINK)
    await render_page()
    expect(dialog_shown()).toBe("false")
    expect(path_shown()).toBe(LINK)

    task_loaded({ id: "task1", name: "Support Bot" })
    await waitFor(() => expect(dialog_shown()).toBe("true"))
  })

  it("leaves the URL, so that a reload doesn't open it again", async () => {
    open_url(LINK)
    await render_page()
    expect(mockGoto.mock.calls).toEqual([
      [LIST_PATH, { replaceState: true, noScroll: true, keepFocus: true }],
    ])
    expect(path_shown()).toBe(LIST_PATH)

    cleanup()
    await render_page()
    expect(dialog_shown()).toBe("false")
  })

  it("keeps the chart's metrics and scales in the URL", async () => {
    const chart_state = "?x_axis=all_evals&y_scale=log"
    open_url(LINK.replace("#", `${chart_state}#`))
    await render_page()
    expect(dialog_shown()).toBe("true")
    expect(path_shown()).toBe(`${LIST_PATH}${chart_state}`)
  })

  it("opens it on a page that's already open", async () => {
    await render_page()
    expect(dialog_shown()).toBe("false")
    open_url(LINK)
    await tick()
    expect(dialog_shown()).toBe("true")
    expect(path_shown()).toBe(LIST_PATH)
  })
})

describe("the Compare Overview chart on Run Configs", () => {
  const ALL_EVALS_BY_COST = { x_axis: "usage:mean_cost", y_axis: "all_evals" }

  beforeEach(() => {
    open_url("/run_configs/proj1/task1")
    mockLoadTask.mockReset()
    mockLoadTask.mockResolvedValue({ id: "task1", name: "Support Bot" })
    mockGoto.mockReset()
    mockGoto.mockImplementation((href: string) => open_url(href))
    const run_configs = ["rc_1", "rc_2", "rc_3"].map((id) =>
      make_agent_config({ id, name: `Config ${id}` }),
    )
    run_configs_by_task_composite_id.set({
      [get_task_composite_id("proj1", "task1")]: run_configs,
      [get_task_composite_id("proj1", "task2")]: run_configs,
    })
    // jsdom has no ResizeObserver, which places the open list.
    vi.stubGlobal(
      "ResizeObserver",
      vi.fn(() => ({ observe() {}, unobserve() {}, disconnect() {} })),
    )
  })

  afterEach(() => {
    cleanup()
    run_configs_by_task_composite_id.set({})
    vi.unstubAllGlobals()
    open_url("/run_configs/proj1/task1")
  })

  const url_state = () => Object.fromEntries(get(page).url.searchParams)
  const chart = () => ({ ...screen.getByTestId("metrics-stub").dataset })
  const axis = (name: "X Axis" | "Y Axis") =>
    screen.findByRole("listbox", { name })
  const log_scale = (name: "X Axis" | "Y Axis") =>
    screen.getByRole<HTMLInputElement>("checkbox", {
      name: `Log scale, ${name}`,
    })

  async function open_chart(query = "") {
    open_url(`/run_configs/proj1/task1${query}`)
    render(Page)
    await axis("Y Axis")
  }
  /** Opens the page again at the URL it has now. */
  async function reload() {
    cleanup()
    await open_chart(get(page).url.search)
  }
  async function pick(name: "X Axis" | "Y Axis", label: string) {
    await fireEvent.click(await axis(name))
    const options = await screen.findAllByRole("option")
    await fireEvent.mouseDown(
      options.find((option) => option.textContent?.trim().startsWith(label))!,
    )
  }

  it("is above the list", async () => {
    await open_chart()
    expect(chart()).toMatchObject({
      x: "Avg Cost",
      y: "Avg Score, Evals Tagged core",
      points: "rc_1,rc_2,rc_3",
    })
    expect(
      screen
        .getByTestId("metrics-stub")
        .compareDocumentPosition(list_heading()!) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
  })

  it("never hides the list when it can't load", async () => {
    respond[EVALS] = () => ({ error: { message: "Broken eval" } })
    render(Page)
    expect(await screen.findByText("Could not load the evals.")).toBeTruthy()
    expect(list_heading()).toBeTruthy()
    expect(screen.getByText("Config rc_1")).toBeTruthy()
  })

  it("leaves its defaults out of the URL", async () => {
    await open_chart()
    expect(mockGoto).not.toHaveBeenCalled()
  })

  it.each([
    {
      name: "X Axis",
      option: "Latency",
      axes: {
        x_axis: "usage:mean_total_llm_latency_ms",
        y_axis: "score:refunds:overall",
      },
      titles: { x: "Avg Latency", y: "Eval refunds" },
    },
    {
      name: "Y Axis",
      option: "All Evals",
      axes: ALL_EVALS_BY_COST,
      titles: { x: "Avg Cost", y: "Avg Score, All Evals" },
    },
  ] as const)(
    "keeps both axes when only the $name is picked",
    async ({ name, option, axes, titles }) => {
      respond[SPECS] = () => ({ data: [] })
      await open_chart()
      await pick(name, option)
      expect(url_state()).toEqual(axes)
      expect(mockGoto).toHaveBeenLastCalledWith(expect.any(String), {
        replaceState: true,
        noScroll: true,
        keepFocus: true,
      })
      expect(chart()).toMatchObject(titles)

      // The default Y axis is the core tag now.
      respond[SPECS] = () => ({ data: demo_specs })
      await reload()
      expect(chart()).toMatchObject(titles)
      expect(url_state()).toEqual(axes)
    },
  )

  it("keeps its scales once they're changed", async () => {
    await open_chart()
    await fireEvent.click(log_scale("X Axis"))
    await fireEvent.click(log_scale("Y Axis"))
    expect(url_state()).toEqual({ x_scale: "linear", y_scale: "log" })

    await reload()
    expect(log_scale("X Axis").checked).toBe(false)
    expect(log_scale("Y Axis").checked).toBe(true)

    await fireEvent.click(log_scale("X Axis"))
    await fireEvent.click(log_scale("Y Axis"))
    expect(get(page).url.href).toBe("http://localhost/run_configs/proj1/task1")
  })

  it("keeps the characters of a tag", async () => {
    const tag = "50%&c++#1,2?退款"
    respond[SPECS] = () => ({ data: [{ id: "spec_tone", tags: [tag] }] })
    await open_chart()
    await pick("Y Axis", `Evals Tagged ${tag}`)
    await reload()
    expect(chart().y).toBe(`Avg Score, Evals Tagged ${tag}`)
  })

  it("goes to the default for a metric that's gone", async () => {
    await open_chart("?x_axis=usage:mean_total_tokens&y_axis=tag:gone")
    expect(chart()).toMatchObject({
      x: "Avg Total Tokens",
      y: "Avg Score, Evals Tagged core",
    })
    expect(url_state()).toEqual({
      x_axis: "usage:mean_total_tokens",
      y_axis: "tag:core",
    })
  })

  it("keeps the URL's axes when it can't load", async () => {
    respond[SPECS] = () => ({ error: { message: "Broken spec" } })
    open_url("/run_configs/proj1/task1?x_axis=all_evals&y_axis=tag:core")
    render(Page)
    await screen.findByText("Could not load the evals.")
    expect(url_state()).toEqual({ x_axis: "all_evals", y_axis: "tag:core" })
  })

  it("puts its axes back in the URL when the sidebar's link takes them out", async () => {
    await open_chart()
    await pick("Y Axis", "All Evals")
    open_url("/run_configs/proj1/task1")
    await waitFor(() => expect(url_state()).toEqual(ALL_EVALS_BY_COST))
    expect(chart().y).toBe("Avg Score, All Evals")
  })

  it("starts again with the URL and the scores of another task", async () => {
    const requested_tasks = () =>
      mockGet.mock.calls
        .filter(([path]) => path === BATCH_SCORES)
        .map(([, { params }]) => params.path.task_id)
    await open_chart()
    await pick("Y Axis", "All Evals")
    expect(requested_tasks()).toEqual(["task1"])

    open_url("/run_configs/proj1/task2?x_axis=usage:mean_total_tokens")
    await waitFor(() => expect(requested_tasks()).toEqual(["task1", "task2"]))
    await axis("Y Axis")
    expect(chart()).toMatchObject({
      x: "Avg Total Tokens",
      y: "Avg Score, Evals Tagged core",
    })
    expect(url_state().y_axis).toBe("tag:core")
  })
})
