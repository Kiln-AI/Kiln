import { retry_scores } from "$lib/stores/retry_scores"
import type {
  ComparisonSelection,
  RunConfigComparisonStore,
} from "$lib/stores/run_config_comparison"
import type { RunConfigEvalScoresStore } from "$lib/stores/run_config_eval_scores"
import type { TaskEvalsStore } from "$lib/stores/task_evals"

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
