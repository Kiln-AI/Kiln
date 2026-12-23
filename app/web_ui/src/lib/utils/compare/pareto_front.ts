import type { Metric } from "./chart_metrics"

/** Where one run config is on two metrics, or several with the same values. */
export type MetricPoint = { run_config_ids: string[]; x: number; y: number }

export type MetricsChart = {
  x: Metric
  y: Metric
  points: MetricPoint[]
  /** The points that no other point beats, from the best x to the best y. */
  front: MetricPoint[]
  /**
   * Whether the top left is the best corner. An informational score on either
   * axis has no best end, so then both axes run the normal way.
   */
  has_best_corner: boolean
  /** Whether an axis runs backwards, to have its best values at the top left. */
  x_reversed: boolean
  y_reversed: boolean
  /** Whether an axis has a log scale. */
  x_log: boolean
  y_log: boolean
}

/** Whether a log scale can show every point. It has no place for 0. */
export const fits_log_scale = (points: MetricPoint[], axis: "x" | "y") =>
  points.every((point) => point[axis] > 0)

/** An axis only gets the log scale it's set to when that fits its points. */
export function metrics_chart(
  x: Metric,
  y: Metric,
  run_config_ids: string[],
  log_setting: { x: boolean; y: boolean },
): MetricsChart {
  const has_best_corner = x.better !== null && y.better !== null
  const points = metric_points(run_config_ids, x, y)
  return {
    x,
    y,
    points,
    front: pareto_front(points, x.better, y.better),
    has_best_corner,
    x_reversed: has_best_corner && x.better === "higher",
    y_reversed: has_best_corner && y.better === "lower",
    x_log: log_setting.x && fits_log_scale(points, "x"),
    y_log: log_setting.y && fits_log_scale(points, "y"),
  }
}

/** Averages of the same scores in another order differ in their last digits. */
const without_float_noise = (value: number) => Number(value.toPrecision(12))

/** A point for each place that has a run config. */
export function metric_points(
  run_config_ids: string[],
  { values: x_values }: Pick<Metric, "values">,
  { values: y_values }: Pick<Metric, "values">,
): MetricPoint[] {
  const points = new Map<string, MetricPoint>()
  for (const id of run_config_ids) {
    const x_value = x_values.get(id)
    const y_value = y_values.get(id)
    if (x_value === undefined || y_value === undefined) continue
    const x = without_float_noise(x_value)
    const y = without_float_noise(y_value)
    const place = `${x},${y}`
    const point = points.get(place)
    if (point) point.run_config_ids.push(id)
    else points.set(place, { run_config_ids: [id], x, y })
  }
  return [...points.values()]
}

/**
 * The points that no other point beats, from the best x to the best y. A point
 * is beaten by one that's at least as good on both metrics, and better on one.
 * There are none without a direction for both.
 */
export function pareto_front(
  points: MetricPoint[],
  x_better: Metric["better"],
  y_better: Metric["better"],
): MetricPoint[] {
  if (x_better === null || y_better === null) return []
  const x_gain = (a: MetricPoint, b: MetricPoint) =>
    x_better === "higher" ? a.x - b.x : b.x - a.x
  const y_gain = (a: MetricPoint, b: MetricPoint) =>
    y_better === "higher" ? a.y - b.y : b.y - a.y
  const beats = (a: MetricPoint, b: MetricPoint) =>
    x_gain(a, b) >= 0 &&
    y_gain(a, b) >= 0 &&
    (x_gain(a, b) > 0 || y_gain(a, b) > 0)
  return points
    .filter((point) => !points.some((other) => beats(other, point)))
    .sort((a, b) => x_gain(b, a))
}
