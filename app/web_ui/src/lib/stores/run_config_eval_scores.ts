import { get, writable, type Readable } from "svelte/store"
import { client } from "$lib/api_client"
import {
  with_score_name,
  type EvalScores,
} from "$lib/utils/compare/eval_scores"
import { createKilnError } from "$lib/utils/error_handlers"

export type EvalScoresState = {
  scores: EvalScores
  /** Error messages, by run config id. */
  errors: Record<string, string>
  /** Run config ids with a request running. */
  loading: Record<string, boolean>
}

export type RunConfigEvalScoresStore = Readable<EvalScoresState> & {
  load: (run_config_ids: string[]) => Promise<void>
  reload: (run_config_id: string) => Promise<void>
  rename_score: (
    eval_id: string,
    score_key: string,
    display_name: string,
  ) => void
}

function without(
  record: Record<string, string>,
  id: string,
): Record<string, string> {
  return Object.fromEntries(
    Object.entries(record).filter(([key]) => key !== id),
  )
}

/**
 * Every run config's mean scores and usage on a task's evals.
 *
 * The first `load` is one request for all of them. Later ones only request run
 * configs that have no scores yet: new ones, or all of them if that first
 * request failed, so that each error is reported on its own run config.
 */
export function create_run_config_eval_scores(
  project_id: string,
  task_id: string,
): RunConfigEvalScoresStore {
  const store = writable<EvalScoresState>({
    scores: {},
    errors: {},
    loading: {},
  })
  const { subscribe, update } = store
  let batch: Promise<void> | null = null
  const latest_request: Record<string, number> = {}

  function set_loading(run_config_ids: string[], loading: boolean) {
    update((state) => ({
      ...state,
      loading: {
        ...state.loading,
        ...Object.fromEntries(run_config_ids.map((id) => [id, loading])),
      },
    }))
  }

  async function load_batch(run_config_ids: string[]) {
    set_loading(run_config_ids, true)
    try {
      const { data, error } = await client.GET(
        "/api/projects/{project_id}/tasks/{task_id}/run_configs/eval_scores",
        { params: { path: { project_id, task_id } } },
      )
      if (error) throw error
      // Anything already here came from a later request for that run config.
      update((state) => ({ ...state, scores: { ...data, ...state.scores } }))
    } catch (e) {
      console.error("Failed to load eval scores for all run configs", e)
    } finally {
      set_loading(run_config_ids, false)
    }
  }

  async function reload(run_config_id: string) {
    const request = (latest_request[run_config_id] ?? 0) + 1
    latest_request[run_config_id] = request
    set_loading([run_config_id], true)
    try {
      const { data, error } = await client.GET(
        "/api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_scores",
        { params: { path: { project_id, task_id, run_config_id } } },
      )
      if (request !== latest_request[run_config_id]) return
      if (error) throw error
      update((state) => ({
        scores: { ...state.scores, [run_config_id]: data },
        errors: without(state.errors, run_config_id),
        loading: { ...state.loading, [run_config_id]: false },
      }))
    } catch (e) {
      if (request !== latest_request[run_config_id]) return
      update((state) => ({
        ...state,
        errors: {
          ...state.errors,
          [run_config_id]: createKilnError(e).getMessage(),
        },
        loading: { ...state.loading, [run_config_id]: false },
      }))
    }
  }

  async function load(run_config_ids: string[]) {
    if (run_config_ids.length === 0) return
    batch ??= load_batch(run_config_ids)
    await batch
    const { scores, errors, loading } = get(store)
    await Promise.all(
      run_config_ids
        .filter((id) => !scores[id] && !errors[id] && !loading[id])
        .map(reload),
    )
  }

  return {
    subscribe,
    load,
    reload,
    rename_score(eval_id, score_key, display_name) {
      update((state) => ({
        ...state,
        scores: with_score_name(state.scores, {
          eval_id,
          score_key,
          display_name,
        }),
      }))
    },
  }
}
