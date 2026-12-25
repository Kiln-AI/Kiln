import { beforeEach, describe, expect, it, vi } from "vitest"
import {
  comparison_row,
  run_cell,
  NOT_RUN,
} from "$lib/utils/compare/__tests__/comparison_fixtures"

const { mock_get, load_task, run_configs } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  load_task: vi.fn(),
  run_configs: [
    { id: "rc_1", name: "First agent" },
    { id: "rc_2", name: "Second agent" },
  ],
}))

vi.mock("$lib/api_client", () => ({ client: { GET: mock_get } }))
vi.mock("$lib/stores", () => ({
  load_task,
  get_task_composite_id: (project_id: string, task_id: string) =>
    `${project_id}:${task_id}`,
}))
vi.mock("$lib/stores/run_configs_store", async () => {
  const { writable } = await import("svelte/store")
  return {
    load_task_run_configs: vi.fn(),
    run_configs_by_task_composite_id: writable({ "p1:t1": run_configs }),
  }
})

const { load_default_run_config_scores } = await import(
  "./default_run_config_scores"
)

beforeEach(() => {
  mock_get.mockReset()
  load_task.mockResolvedValue({ default_run_config_id: "rc_2" })
})

describe("load_default_run_config_scores", () => {
  it("has the eval's complete scores", async () => {
    const row = (eval_id: string, score_key: string, cell: typeof NOT_RUN) =>
      comparison_row(eval_id, { score_key, cells: { rc_2: cell } })
    mock_get.mockResolvedValue({
      data: {
        rows: [
          row("e1", "correct", run_cell(0.75)),
          row("e1", "tone", run_cell(0.5, { percent_complete: 0.4 })),
          row("e1", "brevity", NOT_RUN),
          row("e2", "other", run_cell(0.9)),
        ],
      },
    })

    expect(await load_default_run_config_scores("p1", "t1", "e1")).toEqual({
      run_config_name: "Second agent",
      scores: { correct: 0.75 },
    })
    expect(mock_get.mock.calls[0][1].params.query).toEqual({
      run_config_ids: ["rc_2"],
    })
  })

  it("asks for nothing when the task has no default run config", async () => {
    load_task.mockResolvedValue({ default_run_config_id: null })
    expect(await load_default_run_config_scores("p1", "t1", "e1")).toBeNull()
    expect(mock_get).not.toHaveBeenCalled()
  })

  it("throws the server's error", async () => {
    mock_get.mockResolvedValue({ error: { message: "No access" } })
    await expect(
      load_default_run_config_scores("p1", "t1", "e1"),
    ).rejects.toEqual({ message: "No access" })
  })
})
