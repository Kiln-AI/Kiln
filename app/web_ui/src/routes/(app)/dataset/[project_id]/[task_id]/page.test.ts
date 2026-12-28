// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, cleanup, fireEvent } from "@testing-library/svelte"
import * as svelte from "svelte"
import { get, writable } from "svelte/store"
import type { RunSummary } from "$lib/types"
import { tag_store_by_task_id } from "$lib/stores/tag_store"

const { mockPage, mockClientGET, mockGoto } = vi.hoisted(() => {
  type PageValue = { params: Record<string, string>; url: URL }
  const page_for_task = (task_id: string): PageValue => ({
    params: { project_id: "proj1", task_id },
    url: new URL(`http://localhost/dataset/proj1/${task_id}`),
  })
  let pageValue = page_for_task("task1")
  const subscribers = new Set<(v: PageValue) => void>()
  const mockPage = {
    subscribe(fn: (v: PageValue) => void) {
      subscribers.add(fn)
      fn(pageValue)
      return () => subscribers.delete(fn)
    },
    show_task(task_id: string) {
      pageValue = page_for_task(task_id)
      subscribers.forEach((fn) => fn(pageValue))
    },
  }
  return { mockPage, mockClientGET: vi.fn(), mockGoto: vi.fn() }
})

vi.mock("$app/stores", () => ({ page: mockPage }))
vi.mock("$app/navigation", () => ({ goto: mockGoto, replaceState: vi.fn() }))
vi.mock("$lib/api_client", () => ({ client: { GET: mockClientGET } }))
vi.mock("$lib/stores", () => ({
  model_info: writable(null),
  load_model_info: vi.fn(),
  model_name: (id: string) => id,
}))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))

const Page = (await import("./+page.svelte")).default

const SUMMARIES_PATH =
  "/api/projects/{project_id}/tasks/{task_id}/runs_summaries"
const TAGS_PATH = "/api/projects/{project_id}/tasks/{task_id}/tags"

type SummariesResponse =
  | { data: RunSummary[]; error: null }
  | { data: null; error: { message: string } }

const run_summary: RunSummary = {
  id: "run1",
  created_at: "2024-01-01T00:00:00Z",
  input_preview: "input",
  output_preview: "output",
  tags: ["golden"],
}

async function settle() {
  await svelte.tick()
  await new Promise((r) => setTimeout(r, 0))
  await svelte.tick()
}

function requested_paths(): string[] {
  return mockClientGET.mock.calls.map(([path]) => path as string)
}

describe("dataset +page.svelte", () => {
  let resolve_summaries: (response: SummariesResponse) => void = () => {}

  beforeEach(() => {
    // Under vitest, "svelte" resolves to its SSR build, where onMount never runs.
    // The tag picker loads the tag counts from onMount, so run each callback just
    // after its component is created.
    vi.spyOn(svelte, "onMount").mockImplementation((fn) => {
      queueMicrotask(() => void fn())
    })
    mockPage.show_task("task1")
    mockGoto.mockReset()
    mockClientGET.mockReset()
    mockClientGET.mockImplementation((path: string) => {
      if (path === SUMMARIES_PATH) {
        return new Promise<SummariesResponse>((resolve) => {
          resolve_summaries = resolve
        })
      }
      if (path === TAGS_PATH) {
        return Promise.resolve({ data: { golden: 1 }, error: null })
      }
      return Promise.resolve({ data: null, error: null })
    })
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    tag_store_by_task_id.set({})
  })

  it("requests the tag counts only after the run summaries arrive", async () => {
    render(Page)
    await settle()

    expect(requested_paths()).toEqual([SUMMARIES_PATH])

    resolve_summaries({ data: [run_summary], error: null })
    await settle()

    expect(requested_paths()).toEqual([SUMMARIES_PATH, TAGS_PATH])
    expect(mockClientGET.mock.calls[1][1]).toEqual({
      params: { path: { project_id: "proj1", task_id: "task1" } },
    })
    expect(get(tag_store_by_task_id)["task1"]).toEqual({ golden: 1 })
  })

  it("requests the new task's tag counts only after its run summaries arrive", async () => {
    render(Page)
    await settle()
    resolve_summaries({ data: [run_summary], error: null })
    await settle()

    mockPage.show_task("task2")
    await settle()

    expect(requested_paths()).toEqual([
      SUMMARIES_PATH,
      TAGS_PATH,
      SUMMARIES_PATH,
    ])

    resolve_summaries({ data: [run_summary], error: null })
    await settle()

    expect(requested_paths()).toEqual([
      SUMMARIES_PATH,
      TAGS_PATH,
      SUMMARIES_PATH,
      TAGS_PATH,
    ])
    expect(mockClientGET.mock.calls[3][1]).toEqual({
      params: { path: { project_id: "proj1", task_id: "task2" } },
    })
  })

  it("never requests the tag counts when the run summaries fail", async () => {
    render(Page)
    await settle()

    resolve_summaries({ data: null, error: { message: "Task not found" } })
    await settle()

    expect(requested_paths()).toEqual([SUMMARIES_PATH])
  })

  it("opens Synthetic Data and Add Data from the header", async () => {
    const { getAllByRole } = render(Page)
    await settle()
    resolve_summaries({ data: [run_summary], error: null })
    await settle()

    const [synthetic_data, add_data] = getAllByRole("button")
    expect(synthetic_data.textContent?.trim()).toBe("Generate Synthetic Data")
    expect(add_data.textContent?.trim()).toBe("Add Data")

    await fireEvent.click(synthetic_data)
    expect(mockGoto).toHaveBeenLastCalledWith("/generate/proj1/task1")
    await fireEvent.click(add_data)
    expect(mockGoto).toHaveBeenLastCalledWith("/dataset/proj1/task1/add_data")
  })

  it("leaves both to the empty state when there's no data", async () => {
    const { getByRole, queryByRole } = render(Page)
    await settle()
    expect(queryByRole("button")).toBeNull()

    resolve_summaries({ data: [], error: null })
    await settle()

    expect(queryByRole("button")).toBeNull()
    const href_of = (name: string) =>
      getByRole("link", { name }).getAttribute("href")
    expect(href_of("Generate Synthetic Data")).toBe("/generate/proj1/task1")
    expect(href_of("Manually Add Data")).toBe("/dataset/proj1/task1/add_data")
  })

  it("still opens Synthetic Data when the run summaries fail", async () => {
    const { getByRole } = render(Page)
    await settle()
    resolve_summaries({ data: null, error: { message: "Broken file" } })
    await settle()

    await fireEvent.click(
      getByRole("button", { name: "Generate Synthetic Data" }),
    )
    expect(mockGoto).toHaveBeenLastCalledWith("/generate/proj1/task1")
  })
})
