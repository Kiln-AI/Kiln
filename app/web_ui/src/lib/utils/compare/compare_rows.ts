import type { ComparisonCell, ComparisonRow } from "$lib/types"

export type Confidence = "high" | "medium" | "all"
export type Change = "better" | "worse" | "none"
export type Section =
  | "improved"
  | "mixed"
  | "regressed"
  | "not_run"
  | "no_change"

/** The sections in the order the page shows them. */
export const SECTIONS: readonly Section[] = [
  "improved",
  "mixed",
  "regressed",
  "not_run",
  "no_change",
]

export type SummaryCounts = Record<Section, number> & {
  /** Rows in Mixed that got better on this candidate. */
  mixed_better: number
  /** Rows in Mixed that got worse on this candidate. */
  mixed_worse: number
}

export type TagCount = { tag: string; n_evals: number }

/** How a candidate's score differs from the baseline's, at a confidence. */
export function change_at(
  row: ComparisonRow,
  candidate_id: string,
  confidence: Confidence,
): Change {
  const change = row.changes[candidate_id]
  if (!change || change.direction === "same") {
    return "none"
  }
  if (confidence !== "all" && !change.significant[confidence]) {
    return "none"
  }
  return change.direction
}

/** Whether the row's eval has a complete result for a run config. */
export function has_run(row: ComparisonRow, run_config_id: string): boolean {
  return row.cells[run_config_id]?.percent_complete === 1
}

/** What the page says where a run config has no complete score. */
export function missing_score_text(cell: ComparisonCell | undefined): string {
  // This run config's scores didn't load.
  if (!cell) return "Error"
  if (cell.percent_complete === 1) return "–"
  return cell.percent_complete > 0 ? "Eval Incomplete" : "Not run"
}

/** A change in words. "significantly" is for changes that passed a test. */
export function change_text(change: Change, confidence: Confidence): string {
  if (change === "none") return ""
  return confidence === "all" ? change : `significantly ${change}`
}

export function section_of(
  row: ComparisonRow,
  candidate_ids: string[],
  confidence: Confidence,
): Section {
  const changes = candidate_ids.map((id) => change_at(row, id, confidence))
  const better = changes.includes("better")
  const worse = changes.includes("worse")
  if (better && worse) return "mixed"
  if (better) return "improved"
  if (worse) return "regressed"
  if (!candidate_ids.some((id) => has_run(row, id))) return "not_run"
  return "no_change"
}

/** The rows of each section, in the order they're given. */
export function group_by_section(
  rows: ComparisonRow[],
  candidate_ids: string[],
  confidence: Confidence,
): Record<Section, ComparisonRow[]> {
  const groups: Record<Section, ComparisonRow[]> = {
    improved: [],
    mixed: [],
    regressed: [],
    not_run: [],
    no_change: [],
  }
  for (const row of rows) {
    groups[section_of(row, candidate_ids, confidence)].push(row)
  }
  return groups
}

const CHANGED_SECTIONS: readonly Section[] = ["improved", "mixed", "regressed"]

/** The rows the chart shows: any candidate changed. Keeps the order of `rows`. */
export function chart_rows(
  rows: ComparisonRow[],
  candidate_ids: string[],
  confidence: Confidence,
): ComparisonRow[] {
  return rows.filter((row) =>
    CHANGED_SECTIONS.includes(section_of(row, candidate_ids, confidence)),
  )
}

export function visible_rows(
  rows: ComparisonRow[],
  filter: { hidden_eval_ids: string[]; view_tag: string | null },
): ComparisonRow[] {
  const hidden = new Set(filter.hidden_eval_ids)
  return rows.filter(
    (row) =>
      !hidden.has(row.eval_id) &&
      (filter.view_tag === null || row.tags.includes(filter.view_tag)),
  )
}

function largest_change(row: ComparisonRow, candidate_ids: string[]): number {
  return Math.max(0, ...candidate_ids.map((id) => row.changes[id]?.size ?? 0))
}

/** Priority first, then the largest change on any candidate, then eval name. */
export function sort_rows(
  rows: ComparisonRow[],
  candidate_ids: string[],
): ComparisonRow[] {
  return [...rows].sort(
    (a, b) =>
      a.priority - b.priority ||
      largest_change(b, candidate_ids) - largest_change(a, candidate_ids) ||
      a.eval_name.localeCompare(b.eval_name),
  )
}

/** Each candidate's count in each section. Every candidate's add up to `rows`. */
export function summary_counts(
  rows: ComparisonRow[],
  candidate_ids: string[],
  confidence: Confidence,
): Record<string, SummaryCounts> {
  const counts: Record<string, SummaryCounts> = {}
  for (const id of candidate_ids) {
    counts[id] = {
      improved: 0,
      mixed: 0,
      regressed: 0,
      not_run: 0,
      no_change: 0,
      mixed_better: 0,
      mixed_worse: 0,
    }
  }
  for (const row of rows) {
    const is_mixed = section_of(row, candidate_ids, confidence) === "mixed"
    for (const id of candidate_ids) {
      const change = change_at(row, id, confidence)
      if (is_mixed) {
        counts[id].mixed += 1
        if (change === "better") counts[id].mixed_better += 1
        if (change === "worse") counts[id].mixed_worse += 1
      } else {
        // On its own, a candidate can only have improved, regressed, not run or
        // not changed.
        counts[id][section_of(row, [id], confidence)] += 1
      }
    }
  }
  return counts
}

/** The number of rows each eval has, by eval id. */
export function scores_per_eval(rows: ComparisonRow[]): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const row of rows) {
    counts[row.eval_id] = (counts[row.eval_id] ?? 0) + 1
  }
  return counts
}

/** A row's name on a chart, in full when `suffix` is added to `name`. */
export type RowLabel = {
  name: string
  /** The score's name, when its eval has several. Otherwise empty. */
  suffix: string
}

export function row_label(
  row: ComparisonRow,
  n_scores_by_eval: Record<string, number>,
): RowLabel {
  return {
    name: row.eval_name,
    suffix: n_scores_by_eval[row.eval_id] > 1 ? `: ${row.score_name}` : "",
  }
}

export function count_evals(rows: ComparisonRow[]): number {
  return new Set(rows.map((row) => row.eval_id)).size
}

/**
 * Every eval tag, with its number of evals that aren't hidden, most first. A
 * tag whose evals are all hidden stays in the list with 0.
 */
export function tag_counts(
  rows: ComparisonRow[],
  hidden_eval_ids: string[],
): TagCount[] {
  const tags = [...new Set(rows.flatMap((row) => row.tags))]
  return tags
    .map((tag) => ({
      tag,
      n_evals: count_evals(
        visible_rows(rows, { hidden_eval_ids, view_tag: tag }),
      ),
    }))
    .sort((a, b) => b.n_evals - a.n_evals || a.tag.localeCompare(b.tag))
}
