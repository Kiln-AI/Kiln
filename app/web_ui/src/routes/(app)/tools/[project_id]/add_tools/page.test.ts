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

const { mock_post, mock_goto, mock_uncache, mock_show_error } = vi.hoisted(
  () => ({
    mock_post: vi.fn(),
    mock_goto: vi.fn(),
    mock_uncache: vi.fn(),
    mock_show_error: vi.fn(),
  }),
)

vi.mock("$app/stores", () => ({
  page: readable({
    params: { project_id: "proj1" },
    url: new URL("http://localhost/tools/proj1/add_tools"),
  }),
}))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/stores", () => ({
  ui_state: readable({ current_task_id: "task1" }),
  uncache_available_tools: mock_uncache,
}))
vi.mock("$lib/stores/alert_dialog_store", () => ({
  show_error_alert: mock_show_error,
}))
vi.mock("$lib/api_client", () => ({ client: { POST: mock_post } }))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))

const Page = (await import("./+page.svelte")).default

const section = (heading: string) =>
  within(
    screen
      .getByRole("heading", { level: 2, name: heading })
      .closest("section")!,
  )
const names = (heading: string) =>
  section(heading)
    .getAllByRole("button")
    .map((button) => button.querySelector(".font-medium")?.textContent)
const click = (name: RegExp) =>
  fireEvent.click(screen.getByRole("button", { name }))

describe("Add Tools +page.svelte", () => {
  beforeEach(() => {
    render(Page)
  })

  afterEach(() => {
    cleanup()
    vi.resetAllMocks()
  })

  it("shows every choice once", () => {
    expect(names("Kiln Tools")).toEqual([
      "Search Tool (RAG)",
      "Code Tool",
      "Kiln Task as Sub-Agent",
    ])
    expect(names("Connect a Server")).toEqual([
      "Remote MCP Server",
      "Local MCP Server",
      "OpenEnv Server",
    ])
    expect(names("Example Tools")).toEqual([
      "Linux Sandbox",
      "Web Search & Scrape",
      "Run Python Code",
      "Memory",
      "Math Tools Demo",
    ])
    expect(screen.getAllByRole("button")).toHaveLength(11)
  })

  it.each([
    [/^Search Tool \(RAG\)/, "/docs/rag_configs/proj1/add_search_tool"],
    [/^Code Tool/, "/tools/proj1/add_tools/code_tool"],
    [/^Kiln Task as Sub-Agent/, "/sub_agents/proj1/add"],
    [/^Remote MCP Server/, "/tools/proj1/add_tools/remote_mcp"],
    [/^Local MCP Server/, "/tools/proj1/add_tools/local_mcp"],
    [/^OpenEnv Server/, "/tools/proj1/add_tools/openenv"],
  ])("%s opens %s", async (name, href) => {
    await click(name)
    expect(mock_goto.mock.calls).toEqual([[href]])
  })

  it("opens Local MCP with the setup of an example filled in", async () => {
    await click(/^Web Search & Scrape by Firecrawl/)
    expect(mock_goto.mock.calls).toEqual([
      [
        "/tools/proj1/add_tools/local_mcp",
        {
          state: {
            name: "Web Search & Scrape by Firecrawl",
            description: "Search the web and scrape websites into text.",
            command: "npx",
            args: ["-y", "firecrawl-mcp"],
            env_vars: [
              {
                key: "FIRECRAWL_API_KEY",
                value: "",
                placeholder: "Your Firecrawl API Key",
                is_secret: true,
              },
            ],
            installation_instruction: expect.stringContaining("Node.js"),
          },
        },
      ],
    ])
  })

  it.each([
    [
      "Linux Sandbox by Kiln",
      "Run Linux commands in a sandbox.",
      "Give your agents the ability to run Linux commands in a sandboxed environment.",
    ],
    [
      "Memory by Anthropic",
      "Save facts and recall them later.",
      "Save and retrieve information to a local knowledge graph.",
    ],
  ])(
    "shortens the description of %s in the list, and not in the server's setup",
    async (name, in_list, description) => {
      await click(new RegExp(`^${name} ${in_list}$`))
      expect(mock_goto.mock.calls[0][1].state).toMatchObject({
        name,
        description,
      })
    },
  )

  it("turns the demo tools on in one click, and opens Tools", async () => {
    mock_post.mockResolvedValue({})
    await click(/^Math Tools Demo/)
    await vi.waitFor(() =>
      expect(mock_goto.mock.calls).toEqual([["/tools/proj1"]]),
    )
    expect(mock_post.mock.calls).toEqual([
      ["/api/demo_tools", { params: { query: { enable_demo_tools: true } } }],
    ])
    expect(mock_uncache.mock.calls).toEqual([["proj1"]])
  })

  it("says so when the demo tools can't be turned on", async () => {
    const error = { message: "Settings are read-only" }
    mock_post.mockResolvedValue({ error })
    vi.spyOn(console, "error").mockImplementation(() => {})
    await click(/^Math Tools Demo/)
    await vi.waitFor(() =>
      expect(mock_show_error.mock.calls).toEqual([
        ["Failed to Enable Demo Tools", error],
      ]),
    )
    expect(mock_goto).not.toHaveBeenCalled()
  })
})
