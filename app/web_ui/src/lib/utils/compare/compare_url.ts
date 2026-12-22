import type { Confidence } from "./compare_rows"
import { USAGE_FEATURE_ID } from "./eval_scores"

export const MIN_COLUMNS = 2
export const MAX_COLUMNS = 10

export type CompareUrlState = {
  /** One per column, the baseline first. Null is an empty column. */
  run_config_ids: (string | null)[]
  hidden_eval_ids: string[]
  confidence: Confidence
  /** Null is the Changes view. */
  view_tag: string | null
}

function split_list(value: string | null): string[] {
  return (value ?? "").split(",").map((part) => part.trim())
}

/** Empties every column that repeats an earlier one, so no id appears twice. */
function without_repeats(ids: (string | null)[]): (string | null)[] {
  return ids.map((id, i) => (ids.indexOf(id) === i ? id : null))
}

function read_column_count(params: URLSearchParams, n_ids: number): number {
  const columns = Number(params.get("columns") ?? n_ids)
  if (!Number.isInteger(columns)) {
    return MIN_COLUMNS
  }
  return Math.min(Math.max(columns, MIN_COLUMNS), MAX_COLUMNS)
}

export function read_compare_url(params: URLSearchParams): CompareUrlState {
  const ids = split_list(params.get("models")).map((id) => id || null)
  const columns = read_column_count(params, ids.length)
  const confidence = params.get("confidence")
  return {
    run_config_ids: without_repeats(
      Array.from({ length: columns }, (_, i) => ids[i] ?? null),
    ),
    // Older links can hide the usage section, which was listed as an eval.
    hidden_eval_ids: [
      ...new Set(split_list(params.get("hidden_evals"))),
    ].filter((id) => id !== "" && id !== USAGE_FEATURE_ID),
    confidence:
      confidence === "high" || confidence === "all" ? confidence : "medium",
    view_tag: params.get("view_tag") || null,
  }
}

function set_or_delete(params: URLSearchParams, key: string, value: string) {
  if (value) {
    params.set(key, value)
  } else {
    params.delete(key)
  }
}

/** A copy of `params` with the page's state in it. Other parameters are kept. */
export function write_compare_url(
  params: URLSearchParams,
  state: CompareUrlState,
): URLSearchParams {
  const written = new URLSearchParams(params)
  written.set("columns", String(state.run_config_ids.length))
  written.set("models", state.run_config_ids.map((id) => id ?? "").join(","))
  set_or_delete(written, "hidden_evals", state.hidden_eval_ids.join(","))
  set_or_delete(
    written,
    "confidence",
    state.confidence === "medium" ? "" : state.confidence,
  )
  set_or_delete(written, "view_tag", state.view_tag ?? "")
  return written
}
