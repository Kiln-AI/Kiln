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

type MeanUsage = NonNullable<RunConfigEvalScoresSummary["mean_usage"]>
export type UsageKey = Extract<
  keyof MeanUsage,
  | "mean_input_tokens"
  | "mean_output_tokens"
  | "mean_total_tokens"
  | "mean_cost"
  | "mean_total_llm_latency_ms"
>

function format_tokens(value: number): string {
  return value.toLocaleString("en-US", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })
}

/** In the order the page shows them. */
export const USAGE_METRICS: readonly {
  key: UsageKey
  label: string
  unit?: string
  format: (value: number) => string
}[] = [
  {
    key: "mean_cost",
    label: "Cost",
    unit: "USD",
    format: (value) => `$${value.toFixed(7)}`,
  },
  {
    key: "mean_total_llm_latency_ms",
    label: "Latency",
    format: formatLatency,
  },
  { key: "mean_input_tokens", label: "Input Tokens", format: format_tokens },
  { key: "mean_output_tokens", label: "Output Tokens", format: format_tokens },
  { key: "mean_total_tokens", label: "Total Tokens", format: format_tokens },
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
 * The rows of any number of run configs, for the Compare Metrics chart, and for
 * the table when the comparison didn't load. They have no changes and no likely
 * ranges, so nothing on them can be read as a tested result. They have no targets
 * either: only the comparison says whether a score is under its target.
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
    const spec = specs.find((spec) => spec.id === result.spec_id)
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
        // Older evals keep their priority on their spec.
        priority: evaluator.priority ?? spec?.priority ?? 1,
        tags: spec?.tags ?? [],
        dataset_size: result.dataset_size,
        target: null,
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
  // A critical failure is stored as -1, so that type's mean isn't a pass rate.
  const value =
    (score.type === "five_star"
      ? score_summary?.mean_score
      : score_summary?.pass_rate) ?? null
  return {
    level:
      value === null
        ? null
        : { value, low: null, high: null, n: score_summary?.n_used ?? 0 },
    percent_complete: result?.percent_complete ?? 0,
    n_excluded: result?.n_excluded ?? 0,
    under_target: null,
  }
}
