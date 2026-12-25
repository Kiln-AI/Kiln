import { describe, expect, it, vi } from "vitest"
import type { RunConfigComparisonStore } from "$lib/stores/run_config_comparison"
import type { RunConfigEvalScoresStore } from "$lib/stores/run_config_eval_scores"
import type { TaskEvalsStore } from "$lib/stores/task_evals"
import { retry_comparison } from "./retry_comparison"

describe("retry_comparison", () => {
  it("loads the comparison, the evals, and the scores that failed", async () => {
    const comparison = { load: vi.fn() }
    const task_evals = { load_evals: vi.fn(), load_specs: vi.fn() }
    const eval_scores = { reload_failed: vi.fn() }
    const selection = { baseline_id: "a", candidate_ids: ["b"] }
    await retry_comparison(
      selection,
      comparison as unknown as RunConfigComparisonStore,
      eval_scores as unknown as RunConfigEvalScoresStore,
      task_evals as unknown as TaskEvalsStore,
    )
    expect(comparison.load).toHaveBeenCalledWith(selection)
    expect(task_evals.load_evals).toHaveBeenCalledTimes(1)
    expect(task_evals.load_specs).toHaveBeenCalledTimes(1)
    expect(eval_scores.reload_failed).toHaveBeenCalledTimes(1)
  })
})
