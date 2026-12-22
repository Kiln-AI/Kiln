import { get } from "svelte/store"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { comparison_row } from "$lib/utils/compare/__tests__/comparison_fixtures"

const { mockGet } = vi.hoisted(() => ({ mockGet: vi.fn() }))
vi.mock("$lib/api_client", () => ({ client: { GET: mockGet } }))

const { create_run_config_comparison } = await import("./run_config_comparison")

const loaded = (eval_id: string) => ({
  data: { baseline_run_config_id: "base", rows: [comparison_row(eval_id)] },
})
const failed = (message: string) => ({ error: { message } })

/** A response the test sends when it's ready. */
function held_response() {
  let respond: (response: unknown) => void = () => {}
  mockGet.mockReturnValueOnce(new Promise((resolve) => (respond = resolve)))
  return (response: unknown) => respond(response)
}

describe("create_run_config_comparison", () => {
  beforeEach(() => {
    mockGet.mockReset()
  })

  it("requests the baseline first and keeps what it asked for", async () => {
    mockGet.mockResolvedValueOnce(loaded("e1"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: ["a", "b"] })

    expect(mockGet.mock.calls[0][1].params).toEqual({
      path: { project_id: "p", task_id: "t" },
      query: {
        run_config_ids: ["base", "a", "b"],
        baseline_run_config_id: "base",
      },
    })
    expect(get(store)).toEqual({
      loading: false,
      error: null,
      comparison: {
        baseline_id: "base",
        candidate_ids: ["a", "b"],
        rows: [comparison_row("e1")],
      },
    })
  })

  it("names no baseline when there isn't one", async () => {
    mockGet.mockResolvedValueOnce(loaded("e1"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: null, candidate_ids: ["a"] })
    expect(mockGet.mock.calls[0][1].params.query).toEqual({
      run_config_ids: ["a"],
    })
  })

  it("shows the old comparison while the next one loads", async () => {
    mockGet.mockResolvedValueOnce(loaded("e1"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: ["a"] })

    const respond = held_response()
    const loading = store.load({ baseline_id: "base", candidate_ids: ["b"] })
    expect(get(store).loading).toBe(true)
    expect(get(store).comparison?.candidate_ids).toEqual(["a"])

    respond(loaded("e2"))
    await loading
    expect(get(store).loading).toBe(false)
    expect(get(store).comparison?.candidate_ids).toEqual(["b"])
  })

  it("drops a response that arrives after a newer request", async () => {
    const respond_to_first = held_response()
    mockGet.mockResolvedValueOnce(loaded("newer"))
    const store = create_run_config_comparison("p", "t")
    const first = store.load({ baseline_id: "base", candidate_ids: ["a"] })
    await store.load({ baseline_id: "base", candidate_ids: ["b"] })

    respond_to_first(failed("too late"))
    await first
    expect(get(store).error).toBeNull()
    expect(get(store).comparison?.rows[0].eval_id).toBe("newer")
  })

  it("reports a failure, and recovers with a reload of the same selection", async () => {
    mockGet.mockResolvedValueOnce(failed("Broken file"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: ["a"] })
    expect(get(store).comparison).toBeNull()
    expect(get(store).error?.getMessage()).toContain("Broken file")

    mockGet.mockResolvedValueOnce(loaded("e1"))
    await store.reload()
    expect(mockGet.mock.calls[1]).toEqual(mockGet.mock.calls[0])
    expect(get(store).error).toBeNull()
    expect(get(store).comparison?.candidate_ids).toEqual(["a"])
  })

  it("drops the error for a new selection, and keeps it during a reload", async () => {
    mockGet.mockResolvedValueOnce(failed("Broken file"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: ["a"] })

    held_response()
    store.reload()
    expect(get(store)).toMatchObject({ loading: true })
    expect(get(store).error).not.toBeNull()

    held_response()
    store.load({ baseline_id: "base", candidate_ids: ["b"] })
    expect(get(store)).toEqual({ loading: true, error: null, comparison: null })
  })

  it("empties without a request when nothing is selected", async () => {
    mockGet.mockResolvedValueOnce(loaded("e1"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: [] })
    await store.load({ baseline_id: null, candidate_ids: [] })
    expect(mockGet).toHaveBeenCalledTimes(1)
    expect(get(store).comparison).toBeNull()
  })

  it("renames one score", async () => {
    mockGet.mockResolvedValueOnce({
      data: {
        rows: [
          comparison_row("e1"),
          comparison_row("e1", { score_key: "tone" }),
          comparison_row("e2"),
        ],
      },
    })
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: [] })
    store.rename_score("e1", "overall", "Is polite")
    expect(get(store).comparison?.rows.map((r) => r.score_name)).toEqual([
      "Is polite",
      "Overall",
      "Overall",
    ])
  })
})
