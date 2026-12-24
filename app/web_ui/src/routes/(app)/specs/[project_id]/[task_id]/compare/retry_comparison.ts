import type {
  ComparisonSelection,
  RunConfigComparisonStore,
} from "$lib/stores/run_config_comparison"
import type { RunConfigEvalScoresStore } from "$lib/stores/run_config_eval_scores"
import type { TaskEvalsStore } from "$lib/stores/task_evals"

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

/** Loads everything on the page that failed to load. */
export async function retry_comparison(
  selection: ComparisonSelection,
  comparison: RunConfigComparisonStore,
  eval_scores: RunConfigEvalScoresStore,
  task_evals: TaskEvalsStore,
): Promise<void> {
  await Promise.all([
    comparison.load(selection),
    retry_scores(eval_scores, task_evals),
  ])
}
