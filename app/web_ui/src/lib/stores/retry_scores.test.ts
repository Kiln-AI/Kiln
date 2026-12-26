import { describe, expect, it, vi } from "vitest"
import { retry_scores } from "./retry_scores"
import type { RunConfigEvalScoresStore } from "./run_config_eval_scores"
import type { TaskEvalsStore } from "./task_evals"

describe("retry_scores", () => {
  it("loads the evals, their specs, and the scores that failed", async () => {
    const task_evals = { load_evals: vi.fn(), load_specs: vi.fn() }
    const eval_scores = { reload_failed: vi.fn() }
    await retry_scores(
      eval_scores as unknown as RunConfigEvalScoresStore,
      task_evals as unknown as TaskEvalsStore,
    )
    expect(task_evals.load_evals).toHaveBeenCalledTimes(1)
    expect(task_evals.load_specs).toHaveBeenCalledTimes(1)
    expect(eval_scores.reload_failed).toHaveBeenCalledTimes(1)
  })
})
