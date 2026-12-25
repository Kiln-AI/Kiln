import { get, writable, type Readable } from "svelte/store"
import { client } from "$lib/api_client"
import type { ComparisonRow } from "$lib/types"
import { createKilnError, type KilnError } from "$lib/utils/error_handlers"

export type ComparisonSelection = {
  baseline_id: string | null
  candidate_ids: string[]
}

export type ComparisonResult = ComparisonSelection &
  ({ rows: ComparisonRow[]; error: null } | { rows: null; error: KilnError })

export type RunConfigComparisonState = {
  /**
   * The run configs selected can't be shown yet. Stays false for a request that
   * only brings newer scores. True from the start, until the first `load` ends.
   */
  loading: boolean
  /** What loaded last, kept while the next one loads. Null for no run configs. */
  result: ComparisonResult | null
}

export type RunConfigComparisonStore = Readable<RunConfigComparisonState> & {
  load: (selection: ComparisonSelection) => Promise<void>
  /** Loads newer scores for the same run configs, without `loading`. */
  refresh: () => Promise<void>
  rename_score: (
    eval_id: string,
    score_key: string,
    display_name: string,
  ) => void
}

/** Whether a comparison of `loaded` has everything that `wanted` needs. */
function covers(
  loaded: ComparisonSelection,
  wanted: ComparisonSelection,
): boolean {
  return (
    loaded.baseline_id === wanted.baseline_id &&
    wanted.candidate_ids.every((id) => loaded.candidate_ids.includes(id))
  )
}

/**
 * How the selected run configs score on every eval of a task, and what changed
 * against the baseline. Only the latest request counts: a response that arrives
 * after a newer one was sent is dropped. Removing a candidate needs no request.
 */
export function create_run_config_comparison(
  project_id: string,
  task_id: string,
): RunConfigComparisonStore {
  const store = writable<RunConfigComparisonState>({
    loading: true,
    result: null,
  })
  let selection: ComparisonSelection = { baseline_id: null, candidate_ids: [] }
  /** What the latest request asked for, while it runs. Covers `selection`. */
  let running: ComparisonSelection | null = null

  async function request() {
    const requested = { ...selection }
    const { baseline_id, candidate_ids } = requested
    running = requested
    let result: ComparisonResult
    try {
      const { data, error } = await client.GET(
        "/api/projects/{project_id}/tasks/{task_id}/run_configs/comparison",
        {
          params: {
            path: { project_id, task_id },
            query: {
              run_config_ids: baseline_id
                ? [baseline_id, ...candidate_ids]
                : candidate_ids,
              ...(baseline_id ? { baseline_run_config_id: baseline_id } : {}),
            },
          },
        },
      )
      if (error) throw error
      result = { ...requested, rows: data.rows, error: null }
    } catch (e) {
      result = { ...requested, rows: null, error: createKilnError(e) }
    }
    if (running !== requested) return
    running = null
    // The cause can be a run config that was removed since.
    if (result.error && !covers(selection, requested)) {
      if (get(store).loading) await request()
      return
    }
    store.set({ loading: false, result: { ...result, ...selection } })
  }

  function has_selection(): boolean {
    return selection.baseline_id !== null || selection.candidate_ids.length > 0
  }

  return {
    subscribe: store.subscribe,
    async refresh() {
      if (has_selection()) await request()
    },
    async load(next) {
      selection = next
      if (!has_selection()) {
        running = null
        store.set({ loading: false, result: null })
        return
      }
      const { result } = get(store)
      const is_loaded = !!result?.rows && covers(result, next)
      store.set({
        loading: !is_loaded,
        result: is_loaded ? { ...result, ...next } : result,
      })
      // A running request can be a refresh, so its scores are still wanted.
      const is_requested = running ? covers(running, next) : is_loaded
      if (!is_requested) await request()
    },
    rename_score(eval_id, score_key, display_name) {
      store.update((state) => ({
        ...state,
        result: state.result?.rows
          ? {
              ...state.result,
              rows: state.result.rows.map((row) =>
                row.eval_id === eval_id && row.score_key === score_key
                  ? { ...row, score_name: display_name }
                  : row,
              ),
            }
          : state.result,
      }))
    },
  }
}
