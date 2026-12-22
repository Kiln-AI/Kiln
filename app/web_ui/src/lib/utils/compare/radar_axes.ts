import type { EvalScoresState } from "$lib/stores/run_config_eval_scores"
import type { ComparisonRow } from "$lib/types"
import {
  has_run,
  missing_score_text,
  row_label,
  type RowLabel,
} from "./compare_rows"
import { usage_value, USAGE_METRICS } from "./eval_scores"
import { format_score } from "./score_format"

export type RadarValue = {
  /**
   * Where it's drawn, from 0 at the center to 1 at the edge. Null when there's no
   * value to draw, and `text` says why.
   */
  share: number | null
  text: string
}

export type RadarAxis = RowLabel & {
  /** By run config id. */
  values: Record<string, RadarValue>
}

/** The highest value sits just inside the edge. */
const HEADROOM = 1.1

type UsageMetric = (typeof USAGE_METRICS)[number]

const USAGE_AXES: Partial<
  Record<UsageMetric["key"], { name: string; metric_name: string }>
> = {
  mean_cost: { name: "Cost Efficiency", metric_name: "Mean Cost" },
  mean_total_llm_latency_ms: { name: "Speed", metric_name: "Mean Latency" },
}

/**
 * An axis for each row, then Cost Efficiency and Speed. Each has its own scale,
 * which depends on every run config, so hiding one doesn't move the others.
 */
export function radar_axes(
  rows: ComparisonRow[],
  n_scores_by_eval: Record<string, number>,
  run_config_ids: string[],
  eval_scores: EvalScoresState,
): RadarAxis[] {
  return [
    ...rows.map((row) => ({
      ...row_label(row, n_scores_by_eval),
      values: score_values(row, run_config_ids),
    })),
    ...USAGE_METRICS.flatMap((metric) => {
      const axis = USAGE_AXES[metric.key]
      if (!axis) return []
      return {
        name: axis.name,
        suffix: "",
        values: usage_values(
          metric,
          axis.metric_name,
          run_config_ids,
          eval_scores,
        ),
      }
    }),
  ]
}

function score_values(
  row: ComparisonRow,
  run_config_ids: string[],
): Record<string, RadarValue> {
  const by_id = run_config_ids.map((id) => {
    const level = has_run(row, id) ? row.cells[id].level : null
    return [id, level?.value ?? null] as const
  })
  const highest = Math.max(0, ...by_id.map(([, value]) => value ?? 0))
  const scale = highest > 0 ? highest * HEADROOM : 1
  return Object.fromEntries(
    by_id.map(([id, value]): [string, RadarValue] => [
      id,
      value === null
        ? { share: null, text: missing_score_text(row.cells[id]) }
        : {
            share: Math.max(0, value / scale),
            text: format_score(row.score_type, value),
          },
    ]),
  )
}

function usage_values(
  { key, format }: UsageMetric,
  metric_name: string,
  run_config_ids: string[],
  { scores, errors, loading }: EvalScoresState,
): Record<string, RadarValue> {
  const by_id = run_config_ids.map(
    (id) => [id, usage_value(scores[id], key)] as const,
  )
  const all = by_id.flatMap(([, value]) => value ?? [])
  return Object.fromEntries(
    by_id.map(([id, value]): [string, RadarValue] => {
      if (value === null) {
        const text = loading[id] ? "Loading…" : errors[id] ? "Error" : "–"
        return [id, { share: null, text }]
      }
      const score = efficiency_score(value, all)
      const text = `${score.toFixed(1)} (${metric_name}: ${format(value)})`
      return [id, { share: score / 100, text }]
    }),
  )
}

// Keeps the best and the worst away from the edge and the center.
const EFFICIENCY_PADDING = 10
// From this difference up, as a share of the highest value, the scores use the
// full range. Smaller differences are pulled towards the middle.
const FULL_SPREAD_DIFFERENCE = 0.7

/** A cost or a time as a score from 0 to 100, where the lowest value is best. */
export function efficiency_score(value: number, all_values: number[]): number {
  const lowest = Math.min(...all_values)
  const highest = Math.max(...all_values)
  const range = highest - lowest
  if (range <= 0) return 50

  const position = (value - lowest) / range
  const score =
    EFFICIENCY_PADDING + (1 - position) * (100 - 2 * EFFICIENCY_PADDING)
  const spread = Math.min(1, range / highest / FULL_SPREAD_DIFFERENCE)
  return 50 + spread * (score - 50)
}
