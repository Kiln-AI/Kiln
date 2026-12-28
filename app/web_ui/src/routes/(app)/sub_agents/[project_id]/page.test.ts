// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { readable } from "svelte/store"
import type { KilnTaskToolDescription } from "$lib/types"

const { mock_get, mock_goto } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  mock_goto: vi.fn(),
}))

// The page loads its data from onMount.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/stores", () => ({
  page: readable({
    params: { project_id: "proj1" },
    url: new URL("http://localhost/sub_agents/proj1"),
  }),
}))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/stores", () => ({
  ui_state: readable({ current_task_id: "task1" }),
}))
vi.mock("$lib/api_client", () => ({ client: { GET: mock_get } }))

const Page = (await import("./+page.svelte")).default

function sub_agent(
  tool_server_id: string,
  overrides: Partial<KilnTaskToolDescription> = {},
): KilnTaskToolDescription {
  return {
    tool_server_id,
    tool_name: "refund_checker",
    tool_description: "Checks if an order can be refunded.",
    task_id: "task2",
    task_name: "Refund Check",
    task_description: null,
    is_archived: false,
    created_at: "2026-12-01T10:00:00Z",
    ...overrides,
  }
}

describe("Sub-Agents +page.svelte", () => {
  afterEach(() => {
    cleanup()
    mock_get.mockReset()
    mock_goto.mockReset()
  })

  it("lists the sub-agents, newest first, and opens the page of one", async () => {
    mock_get.mockResolvedValue({
      data: [
        sub_agent("older", { created_at: "2026-11-01T10:00:00Z" }),
        sub_agent("newer", { is_archived: true }),
      ],
    })
    render(Page)

    const table = await screen.findByRole("table")
    const headers = [...table.querySelectorAll("th")].map((th) =>
      th.textContent?.trim(),
    )
    expect(headers).toEqual([
      "Name",
      "Task",
      "When to Use It",
      "Created At",
      "Status",
    ])
    const [first, second] = screen.getAllByRole("button", {
      name: /refund_checker/,
    })
    expect(first.textContent).toContain("newer")
    expect(first.textContent).toContain("Archived")
    expect(second.textContent).toContain("older")
    expect(second.textContent).toContain("Ready")

    await fireEvent.click(first)
    expect(mock_goto.mock.calls).toEqual([["/sub_agents/proj1/newer"]])
  })

  it("shows the task of each sub-agent, with the full text of what may be cut off", async () => {
    mock_get.mockResolvedValue({
      data: [
        sub_agent("full", { task_name: "Order Research" }),
        sub_agent("no_description", {
          task_name: "Tone Review",
          tool_description: null,
        }),
      ],
    })
    render(Page)
    await screen.findByRole("table")

    const [first, second] = screen.getAllByRole("button", {
      name: /refund_checker/,
    })
    const cells = (row: HTMLElement) =>
      [...row.querySelectorAll("td")]
        .slice(1, 3)
        .map((td) => [
          td.textContent?.trim(),
          td.querySelector("[title]")?.getAttribute("title"),
        ])
    expect(cells(first)).toEqual([
      ["Order Research", "Order Research"],
      [
        "Checks if an order can be refunded.",
        "Checks if an order can be refunded.",
      ],
    ])
    expect(cells(second)).toEqual([
      ["Tone Review", "Tone Review"],
      ["N/A", "N/A"],
    ])
  })

  it("is one level under Run Configs, and adds a sub-agent from its header", async () => {
    mock_get.mockResolvedValue({ data: [sub_agent("one")] })
    render(Page)
    await screen.findByRole("table")

    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      "Sub-Agents",
    )
    const breadcrumbs = document.querySelectorAll(".breadcrumbs a")
    expect(
      [...breadcrumbs].map((a) => [a.textContent, a.getAttribute("href")]),
    ).toEqual([["Run Configs", "/run_configs/proj1/task1"]])

    await fireEvent.click(screen.getByRole("button", { name: "Add Sub-Agent" }))
    expect(mock_goto.mock.calls).toEqual([["/sub_agents/proj1/add"]])
  })

  it("explains sub-agents when there are none, without a button in its header", async () => {
    mock_get.mockResolvedValue({ data: [] })
    render(Page)
    expect(await screen.findByText("Split Up Complex Work")).toBeTruthy()

    expect(screen.queryAllByRole("button")).toEqual([])
    const add = screen.getByRole("link", { name: "Add Sub-Agent" })
    expect(add.getAttribute("href")).toBe("/sub_agents/proj1/add")
    expect(add.classList.contains("btn-primary")).toBe(true)
    const docs = screen.getByRole("link", { name: "Docs & Guide" })
    expect(docs.getAttribute("target")).toBe("_blank")
  })

  it("says why the list didn't load", async () => {
    mock_get.mockResolvedValue({ error: { message: "Project not found" } })
    render(Page)
    expect(await screen.findByText("Error Loading Sub-Agents")).toBeTruthy()
    expect(screen.getByText(/Project not found/)).toBeTruthy()
  })
})
