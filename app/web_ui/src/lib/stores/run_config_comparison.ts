import { writable, type Readable } from "svelte/store"
import { client } from "$lib/api_client"
import type { ComparisonRow } from "$lib/types"
import { createKilnError, type KilnError } from "$lib/utils/error_handlers"

export type ComparisonSelection = {
  baseline_id: string | null
  candidate_ids: string[]
}

export type LoadedComparison = ComparisonSelection & { rows: ComparisonRow[] }

export type RunConfigComparisonState = {
  loading: boolean
  error: KilnError | null
  /** The last comparison that loaded, kept while the next one loads. */
  comparison: LoadedComparison | null
}

export type RunConfigComparisonStore = Readable<RunConfigComparisonState> & {
  load: (selection: ComparisonSelection) => Promise<void>
  reload: () => Promise<void>
  rename_score: (
    eval_id: string,
    score_key: string,
    display_name: string,
  ) => void
}

/**
 * How the selected run configs score on every eval of a task, and what changed
 * against the baseline. Only the latest `load` or `reload` is kept: a response
 * that arrives after a newer request is dropped.
 */
export function create_run_config_comparison(
  project_id: string,
  task_id: string,
): RunConfigComparisonStore {
  const { subscribe, set, update } = writable<RunConfigComparisonState>({
    loading: false,
    error: null,
    comparison: null,
  })
  let selection: ComparisonSelection = { baseline_id: null, candidate_ids: [] }
  let latest_request = 0

  async function reload() {
    const request = ++latest_request
    const { baseline_id, candidate_ids } = selection
    const run_config_ids = baseline_id
      ? [baseline_id, ...candidate_ids]
      : candidate_ids
    if (run_config_ids.length === 0) {
      set({ loading: false, error: null, comparison: null })
      return
    }

    update((state) => ({ ...state, loading: true }))
    try {
      const { data, error } = await client.GET(
        "/api/projects/{project_id}/tasks/{task_id}/run_configs/comparison",
        {
          params: {
            path: { project_id, task_id },
            query: {
              run_config_ids,
              ...(baseline_id ? { baseline_run_config_id: baseline_id } : {}),
            },
          },
        },
      )
      if (request !== latest_request) return
      if (error) throw error
      set({
        loading: false,
        error: null,
        comparison: { baseline_id, candidate_ids, rows: data.rows },
      })
    } catch (e) {
      if (request !== latest_request) return
      set({ loading: false, error: createKilnError(e), comparison: null })
    }
  }

  return {
    subscribe,
    reload,
    load(next) {
      selection = next
      // An error is about the run configs it was requested for.
      update((state) => ({ ...state, error: null }))
      return reload()
    },
    rename_score(eval_id, score_key, display_name) {
      update((state) => ({
        ...state,
        comparison: state.comparison && {
          ...state.comparison,
          rows: state.comparison.rows.map((row) =>
            row.eval_id === eval_id && row.score_key === score_key
              ? { ...row, score_name: display_name }
              : row,
          ),
        },
      }))
    },
  }
}
