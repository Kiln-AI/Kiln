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
    expect(get(store)).toEqual({ loading: true, result: null })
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
      result: {
        baseline_id: "base",
        candidate_ids: ["a", "b"],
        rows: [comparison_row("e1")],
        error: null,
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

  it("keeps the old result while another selection loads", async () => {
    mockGet.mockResolvedValueOnce(loaded("e1"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: ["a"] })

    const respond = held_response()
    const loading = store.load({ baseline_id: "base", candidate_ids: ["b"] })
    expect(get(store).loading).toBe(true)
    expect(get(store).result?.candidate_ids).toEqual(["a"])

    respond(loaded("e2"))
    await loading
    expect(get(store).loading).toBe(false)
    expect(get(store).result?.candidate_ids).toEqual(["b"])
  })

  it("drops a response that arrives after a newer request", async () => {
    const respond_to_first = held_response()
    mockGet.mockResolvedValueOnce(loaded("newer"))
    const store = create_run_config_comparison("p", "t")
    const first = store.load({ baseline_id: "base", candidate_ids: ["a"] })
    await store.load({ baseline_id: "base", candidate_ids: ["b"] })

    respond_to_first(failed("too late"))
    await first
    expect(get(store).result).toMatchObject({
      error: null,
      rows: [{ eval_id: "newer" }],
    })
  })

  it("doesn't show another baseline's response after going back", async () => {
    mockGet.mockResolvedValueOnce(loaded("e1"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: ["a"] })

    const respond_to_other = held_response()
    const other = store.load({ baseline_id: "b", candidate_ids: ["a"] })
    mockGet.mockResolvedValueOnce(loaded("e2"))
    await store.load({ baseline_id: "base", candidate_ids: ["a"] })
    respond_to_other(loaded("other baseline"))
    await other
    expect(get(store)).toMatchObject({
      loading: false,
      result: { baseline_id: "base", rows: [{ eval_id: "e2" }] },
    })
  })

  it("drops a response that arrives after everything is unselected", async () => {
    const respond = held_response()
    const store = create_run_config_comparison("p", "t")
    const loading = store.load({ baseline_id: "base", candidate_ids: [] })
    await store.load({ baseline_id: null, candidate_ids: [] })
    respond(loaded("too late"))
    await loading
    expect(get(store)).toEqual({ loading: false, result: null })
  })

  it("reports a failure, and requests the same selection again", async () => {
    mockGet.mockResolvedValueOnce(failed("Broken file"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: ["a"] })
    expect(get(store).result).toMatchObject({
      candidate_ids: ["a"],
      rows: null,
    })
    expect(get(store).result?.error?.getMessage()).toContain("Broken file")

    const respond = held_response()
    const retry = store.load({ baseline_id: "base", candidate_ids: ["a"] })
    expect(get(store).loading).toBe(true)
    expect(get(store).result?.error).not.toBeNull()

    respond(loaded("e1"))
    await retry
    expect(mockGet.mock.calls[1]).toEqual(mockGet.mock.calls[0])
    expect(get(store).result?.error).toBeNull()
  })

  it("loads newer scores without being loading", async () => {
    mockGet.mockResolvedValueOnce(loaded("e1"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: ["a"] })

    const respond = held_response()
    const refresh = store.refresh()
    expect(get(store)).toMatchObject({
      loading: false,
      result: { rows: [{ eval_id: "e1" }] },
    })
    respond(loaded("e2"))
    await refresh
    expect(get(store).result?.rows?.[0].eval_id).toBe("e2")
  })

  describe("when a candidate is removed", () => {
    it("needs no request", async () => {
      mockGet.mockResolvedValueOnce(loaded("e1"))
      const store = create_run_config_comparison("p", "t")
      await store.load({ baseline_id: "base", candidate_ids: ["a", "b"] })
      await store.load({ baseline_id: "base", candidate_ids: ["b"] })
      expect(mockGet).toHaveBeenCalledTimes(1)
      expect(get(store)).toMatchObject({
        loading: false,
        result: { candidate_ids: ["b"], rows: [{ eval_id: "e1" }] },
      })
    })

    it("stops loading when the rest has loaded", async () => {
      mockGet.mockResolvedValueOnce(loaded("e1"))
      const store = create_run_config_comparison("p", "t")
      await store.load({ baseline_id: "base", candidate_ids: ["a"] })

      const respond = held_response()
      const adding = store.load({
        baseline_id: "base",
        candidate_ids: ["a", "b"],
      })
      await store.load({ baseline_id: "base", candidate_ids: ["a"] })
      expect(get(store).loading).toBe(false)

      respond(loaded("e2"))
      await adding
      expect(mockGet).toHaveBeenCalledTimes(2)
      expect(get(store).result).toMatchObject({
        candidate_ids: ["a"],
        rows: [{ eval_id: "e2" }],
      })
    })

    it("keeps the result when the request it was in fails", async () => {
      mockGet.mockResolvedValueOnce(loaded("e1"))
      const store = create_run_config_comparison("p", "t")
      await store.load({ baseline_id: "base", candidate_ids: ["a"] })

      const respond = held_response()
      const adding = store.load({
        baseline_id: "base",
        candidate_ids: ["a", "b"],
      })
      await store.load({ baseline_id: "base", candidate_ids: ["a"] })
      respond(failed("Broken file of b"))
      await adding
      expect(mockGet).toHaveBeenCalledTimes(2)
      expect(get(store)).toMatchObject({
        loading: false,
        result: {
          candidate_ids: ["a"],
          rows: [{ eval_id: "e1" }],
          error: null,
        },
      })
    })

    it("requests the rest when the request it was in fails", async () => {
      const respond = held_response()
      const store = create_run_config_comparison("p", "t")
      const first = store.load({
        baseline_id: "base",
        candidate_ids: ["a", "b"],
      })
      store.load({ baseline_id: "base", candidate_ids: ["a"] })

      const respond_to_rest = held_response()
      respond(failed("Broken file of b"))
      await vi.waitFor(() => expect(mockGet).toHaveBeenCalledTimes(2))
      expect(get(store)).toEqual({ loading: true, result: null })
      expect(mockGet.mock.calls[1][1].params.query.run_config_ids).toEqual([
        "base",
        "a",
      ])

      respond_to_rest(failed("Broken file of a"))
      await first
      expect(mockGet).toHaveBeenCalledTimes(2)
      expect(get(store).loading).toBe(false)
      expect(get(store).result?.error?.getMessage()).toContain(
        "Broken file of a",
      )
    })

    it("keeps waiting for the request that has the rest", async () => {
      const respond = held_response()
      const store = create_run_config_comparison("p", "t")
      const first = store.load({
        baseline_id: "base",
        candidate_ids: ["a", "b"],
      })
      store.load({ baseline_id: "base", candidate_ids: ["b"] })
      expect(get(store).loading).toBe(true)

      respond(loaded("e1"))
      await first
      expect(mockGet).toHaveBeenCalledTimes(1)
      expect(get(store)).toMatchObject({
        loading: false,
        result: { candidate_ids: ["b"] },
      })
    })
  })

  it("empties without a request when nothing is selected", async () => {
    mockGet.mockResolvedValueOnce(loaded("e1"))
    const store = create_run_config_comparison("p", "t")
    await store.load({ baseline_id: "base", candidate_ids: [] })
    await store.load({ baseline_id: null, candidate_ids: [] })
    await store.refresh()
    expect(mockGet).toHaveBeenCalledTimes(1)
    expect(get(store)).toEqual({ loading: false, result: null })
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
    expect(get(store).result?.rows?.map((row) => row.score_name)).toEqual([
      "Is polite",
      "Overall",
      "Overall",
    ])
  })
})
