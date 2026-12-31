// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/svelte"
import { readable } from "svelte/store"

const { mock_get, mock_post, mock_show_error, mock_uncache } = vi.hoisted(
  () => ({
    mock_get: vi.fn(),
    mock_post: vi.fn(),
    mock_show_error: vi.fn(),
    mock_uncache: vi.fn(),
  }),
)

// The page loads its data from onMount.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/stores", () => ({
  page: readable({
    params: { project_id: "proj1" },
    url: new URL("http://localhost/tools/proj1"),
  }),
}))
vi.mock("$app/navigation", () => ({ goto: vi.fn() }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/stores", () => ({
  ui_state: readable({ current_task_id: "task1" }),
  uncache_available_tools: mock_uncache,
}))
vi.mock("$lib/stores/alert_dialog_store", () => ({
  show_error_alert: mock_show_error,
}))
vi.mock("$lib/api_client", () => ({
  client: { GET: mock_get, POST: mock_post },
}))

const Page = (await import("./+page.svelte")).default

const DEMO_TOOLS = "Math Tools Demo"
const SERVER = {
  id: "ts_1",
  name: "Ticket Server",
  type: "remote_mcp",
  description: null,
  missing_secrets: [],
  is_archived: false,
}

function respond_with({ demo_tools = false, servers = [] as object[] }) {
  mock_get.mockImplementation(async (path: string) => {
    if (path === "/api/demo_tools") return { data: demo_tools }
    if (path.endsWith("/available_tool_servers")) return { data: servers }
    return { data: [] }
  })
}

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {})
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  mock_get.mockReset()
  mock_post.mockReset()
  mock_show_error.mockReset()
  mock_uncache.mockReset()
})

describe("Tools +page.svelte", () => {
  it("says None for a server without a description", async () => {
    respond_with({ servers: [SERVER] })
    render(Page)
    const row = await screen.findByRole("button", { name: /Ticket Server/ })
    expect(
      within(row)
        .getAllByRole("cell")
        .map((cell) => cell.textContent?.trim()),
    ).toEqual(["Ticket Server", "Remote MCP", "None", "Ready"])
  })

  it("says what tools are for when there are none, with one button", async () => {
    respond_with({})
    render(Page)
    const add_tools = await screen.findByRole("link", { name: "Add Tools" })
    expect(add_tools.getAttribute("href")).toBe("/tools/proj1/add_tools")
    expect(screen.queryAllByRole("button")).toEqual([])
    expect(
      screen.getByText(
        "Tools let your agent search, run code, and use other services.",
      ),
    ).toBeTruthy()
    expect(
      screen.getByText(
        "Add a search tool, a code tool, a sub-agent, or an MCP server.",
      ),
    ).toBeTruthy()
  })
})

describe("Disable, for the demo tools", () => {
  const row = () => screen.queryByRole("row", { name: new RegExp(DEMO_TOOLS) })
  const disable = () =>
    fireEvent.click(screen.getByRole("button", { name: "Disable" }))

  beforeEach(async () => {
    respond_with({ demo_tools: true, servers: [SERVER] })
    render(Page)
    await vi.waitFor(() => expect(row()).toBeTruthy())
  })

  it("keeps the row until the server has turned them off", async () => {
    let answer = (_: object) => {}
    mock_post.mockReturnValue(new Promise((resolve) => (answer = resolve)))
    await disable()
    expect(mock_post.mock.calls).toEqual([
      ["/api/demo_tools", { params: { query: { enable_demo_tools: false } } }],
    ])
    expect(row()).toBeTruthy()
    expect(mock_uncache).not.toHaveBeenCalled()

    answer({})
    await vi.waitFor(() => expect(row()).toBeNull())
    expect(screen.getByRole("button", { name: /Ticket Server/ })).toBeTruthy()
    expect(mock_uncache.mock.calls).toEqual([["proj1"]])
    expect(mock_show_error).not.toHaveBeenCalled()
  })

  const error = { message: "Settings are read-only" }
  it.each([
    {
      failure: "the server refuses",
      fail_once: () => mock_post.mockResolvedValueOnce({ error }),
    },
    {
      failure: "the server can't be reached",
      fail_once: () => mock_post.mockRejectedValueOnce(error),
    },
  ])(
    "says so and keeps the row when $failure, and can try again",
    async ({ fail_once }) => {
      fail_once()
      await disable()
      await vi.waitFor(() =>
        expect(mock_show_error.mock.calls).toEqual([
          ["Failed to Disable Demo Tools", error],
        ]),
      )
      expect(row()).toBeTruthy()
      expect(mock_uncache).not.toHaveBeenCalled()

      mock_post.mockResolvedValue({})
      await disable()
      await vi.waitFor(() => expect(row()).toBeNull())
      expect(mock_show_error).toHaveBeenCalledOnce()
    },
  )
})
