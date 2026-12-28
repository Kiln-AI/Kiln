// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { readable } from "svelte/store"

const { mock_get, mock_goto, mock_patch } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  mock_goto: vi.fn(),
  mock_patch: vi.fn(),
}))

// The page loads its data from onMount.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/stores", () => ({
  page: readable({
    params: { project_id: "proj1", tool_server_id: "ts_1" },
    url: new URL("http://localhost/sub_agents/proj1/ts_1"),
  }),
}))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/api_client", () => ({
  client: { GET: mock_get, PATCH: mock_patch },
}))
vi.mock("$lib/stores", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores")>()),
  ui_state: readable({ current_task_id: "task1" }),
  load_available_models: vi.fn().mockResolvedValue(undefined),
  load_model_info: vi.fn().mockResolvedValue(undefined),
  load_available_tools: vi.fn().mockResolvedValue(undefined),
}))
vi.mock("$lib/stores/prompts_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/prompts_store")>()),
  load_task_prompts: vi.fn().mockResolvedValue(undefined),
}))
vi.mock("$lib/stores/run_configs_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/run_configs_store")>()),
  load_task_run_configs: vi.fn().mockResolvedValue(undefined),
}))

const Page = (await import("./+page.svelte")).default

const properties = {
  name: "refund_checker",
  description: "Checks refunds & says why.",
  task_id: "task2",
  run_config_id: "rc_1",
  is_archived: false,
}

function respond_with(tool_server: object) {
  mock_get.mockImplementation(async (path: string) => {
    if (path === "/api/projects/{project_id}/tool_servers/{tool_server_id}") {
      return tool_server
    }
    if (path === "/api/projects/{project_id}/tasks/{task_id}") {
      return { data: { id: "task2", name: "Refund Check" } }
    }
    return { data: [] }
  })
}

const respond_with_properties = (changed: Partial<typeof properties> = {}) =>
  respond_with({
    data: {
      id: "ts_1",
      type: "kiln_task",
      name: properties.name,
      description: properties.description,
      created_at: null,
      created_by: null,
      properties: { ...properties, ...changed },
      available_tools: [],
      missing_secrets: [],
    },
  })

describe("Sub-Agent detail +page.svelte", () => {
  beforeEach(() => respond_with_properties())

  afterEach(() => {
    cleanup()
    mock_get.mockReset()
    mock_goto.mockReset()
    mock_patch.mockReset()
  })

  it("is under Run Configs and Sub-Agents", async () => {
    render(Page)
    expect(await screen.findByText("Refund Check")).toBeTruthy()
    const title = screen.getByRole("heading", { level: 1 })
    expect(title.textContent).toBe("Sub-Agent")
    expect(title.nextElementSibling?.textContent).toBe("refund_checker")
    const breadcrumbs = document.querySelectorAll(".breadcrumbs a")
    expect(
      [...breadcrumbs].map((a) => [a.textContent, a.getAttribute("href")]),
    ).toEqual([
      ["Run Configs", "/run_configs/proj1/task1"],
      ["Sub-Agents", "/sub_agents/proj1"],
    ])
  })

  it("clones into the add page, with its form filled in", async () => {
    render(Page)
    await screen.findByText("Refund Check")
    await fireEvent.click(screen.getByRole("button", { name: "Clone" }))

    const url = new URL(mock_goto.mock.calls[0][0], "http://localhost")
    expect(url.pathname).toBe("/sub_agents/proj1/add")
    expect(Object.fromEntries(url.searchParams)).toEqual({
      name: "refund_checker",
      description: "Checks refunds & says why.",
      task_id: "task2",
      run_config_id: "rc_1",
    })
  })

  it("says that an archived one can be unarchived", async () => {
    respond_with_properties({ is_archived: true })
    render(Page)
    expect(
      await screen.findByText(
        "This sub-agent is archived. Unarchive it to use it again.",
      ),
    ).toBeTruthy()
    expect(screen.getByRole("button", { name: "Unarchive" })).toBeTruthy()
  })

  it("goes back to the list when it didn't load", async () => {
    respond_with({ error: { message: "No such tool server" } })
    render(Page)
    expect(await screen.findByText("Error Loading Sub-Agent")).toBeTruthy()
    await fireEvent.click(
      screen.getByRole("button", { name: "Back to Sub-Agents" }),
    )
    expect(mock_goto.mock.calls).toEqual([["/sub_agents/proj1"]])
  })
})
