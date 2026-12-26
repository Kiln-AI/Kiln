import type { RunConfigEvalScoresStore } from "./run_config_eval_scores"
import type { TaskEvalsStore } from "./task_evals"

/** Loads the evals, their specs and the scores again, where they failed. */
export async function retry_scores(
  eval_scores: RunConfigEvalScoresStore,
  task_evals: TaskEvalsStore,
): Promise<void> {
  await Promise.all([
    task_evals.load_evals(),
    task_evals.load_specs(),
    eval_scores.reload_failed(),
  ])
}
