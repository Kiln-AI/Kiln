import { get } from "svelte/store"
import { beforeEach, describe, expect, it, vi } from "vitest"

const { mock_get } = vi.hoisted(() => ({ mock_get: vi.fn() }))
vi.mock("$lib/api_client", () => ({ client: { GET: mock_get } }))

const { create_task_evals } = await import("./task_evals")

const EVALS = "/api/projects/{project_id}/tasks/{task_id}/evals"
const SPECS = "/api/projects/{project_id}/tasks/{task_id}/specs"
const evals = [{ id: "e1" }]
const specs = [{ id: "s1", tags: ["core"] }]

let respond: Record<string, () => unknown>

beforeEach(() => {
  respond = {
    [EVALS]: () => ({ data: { evals } }),
    [SPECS]: () => ({ data: specs }),
  }
  mock_get.mockReset()
  mock_get.mockImplementation(async (path: string) => respond[path]())
})

describe("create_task_evals", () => {
  it("loads each of them without waiting for the other", async () => {
    respond[SPECS] = () => new Promise(() => {})
    const store = create_task_evals("p", "t")
    store.load_specs()
    await store.load_evals()
    expect(get(store.evals)).toMatchObject({ data: evals, error: null })
    expect(get(store.specs)).toMatchObject({ data: null, loading: true })
    expect(mock_get.mock.calls[0][1]).toMatchObject({
      params: { path: { project_id: "p", task_id: "t" } },
    })
  })

  it("has the server's message on an error, and loads again after it", async () => {
    respond[SPECS] = () => ({ error: { message: "Broken spec" } })
    const store = create_task_evals("p", "t")
    await store.load_specs()
    expect(get(store.specs)).toMatchObject({ data: null, error: "Broken spec" })

    respond[SPECS] = () => ({ data: specs })
    await store.load_specs()
    expect(get(store.specs)).toMatchObject({ data: specs, error: null })
  })

  it("requests nothing that's loaded", async () => {
    const store = create_task_evals("p", "t")
    await store.load_evals()
    await store.load_evals()
    expect(mock_get).toHaveBeenCalledTimes(1)
  })
})
