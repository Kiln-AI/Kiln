import { OFFERED_LEVEL, type EvalsFilter } from "./evals_filter"

export const MIN_COLUMNS = 2
export const MAX_COLUMNS = 10

/** Older links can hide the usage section, which they list as an eval. */
const USAGE_SECTION_ID = "kiln_cost_section"

export type CompareUrlState = EvalsFilter & {
  /** One per column, the baseline first. Null is an empty column. */
  run_config_ids: (string | null)[]
  hidden_eval_ids: string[]
  /** The Compare Overview chart's metrics, by key. Null for the default. */
  x_axis: string | null
  y_axis: string | null
  /** Whether each axis is set to a log scale. Only x is by default. */
  x_log: boolean
  y_log: boolean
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
  return {
    run_config_ids: without_repeats(
      Array.from({ length: columns }, (_, i) => ids[i] ?? null),
    ),
    hidden_eval_ids: [
      ...new Set(split_list(params.get("hidden_evals"))),
    ].filter((id) => id !== "" && id !== USAGE_SECTION_ID),
    // Older links can have a level that the page doesn't offer.
    confidence: params.get("confidence") === "all" ? "all" : OFFERED_LEVEL,
    view_tag: params.get("view_tag") || null,
    x_axis: params.get("x_axis") || null,
    y_axis: params.get("y_axis") || null,
    x_log: params.get("x_scale") !== "linear",
    y_log: params.get("y_scale") === "log",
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
  set_or_delete(written, "confidence", state.confidence === "all" ? "all" : "")
  set_or_delete(written, "view_tag", state.view_tag ?? "")
  set_or_delete(written, "x_axis", state.x_axis ?? "")
  set_or_delete(written, "y_axis", state.y_axis ?? "")
  set_or_delete(written, "x_scale", state.x_log ? "" : "linear")
  set_or_delete(written, "y_scale", state.y_log ? "log" : "")
  return written
}
