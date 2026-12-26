import { set_or_delete } from "./url_params"

/** What the user picked on the Compare Overview chart. */
export type ChartUrlState = {
  /** The metrics, by key. Null for the default. */
  x_axis: string | null
  y_axis: string | null
  /** Whether each axis is set to a log scale. Only x is by default. */
  x_log: boolean
  y_log: boolean
}

export function read_chart_url(params: URLSearchParams): ChartUrlState {
  return {
    x_axis: params.get("x_axis") || null,
    y_axis: params.get("y_axis") || null,
    x_log: params.get("x_scale") !== "linear",
    y_log: params.get("y_scale") === "log",
  }
}

/** A copy of `params` with the chart's state in it. Other parameters are kept. */
export function write_chart_url(
  params: URLSearchParams,
  state: ChartUrlState,
): URLSearchParams {
  const written = new URLSearchParams(params)
  set_or_delete(written, "x_axis", state.x_axis ?? "")
  set_or_delete(written, "y_axis", state.y_axis ?? "")
  set_or_delete(written, "x_scale", state.x_log ? "" : "linear")
  set_or_delete(written, "y_scale", state.y_log ? "log" : "")
  return written
}
