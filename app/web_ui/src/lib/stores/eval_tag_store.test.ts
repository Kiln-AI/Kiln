import { describe, it, expect, vi, beforeEach } from "vitest"
import { get } from "svelte/store"
import type { Eval } from "$lib/types"

const { mock_get } = vi.hoisted(() => ({ mock_get: vi.fn() }))
vi.mock("$lib/api_client", () => ({ client: { GET: mock_get } }))

import {
  count_eval_tags,
  eval_tag_store_by_task_id,
  invalidate_eval_tags,
  load_eval_tags,
  set_eval_tags,
} from "./eval_tag_store"

function make_eval(overrides: Partial<Eval> = {}): Eval {
  return {
    id: "eval1",
    name: "Eval One",
    eval_set_filter_id: "tag::eval_set",
    eval_configs_filter_id: "tag::golden",
    output_scores: [{ name: "score", type: "pass_fail" }],
    priority: 1,
    status: "active",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  } as Eval
}

describe("count_eval_tags", () => {
  it("counts how many evals use each tag", () => {
    const evals = [
      make_eval({ id: "e1", tags: ["billing", "v3"] }),
      make_eval({ id: "e2", tags: ["v3"] }),
      make_eval({ id: "e3", tags: [] }),
      make_eval({ id: "e4", tags: null }),
    ]

    expect(count_eval_tags(evals)).toEqual({ billing: 1, v3: 2 })
  })

  it("leaves out archived evals", () => {
    const evals = [
      make_eval({ id: "e1", tags: ["kept"] }),
      make_eval({ id: "e2", tags: ["kept"], status: "deprecated" }),
      make_eval({ id: "e3", tags: ["kept", "retired"], status: "archived" }),
    ]

    expect(count_eval_tags(evals)).toEqual({ kept: 2 })
  })
})

describe("eval tag store", () => {
  beforeEach(() => {
    eval_tag_store_by_task_id.set({})
    mock_get.mockReset()
  })

  function answer_with(...evals: Eval[]) {
    mock_get.mockResolvedValue({
      data: { evals, load_error_count: 0 },
      error: undefined,
    })
  }

  it("loads counts once per task and reuses them", async () => {
    answer_with(make_eval({ tags: ["v3"] }))

    expect(await load_eval_tags("p1", "t1")).toEqual({ v3: 1 })
    expect(await load_eval_tags("p1", "t1")).toEqual({ v3: 1 })
    expect(mock_get).toHaveBeenCalledTimes(1)
  })

  it("remembers that a task has no eval tags", async () => {
    answer_with(make_eval({ tags: [] }))

    expect(await load_eval_tags("p1", "t1")).toEqual({})
    expect(get(eval_tag_store_by_task_id)["t1"]).toEqual({})
  })

  it("fetches again after the task's counts are invalidated", async () => {
    answer_with(make_eval({ tags: ["old"] }))
    await load_eval_tags("p1", "t1")

    invalidate_eval_tags("t1")
    answer_with(make_eval({ tags: ["new"] }))

    expect(await load_eval_tags("p1", "t1")).toEqual({ new: 1 })
  })

  it("returns no suggestions when a request fails", async () => {
    mock_get.mockResolvedValue({ data: undefined, error: { detail: "boom" } })

    expect(await load_eval_tags("p1", "t1")).toEqual({})
    expect(get(eval_tag_store_by_task_id)["t1"]).toBeUndefined()
  })

  it("uses counts the page set without fetching", async () => {
    set_eval_tags("t1", [make_eval({ tags: ["seeded"] })])

    expect(await load_eval_tags("p1", "t1")).toEqual({ seeded: 1 })
    expect(mock_get).not.toHaveBeenCalled()
  })
})
