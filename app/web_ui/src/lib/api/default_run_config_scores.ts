import { get } from "svelte/store"
import { client } from "$lib/api_client"
import { get_task_composite_id, load_task } from "$lib/stores"
import {
  load_task_run_configs,
  run_configs_by_task_composite_id,
} from "$lib/stores/run_configs_store"

export type DefaultRunConfigScores = {
  run_config_name: string
  /** By score key. Has only scores whose result on the test set is complete. */
  scores: Record<string, number>
}

/**
 * How a task's default run config scores on an eval's test set. Null when the
 * task has no default run config.
 */
export async function load_default_run_config_scores(
  project_id: string,
  task_id: string,
  eval_id: string,
): Promise<DefaultRunConfigScores | null> {
  const [task] = await Promise.all([
    load_task(project_id, task_id),
    load_task_run_configs(project_id, task_id),
  ])
  const run_config_id = task?.default_run_config_id
  const run_config = get(run_configs_by_task_composite_id)[
    get_task_composite_id(project_id, task_id)
  ]?.find((config) => config.id === run_config_id)
  if (!run_config_id || !run_config) return null

  const { data, error } = await client.GET(
    "/api/projects/{project_id}/tasks/{task_id}/run_configs/comparison",
    {
      params: {
        path: { project_id, task_id },
        query: { run_config_ids: [run_config_id] },
      },
    },
  )
  if (error) throw error

  const scores: DefaultRunConfigScores["scores"] = {}
  for (const row of data.rows) {
    const cell = row.cells[run_config_id]
    if (row.eval_id === eval_id && cell?.level && cell.percent_complete === 1) {
      scores[row.score_key] = cell.level.value
    }
  }
  return { run_config_name: run_config.name, scores }
}
