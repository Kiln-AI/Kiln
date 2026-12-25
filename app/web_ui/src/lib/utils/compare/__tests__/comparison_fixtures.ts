import type {
  ComparisonCell,
  ComparisonRow,
  Eval,
  RunConfigEvalScoresSummary,
} from "$lib/types"

type CellChange = ComparisonRow["changes"][string]
type EvalResult = RunConfigEvalScoresSummary["eval_results"][number]

/** A complete result on 10 cases. */
export function run_cell(
  value: number,
  overrides: Partial<ComparisonCell> = {},
): ComparisonCell {
  return {
    level: {
      value,
      low: Math.max(value - 0.1, 0),
      high: Math.min(value + 0.1, 1),
      n: 10,
    },
    percent_complete: 1,
    n_excluded: 0,
    under_target: null,
    ...overrides,
  }
}

/** A complete result on 10 cases that's under the row's target. */
export function under_cell(value: number): ComparisonCell {
  return run_cell(value, { under_target: true })
}

/** A complete result on 10 cases that meets the row's target. */
export function met_cell(value: number): ComparisonCell {
  return run_cell(value, { under_target: false })
}

export const NOT_RUN: ComparisonCell = {
  level: null,
  percent_complete: 0,
  n_excluded: 0,
  under_target: null,
}

/** A change that's significant at High unless `significant` says otherwise. */
export function change(
  direction: CellChange["direction"],
  overrides: Partial<CellChange> = {},
): CellChange {
  return {
    direction,
    significant: { high: true, medium: true },
    size: 0.2,
    n_paired: 10,
    n_better: 0,
    n_worse: 0,
    ...overrides,
  }
}

export const MEDIUM_ONLY = { high: false, medium: true }
export const NOT_SIGNIFICANT = { high: false, medium: false }

export function comparison_row(
  eval_id: string,
  overrides: Partial<ComparisonRow> = {},
): ComparisonRow {
  return {
    eval_id,
    eval_name: eval_id,
    spec_id: `spec_${eval_id}`,
    eval_config_id: `judge_${eval_id}`,
    score_key: "overall",
    score_name: "Overall",
    score_type: "pass_fail",
    direction: "higher_is_better",
    priority: 1,
    tags: [],
    dataset_size: 10,
    target: null,
    cells: {},
    changes: {},
    ...overrides,
  }
}

export function eval_result(
  eval_id: string,
  overrides: Partial<EvalResult> = {},
): EvalResult {
  return {
    eval_id,
    eval_name: `Eval ${eval_id}`,
    dataset_size: 10,
    missing_default_eval_config: false,
    spec_id: `spec_${eval_id}`,
    score_display_names: {},
    eval_config_result: {
      eval_config_id: `judge_${eval_id}`,
      results: {
        overall: {
          mean_score: 0.5,
          pass_rate: 0.5,
          n_used: 10,
          n_excluded: 0,
        },
      },
      percent_complete: 1,
      n_excluded: 0,
    },
    ...overrides,
  }
}

export function eval_scores_summary(
  eval_results: EvalResult[],
  mean_total_tokens: number | null = null,
): RunConfigEvalScoresSummary {
  return {
    eval_results,
    mean_usage:
      mean_total_tokens === null
        ? null
        : {
            mean_input_tokens: null,
            mean_output_tokens: null,
            mean_total_tokens,
            mean_cost: null,
            mean_total_llm_latency_ms: null,
          },
  }
}

export function usage_summary(
  mean_cost: number | null,
  mean_total_llm_latency_ms: number | null,
): RunConfigEvalScoresSummary {
  const summary = eval_scores_summary([], 1)
  return {
    ...summary,
    mean_usage: {
      ...summary.mean_usage!,
      mean_cost,
      mean_total_llm_latency_ms,
    },
  }
}

export function demo_eval(
  id: string,
  output_scores: Eval["output_scores"],
  overrides: Partial<Eval> = {},
): Eval {
  return {
    id,
    name: `Eval ${id}`,
    output_scores,
    priority: 1,
    ...overrides,
  } as Eval
}
