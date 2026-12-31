// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/svelte"
import { readable, writable } from "svelte/store"

const { mock_get, mock_post } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  mock_post: vi.fn(),
}))

const page_params = (document_id: string) => ({
  params: { project_id: "proj1", document_id },
  url: new URL(`http://localhost/docs/library/proj1/${document_id}`),
})
const page_store = writable(page_params("doc_1"))

vi.mock("$app/stores", () => ({
  page: {
    subscribe: (...args: Parameters<typeof page_store.subscribe>) =>
      page_store.subscribe(...args),
  },
}))
vi.mock("$app/navigation", () => ({ goto: vi.fn(), beforeNavigate: vi.fn() }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/stores", () => ({
  ui_state: readable({ current_task_id: "task1" }),
}))
vi.mock("$lib/stores/rag_progress_store", () => ({
  ragProgressStore: { run_all_rag_configs: vi.fn() },
}))
vi.mock("$lib/ui/tag_picker.svelte", async () => ({
  default: (
    await import(
      "../../../../specs/[project_id]/[task_id]/spec_builder/__tests__/empty_stub.svelte"
    )
  ).default,
}))
vi.mock("$lib/api_client", () => ({
  base_url: "http://localhost",
  client: { GET: mock_get, POST: mock_post },
}))

const Page = (await import("./+page.svelte")).default

const OPEN_FOLDER_PATH =
  "/api/projects/{project_id}/documents/{document_id}/open_enclosing_folder"

const document_named = (id: string) => ({
  id,
  friendly_name: `Refund Policy ${id}`,
  original_file: { size: 10, mime_type: "text/plain" },
  kind: "document",
  created_at: "2026-01-01T00:00:00Z",
  tags: [],
})

beforeEach(() => {
  page_store.set(page_params("doc_1"))
  mock_get.mockImplementation(
    async (
      path: string,
      { params }: { params: { path: { document_id: string } } },
    ) => ({
      data: path.endsWith("/extractions")
        ? []
        : document_named(params.path.document_id),
    }),
  )
})

afterEach(() => {
  cleanup()
  mock_get.mockReset()
  mock_post.mockReset()
})

async function open_folder() {
  const loaded = await screen.findByText(
    "No extractions found for this document.",
  )
  expect(loaded).toBeTruthy()
  // The folder button has only an icon.
  const icon = document.querySelector('img[src="/images/folder.svg"]')
  await fireEvent.click(icon?.closest("button") as HTMLElement)
}

const error_text = () => screen.queryByText(/No file manager/)

describe("opening the folder of a document", () => {
  it("asks the server to open it, and says nothing when it did", async () => {
    mock_post.mockResolvedValue({})
    render(Page)
    await open_folder()
    await waitFor(() => expect(mock_post).toHaveBeenCalledOnce())
    expect(mock_post.mock.calls[0]).toEqual([
      OPEN_FOLDER_PATH,
      { params: { path: { project_id: "proj1", document_id: "doc_1" } } },
    ])
    expect(await screen.findByText("Document Extractions")).toBeTruthy()
    expect(screen.queryByText(/error/i)).toBeNull()
  })

  const error = { message: "No file manager" }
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
    "says why on the page when $failure, until it works",
    async ({ fail_once }) => {
      fail_once()
      render(Page)
      await open_folder()
      await waitFor(() => expect(error_text()).toBeTruthy())
      expect(screen.getByText("Document Extractions")).toBeTruthy()

      mock_post.mockResolvedValue({})
      await open_folder()
      await waitFor(() => expect(mock_post).toHaveBeenCalledTimes(2))
      expect(await screen.findByText("Document Extractions")).toBeTruthy()
      expect(error_text()).toBeNull()
    },
  )

  it("doesn't carry the error over to another document", async () => {
    mock_post.mockResolvedValueOnce({ error })
    render(Page)
    await open_folder()
    await waitFor(() => expect(error_text()).toBeTruthy())

    page_store.set(page_params("doc_2"))
    await waitFor(() =>
      expect(screen.getAllByText("Refund Policy doc_2")).toBeTruthy(),
    )
    expect(error_text()).toBeNull()
  })
})
