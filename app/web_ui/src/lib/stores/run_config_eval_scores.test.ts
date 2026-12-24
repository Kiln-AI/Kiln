import { get } from "svelte/store"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  eval_result,
  eval_scores_summary,
} from "$lib/utils/compare/__tests__/comparison_fixtures"

const { mockGet } = vi.hoisted(() => ({ mockGet: vi.fn() }))
vi.mock("$lib/api_client", () => ({ client: { GET: mockGet } }))

const { create_run_config_eval_scores } = await import(
  "./run_config_eval_scores"
)

const BATCH =
  "/api/projects/{project_id}/tasks/{task_id}/run_configs/eval_scores"

const summary = (tokens: number) =>
  eval_scores_summary([eval_result("e1")], tokens)

/** The run configs requested on their own, in order. */
const single_requests = () =>
  mockGet.mock.calls
    .filter(([path]) => path !== BATCH)
    .map(([, options]) => options.params.path.run_config_id)

describe("create_run_config_eval_scores", () => {
  beforeEach(() => {
    mockGet.mockReset()
    vi.spyOn(console, "error").mockImplementation(() => {})
  })
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it("loads all run configs in one request, then only new ones", async () => {
    mockGet.mockResolvedValueOnce({ data: { a: summary(1), b: summary(2) } })
    const store = create_run_config_eval_scores("p", "t")
    await store.load(["a", "b"])
    expect(mockGet).toHaveBeenCalledTimes(1)
    expect(mockGet.mock.calls[0][0]).toBe(BATCH)

    mockGet.mockResolvedValueOnce({ data: summary(3) })
    await store.load(["a", "b", "c"])
    expect(single_requests()).toEqual(["c"])
    expect(get(store).scores.c).toEqual(summary(3))
    expect(get(store).loading.c).toBe(false)
  })

  it("does nothing without run configs", async () => {
    await create_run_config_eval_scores("p", "t").load([])
    expect(mockGet).not.toHaveBeenCalled()
  })

  it("requests each run config when the batch fails, and keeps their errors apart", async () => {
    mockGet.mockImplementation(async (path, options) => {
      if (path === BATCH) return { error: { message: "Batch failed" } }
      return options.params.path.run_config_id === "a"
        ? { data: summary(1) }
        : { error: { message: "Broken run config" } }
    })
    const store = create_run_config_eval_scores("p", "t")
    await store.load(["a", "b"])
    expect(get(store).scores).toEqual({ a: summary(1) })
    expect(get(store).errors.b).toContain("Broken run config")

    await store.load(["a", "b"])
    expect(single_requests()).toEqual(["a", "b"])
  })

  it("keeps the newest reload when they finish out of order", async () => {
    let finish_first: (response: unknown) => void = () => {}
    mockGet
      .mockReturnValueOnce(new Promise((resolve) => (finish_first = resolve)))
      .mockResolvedValueOnce({ data: summary(2) })
    const store = create_run_config_eval_scores("p", "t")
    const first = store.reload("a")
    await store.reload("a")
    finish_first({ data: summary(1) })
    await first
    expect(get(store).scores.a).toEqual(summary(2))
  })

  it("clears the error of a run config that loads", async () => {
    mockGet
      .mockResolvedValueOnce({ error: { message: "Broken run config" } })
      .mockResolvedValueOnce({ data: summary(1) })
    const store = create_run_config_eval_scores("p", "t")
    await store.reload("a")
    expect(get(store).errors.a).toBeDefined()
    await store.reload("a")
    expect(get(store).errors).toEqual({})
  })

  describe("reload_failed", () => {
    const BROKEN = { error: { message: "Broken" } }
    /** A store with the scores of `a`, and errors for the others. */
    async function with_failed(ids: string[]) {
      mockGet.mockImplementation(async (path, options) =>
        path !== BATCH && options.params.path.run_config_id === "a"
          ? { data: summary(1) }
          : BROKEN,
      )
      const store = create_run_config_eval_scores("p", "t")
      await store.load(["a", ...ids])
      expect(Object.keys(get(store).errors)).toEqual(ids)
      mockGet.mockClear()
      return store
    }

    it("is one request for several run configs, and keeps the scores it has", async () => {
      const store = await with_failed(["b", "c"])
      let finish: (response: unknown) => void = () => {}
      mockGet.mockReturnValue(new Promise((resolve) => (finish = resolve)))
      const reloading = store.reload_failed()
      expect(get(store)).toMatchObject({
        scores: { a: summary(1) },
        loading: { a: false, b: true, c: true },
      })
      finish({ data: { a: summary(9), b: summary(2), c: summary(3) } })
      await reloading
      expect(mockGet.mock.calls.map(([path]) => path)).toEqual([BATCH])
      expect(get(store)).toEqual({
        scores: { a: summary(1), b: summary(2), c: summary(3) },
        errors: {},
        loading: { a: false, b: false, c: false },
      })
    })

    it("only requests the one that failed", async () => {
      const store = await with_failed(["b"])
      mockGet.mockResolvedValue({ data: summary(2) })
      await store.reload_failed()
      expect(mockGet).toHaveBeenCalledTimes(1)
      expect(single_requests()).toEqual(["b"])
      expect(get(store).errors).toEqual({})
    })

    it("loads the others when a broken run config fails the batch", async () => {
      const store = await with_failed(["b", "c"])
      mockGet.mockImplementation(async (path, options) =>
        path !== BATCH && options.params.path.run_config_id === "b"
          ? { data: summary(2) }
          : BROKEN,
      )
      await store.reload_failed()
      expect(single_requests()).toEqual(["b", "c"])
      expect(get(store).scores.b).toEqual(summary(2))
      expect(Object.keys(get(store).errors)).toEqual(["c"])
    })

    it("replaces old scores whose reload failed", async () => {
      const store = await with_failed(["b"])
      mockGet.mockResolvedValue(BROKEN)
      await store.reload("a")
      expect(get(store).scores.a).toEqual(summary(1))
      mockGet.mockResolvedValue({ data: { a: summary(9), b: summary(2) } })
      await store.reload_failed()
      expect(get(store).scores.a).toEqual(summary(9))
    })
  })

  it("renames a score", async () => {
    mockGet.mockResolvedValueOnce({ data: summary(1) })
    const store = create_run_config_eval_scores("p", "t")
    await store.reload("a")
    store.rename_score("e1", "overall", "Is polite")
    expect(
      get(store).scores.a.eval_results[0].score_display_names.overall,
    ).toBe("Is polite")
  })
})
