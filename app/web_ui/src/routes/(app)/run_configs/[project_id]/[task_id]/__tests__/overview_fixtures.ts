import type { RunConfigEvalScoresSummary } from "$lib/types"
import {
  demo_eval,
  eval_result,
  usage_summary,
} from "$lib/utils/compare/__tests__/comparison_fixtures"

const TASK = "/api/projects/{project_id}/tasks/{task_id}"
export const EVALS = `${TASK}/evals`
export const SPECS = `${TASK}/specs`
export const BATCH_SCORES = `${TASK}/run_configs/eval_scores`
export const ONE_CONFIG_SCORES = `${TASK}/run_configs/{run_config_id}/eval_scores`

const EVAL_IDS = ["tone", "refunds"]

/** One of them, "Eval tone", is tagged core by the specs. */
export const demo_evals = EVAL_IDS.map((id) =>
  demo_eval(id, [
    { name: "Overall", type: "pass_fail", direction: "higher_is_better" },
  ]),
)
export const demo_specs = [{ id: "spec_tone", tags: ["core"] }]

/** The scores of a run config that has completed only the evals in `eval_ids`. */
export function scores_on(...eval_ids: string[]): RunConfigEvalScoresSummary {
  return {
    ...usage_summary(0.02, 900),
    eval_results: EVAL_IDS.map((id) =>
      eval_result(
        id,
        eval_ids.includes(id) ? {} : { eval_config_result: null },
      ),
    ),
  }
}
export const all_scores = () => scores_on(...EVAL_IDS)
