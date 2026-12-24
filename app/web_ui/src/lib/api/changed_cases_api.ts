import { client } from "$lib/api_client"
import type {
  ChangedCase,
  ChangedCaseCounts,
  EvalRunWithTrace,
} from "$lib/types"
import type { EvalSplitName } from "$lib/utils/eval_splits"

/** One score of an eval, on a baseline and a candidate. */
export type ScorePair = {
  project_id: string
  task_id: string
  eval_id: string
  eval_config_id: string
  score_key: string
  baseline_id: string
  candidate_id: string
}

/** How many cases changed on each of the eval's sets. Has no case content. */
export async function get_changed_case_counts(
  pair: ScorePair,
  signal: AbortSignal,
): Promise<ChangedCaseCounts[]> {
  const { data, error } = await client.GET(
    "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases/counts",
    {
      params: {
        path: path_of(pair),
        query: {
          baseline_run_config_id: pair.baseline_id,
          score_key: pair.score_key,
        },
      },
      signal,
    },
  )
  if (error) throw error
  return data
}

/** The cases of one set that changed, with their content. */
export async function get_changed_cases(
  pair: ScorePair,
  split: EvalSplitName,
  signal: AbortSignal,
): Promise<ChangedCase[]> {
  const { data, error } = await client.GET(
    "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases",
    {
      params: {
        path: path_of(pair),
        query: {
          baseline_run_config_id: pair.baseline_id,
          score_key: pair.score_key,
          split,
        },
      },
      signal,
    },
  )
  if (error) throw error
  return data
}

/** One run of a case: its scores, the judge's reasoning and its conversation. */
export async function get_eval_run_result(
  pair: ScorePair,
  eval_run_id: string,
  signal: AbortSignal,
): Promise<EvalRunWithTrace> {
  const { project_id, task_id, eval_id, eval_config_id } = pair
  const { data, error } = await client.GET(
    "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/eval_run/{eval_run_id}/result",
    {
      params: {
        path: { project_id, task_id, eval_id, eval_config_id, eval_run_id },
      },
      signal,
    },
  )
  if (error) throw error
  return data
}

function path_of(pair: ScorePair) {
  const { project_id, task_id, eval_id, eval_config_id, candidate_id } = pair
  return {
    project_id,
    task_id,
    eval_id,
    eval_config_id,
    run_config_id: candidate_id,
  }
}
