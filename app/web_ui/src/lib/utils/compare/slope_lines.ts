import type { ComparisonRow } from "$lib/types"
import {
  change_at,
  has_run,
  missing_score_text,
  row_label,
  type Change,
  type Confidence,
} from "./compare_rows"
import { format_score, score_position } from "./score_format"

export type SlopePoint = {
  /**
   * From 0 at the bottom of the score's range to 1 at the top. Null when there's
   * no complete score, and `text` says why.
   */
  position: number | null
  text: string
}

export type SlopeLine = {
  key: string
  name: string
  change: Change
  baseline: SlopePoint
  candidate: SlopePoint
}

/** A line for each row, from the baseline's score to one candidate's. */
export function slope_lines(
  rows: ComparisonRow[],
  n_scores_by_eval: Record<string, number>,
  baseline_id: string,
  candidate_id: string,
  confidence: Confidence,
): SlopeLine[] {
  return rows.map((row) => {
    const { name, suffix } = row_label(row, n_scores_by_eval)
    return {
      key: `${row.eval_id}::${row.score_key}`,
      name: name + suffix,
      change: change_at(row, candidate_id, confidence),
      baseline: slope_point(row, baseline_id),
      candidate: slope_point(row, candidate_id),
    }
  })
}

function slope_point(row: ComparisonRow, run_config_id: string): SlopePoint {
  const cell = row.cells[run_config_id]
  if (!has_run(row, run_config_id) || !cell.level) {
    return { position: null, text: missing_score_text(cell) }
  }
  return {
    position: score_position(row.score_type, cell.level.value),
    text: format_score(row.score_type, cell.level.value),
  }
}

/** Whether every row is a pass rate, so one axis from 0 to 100% fits them all. */
export function share_percent_axis(rows: ComparisonRow[]): boolean {
  return rows.every(
    ({ score_type }) =>
      score_type === "pass_fail" || score_type === "pass_fail_critical",
  )
}
