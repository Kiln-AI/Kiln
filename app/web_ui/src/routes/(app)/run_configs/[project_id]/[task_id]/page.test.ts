// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { tick } from "svelte"
import { get_task_composite_id } from "$lib/stores"
import { run_configs_by_task_composite_id } from "$lib/stores/run_configs_store"
import { make_agent_config } from "$lib/utils/lineage/__tests__/lineage_fixtures"

const { mockPage, mockGoto, mockLoadTask } = vi.hoisted(() => {
  type PageValue = { params: Record<string, string>; url: URL }
  const pageValue: PageValue = {
    params: { project_id: "proj1", task_id: "task1" },
    url: new URL("http://localhost/run_configs/proj1/task1"),
  }
  return {
    mockPage: {
      subscribe(fn: (v: PageValue) => void) {
        fn(pageValue)
        return () => {}
      },
    },
    mockGoto: vi.fn(),
    mockLoadTask: vi.fn(),
  }
})

vi.mock("$app/stores", () => ({ page: mockPage }))
vi.mock("$app/navigation", () => ({ goto: mockGoto }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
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
  load_task_run_configs: vi.fn().mockResolvedValue(undefined),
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
    run_configs_by_task_composite_id.set({
      [get_task_composite_id("proj1", "task1")]: [
        make_agent_config({ id: "rc_1", name: "Gusty Forest" }),
      ],
    })
  })

  afterEach(() => {
    cleanup()
    run_configs_by_task_composite_id.set({})
  })

  it("links to the page from the end of the list's subtitle", async () => {
    await render_page()

    const link = screen.getByRole("link", { name: "See experiment evolution." })
    expect(link.getAttribute("href")).toBe(LINEAGE_PATH)
    expect(link.parentElement?.textContent?.trim()).toMatch(
      /^Compare run configs to find the best one\.\s*See experiment evolution\.$/,
    )
  })

  it("keeps the subtitle link in select mode", async () => {
    await render_page()

    await fireEvent.click(screen.getByRole("button", { name: "Compare" }))
    expect(
      screen.getByRole("link", { name: "See experiment evolution." }),
    ).toBeTruthy()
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
  const RUN_CONFIG_IDS = [
    "rc_1",
    "rc_2",
    "rc_3",
    "rc_4",
    "rc_5",
    "rc_6",
    "rc_7",
  ]

  beforeEach(() => {
    mockGoto.mockReset()
    mockLoadTask.mockReset()
    mockLoadTask.mockResolvedValue({ id: "task1", name: "Support Bot" })
    run_configs_by_task_composite_id.set({
      [get_task_composite_id("proj1", "task1")]: RUN_CONFIG_IDS.map((id) =>
        make_agent_config({ id, name: `Config ${id}` }),
      ),
    })
  })

  afterEach(() => {
    cleanup()
    run_configs_by_task_composite_id.set({})
  })

  const button = (name: string) =>
    screen.getByRole<HTMLButtonElement>("button", { name })
  const click_row = (id: string) =>
    fireEvent.click(screen.getByText(`Config ${id}`))
  const dialog_shown = () =>
    screen.getByTestId("create-new-run-config-dialog-stub").dataset.shown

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

  it("compares the selected run configs, 6 at most", async () => {
    await render_page()
    await fireEvent.click(button("Compare"))
    for (const id of RUN_CONFIG_IDS) {
      await click_row(id)
    }
    expect(screen.getByText(/6 selected/).textContent).toContain("(max)")

    await fireEvent.click(button("Compare"))
    const url = new URL(mockGoto.mock.calls[0][0], "http://localhost")
    expect(url.pathname).toBe("/specs/proj1/task1/compare")
    expect(Object.fromEntries(url.searchParams)).toEqual({
      from: "run_configs",
      columns: "6",
      models: RUN_CONFIG_IDS.slice(0, 6).join(","),
    })
  })
})
