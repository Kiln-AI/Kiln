import type {
  ComparisonCell,
  ComparisonRow,
  Eval,
  EvalOutputScore,
  RunConfigEvalScoresSummary,
  Spec,
} from "$lib/types"
import { formatLatency, score_display_name } from "$lib/utils/formatters"
import { string_to_json_key } from "$lib/utils/json_schema_editor/json_schema_templates"
import type { Change } from "./compare_rows"

/** Each run config's scores on every eval, by run config id. */
export type EvalScores = Record<string, RunConfigEvalScoresSummary>

/** A group of values the charts can plot: an eval's scores, or usage. */
export type ComparisonFeature = {
  category: string
  items: { label: string; key: string }[]
  has_default_eval_config: boolean | undefined
  eval_id: string
}

type MeanUsage = NonNullable<RunConfigEvalScoresSummary["mean_usage"]>
export type UsageKey = Extract<
  keyof MeanUsage,
  | "mean_input_tokens"
  | "mean_output_tokens"
  | "mean_total_tokens"
  | "mean_cost"
  | "mean_total_llm_latency_ms"
>

export const USAGE_FEATURE_ID = "kiln_cost_section"
const USAGE_KEY_PREFIX = "cost"

function format_tokens(value: number): string {
  return value.toLocaleString("en-US", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })
}

export const USAGE_METRICS: readonly {
  key: UsageKey
  label: string
  format: (value: number) => string
}[] = [
  { key: "mean_input_tokens", label: "Input Tokens", format: format_tokens },
  { key: "mean_output_tokens", label: "Output Tokens", format: format_tokens },
  { key: "mean_total_tokens", label: "Total Tokens", format: format_tokens },
  {
    key: "mean_cost",
    label: "Cost (USD)",
    format: (value) => `$${value.toFixed(7)}`,
  },
  {
    key: "mean_total_llm_latency_ms",
    label: "Latency",
    format: formatLatency,
  },
]

export function usage_value(
  summary: RunConfigEvalScoresSummary | undefined,
  key: UsageKey,
): number | null {
  return summary?.mean_usage?.[key] ?? null
}

const EVEN = "even"
const NO_PERCENTAGE = "N/A"

/** The change from `base`, such as "+7.7%". Null when either is missing. */
export function percent_difference(
  base: number | null,
  compare: number | null,
): string | null {
  if (base === null || compare === null) return null
  if (base === 0) return compare === 0 ? EVEN : NO_PERCENTAGE

  const percent = ((compare - base) / base) * 100
  const size = Math.abs(percent)
  if (size < 0.01) return EVEN
  const digits = size < 1 ? 2 : size < 10 ? 1 : 0
  return `${percent >= 0 ? "+" : ""}${percent.toFixed(digits)}%`
}

/**
 * A usage metric's change from the baseline, where less is better. Null when
 * there's no percentage to show.
 */
export function usage_change(
  baseline: RunConfigEvalScoresSummary | undefined,
  candidate: RunConfigEvalScoresSummary | undefined,
  key: UsageKey,
): { text: string; change: Change } | null {
  const base = usage_value(baseline, key)
  const compare = usage_value(candidate, key)
  if (base === null || compare === null) return null
  const text = percent_difference(base, compare)
  if (text === null || text === NO_PERCENTAGE) return null
  if (text === EVEN) return { text, change: "none" }
  return { text, change: compare < base ? "better" : "worse" }
}

function label_from_score_key(score_key: string): string {
  return score_key.replace(/_/g, " ").replace(/\b\w/g, (l) => l.toUpperCase())
}

/** What the charts can plot for these run configs. Usage is always last. */
export function comparison_features(
  run_config_ids: string[],
  scores: EvalScores,
): ComparisonFeature[] {
  const features = new Map<string, ComparisonFeature>()
  for (const id of run_config_ids) {
    for (const result of scores[id]?.eval_results ?? []) {
      const eval_id = result.eval_id ?? ""
      let feature = features.get(eval_id)
      if (!feature) {
        feature = {
          category: result.eval_name || eval_id,
          items: [],
          has_default_eval_config: !result.missing_default_eval_config,
          eval_id,
        }
        features.set(eval_id, feature)
      }
      for (const score_key of Object.keys(
        result.eval_config_result?.results ?? {},
      )) {
        const key = `${eval_id}::${score_key}`
        if (!feature.items.some((item) => item.key === key)) {
          feature.items.push({
            key,
            label:
              result.score_display_names?.[score_key] ||
              label_from_score_key(score_key),
          })
        }
      }
    }
  }
  return [
    ...features.values(),
    {
      category: "Average Usage, Cost & Latency",
      items: USAGE_METRICS.map(({ key, label }) => ({
        label,
        key: `${USAGE_KEY_PREFIX}::${key}`,
      })),
      has_default_eval_config: undefined,
      eval_id: USAGE_FEATURE_ID,
    },
  ]
}

/** Drops the evals `keep_eval` refuses. Usage always stays. */
export function filter_features(
  features: ComparisonFeature[],
  keep_eval: (eval_id: string) => boolean,
): ComparisonFeature[] {
  return features.filter(
    (feature) =>
      feature.eval_id === USAGE_FEATURE_ID || keep_eval(feature.eval_id),
  )
}

/** A run config's value for the `key` of one of the features' items. */
export function feature_value(
  scores: EvalScores,
  run_config_id: string | null,
  key: string,
): number | null {
  const summary = run_config_id ? scores[run_config_id] : undefined
  const [prefix, value_key] = key.split("::")
  if (!summary || !value_key) return null

  if (prefix === USAGE_KEY_PREFIX) {
    const metric = USAGE_METRICS.find((metric) => metric.key === value_key)
    return metric ? usage_value(summary, metric.key) : null
  }
  const result = summary.eval_results.find((r) => r.eval_id === prefix)
  return result?.eval_config_result?.results[value_key]?.mean_score ?? null
}

/** `scores` with one score renamed, for every run config. */
export function with_score_name(
  scores: EvalScores,
  renamed: { eval_id: string; score_key: string; display_name: string },
): EvalScores {
  return Object.fromEntries(
    Object.entries(scores).map(([id, summary]) => [
      id,
      {
        ...summary,
        eval_results: summary.eval_results.map((result) =>
          result.eval_id === renamed.eval_id
            ? {
                ...result,
                score_display_names: {
                  ...result.score_display_names,
                  [renamed.score_key]: renamed.display_name,
                },
              }
            : result,
        ),
      },
    ]),
  )
}

/**
 * Rows for the table when the comparison didn't load. They have no changes and
 * no likely ranges, so nothing on them can be read as a tested result.
 */
export function rows_from_eval_scores(
  run_config_ids: string[],
  scores: EvalScores,
  evals: Eval[],
  specs: Spec[],
): ComparisonRow[] {
  const loaded_ids = run_config_ids.filter((id) => scores[id])
  // Every run config lists the same evals, so the first one names the rows.
  const results = scores[loaded_ids[0]]?.eval_results ?? []
  return results.flatMap((result) => {
    const evaluator = evals.find((e) => e.id === result.eval_id)
    if (!evaluator?.id) return []
    const eval_id = evaluator.id
    return evaluator.output_scores.map((score): ComparisonRow => {
      const score_key = string_to_json_key(score.name)
      return {
        eval_id,
        eval_name: evaluator.name,
        spec_id: result.spec_id ?? null,
        eval_config_id: result.missing_default_eval_config
          ? null
          : result.eval_config_result?.eval_config_id ?? null,
        score_key,
        score_name:
          result.score_display_names?.[score_key] || score_display_name(score),
        score_type: score.type,
        direction: score.direction,
        priority: evaluator.priority ?? 1,
        tags: specs.find((spec) => spec.id === result.spec_id)?.tags ?? [],
        dataset_size: result.dataset_size,
        cells: Object.fromEntries(
          loaded_ids.map((id) => [
            id,
            plain_cell(scores[id], eval_id, score_key, score),
          ]),
        ),
        changes: {},
      }
    })
  })
}

function plain_cell(
  summary: RunConfigEvalScoresSummary,
  eval_id: string,
  score_key: string,
  score: EvalOutputScore,
): ComparisonCell {
  const result = summary.eval_results.find(
    (r) => r.eval_id === eval_id,
  )?.eval_config_result
  const score_summary = result?.results[score_key]
  // A critical failure is stored as -1, so this type's mean isn't a pass rate.
  const is_critical = score.type === "pass_fail_critical"
  const value = is_critical ? null : score_summary?.mean_score ?? null
  return {
    level:
      value === null
        ? null
        : { value, low: null, high: null, n: score_summary?.n_used ?? 0 },
    percent_complete: result?.percent_complete ?? 0,
    n_excluded: is_critical ? 0 : result?.n_excluded ?? 0,
  }
}
