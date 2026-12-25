import type { ComparisonRow } from "$lib/types"
import {
  count_results,
  type CandidateResult,
  type Change,
  type Confidence,
} from "./compare_rows"
import { usage_change, type EvalScores, type UsageKey } from "./eval_scores"

export type SummaryCell = {
  text: string
  /** The color of the arrow. There's no arrow for "none". */
  change: Change
  arrow: "up" | "down"
  /** Nothing to look at: no value, or a 0 next to a candidate with more. */
  is_empty: boolean
}

export type SummaryRow = {
  title: string
  /** Whether the title doesn't say which way is better. */
  is_neutral_title: boolean
  /** Null on a row that compares, as the baseline has no change of its own. */
  baseline_cell: SummaryCell | null
  /** One for each candidate, in their order. */
  cells: SummaryCell[]
}

type ResultCount = { result: CandidateResult; title: string; change: Change }

const CHANGED_COUNTS: readonly ResultCount[] = [
  { result: "improved", title: "Improved Evals", change: "better" },
  { result: "regressed", title: "Regressed Evals", change: "worse" },
]
const UNCHANGED_COUNTS: readonly ResultCount[] = [
  { result: "not_run", title: "Not Run Evals", change: "none" },
  { result: "no_change", title: "No Measurable Change Evals", change: "none" },
]

const USAGE: readonly { key: UsageKey; title: string }[] = [
  { key: "mean_cost", title: "Avg Cost" },
  { key: "mean_total_llm_latency_ms", title: "Avg Latency" },
]

/**
 * How each candidate did against the baseline: its number of rows with each
 * result, then its cost and latency. A row under target is counted for each run
 * config that is under, on top of its result. Leaves out a row that's empty for
 * all.
 */
export function summary_rows(
  rows: ComparisonRow[],
  baseline_id: string | null,
  candidate_ids: string[],
  confidence: Confidence,
  scores: EvalScores,
): SummaryRow[] {
  const counts = candidate_ids.map((id) => count_results(rows, id, confidence))
  const count_row = ({ result, title, change }: ResultCount): SummaryRow => ({
    title,
    is_neutral_title: false,
    baseline_cell: null,
    cells: counts.map((by_result) => count_cell(by_result[result], change)),
  })
  return [
    ...CHANGED_COUNTS.map(count_row),
    {
      title: "Under Target Evals",
      is_neutral_title: true,
      baseline_cell: baseline_id ? under_target_cell(rows, baseline_id) : null,
      cells: candidate_ids.map((id) => under_target_cell(rows, id)),
    },
    ...UNCHANGED_COUNTS.map(count_row),
    ...USAGE.map(({ key, title }) => ({
      title,
      is_neutral_title: true,
      baseline_cell: null,
      cells: candidate_ids.map((id) =>
        usage_cell(usage_change(scores[baseline_id ?? ""], scores[id], key)),
      ),
    })),
  ].filter(({ baseline_cell, cells }) =>
    [baseline_cell, ...cells].some((cell) => cell && !cell.is_empty),
  )
}

function under_target_cell(
  rows: ComparisonRow[],
  run_config_id: string,
): SummaryCell {
  const n_under = rows.filter(
    (row) => row.cells[run_config_id]?.under_target === true,
  ).length
  return count_cell(n_under, "none")
}

function count_cell(count: number, change: Change): SummaryCell {
  return {
    text: String(count),
    change: count > 0 ? change : "none",
    arrow: change === "worse" ? "down" : "up",
    is_empty: count === 0,
  }
}

function usage_cell(usage: ReturnType<typeof usage_change>): SummaryCell {
  return {
    text: usage?.text ?? "–",
    change: usage?.change ?? "none",
    arrow: usage?.change === "better" ? "down" : "up",
    is_empty: usage === null,
  }
}
